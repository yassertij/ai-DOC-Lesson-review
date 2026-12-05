#!/usr/bin/env bash
# Encrypted backup (spec §11.6): database dump + stored files, AES-256 with a passphrase file,
# kept 35 days. Cron example (daily 03:15):
#   15 3 * * * cd /opt/docuai/deploy && ./backup.sh >> backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
: "${BACKUP_DIR:=./backups}"
: "${BACKUP_PASSPHRASE_FILE:=./backup.passphrase}"   # chmod 600; keep a copy off the server
: "${KEEP_DAYS:=35}"
COMPOSE="docker compose -f docker-compose.prod.yml"
set -a; . ./.env; set +a

[ -s "$BACKUP_PASSPHRASE_FILE" ] || { echo "missing $BACKUP_PASSPHRASE_FILE" >&2; exit 1; }
mkdir -p "$BACKUP_DIR"
ts=$(date -u +%Y%m%dT%H%M%SZ)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT

$COMPOSE exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > "$work/db.dump"
$COMPOSE exec -T api tar -C /data -cf - storage > "$work/storage.tar"   # files are already encrypted
tar -C "$work" -cf - db.dump storage.tar \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass "file:$BACKUP_PASSPHRASE_FILE" \
  > "$BACKUP_DIR/docuai-$ts.tar.enc"
sha256sum "$BACKUP_DIR/docuai-$ts.tar.enc" > "$BACKUP_DIR/docuai-$ts.tar.enc.sha256"
find "$BACKUP_DIR" -name 'docuai-*.tar.enc*' -mtime +"$KEEP_DAYS" -delete
echo "backup ok: $BACKUP_DIR/docuai-$ts.tar.enc"
