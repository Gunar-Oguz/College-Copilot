"""
Run the real CollegeCopilot app for local QA and load tests with the AI switched off (no AI money spent).

/ask goes through everything real (rate limits, daily limits, logging) except the Claude calls, which are
replaced by a canned answer after QA_FAKE_AI_MS milliseconds (default 300, about a real planner round trip
is 2-6 s, so this measures the app, not Anthropic). Campus photos are not fetched from Wikimedia.

    cd backend && WEB_CONCURRENCY=3 python ../tests/load/qa_server.py

Never used in production: render.yaml starts backend/serve.py.
"""

import os
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import main  # noqa: E402
import school_profile  # noqa: E402

FAKE_AI_SECONDS = int(os.getenv("QA_FAKE_AI_MS", "300")) / 1000


def fake_answer(question, history=None, summary_stats=None):
    time.sleep(FAKE_AI_SECONDS)
    return main.AskResponse(question=question, kind="result", response="(AI disabled for load test)"), [], "SELECT 1"


main.answer_question = fake_answer
school_profile.get_photo = lambda unitid: None
app = main.app

if __name__ == "__main__":
    import uvicorn

    import serve

    os.chdir(BACKEND)
    uvicorn.run("qa_server:app", host="127.0.0.1", port=int(os.getenv("PORT", "8000")),
                workers=serve.worker_count(), timeout_keep_alive=30, access_log=False)
