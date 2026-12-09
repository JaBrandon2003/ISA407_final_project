# Local test stack

Everything binds to 127.0.0.1 only. Use this stack for functional testing, especially the security
cases (SEC-03 etc.) that must never be run against the public server.

## Start

```bash
docker compose -f deploy/docker-compose.yml up -d seaweedfs etcd milvus mongodb redis   # Attu left out (D-02)
bash testing/local/start_api.sh            # API on 127.0.0.1:8000, uses the key in rag_eval/.env.eval
cd apps/web && pnpm dev --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173.

## One-time data setup (already done on 2026-11-24)

```bash
set -a; . rag_eval/.env.eval; set +a
uv run python scripts/init_milvus_collection.py
uv run --package campus-api python scripts/init_indexes.py
uv run python scripts/ingest_articles.py --limit 1000        # 312 articles, 1,919 chunks
uv run python testing/local/apply_meta_local.py              # account / publish_time from articles_meta.json (offline)
uv run python scripts/sync_metadata_to_milvus.py
uv run --package campus-api python testing/local/create_test_users.py   # two local test users
```

Test accounts and their random passwords are in `testing/local/test_account.local.txt` (gitignored, local DB only).
Registration on the local stack sends a real email through the SMTP account in `.env`; use the two pre-made users instead.

## Differences from the public server

- `AGENT_SEARCH_TIMEOUT=70` (default 30) to work around defect D-07. Remove it from `start_api.sh` to reproduce D-07.
- LLM is `qwen3.7-plus` on my own key (the server uses `qwen4-max` with the shared key).

## Stop

```bash
kill $(lsof -tiTCP:8000 -sTCP:LISTEN) $(lsof -tiTCP:5173 -sTCP:LISTEN)
docker compose -f deploy/docker-compose.yml stop
```
