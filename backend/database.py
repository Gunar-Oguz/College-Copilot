"""
Database access for the app, on one of two backends:

- PostgreSQL (the full FastAPI app): DATABASE_URL or DB_NAME / DB_USER / DB_HOST / ...
- DuckDB (the Streamlit demo): a read-only file exported by scripts/export_duckdb.py, chosen when
  DB_BACKEND=duckdb or DUCKDB_PATH is set.

Application code writes PostgreSQL-style SQL with psycopg2 placeholders (%s, %(name)s); on DuckDB
the placeholders are translated and the session is configured to behave like PostgreSQL where it
matters for answers (integer division, NULL ordering). Untrusted SQL from the planner always goes
through validate_select() and run_readonly_query(), with a read-only connection, a timeout and a
row cap on both backends.
"""

import logging
import os
import re
import threading
import time
from contextlib import contextmanager

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # the DuckDB demo does not need PostgreSQL
    psycopg2 = None

try:
    import duckdb
except ImportError:  # the FastAPI app does not need DuckDB
    duckdb = None

logger = logging.getLogger(__name__)

MAX_ROWS = 500
STATEMENT_TIMEOUT_MS = 5000
TIMEOUT_MESSAGE = "canceling statement due to statement timeout"  # PostgreSQL's wording, on both backends

# Defense in depth on top of the read-only transaction: block multiple statements
# and server functions that read files or reach outside the database.
_FORBIDDEN_PATTERNS = [
    r"\bpg_\w+",  # system functions and views (pg_read_file, pg_stat_activity, pg_settings, ...)
    r"\blo_\w+\s*\(",
    r"\bdblink\w*",
    r"\bcopy\b",
    r"\binto\b",
    r"set_config",
    r"\bcurrent_setting\b",
    r"\w*_to_xml\w*\s*\(",  # query_to_xml('select ...') runs SQL hidden in a string
    r"\bxpath\w*\s*\(",
    # Other schemas: Supabase's auth, storage and vault (user emails, secrets) and the system catalogs.
    r"\b(auth|storage|vault|extensions|graphql|graphql_public|realtime|supabase_functions|pg_catalog"
    r"|information_schema|pg_toast)\"?\s*\.",
    r"\bu&['\"]",  # unicode-escaped names could spell a blocked word
    r"\buser_\w+",  # per-user data (saved schools, notes, reviews, plans, profiles, checklists)
    r"\b(query_logs|feedback|usage_tracking|stripe_events|school_photos)\b",  # logs, usage, billing, caches
    r"\b(review_reports|account_deletion_requests)\b",  # moderation and account deletion records
    r"\b(site_feedback|daily_metrics|shared_reports)\b",  # product feedback, usage counts, shared report links
    # DuckDB: file and network readers, SQL-in-a-string, catalog and extension commands.
    r"\bread_\w+\s*\(",
    r"\b(glob|query|query_table|sniff_csv|parquet_\w+|iceberg_\w+|delta_scan)\s*\(",
    r"\bduckdb_\w+\s*\(",
    r"\b(attach|detach|install|pragma|getvariable|setvariable)\b",
]

# The same formula and rounding as the PostgreSQL function created by load_zipcodes.py:
# haversine distance in miles, returned as a decimal rounded half away from zero to 0.1 mile.
MILES_BETWEEN_DUCKDB = """
CREATE OR REPLACE MACRO miles_between(lat1, lon1, lat2, lon2) AS
    round(CAST(3958.8 * 2 * asin(sqrt(
        pow(sin(radians(lat2 - lat1) / 2), 2)
        + cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lon2 - lon1) / 2), 2)
    )) AS DECIMAL(18, 6)), 1)
"""

# Per-cursor settings that make DuckDB answer like PostgreSQL.
DUCKDB_SESSION_SQL = (
    "SET integer_division = true",  # 7 / 2 = 3, as in PostgreSQL
    "SET default_null_order = 'nulls_last_on_asc_first_on_desc'",  # PostgreSQL's default NULL order
)


class UnsafeQueryError(ValueError):
    pass


class QueryTimeoutError(Exception):
    """An untrusted query ran longer than STATEMENT_TIMEOUT_MS (DuckDB backend)."""


