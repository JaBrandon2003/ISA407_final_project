#!/usr/bin/env bash
# Local test stack: API on 127.0.0.1 only (never 0.0.0.0), using my own key from rag_eval/.env.eval.
cd "$(dirname "$0")/../.."
set -a
[ -f rag_eval/.env.eval ] && . rag_eval/.env.eval
set +a
# Workaround for defect D-07: the agent's search timeout (30 s) equals the rerank timeout (30 s),
# so a slow rerank makes every answer fail. Locally we give the agent more time; remove to reproduce D-07.
export AGENT_SEARCH_TIMEOUT="${AGENT_SEARCH_TIMEOUT:-70}"
exec uv run --package campus-api uvicorn campus_api.main:app --host 127.0.0.1 --port 8000
