You are building a benchmark for a question-answering assistant over XJTLU WeChat articles. The two articles below are very similar (same series, template or topic) but differ in some concrete detail: date, campus, city, year, programme, amount, condition, venue, etc.

Write ONE question in Chinese that a student might really ask, such that:
- Article A answers it correctly.
- Article B contains a similar-looking but DIFFERENT fact, so a system that retrieves B instead of A would give a wrong answer.
- The question itself contains the distinguishing condition (e.g. the campus, city, year or programme), so it has exactly one correct answer.
- The answer is a concrete, checkable fact.

Copy the supporting quotes character-for-character (<= 40 characters each): quote_a from A, quote_b from B (the confusable fact).
If no such question is possible, return {{"question": ""}}.

Return JSON only:
{{"question": "...", "question_en": "<English translation>", "answer": "...", "quote_a": "...", "quote_b": "...", "why": "<one sentence: what differs between A and B>"}}

=== Article A ===
Title: {title_a}
{text_a}

=== Article B ===
Title: {title_b}
{text_b}
