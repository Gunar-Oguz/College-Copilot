"""Tests for the data refresh pipeline (scripts/refresh_data.py), its GitHub Actions workflow and the
production copy settings. No database or network: loaders are replaced by tiny fake commands."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("refresh_data", ROOT / "scripts" / "refresh_data.py")
refresh = importlib.util.module_from_spec(SPEC)
sys.modules["refresh_data"] = refresh
SPEC.loader.exec_module(refresh)

WORKFLOW = ROOT / ".github" / "workflows" / "data-refresh.yml"


def order(name: str) -> int:
    return refresh.STEP_NAMES.index(name)


def test_every_loader_is_in_the_pipeline_and_every_step_script_exists():
    scripts = {s.args[0] for s in refresh.STEPS}
    for step in refresh.STEPS:
        assert step.script.exists(), step.script
    loaders = {p.name for p in (ROOT / "backend").glob("load_*.py")}
    # Older single-year Scorecard loaders replaced by load_all_years.py.
    assert loaders - scripts == {"load_all_schools.py", "load_recent_years.py"}
    assert len(set(refresh.STEP_NAMES)) == len(refresh.STEP_NAMES)


def test_steps_run_in_dependency_order():
    assert refresh.STEP_NAMES[0] == "load_all_years"
    for later in ("load_programs", "load_aliases", "load_zipcodes", "load_census", "load_ipeds"):
        assert order("load_all_years") < order(later)
    for later in ("load_mobility", "load_default_rates", "load_irs990", "compute_scores"):
        assert order("load_ipeds") < order(later)
    assert order("compute_scores") > max(order(n) for n in refresh.STEP_NAMES if n.startswith("load_")
                                         and n not in ("load_deadlines", "load_state_aid"))
    assert refresh.STEP_NAMES[-1] == "document_sources"


def test_scorecard_steps_are_flagged_and_reload_ten_years():
    flagged = {s.name for s in refresh.STEPS if s.needs_scorecard_key}
    assert flagged == {"load_all_years", "load_programs", "load_aliases", "load_zipcodes"}
    schools = refresh.STEPS[order("load_all_years")]
    assert "--recreate" in schools.args
    assert schools.args[schools.args.index("--start-year") + 1] == "2015"


def test_select_steps():
    assert [s.name for s in refresh.select_steps()] == refresh.STEP_NAMES
    assert refresh.select_steps(start="document_sources")[0].name == "document_sources"
    assert len(refresh.select_steps(start="load_ipeds")) == len(refresh.STEPS) - order("load_ipeds")
    only = refresh.select_steps(only=["document_sources", "load_deadlines"])
    assert [s.name for s in only] == ["load_deadlines", "document_sources"]  # pipeline order, not argument order
    assert "load_irs990" not in [s.name for s in refresh.select_steps(skip=["load_irs990"])]
    with pytest.raises(ValueError, match="unknown step"):
        refresh.select_steps(only=["load_nothing"])


def fake_runner(exit_codes: dict[str, int], calls: list[str]):
    def run(step, log):
        calls.append(step.name)
        return exit_codes.get(step.name, 0)
    return run


def test_pipeline_runs_all_steps_and_logs_them(tmp_path):
    calls = []
    log = refresh.Log(tmp_path / "refresh.log")
    assert refresh.run_pipeline(list(refresh.STEPS), log, runner=fake_runner({}, calls)) is True
    log.close()
    assert calls == refresh.STEP_NAMES
    text = (tmp_path / "refresh.log").read_text()
    assert f"STEP 1/{len(refresh.STEPS)} load_all_years" in text
    assert "ok document_sources" in text


def test_pipeline_stops_at_the_first_failure(tmp_path):
    calls = []
    log = refresh.Log(tmp_path / "refresh.log")
    ok = refresh.run_pipeline(list(refresh.STEPS), log, runner=fake_runner({"load_ipeds": 3}, calls))
    log.close()
    assert ok is False
    assert calls[-1] == "load_ipeds" and "load_mobility" not in calls
    text = (tmp_path / "refresh.log").read_text()
    assert "FAILED load_ipeds (exit code 3)" in text
    assert "--from load_ipeds" in text


def test_run_step_streams_output_and_returns_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh, "BACKEND_DIR", tmp_path)
    (tmp_path / "ok.py").write_text("print('loaded 5 rows')")
    (tmp_path / "bad.py").write_text("import sys; print('boom'); sys.exit(4)")
    log = refresh.Log(tmp_path / "out.log")
    assert refresh.run_step(refresh.Step("ok", ("ok.py",), "test"), log) == 0
    assert refresh.run_step(refresh.Step("bad", ("bad.py",), "test"), log) == 4
    log.close()
    text = (tmp_path / "out.log").read_text()
    assert "loaded 5 rows" in text and "boom" in text


def test_main_list_and_bad_step(capsys):
    assert refresh.main(["--list"]) == 0
    assert "document_sources" in capsys.readouterr().out
    assert refresh.main(["--only", "load_nothing"]) == 2


def test_preflight_needs_the_scorecard_key_only_for_scorecard_steps(monkeypatch, tmp_path):
    monkeypatch.delenv("COLLEGE_SCORECARD_API_KEY", raising=False)

    class Conn:
        def close(self):
            pass

    monkeypatch.setattr(refresh, "connect", lambda: Conn())
    log = refresh.Log(None)
    assert refresh.preflight(refresh.select_steps(only=["load_all_years"]), log) is False
    assert refresh.preflight(refresh.select_steps(only=["load_deadlines"]), log) is True


def test_preflight_fails_without_a_database(monkeypatch):
    monkeypatch.setenv("COLLEGE_SCORECARD_API_KEY", "x")

    def no_db():
        raise OSError("connection refused")

    monkeypatch.setattr(refresh, "connect", no_db)
    assert refresh.preflight(list(refresh.STEPS), refresh.Log(None)) is False


# ---------- workflow ----------

def test_workflow_runs_monthly_and_by_hand():
    text = WORKFLOW.read_text()
    assert "workflow_dispatch:" in text
    cron = re.search(r'cron: "([^"]+)"', text).group(1).split()
    assert cron[2] != "*" and cron[3:] == ["*", "*"]  # a fixed day of every month
    assert "python scripts/refresh_data.py" in text


def test_workflow_uses_only_documented_secrets_and_never_copies_on_schedule():
    text = WORKFLOW.read_text()
    assert set(re.findall(r"secrets\.(\w+)", text)) == {"COLLEGE_SCORECARD_API_KEY", "PRODUCTION_DATABASE_URL"}
    copy_step = text[text.index("- name: Copy to production"):]
    assert "github.event_name == 'workflow_dispatch'" in copy_step and "inputs.copy_to_production" in copy_step
    assert "permissions:\n  contents: read" in text
    docs = (ROOT / "docs" / "DATA_SOURCES.md").read_text()
    for secret in ("COLLEGE_SCORECARD_API_KEY", "PRODUCTION_DATABASE_URL", "data-refresh.yml"):
        assert secret in docs


def test_data_sources_doc_matches_its_generator():
    sys.path.insert(0, str(ROOT / "backend"))
    pytest.importorskip("dotenv")
    from document_sources import REFRESH_NOTES

    assert "\n".join(REFRESH_NOTES) in (ROOT / "docs" / "DATA_SOURCES.md").read_text()


# ---------- production copy ----------

def test_production_keeps_at_least_four_years_of_programs():
    text = (ROOT / "scripts" / "copy_to_production.sh").read_text()
    default = int(re.search(r'PROGRAM_YEARS="\$\{PROGRAM_YEARS:-(\d+)\}"', text).group(1))
    assert default >= 4
