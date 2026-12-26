"""
A stand-in for Supabase Auth, for local QA and load tests only (never deployed).

The app checks every sign-in token with GET {SUPABASE_URL}/auth/v1/user and deletes a user's own sign-in
with DELETE {SUPABASE_URL}/auth/v1/admin/users/<id>. This server answers both, so the real app can run
signed-in flows locally without a Supabase project or Google.

Tokens are "qa-<age>-<user id>", where <age> is the answer to the sign-up age question:
    18_plus, 13_17   -> answered, 13 or older
    under_13         -> answered "Under 13" (the app must refuse it)
    none             -> not answered yet (the app must ask before writing anything)

    python tests/load/fake_supabase.py --port 54321
    SUPABASE_URL=http://127.0.0.1:54321 SUPABASE_ANON_KEY=qa-anon ...

GET /qa/deleted lists the user ids deleted through the admin API (for checks). Deleted users get 401.
"""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = re.compile(r"^qa-(18_plus|13_17|under_13|none)-([\w-]{1,64})$")
deleted: list[str] = []


def user_for(token: str) -> dict | None:
    match = TOKEN.match(token or "")
    if not match or match.group(2) in deleted:
        return None
    age, user_id = match.groups()
    meta = {} if age == "none" else {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": age}
    return {"id": user_id, "email": f"{user_id}@example.test", "user_metadata": meta}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if self.path == "/qa/deleted":
            return self._send(200, deleted)
        if self.path == "/auth/v1/user":
            token = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
            user = user_for(token)
            return self._send(200, user) if user else self._send(401, {"msg": "invalid token"})
        self._send(404, {})

    def do_DELETE(self):  # noqa: N802
        match = re.match(r"^/auth/v1/admin/users/([\w-]+)$", self.path)
        if match and self.headers.get("apikey"):
            deleted.append(match.group(1))
            return self._send(200, {})
        self._send(404, {})

    def log_message(self, *args):  # quiet
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=54321)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
