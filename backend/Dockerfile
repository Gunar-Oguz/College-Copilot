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
# --proxy-headers: trust the host's HTTPS proxy so redirects and links use https://
# --no-access-log: access lines pair visitors' IP addresses with what they did; errors are still logged
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 30 --no-access-log"]
