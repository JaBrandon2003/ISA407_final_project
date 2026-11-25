# rag_eval —— RAG 检索评测与消融实验

离线评测 `packages/rag` 的检索质量。直接复用线上的切片器（`campus_rag.chunking`）、
嵌入模型（`campus_rag.embedding`）和 LLM 精排（`campus_rag.retrieval.Retriever.rerank`），
所以测到的就是真实系统；但不依赖 Milvus / MongoDB，向量在本地用 numpy 计算，跑得快、可复现。

## 运行

需要 `uv` 和 key。先把 `rag_eval/.env.eval.example` 复制成 `rag_eval/.env.eval`（已 gitignore），填上自己的百炼 key；没填的项回退到仓库根目录的 `.env`。`run.sh` 会建一个独立环境，不影响工作区。

完整流程：

```bash
# 1. 构建基准（候选题，全部 verified=false）
rag_eval/run.sh rag_eval.build_benchmark            # 按文章聚类划分 dev/test，起草 6 类题目
rag_eval/run.sh rag_eval.benchmark validate         # 校验证据原文、dev/test 无泄漏

# 2. 人工核对（必须做）
rag_eval/run.sh rag_eval.review export dev          # -> data/review_dev.csv，用 Excel 打开逐条核对
rag_eval/run.sh rag_eval.review import dev          # 写回 dev.jsonl，并在 review_log.json 记录丢弃率

# 3. 检索消融 + 错误分析 + 画图（dev 上反复做）
rag_eval/run.sh rag_eval.run_retrieval --split dev --configs retriever,improve --verified-only
rag_eval/run.sh rag_eval.analyze rag_eval/results/<run>
rag_eval/run.sh rag_eval.compare rag_eval/results/<run> system hybrid_tr --metric final_evidence@3
rag_eval/run.sh rag_eval.figures rag_eval/results/<run> --configs dense,bm25,hybrid,hybrid_tr

# 4. 端到端（回答 + LLM 裁判），以及人工复核裁判
rag_eval/run.sh rag_eval.run_answers --split dev --configs system,hybrid_tr
rag_eval/run.sh rag_eval.run_answers --human-sample rag_eval/results/<answers_run> --n 30
rag_eval/run.sh rag_eval.run_answers --agreement rag_eval/results/<answers_run>/human_sample.csv

# 5. 最后只跑一次 test（必须先人工核对完 test）
rag_eval/run.sh rag_eval.run_retrieval --split test --configs retriever,improve --verified-only --final
rag_eval/run.sh rag_eval.run_answers   --split test --configs system,<best> --verified-only --final
```

费用：全库约 206 万字。每种切片配置第一次嵌入约 200 多万 token（text-embedding-v4，花费很低），
之后结果缓存在 `rag_eval/cache/`（已 gitignore），重跑不再计费。LLM 精排结果也有缓存。

## 目录

| 文件 | 作用 |
|---|---|
| `corpus.py` | 读取 `data_collection/articles_txt`，文章 id = 文件名前 3 位（如 `276`），同时算出线上 `doc_id` |
| `benchmark.py` | 题目格式、加载、校验（证据原文必须能在文章里找到；dev/test 不能有重复题） |
| `chunkers.py` | 切片变体：大小 / 重叠率 / 是否加【标题】前缀 |
| `retrievers.py` | dense、BM25（jieba）、hybrid（RRF 融合）、线上 LLM 精排 |
| `metrics.py` | 文档级 Recall@k、Hit@k、All@k、MRR、nDCG，bootstrap 95% 置信区间，配对显著性检验 |
| `experiments.py` | 所有实验配置都按名字登记在这里，保证可复现 |
| `run_retrieval.py` | 跑实验，输出 `results/<时间>_<split>/{config.json, per_question.jsonl, summary.csv}` |
| `compare.py` | 两个配置之间的配对 bootstrap 检验 |
| `draft_questions.py` | 用 LLM 起草**候选**题（单篇），必须人工核对后才能放进 dev/test |
| `build_benchmark.py` | 半自动构建全部 6 类题目；按相似文章聚类划分 dev/test |
| `review.py` | 导出 / 导入人工核对表 |
| `analyze.py` | 错误分类（分片错了 / 多文档只找到一部分 / 被干扰项混淆 / 排序丢失 / 没召回）、冗余度、拒答信号 AUROC |
| `run_answers.py` | 端到端：同一个回答 prompt + LLM 裁判；导出人工复核样本，计算 Cohen's κ |
| `figures.py` | 报告用图（PDF + PNG） |
| `prompts/` | 代码里调用 LLM 的全部 prompt（英文，直接进 prompts.md） |
| `data/dev.jsonl`、`data/test.jsonl` | 基准题目 |

