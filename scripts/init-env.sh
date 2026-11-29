#!/usr/bin/env bash
# Creates .env.prod for docker-compose.prod.yml from .env.prod.example, with every required
# secret generated. Run it once, from anywhere; it never overwrites an existing file:
#   scripts/init-env.sh [output file, default .env.prod]
# Needs openssl (in Git Bash on Windows). Review the result's model settings, then:
#   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:-$root/.env.prod}"

if [ -e "$out" ]; then
  # Its secrets are in use: new ones would lock the stack out of its own data (Postgres
  # keeps the password it was created with) and make stored API keys unreadable.
  echo "$out already exists; not overwriting it." >&2
  exit 1
fi

# Hex for the passwords: POSTGRES_PASSWORD goes into a URL, where @ : / # break it.
# OpenSearch demands upper and lower case, a digit and a symbol.
awk \
  -v postgres="$(openssl rand -hex 24)" \
  -v minio="$(openssl rand -hex 24)" \
  -v jwt="$(openssl rand -hex 32)" \
  -v enc="$(openssl rand -base64 32)" \
  -v opensearch="Ragnex-$(openssl rand -hex 12)" \
  '
  /^POSTGRES_PASSWORD=$/                 { print $0 postgres;   next }
  /^MINIO_ROOT_PASSWORD=$/               { print $0 minio;      next }
  /^JWT_SECRET=$/                        { print $0 jwt;        next }
  /^RAGNEX_ENCRYPTION_KEY=$/             { print $0 enc;        next }
  /^OPENSEARCH_INITIAL_ADMIN_PASSWORD=$/ { print $0 opensearch; next }
  { print }
  ' "$root/.env.prod.example" > "$out"
chmod 600 "$out"

echo "Created $out with generated secrets."
echo "Keep a copy of RAGNEX_ENCRYPTION_KEY apart from database backups (docs/deployment.md)."
