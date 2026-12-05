#!/usr/bin/env bash
# Quarterly restore drill (spec §11.6): restores the latest backup into a throwaway project
# (no published ports), checks the data and that stored files decrypt, then removes it.
set -euo pipefail
cd "$(dirname "$0")"
latest=$(ls -1t backups/docuai-*.tar.enc | head -1)
P=docuai-restoretest
cleanup() { docker compose -p $P -f docker-compose.prod.yml down -v >/dev/null 2>&1 || true; }
trap cleanup EXIT
./restore.sh "$latest" $P >/dev/null
docker compose -p $P -f docker-compose.prod.yml exec -T api python - <<'PY'
from sqlalchemy import func, select
from app.db import SessionLocal
from app.models import DocumentVersion, User
from app.services import storage
with SessionLocal() as db:
    users = db.scalar(select(func.count()).select_from(User))
    vs = list(db.scalars(select(DocumentVersion)))
    for v in vs:
        storage.get(v.storage_key, v.encryption_key_ref)  # raises if missing or not decryptable
print(f"restore drill ok: {users} users, {len(vs)} files decrypted")
PY
echo "tested: $latest"
