"""The age dialog must not come back after the user answers (stale cached user from before the answer)."""

import time

import user_data


class _Resp:
    def __init__(self, user):
        self.status_code = 200
        self._user = user

    def json(self):
        return self._user


def test_unconfirmed_user_is_not_cached(monkeypatch):
    user_data._token_cache.clear()
    calls = []
    states = [
        {"id": "u1", "user_metadata": {}},
        {"id": "u1", "user_metadata": {"age_confirmed_at": "2026-12-25T00:00:00Z", "age_group": "18_plus"}},
    ]

    def fake_get(url, headers=None, timeout=None):
        calls.append(url)
        return _Resp(states[min(len(calls) - 1, 1)])

    monkeypatch.setattr(user_data, "supabase_config", lambda: {"url": "https://x.supabase.co", "anon_key": "k"})
    monkeypatch.setattr(user_data.requests, "get", fake_get)
    monkeypatch.setattr(user_data, "token_expiry", lambda token: time.time() + 3600)

    first = user_data.get_user("same-token")
    assert not first["user_metadata"]
    second = user_data.get_user("same-token")  # after answering: must be fetched again, not served from cache
    assert second["user_metadata"]["age_group"] == "18_plus"
    third = user_data.get_user("same-token")  # confirmed accounts are cached as before
    assert len(calls) == 2 and third is second
    user_data._token_cache.clear()
