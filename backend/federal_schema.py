"""
Render data/federal_schema.sql from the federal loaders' column lists, so the reference schema can
never drift from what the loaders create (tests/test_federal_additions.py checks it).

Usage (from backend/):
    python federal_schema.py > ../data/federal_schema.sql
"""

import load_closed_schools
import load_fsa_oversight
import load_pseo

HEAD = """-- Federal additions (data team round 2). The loaders create these tables with
-- source_data.replace_table (drop + recreate on each load, column comments stored in Postgres);
-- this file mirrors their column lists for reference. Regenerate from backend/ with:
--   python federal_schema.py > ../data/federal_schema.sql
"""

def render() -> str:
    parts = [HEAD]
    for table, cols, module in [
        ("pseo_earnings", load_pseo.COLUMNS, "backend/load_pseo.py"),
        ("heightened_cash_monitoring", load_fsa_oversight.HCM_COLUMNS, "backend/load_fsa_oversight.py"),
        ("financial_responsibility_scores", load_fsa_oversight.COMPOSITE_COLUMNS, "backend/load_fsa_oversight.py"),
        ("closed_schools", load_closed_schools.COLUMNS, "backend/load_closed_schools.py"),
    ]:
        body = ",\n".join(f"    {n} {t}" for n, t, _ in cols)
        notes = "\n".join(f"--   {n}: {c}" for n, _, c in cols)
        parts.append(f"\n-- {table} (loaded by {module})\n{notes}\nCREATE TABLE IF NOT EXISTS {table} (\n{body}\n);\n")
    return "".join(parts)

if __name__ == "__main__":
    print(render(), end="")
