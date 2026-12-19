#!/usr/bin/env bash
# Run a rag_eval module in an isolated uv env (does not touch the workspace venv).
#   rag_eval/run.sh rag_eval.benchmark validate
#   rag_eval/run.sh rag_eval.run_retrieval --split dev --configs system,bm25
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR/.."
# Personal overrides (own API key / model). Exported vars win over the repo .env,
# because campus_rag.config.load_env never overwrites existing variables.
if [ -f "$DIR/.env.eval" ]; then
  set -a; . "$DIR/.env.eval"; set +a
fi
exec uv run --no-project --python 3.12 --with-requirements "$DIR/requirements.txt" python -m "$@"