# Errors from either database, for callers that turn them into messages.
DB_ERRORS: tuple[type[Exception], ...] = tuple(
    e for e in (getattr(psycopg2, "Error", None), getattr(duckdb, "Error", None), QueryTimeoutError) if e)


def backend() -> str:
    """'duckdb' or 'postgres'. Read on every call, so the demo can set DUCKDB_PATH at startup."""
    explicit = os.getenv("DB_BACKEND", "").strip().lower()
    if explicit in ("duckdb", "postgres"):
        return explicit
    return "duckdb" if os.getenv("DUCKDB_PATH") else "postgres"


# ---------- PostgreSQL ----------

# ---------- Connection pool ----------
# A hosted database is a network hop away, and opening a TLS connection for every query adds
# tens of milliseconds each time. Connections are kept open and reused instead. Callers keep
# using get_db_connection() / conn.close() (or `with get_db_connection() as conn`) as before:
# close() and leaving the `with` block hand the connection back to the pool.

# Sizing (per server process; multiply by WEB_CONCURRENCY for the whole app):
#   DB_POOL_SIZE   idle connections kept open for reuse (default 8)
#   DB_POOL_MAX    connections open at once; more requests wait for one (default 10, 0 = no cap)
#   DB_POOL_TIMEOUT seconds a request waits for a free connection before failing (default 10)
# Keep WEB_CONCURRENCY x DB_POOL_MAX under the database's connection limit (Supabase's session pooler
# allows 15 clients on the free and smallest paid plans, so 3 workers x 4 = 12 leaves room for scripts).
POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "8"))
POOL_MAX = int(os.getenv("DB_POOL_MAX", "10"))
POOL_TIMEOUT_S = float(os.getenv("DB_POOL_TIMEOUT", "10"))
STALE_AFTER_S = 60  # an idle connection is checked with SELECT 1 before reuse


class PoolExhausted(psycopg2.OperationalError):
    """Every connection this process may open is in use, and none came back within DB_POOL_TIMEOUT."""


