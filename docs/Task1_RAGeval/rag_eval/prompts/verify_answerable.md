You are checking one item of a QA benchmark built from XJTLU WeChat articles. Be strict: a benchmark item is only usable if the reference answer is correct and complete according to the gold articles, and the question has one clear answer in the collection.

Question: {question}
Reference answer: {answer}

Gold article(s):
{gold}

Other passages from the collection that a search engine returned for this question (NOT gold):
{others}

Check:
1. answer_correct: "yes" if every fact in the reference answer is stated in the gold article(s); "partial" if part is missing, extra or slightly wrong; "no" if it is wrong.
2. ambiguous: true if the question could reasonably be answered differently using one of the other passages (e.g. another campus, year, or event with a different answer), or if the question is too vague / open-ended to have one answer.
3. problem: one sentence describing any problem (empty string if none). Suggest a fix if possible.

Return JSON only: {{"answer_correct": "yes|partial|no", "ambiguous": true|false, "problem": "<one sentence>"}}
