"""Gunicorn config for production (Render / Docker). Uvicorn async workers."""
import multiprocessing
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"
worker_class = "uvicorn.workers.UvicornWorker"
# Default: 2 x CPU + 1, capped at 8 (each worker holds its own Mongo pool)
workers = int(os.environ.get("WEB_CONCURRENCY") or min(multiprocessing.cpu_count() * 2 + 1, 8))
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "60"))
graceful_timeout = 30
keepalive = 5
max_requests = 2000          # recycle workers to cap memory growth
max_requests_jitter = 200
forwarded_allow_ips = "*"    # Render's proxy sets X-Forwarded-*; client IP is resolved in-app
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