class _Pool:
    def __init__(self, size: int, max_open: int = 0, timeout: float = 10.0):
        self._size = size
        self._idle: list[tuple[object, float]] = []  # (connection, returned at)
        self._lock = threading.Lock()
        self._permits = threading.BoundedSemaphore(max_open) if max_open > 0 else None
        self._timeout = timeout
        # Connections each thread holds. A thread that already holds one may open another without waiting
        # (nested queries), so it can never wait on itself.
        self._held: dict[int, int] = {}

    def _acquire(self) -> tuple[int, bool] | None:
        """A ticket (thread id, took a permit) for one connection; waits while the cap is reached."""
        if self._permits is None:
            return None
        thread = threading.get_ident()
        with self._lock:
            nested = self._held.get(thread, 0) > 0
        if not nested and not self._permits.acquire(timeout=self._timeout):
            raise PoolExhausted("database busy: every connection is in use, please try again")
        with self._lock:
            self._held[thread] = self._held.get(thread, 0) + 1
        return thread, not nested

    def _release(self, ticket: tuple[int, bool] | None) -> None:
        if ticket is None:
            return
        thread, permit = ticket
        with self._lock:
            left = self._held.get(thread, 0) - 1
            if left > 0:
                self._held[thread] = left
            else:
                self._held.pop(thread, None)
        if permit:
            self._permits.release()

    def take(self):
        """(connection, ticket); give both back with give_back()."""
        ticket = self._acquire()
        try:
            return self._take(), ticket
        except BaseException:
            self._release(ticket)
            raise

    def _take(self):
        while True:
            with self._lock:
                conn, returned_at = self._idle.pop() if self._idle else (None, 0.0)
            if conn is None:
                return _connect()
            if conn.closed:
                continue
            if time.monotonic() - returned_at < STALE_AFTER_S:
                return conn
            try:  # the server or a proxy may have dropped a long-idle connection
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                conn.rollback()
                return conn
            except psycopg2.Error:
                _close_quietly(conn)

    def give_back(self, conn, ticket: tuple[int, bool] | None = None) -> None:
        try:
            self._keep(conn)
        finally:
            self._release(ticket)

    def _keep(self, conn) -> None:
        if conn.closed:
            return
        try:
            # Clear everything a caller may have changed: open transaction, read-only mode,
            # SET LOCAL / set_config values (transaction-scoped, so the rollback clears them).
            conn.rollback()
            conn.reset()
        except psycopg2.Error:
            _close_quietly(conn)
            return
        with self._lock:
            if len(self._idle) < self._size:
                self._idle.append((conn, time.monotonic()))
                return
        _close_quietly(conn)

    def clear(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for conn, _ in idle:
            _close_quietly(conn)


def _close_quietly(conn) -> None:
    try:
        conn.close()
    except psycopg2.Error:
        pass


_pool = _Pool(POOL_SIZE, POOL_MAX, POOL_TIMEOUT_S)


class PooledConnection:
    """A psycopg2 connection that goes back to the pool on close() or at the end of a `with` block."""

    def __init__(self, conn, ticket: tuple[int, bool] | None = None):
        self._conn = conn
        self._ticket = ticket

    def _raw(self):
        if self._conn is None:
            raise psycopg2.InterfaceError("connection already returned to the pool")
        return self._conn

    def __getattr__(self, name):
        return getattr(self._raw(), name)

    def __enter__(self):
        self._raw()
        return self

    def __exit__(self, exc_type, exc, tb):
        conn = self._raw()
        try:
            if exc_type is None:
                conn.commit()
            else:
                conn.rollback()
        finally:
            self.close()
        return False

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            _pool.give_back(conn, self._ticket)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


@contextmanager
def startup_lock(key: int = 4242001):
    """Hold a PostgreSQL advisory lock, so several workers starting together set up tables one at a time.

    Without it, parallel CREATE TABLE IF NOT EXISTS / CREATE POLICY from each uvicorn worker can fail with
    duplicate-object errors. DuckDB (read-only) and an unreachable database just run without the lock.
    """
    conn = None
    if backend() == "postgres":
        try:
            conn = _connect()
            conn.autocommit = True
            with conn.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", (key,))
        except psycopg2.Error as e:
            logger.warning("Startup lock unavailable, continuing without it: %s", e)
            if conn is not None:
                _close_quietly(conn)
            conn = None
    try:
        yield
    finally:
        if conn is not None:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", (key,))
            except psycopg2.Error:
                pass
            _close_quietly(conn)


def get_db_connection() -> PooledConnection:
    return PooledConnection(*_pool.take())


def _connect():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return psycopg2.connect(database_url, connect_timeout=10, keepalives=1, keepalives_idle=30)
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME", "collegecopilot"),
        user=os.getenv("DB_USER", os.getenv("USER")),
        host=os.getenv("DB_HOST", "localhost"),
        password=os.getenv("DB_PASSWORD") or None,
        port=os.getenv("DB_PORT", "5432"),
    )


# ---------- DuckDB ----------

_duck_state: dict = {"conn": None, "path": None}
_duck_lock = threading.Lock()


def open_duckdb(path: str):
    """A read-only DuckDB connection with file and network access turned off."""
    if duckdb is None:
        raise RuntimeError("duckdb is not installed")
    return duckdb.connect(str(path), read_only=True, config={
        "enable_external_access": False,  # no read_csv('/etc/passwd'), no httpfs, no extensions
        "threads": int(os.getenv("DUCKDB_THREADS", "2")),
        "memory_limit": os.getenv("DUCKDB_MEMORY_LIMIT", "1GB"),
    })


def use_duckdb(conn, path: str | None = None) -> None:
    """Make this connection the app's database (the Streamlit app passes its cached connection)."""
    with _duck_lock:
        _duck_state.update(conn=conn, path=path)


def duckdb_connection():
    with _duck_lock:
        path = os.getenv("DUCKDB_PATH")
        if _duck_state["conn"] is None or (path and path != _duck_state["path"]):
            if not path:
                raise RuntimeError("Set DUCKDB_PATH to the DuckDB file (see scripts/export_duckdb.py)")
            _duck_state.update(conn=open_duckdb(path), path=path)
        return _duck_state["conn"]


def database_token() -> str:
    """Identifies the current database, for caches of data loaded from it."""
    return f"duckdb:{_duck_state['path'] or id(_duck_state['conn'])}" if backend() == "duckdb" else "postgres"


