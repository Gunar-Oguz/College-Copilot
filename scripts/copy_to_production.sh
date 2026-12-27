#!/usr/bin/env bash
# Copy the college data from your local database to the production database (Supabase).
#
#   scripts/copy_to_production.sh "postgresql://postgres.<ref>:<password>@aws-0-us-east-1.pooler.supabase.com:5432/postgres"
#
# - Copies every data table (schools, IPEDS, careers, scores, Common Data Set cds_admissions/cds_aid, ...). Accounts, saved schools, notes,
#   reviews, plans, usage counts and logs are NOT copied and never touched on the target: the app
#   creates those tables itself on first start, so running this again later only refreshes the data.
# - programs (the biggest table) is copied for the most recent PROGRAM_YEARS years only (default 4, so
#   trend questions about programs work). Measured Dec 2026: 4 years = 842k rows, ~150-165 MB with
#   indexes; with the other data tables (~111 MB) the database is ~260-275 MB of Supabase's free 500 MB
#   (measured locally 26 Dec 2026, release v2: programs 4 years ~150 MB + other data tables 111 MB).
#   5 years would be ~310 MB. schools keeps every year.
# - Data tables are found automatically (everything except APP_TABLES below), so new source tables are
#   copied without listing them here. Federal additions (Dec 2026, docs/data/FEDERAL_ADDITIONS.md):
#   pseo_earnings (~12 MB), closed_schools (~4 MB), financial_responsibility_scores (~1 MB) and
#   heightened_cash_monitoring (~0.1 MB): about 17 MB in total. Release v2 also adds cds_admissions and
#   cds_aid (Common Data Set, ~0.3 MB), school_deadlines (~0.3 MB) and state_aid_programs (~0.1 MB).
#
# Options (environment variables):
#   SOURCE_DATABASE_URL  default: postgresql:///collegecopilot (your local database)
#   PROGRAM_YEARS        default: 4 (use 2 if the database ever nears 400 MB)
#   PG_BIN               folder with pg_dump/pg_restore/psql matching your local server's major version
set -euo pipefail

TARGET="${1:-${PRODUCTION_DATABASE_URL:-}}"
if [[ -z "$TARGET" ]]; then
  echo "Usage: $0 <production DATABASE_URL>" >&2
  exit 1
fi
SOURCE="${SOURCE_DATABASE_URL:-postgresql:///collegecopilot}"
PROGRAM_YEARS="${PROGRAM_YEARS:-4}"
if ! [[ "$PROGRAM_YEARS" =~ ^[1-9][0-9]*$ ]]; then
  echo "PROGRAM_YEARS must be a positive whole number, got: $PROGRAM_YEARS" >&2
  exit 1
fi

if [[ -z "${PG_BIN:-}" ]]; then
  major=$(psql "$SOURCE" -Atc "SHOW server_version_num" | cut -c1-2)
  for dir in "/opt/homebrew/opt/postgresql@$major/bin" "/usr/local/opt/postgresql@$major/bin" "/usr/lib/postgresql/$major/bin"; do
    [[ -x "$dir/pg_dump" ]] && PG_BIN="$dir" && break
  done
fi
PSQL="${PG_BIN:+$PG_BIN/}psql"
PG_DUMP="${PG_BIN:+$PG_BIN/}pg_dump"
PG_RESTORE="${PG_BIN:+$PG_BIN/}pg_restore"
echo "Using $("$PG_DUMP" --version)"

# Every other table is a data table and is copied, including school_deadlines (with its application_fee,
# fee_waiver_note, checked_on and verification columns) and state_aid_programs.
# Tables that belong to the running app, never copied or replaced.
APP_TABLES=(user_favorites user_notes user_reviews user_plans user_profiles user_checklist_items
            usage_tracking stripe_events query_logs feedback review_reports user_activity
            account_deletion_requests site_feedback daily_metrics shared_reports
            usage_monthly ai_usage_daily answer_cache plan_interest founding_subscribers
            user_workspace user_students user_student_schools user_student_notes user_workspace_audit)
# Same rule as database.is_app_table(): any table starting with user_ or with "report" in its name belongs to the
# app even if it isn't listed above yet, so a future per-user table is never dropped and replaced by the local
# copy (--clean below drops every table in the dump on the target). Security review 2026-12-27.
APP_TABLE_PATTERNS=("user_*" "*report*")
EXCLUDE=()
# Their id sequences too: pg_dump would otherwise copy them and the restore would try to drop a sequence
# the live app table still uses.
for t in "${APP_TABLES[@]}" "${APP_TABLE_PATTERNS[@]}"; do
  EXCLUDE+=(--exclude-table="public.$t" --exclude-table="public.${t}_*seq")
done

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

echo "1/4 Dumping data tables (programs structure only)..."
"$PG_DUMP" "$SOURCE" --format=custom --no-owner --no-privileges \
  "${EXCLUDE[@]}" --exclude-table-data=public.programs --file="$WORK/data.dump"

echo "2/4 Restoring into production..."
"$PSQL" "$TARGET" -v ON_ERROR_STOP=1 -qc "CREATE EXTENSION IF NOT EXISTS pg_trgm"
# --clean drops and recreates only the objects in the dump (the data tables), never the app tables.
# One transaction: on any error nothing changes on the target.
"$PG_RESTORE" --dbname="$TARGET" --no-owner --no-privileges --clean --if-exists --single-transaction \
  --exit-on-error "$WORK/data.dump"

YEARS=$("$PSQL" "$SOURCE" -Atc "SELECT string_agg(quote_literal(year), ',') FROM (SELECT DISTINCT year FROM programs ORDER BY year DESC LIMIT $PROGRAM_YEARS) y")
echo "3/4 Copying programs for years $YEARS..."
# One year at a time, with the statement timeout off in the same session: Supabase's default timeout
# cancelled a single 842k-row COPY halfway (26 Dec 2026), and the pooler ignores PGOPTIONS.
for y in $("$PSQL" "$SOURCE" -Atc "SELECT DISTINCT year FROM programs WHERE year IN ($YEARS) ORDER BY year DESC"); do
  "$PSQL" "$SOURCE" -v ON_ERROR_STOP=1 -c "\\copy (SELECT * FROM programs WHERE year = '$y') TO STDOUT" \
    | "$PSQL" "$TARGET" -v ON_ERROR_STOP=1 -c "SET statement_timeout = 0" -c "\\copy programs FROM STDIN"
  echo "   programs $y copied"
done

echo "4/4 Locking tables away from Supabase's public API and updating statistics..."
# Same as the app does at startup (database.restrict_public_api), so the data is never exposed in between.
"$PSQL" "$TARGET" -v ON_ERROR_STOP=1 -q <<'SQL'
DO $lock$
DECLARE t record;
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
    REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user LOOP
      EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
    END LOOP;
  END IF;
END
$lock$;
SET statement_timeout = 0;
ANALYZE;
SQL
"$PSQL" "$TARGET" -Atc "SELECT 'Done. Schools: ' || (SELECT count(*) FROM schools) || ', programs: ' || (SELECT count(*) FROM programs) || ', database size: ' || pg_size_pretty(pg_database_size(current_database()))"
