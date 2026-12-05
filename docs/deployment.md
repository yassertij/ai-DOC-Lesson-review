# Deploying DOCUAI on a single VPS

Profile B (spec §12.2): one Linux server running Docker. Caddy terminates HTTPS with automatic
Let's Encrypt certificates; PostgreSQL (pgvector), the API, the document worker and the web app run
on a private Docker network. Only ports 80 and 443 are open.

## 1. Server

- Ubuntu 24.04 or Debian 12, 2 vCPU / 4 GB RAM / 40 GB disk is enough to start.
- Install Docker Engine with the Compose plugin, and `openssl`.
- Firewall: allow 22 (SSH, keys only), 80, 443. Nothing else.
- Point a DNS `A`/`AAAA` record for your domain at the server **before** the first start.

## 2. Configuration

```bash
git clone <your repository> /opt/docuai && cd /opt/docuai/deploy
cp .env.production.example .env && chmod 600 .env
```

Fill in `.env`:

| Variable | Notes |
|---|---|
| `DOMAIN`, `FRONTEND_ORIGIN` | your domain; origin must be `https://` |
| `POSTGRES_PASSWORD`, `DATABASE_URL` | the same long random password in both |
| `MASTER_KEY` | 32 random bytes, base64. **Store a copy outside the server** (password manager). Lose it and the database and every backup are unreadable. |
| `SMTP_*`, `MAIL_FROM` | a mail provider that supports STARTTLS on 587; needed for sign-up and password reset |

The API refuses to start in production if the master key, the origin or the database URL is unsafe.

## 3. Legal pages

Before opening to the public, fill every `[PLACEHOLDER]` in `apps/web/lib/legal.ts`
(operator, contact, host, authority, licence, date). They are highlighted on `/fr/privacy`,
`/fr/legal` (and `ar`, `en`) until replaced.

## 4. Start

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
curl -fsS https://$DOMAIN/api/v1/health
```

The API applies database migrations on start. The worker processes documents, generates courses and
runs the retention job every hour (expired exports, accounts past their 30-day grace period, logs
older than 90 days).

To create an admin: register normally, then
`docker compose -f docker-compose.prod.yml exec db psql -U docuai -c "update users set role='admin' where email='you@example.org'"`.

## 5. Backups

```bash
python3 -c "import secrets;print(secrets.token_urlsafe(32))" > backup.passphrase && chmod 600 backup.passphrase
./backup.sh                      # writes backups/docuai-<time>.tar.enc (+ .sha256)
crontab -e                       # 15 3 * * * cd /opt/docuai/deploy && ./backup.sh >> backup.log 2>&1
```

- A backup holds a `pg_dump` and the stored files (already encrypted with `MASTER_KEY`), encrypted
  again with AES-256 using the passphrase. Backups older than 35 days are deleted.
- Copy `backups/` off the server (e.g. `rclone`, `rsync`) — a backup on the same disk is not a backup.
- Keep the passphrase and `MASTER_KEY` together, off the server.

**Restore drill, at least once a quarter** (spec §11.6):

```bash
./restore-test.sh    # restores the latest backup into a throwaway stack and decrypts every file
```

**Real restore** (replaces the live data): `./restore.sh backups/docuai-<time>.tar.enc`

## 6. Updates

```bash
git pull && docker compose -f docker-compose.prod.yml up -d --build
```

Run `./backup.sh` first. Migrations run on start; downgrades are not automatic.

## 7. Load check

From any machine, with a verified test account:

```bash
DOCUAI_URL=https://$DOMAIN DOCUAI_EMAIL=... DOCUAI_PASSWORD=... python apps/api/scripts/load_test.py
```

It processes 10 PDFs of 20 pages at once and fails if a document takes 60 s or more, or if the API's
p95 latency degrades beyond 500 ms (spec §13.4). It deletes its documents afterwards.