def _duck_cursor():
    cursor = duckdb_connection().cursor()
    for statement in DUCKDB_SESSION_SQL:
        cursor.execute(statement)
    return cursor


_PARAM_RE = re.compile(r"%\((\w+)\)s|%s|%%")


def to_duckdb_params(sql: str, params) -> tuple[str, list | dict | None]:
    """psycopg2 placeholders -> DuckDB ($name, ?); '%%' -> '%'. Only when params are given, like psycopg2."""
    if params is None:
        return sql, None
    names: list[str] = []

    def replace(match: re.Match) -> str:
        if match.group(0) == "%%":
            return "%"
        if match.group(1):
            names.append(match.group(1))
            return f"${match.group(1)}"
        return "?"

    converted = _PARAM_RE.sub(replace, sql)
    if isinstance(params, dict):
        return converted, {k: (list(v) if isinstance(v, tuple) else v) for k, v in params.items() if k in names}
    return converted, [list(v) if isinstance(v, tuple) else v for v in params]


_STRING_RE = re.compile(r"('(?:[^']|'')*')")
_NUMERIC_CAST_RE = re.compile(r"(::\s*|\bas\s+)(numeric|decimal)\b(\s*\(\s*\d+\s*(?:,\s*\d+\s*)?\))?", re.IGNORECASE)


def to_duckdb_sql(sql: str) -> str:
    """Planner SQL written for PostgreSQL, made to mean the same on DuckDB.

    PostgreSQL's unconstrained numeric is exact with any precision, but DuckDB's NUMERIC is
    DECIMAL(18,3), which would round 0.2546 to 0.255; such casts become DOUBLE. String literals
    are left alone.
    """
    def fix(part: str) -> str:
        def cast(match: re.Match) -> str:
            if match.group(3):  # numeric(p, s) has a fixed precision on both backends
                return f"{match.group(1)}DECIMAL{match.group(3)}"
            return f"{match.group(1)}DOUBLE"
        return _NUMERIC_CAST_RE.sub(cast, part)

    return "".join(part if i % 2 else fix(part) for i, part in enumerate(_STRING_RE.split(sql)))


def _rows(cursor, limit: int | None = None) -> list[dict]:
    if cursor.description is None:
        return []
    names = [d[0] for d in cursor.description]
    rows = cursor.fetchmany(limit) if limit is not None else cursor.fetchall()
    return [dict(zip(names, row)) for row in rows]


# ---------- shared ----------

def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    return re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)


def validate_select(sql: str) -> str:
    """Return a cleaned single SELECT statement, or raise UnsafeQueryError."""
    cleaned = _strip_comments(sql).strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeQueryError("Empty query")
    if ";" in cleaned:
        raise UnsafeQueryError("Only one statement is allowed")
    if not re.match(r"^(select|with)\b", cleaned, re.IGNORECASE):
        raise UnsafeQueryError("Only SELECT queries are allowed")
    for pattern in _FORBIDDEN_PATTERNS:
        if re.search(pattern, cleaned, re.IGNORECASE):
            raise UnsafeQueryError("Query uses a forbidden construct")
    # Every app table by name, so a table added to APP_TABLES is refused here too, not only by the planner role
    # (security review 2026-12-27: usage_monthly, ai_usage_daily and answer_cache were missing from the list above).
    if any(word.lower() in APP_TABLES for word in re.findall(r"[A-Za-z_][A-Za-z0-9_$]*", cleaned)):
        raise UnsafeQueryError("Query uses a forbidden construct")
    return cleaned


