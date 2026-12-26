"""
Load guards for the federal loaders (PSEO, HCM, composite scores, closed schools).

source_data.replace_table drops and recreates a table with whatever rows it gets, even none. If a
source changes shape (FSA renames the "All HCM" sheet or the "CLOSED DATE" column, Census changes
agg_level_pseo codes, a download returns an error page that parses as nothing), a loader would
"succeed" with an empty or partial table. check_rows runs BEFORE replace_table and raises
LoadGuardError instead, so the table already in the database is kept and the run fails loudly
(non-zero exit; refresh_data.py stops on it).

Checks:
- at least min_rows rows;
- every row has exactly one value per column;
- required columns are never NULL;
- at least min_share of rows have a value in each "mostly filled" column (e.g. school_id matched);
- the new load is not much smaller than the table it replaces (max_drop, default 20%), unless the
  caller passes allow_shrink=True (loader flag --allow-shrink) after checking the source by hand.
"""


class LoadGuardError(RuntimeError):
    """A new load looks broken; the existing table was left unchanged."""


def current_row_count(conn, table: str) -> int | None:
    """Rows in the existing table, or None when it does not exist yet."""
    with conn.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", (f"public.{table}",))
        if cursor.fetchone()[0] is None:
            return None
        cursor.execute(f"SELECT count(*) FROM {table}")
        return cursor.fetchone()[0]


def check_rows(table: str, columns: list[tuple], rows: list[tuple], *, min_rows: int,
               required: tuple[str, ...] = (), min_share: dict[str, float] | None = None,
               existing_rows: int | None = None, max_drop: float = 0.2, allow_shrink: bool = False) -> None:
    """Raise LoadGuardError when rows do not look like a complete, well-formed load of table."""
    names = [c[0] for c in columns]
    problems = []
    if len(rows) < min_rows:
        problems.append(f"{len(rows):,} rows, fewer than the minimum {min_rows:,}")
    bad_width = sum(1 for r in rows if len(r) != len(names))
    if bad_width:
        problems.append(f"{bad_width:,} rows do not have {len(names)} values")
    elif rows:
        for name in required:
            index = names.index(name)
            missing = sum(1 for r in rows if r[index] is None)
            if missing:
                problems.append(f"{missing:,} rows have no {name}")
        for name, share in (min_share or {}).items():
            index = names.index(name)
            filled = sum(1 for r in rows if r[index] is not None) / len(rows)
            if filled < share:
                problems.append(f"only {filled:.0%} of rows have {name} (expected at least {share:.0%})")
    if existing_rows and not allow_shrink and len(rows) < existing_rows * (1 - max_drop):
        problems.append(f"{len(rows):,} rows would replace {existing_rows:,} (a drop of more than "
                        f"{max_drop:.0%}; rerun with --allow-shrink only after checking the source)")
    if problems:
        raise LoadGuardError(f"{table}: refusing to replace the table (kept the existing one): " + "; ".join(problems))


def guarded(conn, table: str, columns: list[tuple], rows: list[tuple], allow_shrink: bool = False, **limits) -> None:
    """check_rows against the table currently in the database."""
    check_rows(table, columns, rows, existing_rows=current_row_count(conn, table), allow_shrink=allow_shrink, **limits)
