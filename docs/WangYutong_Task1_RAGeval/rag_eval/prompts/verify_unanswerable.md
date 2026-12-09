You are checking an "unanswerable" item of a QA benchmark built from XJTLU WeChat articles. The item is only usable if the collection really does NOT contain the answer.

Question: {question}

Below are the 10 passages a hybrid search engine (vector + keyword) found most relevant in the whole collection.

- "no": none of the passages answers the question (good unanswerable item).
- "partial": a passage gives part of the answer or a closely related fact a student would accept.
- "yes": a passage answers the question.

Return JSON only: {{"verdict": "yes|partial|no", "evidence_passage": <number or null>, "reason": "<one sentence>"}}

Passages:
{context}