def run_readonly_query(sql: str, max_rows: int = MAX_ROWS) -> list[dict]:
    """Run an untrusted SELECT in a read-only transaction with a timeout and row cap."""
    cleaned = validate_select(sql)
    if backend() == "duckdb":
        return _run_readonly_duckdb(to_duckdb_sql(cleaned), max_rows)
    conn = get_db_connection()
    try:
        conn.set_session(readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SET LOCAL statement_timeout = %s", (STATEMENT_TIMEOUT_MS,))
            if planner_role_ready():
                cursor.execute(f"SET LOCAL ROLE {PLANNER_ROLE}")  # can only read the public college data
            cursor.execute(cleaned)
            rows = cursor.fetchmany(max_rows)
            return [dict(row) for row in rows]
    finally:
        conn.rollback()
        conn.close()


def _run_readonly_duckdb(sql: str, max_rows: int) -> list[dict]:
    """The file is opened read-only with external access off; a watchdog interrupts slow queries."""
    cursor = _duck_cursor()
    timed_out = threading.Event()

    def stop():
        timed_out.set()
        cursor.interrupt()

    watchdog = threading.Timer(STATEMENT_TIMEOUT_MS / 1000, stop)
    watchdog.start()
    try:
        cursor.execute(sql)
        return _rows(cursor, max_rows)
    except duckdb.Error as exc:
        if timed_out.is_set():
            raise QueryTimeoutError(TIMEOUT_MESSAGE) from exc
        raise
    finally:
        watchdog.cancel()
        cursor.close()


def execute_sql(sql: str, params: tuple | list | dict | None = None) -> list[dict]:
    """Run trusted, application-written SQL."""
    if backend() == "duckdb":
        cursor = _duck_cursor()
        try:
            cursor.execute(*[p for p in to_duckdb_params(sql, params) if p is not None])
            return _rows(cursor)
        finally:
            cursor.close()
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def table_exists(name: str) -> bool:
    if backend() == "duckdb":
        return bool(execute_sql("SELECT 1 AS ok FROM information_schema.tables WHERE table_name = %s", (name,)))
    return execute_sql("SELECT to_regclass(%s) IS NOT NULL AS ok", (name,))[0]["ok"]


def restrict_public_api() -> None:
    """On Supabase, keep every app table out of the public Data API.

    The browser gets the Supabase anon key (it is public by design) and could call Supabase's REST API
    directly. The app only talks to the database from the server, so the anon and authenticated roles
    get no table privileges, and row-level security is on for every table as a second lock. The app's
    own role owns the tables, so it is not affected. Does nothing on a plain Postgres server.
    """
    if backend() != "postgres":
        return
    roles = execute_sql("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
    names = [r["rolname"] for r in roles]
    if not names:
        return
    who = ", ".join(names)
    tables = execute_sql(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user"
    )
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {who}")
            cursor.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {who}")
            cursor.execute(f"REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM {who}")
            cursor.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {who}")
            cursor.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {who}")
            cursor.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM {who}")
            for row in tables:
                cursor.execute(f'ALTER TABLE public."{row["tablename"]}" ENABLE ROW LEVEL SECURITY')
    finally:
        conn.close()


# ---------- Read-only role for planner SQL ----------
# The regex checks in validate_select are one layer; the database role is the one that holds even if a
# query slips past them. planner_ro can read the college-data tables and nothing else: no user data,
# logs, usage or billing records. run_readonly_query switches to it for each untrusted query.

PLANNER_ROLE = "planner_ro"
APP_TABLES = {"query_logs", "feedback", "usage_tracking", "usage_monthly", "ai_usage_daily", "answer_cache",
              "stripe_events", "school_photos", "account_deletion_requests",
              "site_feedback", "daily_metrics", "shared_reports",
              # plans-fix (release v5): "Notify me" flags and the founding-price counter are live app state
              "plan_interest", "founding_subscribers"}
_planner_role: dict = {"ready": None}  # None until ensure_planner_role() has run in this process
_planner_role_lock = threading.Lock()


def is_app_table(name: str) -> bool:
    """Tables the app writes (user data, logs, billing, review reports), never readable by the planner."""
    return name.startswith("user_") or name in APP_TABLES or "report" in name


def ensure_planner_role() -> bool:
    """Create planner_ro and grant it SELECT on the public data tables only (idempotent, PostgreSQL only).

    Returns False, after logging an error, when the role can't be set up (e.g. no CREATEROLE privilege);
    planner queries then rely on validate_select alone.
    """
    if backend() != "postgres":
        return False
    with _planner_role_lock:
        try:
            try:
                _setup_planner_role()
            except psycopg2.Error:  # another server starting at the same moment may have created it first
                time.sleep(0.2)
                _setup_planner_role()
            _planner_role["ready"] = True
        except psycopg2.Error as e:
            logger.error("Could not set up the %s role, planner SQL is limited by validate_select only: %s",
                         PLANNER_ROLE, e)
            _planner_role["ready"] = False
        return _planner_role["ready"]


def planner_role_ready() -> bool:
    if _planner_role["ready"] is None:
        ensure_planner_role()
    return bool(_planner_role["ready"])


def _setup_planner_role() -> None:
    role = PLANNER_ROLE
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
            if not cursor.fetchone():
                cursor.execute(f"CREATE ROLE {role} NOLOGIN")
            # SET ROLE needs the SET option on the membership. On PostgreSQL 16+ a CREATEROLE user (Supabase's
            # postgres) is an ADMIN member of the roles it creates without SET, so check SET, not MEMBER.
            cursor.execute("SHOW server_version_num")
            pg16 = int(cursor.fetchone()[0]) >= 160000
            cursor.execute("SELECT pg_has_role(current_user, %s, %s)", (role, "SET" if pg16 else "MEMBER"))
            if not cursor.fetchone()[0]:
                if pg16:
                    cursor.execute(f"GRANT {role} TO current_user WITH INHERIT FALSE, SET TRUE")
                else:
                    cursor.execute(f"GRANT {role} TO current_user")
            cursor.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
            cursor.execute("SELECT tablename, rowsecurity FROM pg_tables "
                           "WHERE schemaname = 'public' AND tableowner = current_user")
            tables = cursor.fetchall()
            for name, row_security in tables:
                table = f'public."{name}"'
                cursor.execute(f"DROP POLICY IF EXISTS planner_read ON {table}")
                if is_app_table(name):
                    cursor.execute(f"REVOKE ALL ON {table} FROM {role}")
                    continue
                cursor.execute(f"GRANT SELECT ON {table} TO {role}")
                if row_security:  # on Supabase every table has row-level security on
                    cursor.execute(f"CREATE POLICY planner_read ON {table} FOR SELECT TO {role} USING (true)")
            cursor.execute("SELECT p.oid::regprocedure::text FROM pg_proc p "
                           "JOIN pg_namespace n ON n.oid = p.pronamespace "
                           "WHERE n.nspname = 'public' AND p.proname = 'miles_between'")
            for (signature,) in cursor.fetchall():
                cursor.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {role}")
    finally:
        conn.close()


def get_latest_year() -> str:
    rows = execute_sql("SELECT MAX(year) AS year FROM schools")
    return rows[0]["year"] if rows and rows[0]["year"] else "2024-25"


def get_data_sources() -> list[dict]:
    """Extra source tables (IPEDS, Opportunity Insights, ...) recorded by the loaders."""
    if not table_exists("data_sources"):
        return []
    return execute_sql("SELECT table_name, source, data_year FROM data_sources ORDER BY table_name")


SCHEMA_SQL = {
    "postgres": """
        SELECT c.table_name, c.column_name, c.data_type,
               col_description(format('%%I', c.table_name)::regclass, c.ordinal_position) AS note,
               obj_description(format('%%I', c.table_name)::regclass, 'pg_class') AS table_note
        FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.table_name = ANY(%s)
        ORDER BY c.table_name, c.ordinal_position
        """,
    # The export stored each column's PostgreSQL type and description, so the prompt is the same.
    "duckdb": """
        SELECT table_name, column_name, data_type, note, table_note
        FROM app_schema WHERE table_name = ANY(%s)
        ORDER BY table_name, ordinal_position
        """,
}


def get_schema(tables: tuple[str, ...] | None = None) -> str:
    """Columns of the core tables plus every loaded source table, with their descriptions."""
    if tables is None:
        tables = ("schools", "programs", *(s["table_name"] for s in get_data_sources()))
    rows = execute_sql(SCHEMA_SQL[backend()], (list(tables),))
    lines = []
    for table in tables:
        columns = [r for r in rows if r["table_name"] == table]
        table_note = columns[0]["table_note"] if columns else None
        lines.append(f"Table: {table}" + (f" ({table_note})" if table_note else ""))
        lines.extend(
            f"- {r['column_name']}: {r['data_type']}" + (f" -- {r['note']}" if r["note"] else "")
            for r in columns
        )
        lines.append("")
    return "\n".join(lines).strip()
