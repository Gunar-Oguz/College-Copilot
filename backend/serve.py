"""
Start the web server: uvicorn with several worker processes.

    python serve.py            # what the Dockerfile runs

WEB_CONCURRENCY sets the number of worker processes. When it isn't set, it is chosen from the memory
the container may use (about 600 MB per worker, 1 to 4 workers): 3 on Render Standard (2 GB),
1 on Render Starter (512 MB). Each worker is a separate Python process with its own database pool
(DB_POOL_MAX connections) and its own AI queue (AI_CONCURRENCY), so the totals are those x workers.
Rate limits are shared between workers through Redis when REDIS_URL is set (see counters.py).
"""

import os
from pathlib import Path

MB = 1024 * 1024
PER_WORKER_BYTES = 600 * MB
MAX_WORKERS = 4
CGROUP_FILES = ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes")


def memory_limit_bytes(files=CGROUP_FILES) -> int | None:
    """The container's memory limit (cgroup v2 or v1), or None when there is none to read."""
    for name in files:
        try:
            text = Path(name).read_text().strip()
        except OSError:
            continue
        if text.isdigit() and int(text) < 1 << 50:  # "max" or a huge number means no limit
            return int(text)
    return None


def default_workers(memory_bytes: int | None) -> int:
    if memory_bytes is None:
        return 1  # unknown (e.g. a laptop): one worker, like `uvicorn main:app`
    return max(1, min(MAX_WORKERS, memory_bytes // PER_WORKER_BYTES))


def worker_count(env=os.environ, files=CGROUP_FILES) -> int:
    configured = (env.get("WEB_CONCURRENCY") or "").strip()
    if configured:
        return max(1, int(configured))
    return default_workers(memory_limit_bytes(files))


def main() -> None:
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        workers=worker_count(),
        proxy_headers=True,          # trust the host's HTTPS proxy so redirects and links use https://
        forwarded_allow_ips="*",
        timeout_keep_alive=30,
        access_log=False,            # access lines pair visitors' IPs with what they did; errors still logged
    )


if __name__ == "__main__":
    main()
