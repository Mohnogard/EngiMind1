# EngiMind

**Ask questions about your engineering documents. Every answer shows the page or row it came from, and says so when the documents don't have the answer.**

Upload a datasheet (PDF) or a table (CSV), type a question, and get a short answer with numbered sources you can click to read the original source. EngiMind is built as a RAG (retrieval augmented generation) project, with an evaluation option that measures how well it really works.

![EngiMind answering a question with a source](docs/engiMind.png)

## What it does

- **Upload your own PDF or CSV files** in the browser. The Arduino Mega 2560 datasheet and pin table are default, and you can remove or replace them.
- **Ask one or many questions** (one per line, up to 20 at a time). They are answered in parallel.
- **See where every answer came from** Gold numbered markers in the answer open the exact passage, with document name and page or row.
- **Honest "not enough information"** If the documents don't contain the answer, it tells the user instead of guessing.
- **Choose which documents to search** with the checkboxes.
- **Measured, not guessed** `backend/eval` asks a set of questions several times, grades the answers, citations and refusals automatically, and keeps every result.

## How it works

```mermaid
flowchart LR
  U["Upload PDF or CSV"] --> C["Cut into small chunks<br/>(remember page or row)"]
  C --> E["Turn each chunk into 384 numbers<br/>(an embedding)"]
  E --> DB[("PostgreSQL + pgvector")]
  Q["Your question"] --> S["Find the 8 chunks<br/>closest in meaning"]
  DB --> S
  S --> P["Number them [1] to [8]<br/>and add the rules"]
  P --> L["Claude writes a short answer<br/>with [n] markers"]
  L --> R["Our code maps each [n] back to<br/>document + page or row"]
```

1. **Cut** Each PDF page is split into chunks of at most 200 tokens (the embedding model reads at most 256). Page footers and repeated running headers are dropped. A CSV becomes one chunk per row, plus one chunk with the whole table so counting questions work.
2. **Embed and store** Small local model (`all-MiniLM-L6-v2`) turns every chunk into 384 numbers that capture its meaning. They are stored next to the text in PostgreSQL with the pgvector extension.
3. **Search** The question gets the same treatment, and the database returns the 8 chunks with the smallest cosine distance.
4. **Answer** Claude receives the 8 chunks as numbered sources and strict rules: use only the sources, cite the number after every fact, and reply with the single code word `NOT_ENOUGH_INFORMATION` if the sources don't contain the answer.
5. **Cite** Claude never writes a document name. It writes `[3]`, and our code looks up what source 3 was. A made-up number is ignored, so a citation cannot be invented.

## Results

On the 7 spec questions about the Arduino Mega 2560, asked 3 times each with Claude Haiku 4.5:

| | RAG (this project) | Whole documents pasted into the prompt |
|---|---|---|
| Questions passed (answer, citation and refusal all correct) | 18/21 | 18/21 |
| Input tokens per question | 2,523 | 14,724 |
| Citations to document and page | yes | no |
| Cost per 1,000 questions (list prices) | about $2.70 | about $14.90 |

With documents this small, pasting everything is just as accurate. RAG gives checkable citations, about 5.5 times lower cost, and it still works when the documents are too big for one prompt. There is one failing question (Q2, which power rails the board provides) which is a known search limit: the answer sits in a chunk of pin table rows that the search does not rank in its top 8, so Claude correctly says it has no answer. Keyword plus meaning (hybrid) search is the planned fix. A later run with four extra questions scored 30/33, with the extras at 12/12. Details, failure analysis and the limits of the test are in [docs/evaluation.md](docs/evaluation.md).

## Quick start (Windows PowerShell)

You need Python 3.10 or newer, Docker Desktop, and an [Anthropic API key](https://console.anthropic.com/).

```powershell
git clone <this repo>
cd EngiMind

python -m venv venv
venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt      # the first install is large (PyTorch)

copy backend\.env.example backend\.env       # first setup only: this overwrites an existing .env! Then put your API key in it

docker compose up -d                          # starts the database
cd backend
uvicorn app.main:app --reload
```

Open <http://localhost:8000>. The first start downloads the embedding model (approx 90 MB) and loads the sample documents, so it might take some time.
The interactive API docs are at <http://localhost:8000/docs>.

To reload the sample documents by hand: `python -m app.ingest`.

## API

| Method and path | What it does |
|---|---|
| `GET /` | The web page |
| `POST /ask` | `{"questions": ["..."], "documents": ["optional.pdf"]}` returns one result per question: answer, `answerable`, citations (document, page or row, passage) |
| `POST /upload` | Upload a `.pdf` or `.csv` (max 10 MB). Uploading the same name again replaces it |
| `GET /documents` | The documents in the library |
| `DELETE /documents/{name}` | Remove a document |
| `POST /documents/restore-samples` | Put the sample documents back |
| `POST /ask-baseline` | The "paste everything" version over the sample documents, kept for comparison |
| `GET /health` | `{"status": "ok"}` |

## Project layout

```
backend/app/       the application
  main.py            web server and endpoints
  rag.py             search -> prompt -> Claude -> citations
  retrieval.py       turns a question into a vector and searches the database
  ingest.py          cut, embed and store a file
  chunking.py        how PDFs and CSVs are cut into chunks
  library.py         list and delete documents
  llm.py             the whole-document baseline
  static/index.html  the web page (one file, no build step)
backend/eval/      the evaluation suite (answer key, grader, runner, saved results)
documents/sample/  the Arduino Mega 2560 datasheet and pin table
docs/              spec, design decisions, evaluation write-up
docker-compose.yml PostgreSQL with pgvector
```

## Limitations

- **Text only** Scanned PDFs (pictures of pages) have no text to read and are refused. Tables inside PDFs are read as plain lines of text, so complex tables can lose their structure.
- **English** The embedding model is English only. Translated pages in a mostly English document are skipped.
- **One question at a time** There is no chat memory: each question is answered on its own.
- **No login** Anyone who can reach the server can upload, delete and ask. Run it locally, or add authentication before putting it online. The database password in `docker-compose.yml` is for local development only.
- **Search can miss answers buried in big tables** (see Q2 in the evaluation).
- **Small test** The evaluation covers eleven questions about one datasheet family. It shows the approach works, not that it works on every document.
- **Costs money** Each question is one Claude API call (a fraction of a cent with Haiku).

## What's next

More questions and a second datasheet to test generality, keyword plus vector (hybrid) search, a Docker image for the whole app, and a protected public demo with a spending cap.
