#!/usr/bin/env bash
# Restore a backup made by backup.sh into the stack of the given compose project (default: docuai).
# DESTRUCTIVE for that project's database and files. Usage: ./restore.sh backups/docuai-<ts>.tar.enc [project]
set -euo pipefail
cd "$(dirname "$0")"
file=$1; project=${2:-docuai}
: "${BACKUP_PASSPHRASE_FILE:=./backup.passphrase}"
COMPOSE="docker compose -p $project -f docker-compose.prod.yml"
set -a; . ./.env; set +a

sha256sum -c "$file.sha256"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass "file:$BACKUP_PASSPHRASE_FILE" -in "$file" | tar -C "$work" -xf -

$COMPOSE stop worker api web 2>/dev/null || true
$COMPOSE up -d db
until $COMPOSE exec -T db pg_isready -U "$POSTGRES_USER" >/dev/null; do sleep 1; done
$COMPOSE exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner < "$work/db.dump"
$COMPOSE run --rm -T --no-deps --entrypoint sh api -c 'rm -rf /data/storage/* && tar -C /data -xf -' < "$work/storage.tar"
services="db api worker web"; [ "$project" = docuai ] && services="$services caddy"
$COMPOSE up -d $services
echo "restore ok into project $project"
