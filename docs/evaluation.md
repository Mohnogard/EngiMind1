# Evaluation

How well does EngiMind answer, and how do we know? This page explains how it is measured, what the numbers were, and what they do and do not prove.

## How it is measured

- **Questions and answer key** `backend/eval/cases.json` holds test questions, I wrote that the answer must contain the document and page where the answer lives, and whether the question can be answered at all. Questions 1 to 7 are the spec questions. Questions 8 to 11 are extras.
- **Three checks per answer** (`backend/eval/scoring.py`):
  1. *Answer*: every required fact appears. Numbers must stand alone (so "5" is not found inside "15 mA"), and citation markers like `[5]` are ignored.
  2. *Citation*: at least one cited source is the right document and page. For an unanswerable question there must be no citations at all.
  3. *Abstention*: the system answers exactly when the question is answerable, if not, it says "not enough information". A question passes only if all checks pass.
- **Repeated runs** The model can word things differently each time, so every question is asked several times (default is 3). Because newer Claude models do not accept a temperature setting, so repeated runs are how stability is measured.
- **Tracing** Every run saves its settings (model, chunk size, k, a fingerprint of the prompt) and every answer to `backend/eval/results/`, so any number can be traced to what produced it.
- **The grader is tested too** `python -m eval.scoring` feeds the grader hand-made right and wrong answers and checks its verdicts. No Claude calls, no database.

```
cd backend
python -m eval.scoring                       # test the grader (free, offline)
python -m eval.run_eval --runs 3             # RAG, all questions
python -m eval.run_eval --system baseline    # whole-document baseline
python -m eval.show_failures                 # list the failing rows of the latest run
```

The evaluation assumes the library contains only the two sample documents.

## Results so far

All runs use `claude-haiku-4-5-20251001`, k = 8 chunks, chunks of at most 200 tokens. These runs are on the original 7 questions.

| Run | System | Prompt fingerprint | Passed | Notes |
|---|---|---|---|---|
| 1 | RAG | `7a0174be` | 17/21 | Q2 failed every time, Q3 passed 2 of 3 |
| 2 | RAG, Q3 only | `6dac162d` | 0/10 | Prompt told the model to answer first |
| 3 and 4 | RAG, Q3 only | `2f194af0` | 0/2 and 0/2 | Another extra rule, no luck |
| 5 | RAG, Q3 only | `4379ffe6` | 10/10 | "List the items, then the total" |
| 6 | RAG, all | `4379ffe6` | **18/21** | Q2 failed every time, everything else passed |
| 7 | Baseline, all | `740f853a` | 18/21 | Same as RAG |
| 8 | RAG, 11 questions (2026-12-04) | `4379ffe6` | **30/33** | Spec questions 18/21, extras (q8 to q11) 12/12, Q2 reworded but still 0/3. 2,417 input tokens and 0.92 s per question |

The spec asks for at least 6 of 7 questions correct with correct citations. Run 6 meets it in all three repeats (6 of 7 each time).

### RAG against "paste everything into the prompt"

The baseline (`llm.py`) puts both whole documents into every prompt.

| | RAG | Baseline |
|---|---|---|
| Passed | 18/21 | 18/21 |
| Input tokens per question | 2,523 | 14,724 |
| Output tokens per question | 36 | 33 |
| Seconds per question | 1.06 | 1.02 |
| Citations to document and page | yes | no |
| Cost per 1,000 questions* | about $2.70 | about $14.90 |

\*Assuming Claude Haiku 4.5 list prices of $1 per million input tokens and $5 per million output tokens. Check your own billing page.

**What this says** With two small documents, the baseline is just as accurate. RAG's advantages are real but different: every answer carries a checkable citation, it costs about 5.5 times less per question, and it keeps working when the documents are far too big for one prompt, where the baseline cannot work at all.

## What failed, and why

- **Q2 (output voltage) failed 0 of 3, for RAG and for the baseline** The baseline sees the whole datasheet, so this was not a search problem. The datasheet never says "output voltage": page 11 only lists "+3V3 Power Rail" and "+5V Power Rail". Declining to answer was a fair reading, so the question was reworded (see `decisions.md`). Lesson: when a test fails, check the test before blaming the system.
- **Q3 (count PWM pins) failed 14 of 14 runs with the first prompt variants** The model wrote the total first and then listed the pins, and the total was wrong. Telling it to *list the items, then state the total* fixed it (10 of 10). Vague rules such as "no conclusions of your own" made it refuse legitimate counting, so the rules were rewritten as precise sentences.
- **A grader bug found by the offline tests** A plain text search said "5" was in "15 mA". The grader now matches whole numbers only.

## Q2 after the rewording (run 8)

Q2 was reworded to "Which power rails does the Arduino Mega 2560 provide on its pin headers?" so that it matches what the datasheet says. It still failed 0 of 3, and this time the cause is search. All three runs received exactly the same sources (same input size), and `python -m app.retrieval` reports a MISS: page 11 is not in the top 8. The top hits are the overview pages 7, 1 and 8, because they match "Arduino Mega 2560 ... provide" better than a chunk full of pin rows does. The power pins (+3V3, +5V) share a chunk with the analog pins, so that chunk's meaning is mostly "analog inputs". Claude then correctly says the sources don't contain the answer.

This is a documented limit, not a hidden failure. The planned fix is hybrid search: combine the meaning search with a keyword search, so a question that says "+3V3" or "power rail" also finds the chunk that contains those words.

Other changes in run 8, all verified by it: the grader ignores `[n]` markers and accepts alternative spellings, and chunk cleaning no longer depends on one product name. The extra questions (q8 to q11) all passed, including the unanswerable one.

## What these numbers do not prove

- Eleven questions on one datasheet family is a small test. 10 of 10 passes only says the true failure rate is probably below about 30% (the "rule of three").
- The citation check is lenient: one correct citation is enough, extra ones are allowed.
- Only one model was tested. Changing the model name in `.env` and re-running is the way to compare.
- The chunk-cleaning rules were first tuned on this datasheet. Other documents may need other rules.
