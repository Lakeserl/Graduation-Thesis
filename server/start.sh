#!/bin/bash
set -euo pipefail

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}" --workers "${UVICORN_WORKERS:-1}" --proxy-headers
