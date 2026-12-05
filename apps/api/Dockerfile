FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY app app
COPY migrations migrations
RUN pip install --no-cache-dir . \
 && useradd -m -u 10001 docuai \
 && mkdir -p /data/storage && chown docuai:docuai /data/storage
USER docuai
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --workers 2"]
