# AI usage log — Wang Yutong (RAG evaluation, functional testing)

English only, as required. Originals were in Chinese; these are faithful translations.
Tool: Claude Code (Claude Opus 5.5), desktop app. Responses are not recorded (not required).

## A. Conversational prompts to Claude Code

1. (2026-11-24) "I am Wang Yutong. I want a high mark for the part I am responsible for. Based on the teacher's Final Report requirements, help me work out how to do it. Please look at everything I send you." Attached: the project brief PDF; screenshots of the group meeting outline (testing & evaluation phase: four tasks, pairing, issue reporting, contribution split); the group chat log; my chat with the team leader (I take the RAG evaluation in addition to functional testing); the course page text; the GitHub repository.
2. (2026-11-24) "OK, build the framework first."
3. (2026-11-24) "Following the personal work items you suggested, complete them one by one."
4. (2026-11-24) "I will apply for a key on my own Bailian account. Are there any model requirements?"
5. (2026-11-24) "Is it this one?" (screenshot of the Bailian model page for qwen3.7-text-embedding)
6. (2026-11-24) "I have filled in the key. Let's continue."
7. (2026-11-24) "Yes, run it." (approval for the paid chunking ablation, about 3.3M embedding tokens on my own key)
8. (2026-11-24) "Continue."
9. (2026-11-24) "What do I need to do? I don't really understand yet; I don't really understand this project or what I am responsible for."
10. (2026-11-24) "I have looked at all of them; the ones with answers are all correct. Please verify them too. What should I do about the ones without answers? Also, just get the project running locally first, so testing is easier."
11. (2026-11-24) "I sent you the meeting outline before; didn't you read it? Check whether what I (Wang Yutong) have to do for Task 1 is finished. When it is done it has to be handed over to the next student. Don't you know what has to be produced?" Attached: screenshots of the meeting outline.
12. (2026-11-24) "I accidentally sent a zip archive; you don't need to look at it."
13. (2026-11-24) "Where are the files I need to send to Wang Yiqi for the test data analysis and report writing, and which ones are they?"
14. (2026-11-24) "What do I need to send to the team leader? Also, are the tests you ran earlier still useful, the ones before I asked you to start writing the handover files?"
15. (2026-11-24) "Can the leader see rag_eval? Did you push it?"
16. (2026-11-25) "Please look at the report Wang Yiqi wrote, improve it for her, and then work out how to hand it to the team leader or what to tell the leader." Attached: Wang Yiqi's Test Analysis Report (.docx), her analysis notebook and the two CSV files.

(Append every later prompt here, translated into English, with the date.)

## B. Programmatic prompts (LLM calls made by the evaluation code)

All templates are stored verbatim in `rag_eval/prompts/` and are part of this record:

| File | Used by | Purpose |
|---|---|---|
| `draft_questions.md` | `build_benchmark.py`, `draft_questions.py` | draft factual / paraphrase / cross-lingual candidate questions |
| `draft_disambiguation.md` | `build_benchmark.py` | draft questions whose near-duplicate article is a distractor |
| `draft_multidoc.md` | `build_benchmark.py` | draft questions that need two articles |
| `draft_unanswerable.md` | `build_benchmark.py` | propose questions outside the collection |
| `check_unanswerable.md` | `build_benchmark.py` | filter: do the top-5 retrieved passages answer the question? |
| `answer.md` | `run_answers.py` | answer generation from retrieved passages (same for every pipeline) |
| `judge.md` | `run_answers.py` | LLM-as-judge: correctness, abstention, citation support |
| `TRANSLATE_PROMPT` in `retrievers.py` | `run_retrieval.py` | translate non-Chinese queries into Chinese |
| `RERANK_SYSTEM_PROMPT` in `packages/rag/.../retrieval.py` | production reranker (team code) | 10 -> 3 LLM rerank |

Model for all programmatic calls: `qwen3.7-plus` (temperature 0, except question drafting at 0.7); embeddings: `text-embedding-v4` (1024-d).

## C. Benchmark inputs in Chinese

Every benchmark question carries an English translation in its `question_en` field
(`rag_eval/data/dev.jsonl`, `rag_eval/data/test.jsonl`); the Chinese originals are kept in `question`.
