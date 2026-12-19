You are helping build an evaluation benchmark for a question-answering assistant over XJTLU (Xi'an Jiaotong-Liverpool University) WeChat articles. Students will ask it practical questions.

Below is ONE article (title + body, in Chinese). Propose {n} candidate questions that a student might really ask and that THIS article answers.

Rules:
- Mix types: "factual" (wording close to the article), "paraphrase" (same fact, reworded colloquially, avoid copying key phrases), and "cross_lingual" (written in English).
- Each answer must be fully supported by ONE short exact quote copied character-for-character from the article (<= 40 characters). Do not paraphrase the quote.
- Prefer concrete, checkable facts (dates, places, amounts, conditions, names). Avoid opinion or summary questions.
- If the article mentions a campus, year or date, put it in the question so it is unambiguous.
- Give an English translation of every question.

Return JSON only:
{{"questions": [{{"type": "factual|paraphrase|cross_lingual", "lang": "zh|en", "question": "...", "question_en": "...", "answer": "...", "quote": "..."}}]}}

Title: {title}
Article:
{text}
