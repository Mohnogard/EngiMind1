# Design Decisions

## 2026-09-29 — /ask accepts a list of questions
**Context:** The spec says "ask a question", but the original goal was answering a list.
**Decision:** The request has `questions: list[str]` (1–20 items); the response has one result per question, in the same order.
**Why:** Covers both cases — a single question is a list of one. The 20-item cap limits cost and abuse.
**Trade-off:** Questions should be answered concurrently, and one failing question must not fail the whole request.

## 2026-09-29 — Separate `answerable` boolean in each result
**Context:** The spec requires answering "not enough information" when documents don't contain the answer.
**Decision:** Each result has `answerable: bool` alongside the text answer.
**Why:** Code (like the evaluation script) can check a boolean reliably; checking the wording of a sentence is fragile.

## 2026-09-29 — Citations store document + page or row
**Context:** The spec requires citations to the exact document and page (PDF) or row (CSV).
**Decision:** `Citation` has `document`, plus optional `page` and `row`. Every stored chunk must keep its page/row number from ingestion onward.
**Why:** Page numbers can't be recovered after extraction if they weren't saved. One model covers both file types.

## 2026-09-30 — Reject unknown fields in requests
**Context:** Pydantic silently ignores unknown fields by default.
**Decision:** Request models use `extra="forbid"`.
**Why:** A misspelled optional field would otherwise be silently ignored, producing confusing behaviour with no error.

## 2026-10-06 — PostgreSQL + pgvector in Docker
**Context:** Chunks need to be stored with their text, metadata (document, page/row) and embeddings, and searched by similarity.
**Decision:** Use PostgreSQL 17 with the pgvector extension (`pgvector/pgvector:pg17` image), run via Docker Compose with a named volume (`pgdata`).
**Why:** One database holds both normal data and vectors — no separate vector database to run. Docker makes it reproducible; the volume keeps data across container restarts.
**Trade-off:** Dev credentials are written in docker-compose.yml for now — acceptable only for local development

## 2026-10-06 — requirements.txt lives in backend/
**Decision:** The dependency list is `backend/requirements.txt`; run `pip freeze` from `backend/`.
**Why:** The API's Dockerfile will live in backend/, next to its dependency list.

## 2026-10-10 — CSV row numbers follow Excel: 
**Decision:** Rows start from index 2, the header is row 1
**Why:** To allow a person to open the file and find the cited row. 

## 2026-10-10 - Chunks are split by tokens, not characters:
**Context** A first attempt split pages at 700 characters, but 11 chunks were still over the embedding model's 256-token limit, turns out
it was because the PDF includes Chinese pages, where one character is about one token.
**Decision** Content is split using a 200-token limit, measured with the embedding model’s own tokenizer. 256 is the limit, but the 
split limit was set to 200 to leave a safety margin
**Why:** the model ignores everything past 256 tokens, and a character count was wrong for the Chinese pages, so 11 chunks went over the limit, 
and any text over the limit is ignored.

## 2026-10-10 - A whole-table chunk for the CSV, on top of the row chunks:
**Decision:** Append an extra entry which contains all the rows of the table as one chunk 
**Why:** Counting questions (like PWM pins) need all rows together. 
**Trade-off:** its vector reflects only the first 256 tokens, though Claude still receives the full text.

## 2026-10-10 - Chinese pages (19–34) kept for now: 
**Context:** Pages 19 to 34, and the table of contents on page 4, are a Chinese translation of the English pages.
**Decision:** Keep all pages for now.
**Why:** It's the simplest starting point.
**Trade-off:** They duplicate the English content, and the embedding model is English-only, so they may add noise. If they do, they will be removed

## 2026-10-10 - Re-uploading a file replaces its old rows (delete and insert in one transaction): 
**Decision:** Delete the document's old rows and insert the new ones in a single transaction.
**Why:** Avoids duplicates, and a failed upload can't lose the old data.

## 2026-10-12 - Embedding runs inside the upload request
**Decision:** Run the embedding step directly in the request.
**Why:** Simpler and fine for a demo.
**Trade-off:** The server is blocked while it runs, so a large PDF freezes other requests for a few seconds. A possible fix is to run it in a background thread.

## 2026-10-12 - Upload accepts only .pdf and .csv, checked by file ending
**Decision:** Check the file ending, case-insensitive. Anything else gets a 400 error.
**Why:** Simple and fine for a demo.
**Trade-off:** A filename can lie. A stricter check would confirm that a PDF starts with `%PDF-`.

## 2026-10-18 Chunk size stays at 200 tokens
**Decision:** Kept MAX_TOKENS = 200 after testing 100.
**Why:** At 100 tokens, Q2 (output voltage) still missed and other questions that had hit started to miss.
**Trade-off:** Q2 stays a known miss for pure vector search: the +3V3/+5V rows sit inside a pin-table chunk whose overall meaning is "analog pins". Planned fix: hybrid search (vector + keyword).

## 2026-10-18 Test expectation corrections
**Decision:** Fixed expected pages of results
**Why:** The results' expected pages were incorrect, leading to a constant misses

## 2026-10-19 Fixed format of results and made it clear 
**Decision:** Sources are numbered, and Claude cites by number. 
**Why:** our code maps numbers back to document/page/row, so Claude can’t invent a citation.

## 2026-10-21 Citations, abstraction, and test "ask-rag" added 
**Decision:** Added citations and abstractions, and created a test ask function to evaluate system

