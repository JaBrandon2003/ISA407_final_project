"""Offline evaluation toolkit for the campus RAG module.

Reuses the production chunker / embedder / reranker from ``packages/rag`` so
that ablations measure the real system, not a re-implementation.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EVAL_ROOT = Path(__file__).resolve().parent
DATA_DIR = EVAL_ROOT / "data"
CACHE_DIR = EVAL_ROOT / "cache"
RESULTS_DIR = EVAL_ROOT / "results"

_RAG_SRC = REPO_ROOT / "packages" / "rag" / "src"
if str(_RAG_SRC) not in sys.path:
    sys.path.insert(0, str(_RAG_SRC))