## 指标说明

- `cand_*`：精排前候选列表（top_k=10 个分片）的指标，衡量"有没有召回到"。
- `final_*`：最终交给回答模型的 final_k=3 个分片的指标，衡量"最后给 LLM 的证据对不对"。
- 全部是**文档级**指标：同一篇文章的多个分片只算一次。
- `final_all@3`：所有标准文章是否都进了前 3。多文档题主要看这个指标。
- `final_evidence@3`：**证据级**指标，看标注的证据原文是否真的出现在交给 LLM 的分片里。文档级指标会把"找到了文章、但不是含答案的那个分片"算成命中，这个指标不会，所以是最严格、也最接近回答质量的检索指标。
- 无答案题不参与检索指标的计算，但会记录 `top_dense_score`，用来分析"能不能靠分数阈值判断该拒答"。

## 题目格式（每行一个 JSON）

```json
{"qid": "dev-002", "type": "disambiguation", "lang": "zh",
 "question": "太仓校园的2026级硕士新生哪天去现场报到注册？",
 "question_en": "On which day do 2026 master's freshmen at the Taicang campus do on-site registration?",
 "answer": "9月1日……", "gold_docs": ["133"],
 "evidence": [{"doc": "133", "quote": "地点：太仓校园多功能厅M栋-1018"}],
 "annotator": "wyt", "verified": true, "notes": "与 132（工业园区校园，8月31日）几乎相同"}
```

| type | 含义 | 建议数量（dev / test） |
|---|---|---|
| `factual` | 单篇文章，措辞接近原文 | 8 / 20 |
| `paraphrase` | 单篇文章，故意换说法、口语化 | 6 / 15 |
| `cross_lingual` | 用英文问，答案在中文文章里 | 6 / 15 |
| `multi_doc` | 需要 ≥2 篇文章 | 6 / 15 |
| `disambiguation` | 有多篇相似文章（校区 / 年份 / 日期不同），只有一篇对 | 6 / 15 |
| `unanswerable` | 知识库里确实没有，系统应拒答 | 6 / 15 |

`question_en` 必须填：作业要求 prompts.md 只能用英文，非英文的评测输入要附英文翻译。

## 标注规范（写报告时可以直接引用）

1. **先造 dev，后造 test**：所有调参（切片大小、融合方式、阈值）只看 dev。test 最后用 `--final` 只跑一次，跑完不能再改系统。
2. LLM 起草的题必须逐条人工核对：答案对不对、证据原文对不对、题目像不像学生真的会问的问题。核对后把 `annotator` 改成自己，并设 `verified: true`。不合格的直接删掉，并记录删除比例（写进报告，可以体现标注严谨）。
3. `disambiguation` 和 `multi_doc` 两类 LLM 很难起草，需要人工找相似文章组。可以先用文件名 grep，例如 132/133（两个校区的硕士入学指南），或 20 周年系列文章。
4. `unanswerable` 要先用 grep 确认全库确实没有，在 `notes` 里写明查过什么关键词。
5. 一致性检查：请另一位组员独立标注约 20 道 test 题的 `gold_docs`，计算一致率（Cohen's κ 或百分比一致率）。
6. `seed-claude` 标注的 7 道示例题还没有核对，核对后再改成 `verified: true`。

## 与线上代码的关系

BM25、RRF 融合和查询翻译都放在 `packages/rag/src/campus_rag/lexical.py`，`rag_eval` 直接调用它，所以**评测的就是线上代码**。线上通过环境变量开启：`RETRIEVAL_MODE=hybrid`、`QUERY_TRANSLATE=1`；精排可见长度和超时也可配置：`RERANK_CONTENT_CHARS`（默认 300，评测建议 800，见 FINDINGS F7）、`RERANK_TIMEOUT`（默认 30 秒）。默认值全部保持原来的行为。单元测试：`uv run --package campus-rag --with pytest pytest packages/rag/tests -q`。