## 2026-10-24 - Answer check: numbers must stand alone
**Context:** A plain substring check said "5" was found in "15 mA" and "85 °C". Found by the offline fake-answer tests.
**Decision:** The grader matches a number only when it is not part of a longer number (regex with look-around).
**Why:** A wrong answer must not pass because it happens to contain the right digits.

## 2026-10-24 - Prompt: "list the items, then the total"
**Context:** Q3 (count the PWM pins) failed in 14 of 14 runs across two prompt variants, one of which told the model to give the answer first. The model wrote the total before counting and got it wrong.
**Decision:** The prompt says: when counting, first list the items, then state the total (prompt fingerprint 4379ffe6). Q3 then passed 10 of 10 runs.
**Why:** The model works left to right, so it needs to see the items before it writes the number.
**Trade-off:** Vague rules like "no conclusions of your own" made it refuse legitimate counting, so the rules are written as precise, testable sentences.

## 2026-10-24 - Compare against a "whole document in the prompt" baseline
**Decision:** `llm.py` pastes both sample documents into every prompt. The evaluation can run it with `--system baseline`.
**Result:** Same accuracy as RAG (18/21 each) at about 5.8x the input tokens and with no citations. See evaluation.md.
**Why:** It shows what RAG actually buys: citations, lower cost, and documents too big for one prompt.

## 2026-12-04 - Question 2 reworded
**Context:** Q2 failed in every run, for RAG and for the baseline that sees the whole datasheet. The datasheet never says "output voltage". Page 11 only lists "+3V3 Power Rail" and "+5V Power Rail", so abstaining was a fair reading.
**Decision:** The question is now "Which power rails does the Arduino Mega 2560 provide on its pin headers?" (same page 11). The old results files stay in `eval/results/` as evidence.
**Why:** A test question must be answerable from the document, otherwise it measures the question, not the system.
**Trade-off:** The first chunk of page 11 mixes the power pins with the analog pins, so retrieval may still rank it low.
**Result (same day):** It does. `python -m app.retrieval` reports a MISS (page 11 is not in the top 8) and the question still fails 0 of 3. Kept as a documented limitation. The planned fix is hybrid (keyword plus meaning) search.

## 2026-12-04 - Grader improvements
**Decision:** (1) Citation markers like `[5]` are removed before checking the answer, so a marker can never count as the number 5. (2) A required fact may be a list of alternative spellings, for example `["3V3", "3.3 V"]`.
**Why:** The first closes a loophole. The second avoids marking a correct answer wrong just because it wrote "3.3 V" instead of "+3V3".

## 2026-12-04 - Four extra questions (q8-q11), reported separately
**Decision:** Added questions about the VIN range, the clock frequency, the number of UARTs, and one unanswerable one (price). They are marked `"extra": true`, and `run_eval` prints the q1-q7 score on its own line.
**Why:** The spec's success rule (6 of 7) stays comparable with the old runs, while the extra questions test more of the pipeline.

## 2026-12-04 - Chunk cleaning no longer hard-codes one datasheet
**Context:** The old code dropped every line containing "Arduino® Mega 2560 Rev3" (70 lines, including the first sentence of page 1) and every line containing something like "1907/2006" (a regulation number inside a normal sentence).
**Decision:** A page footer must START the line ("11 / 34 ..." or "Page 3 of 10"). Running headers are found by repetition: an identical line on at least half of the pages (and at least 4) is dropped. Chinese pages are skipped only when most of the document is not Chinese.
**Why:** The project now accepts any uploaded PDF, so the rules cannot depend on one product name.
**Trade-off:** Chunks changed slightly, so the sample documents must be re-ingested (`python -m app.ingest`) and the evaluation re-run.

## 2026-12-04 - A web page on top of the same API
**Decision:** One HTML file (`backend/app/static/index.html`), served by FastAPI at `/`. No build step, no framework, no new libraries.
**Why:** The goal is "upload your own documents and ask questions". A single file is easy to read and to change. All text from documents and answers is inserted with `textContent`, never `innerHTML`, so an uploaded file cannot inject script into the page.

## 2026-12-04 - Document library endpoints and a document filter
**Decision:** `GET /documents`, `DELETE /documents/{name}`, `POST /documents/restore-samples`, and an optional `documents` list in `/ask` that limits the search to those documents.
**Why:** Users can replace the sample documents with their own, remove them, and leave a document out of a question.

## 2026-12-04 - Citations carry their number and their passage
**Decision:** Each citation has `ref` (the [n] number in the answer) and `text` (the passage). The page shows the markers as numbered pads, in order of appearance, and the passage when clicked.
**Why:** The user can check an answer against the source in one click. This is the point of the project.

## 2026-12-04 - Server start-up creates what it needs
**Decision:** On start, the app creates the pgvector extension and the table if missing, and loads the sample documents when the library is empty. The database connections are closed when the server stops (`engine.dispose()` inside the lifespan, once).
**Why:** A new machine needs only `docker compose up -d` and `uvicorn`. Closing connections belongs to the end of the server's life, not to a single request.

## 2026-12-04 - Upload is stricter, and one failing question no longer fails the request
**Decision:** Uploads are limited to 10 MB, PDFs must start with `%PDF-`, unreadable or text-less files return a clear 422 message, and the embedding runs in a helper thread so the server stays responsive. If one question fails (for example the Claude API is down), that result carries an `error` and the others still return.
**Why:** It keeps the "one failing question must not fail the whole request" promise from 2026-09-29.
**Trade-off:** No login yet. Run it locally, or put it behind a password before putting it on the internet.
