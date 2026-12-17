#!/bin/sh
# Role ứng dụng dub_app (chỉ quyền alembic cấp); migration chạy bằng role chủ POSTGRES_USER.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE dub_app LOGIN PASSWORD '${DUB_APP_PASSWORD:-dub_app}';
GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO dub_app;
SQL
