# Error analysis: system

| type | n | ok | wrong_chunk | partial | confused | rank_loss | miss |
|---|---|---|---|---|---|---|---|
| ALL | 6 | 5 (83%) | 1 (17%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| cross_lingual | 1 | 1 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| disambiguation | 1 | 1 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| factual | 2 | 2 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| multi_doc | 1 | 1 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| paraphrase | 1 | 0 (0%) | 1 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |

**Redundancy**: mean distinct articles among final chunks = 1.71 (final lists with only 1 article: 3/7)

**Abstention signal** (top dense cosine): answerable mean 0.750, unanswerable mean 0.626, AUROC 0.833, best single threshold 0.612 -> accuracy 85.7% (optimistic: tuned on the same data)

### wrong_chunk (1)
- **dev-004** [paraphrase] 被西浦录取后想拿新生入学奖学金，需要自己额外提交申请吗？
  - gold: 276 重要发布 | 西交利物浦大学2026年中国内地本科新生入
  - final: 276 重要发布 | 西交利物浦大学2026年中国内地本科新生入; 073 硕士招生 | 2027西交利物浦大学硕士研究生申请常见问; 206 重要发布！西浦2026/27学年新生选专业指南