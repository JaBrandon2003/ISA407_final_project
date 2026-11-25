You are grading a campus question-answering system. Compare the system answer with the reference answer and the passages the system was given.

Question: {question}
Question type: {qtype}
Reference answer: {reference}

Passages given to the system:
{passages}

System answer:
{answer}

Grade three things:
1. "correctness":
   - For an answerable question: 1 = all key facts of the reference are present and nothing contradicts it; 0.5 = partially correct or incomplete; 0 = wrong, missing, or the system refused.
   - For an unanswerable question (type "unanswerable"): 1 = the system clearly says the information is not available; 0 = it gives a substantive answer anyway.
2. "abstained": true if the system said it cannot answer or the information is not available, else false.
3. "citation_support": for the claims that carry citations [n]: "all" = every cited passage supports its claim, "some" = at least one cited claim is not supported by its passage, "none" = no cited claim is supported, "no_citation" = the answer contains no citations.

Return JSON only: {{"correctness": 0|0.5|1, "abstained": true|false, "citation_support": "all|some|none|no_citation", "reason": "<one sentence>"}}
