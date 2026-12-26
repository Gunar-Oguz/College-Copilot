FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY frontend/ /frontend

# Run as an unprivileged user
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000
# serve.py runs uvicorn with WEB_CONCURRENCY worker processes (default from the container's memory:
# 3 on 2 GB, 1 on 512 MB), behind the host's HTTPS proxy, without access logs (they pair visitors' IPs
# with what they did; errors are still logged).
CMD ["python", "serve.py"]
