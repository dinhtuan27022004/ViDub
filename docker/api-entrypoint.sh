#!/bin/sh
# Chạy migration (role chủ) trước khi khởi động API; lệnh khác (pipeline, users) chạy thẳng.
set -e
if [ "$1" = "uvicorn" ] && [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  echo "alembic upgrade head"
  (cd /app/server && alembic upgrade head)
fi
exec "$@"
