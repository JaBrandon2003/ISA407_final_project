You are building a benchmark for a question-answering assistant over XJTLU WeChat articles. Below are two related articles.

Write ONE question in Chinese that a student might really ask and that can ONLY be answered fully by combining a fact from Article A with a fact from Article B (e.g. a comparison, a list across both, or a two-step question). Neither article alone should be enough.

Copy one supporting quote from each article character-for-character (<= 40 characters each).
If no natural question of this kind exists, return {{"question": ""}}.

Return JSON only:
{{"question": "...", "question_en": "<English translation>", "answer": "<combined answer>", "quote_a": "...", "quote_b": "..."}}

=== Article A ===
Title: {title_a}
{text_a}

=== Article B ===
Title: {title_b}
{text_b}
