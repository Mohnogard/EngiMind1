import asyncio
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import text

from app import library, models, rag      # noqa: F401  (models must be imported so the "chunks" table is known)
from app.database import Base, engine
from app.ingest import ingest_file, load_samples
from app.llm import ask_llm
from app.schemas import AskRequest, AskResponse, DocumentList, QuestionResult

logger = logging.getLogger("engimind")

STATIC_DIR = Path(__file__).parent / "static"
MAX_PARALLEL = 5
MAX_UPLOAD_MB = 10
limit = asyncio.Semaphore(MAX_PARALLEL)         # at most 5 questions being answered at once


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once when the server starts (before "yield") and once when it stops (after it)."""
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)      # creates the table if it is missing
    if await library.is_empty():                           # first start: begin with the sample documents
        logger.info("Library is empty, loading the sample documents...")
        try:
            logger.info("Loaded %s sample chunks", await load_samples())
        except Exception:
            logger.exception("Could not load the sample documents")
    yield
    await engine.dispose()                                 # server is stopping: close the database connections


app = FastAPI(title="EngiMind", lifespan=lifespan)


# ---------- the web page ----------

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health_check():
    return {"status": "ok"}


# ---------- asking questions ----------

async def answer_one(question: str, documents: list[str] | None) -> QuestionResult:
    async with limit:                           # wait here if 5 are already running
        try:
            out = await rag.answer(question, documents=documents)
        except Exception:
            # One failing question (e.g. the Claude API is down) must not take the others down with it.
            logger.exception("Failed to answer: %s", question)
            return QuestionResult(question=question, answer="", answerable=False,
                                  error="Something went wrong while answering this question. Please try again.")
    return QuestionResult(
        question=question,
        answer=out["answer"],
        answerable=out["found"],
        citations=out["citations"],
    )


@app.post("/ask")
async def ask(req: AskRequest) -> AskResponse:
    results = await asyncio.gather(*(answer_one(q, req.documents) for q in req.questions))
    return AskResponse(results=list(results))   # gather keeps the answers in the same order as the questions


@app.post("/ask-baseline")                      # the "paste the whole sample documents into the prompt" version, kept for comparison
async def ask_baseline(req: AskRequest) -> AskResponse:
    results = []
    for question in req.questions:
        answer, answerable = await ask_llm(question)
        results.append(QuestionResult(question=question, answer=answer,
                                      answerable=answerable, citations=[]))
    return AskResponse(results=results)


# ---------- the document library ----------

@app.get("/documents")
async def list_documents() -> DocumentList:
    return DocumentList(documents=await library.list_documents())


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    # 1. work out the file type from its ending (lowercase, so ".PDF" also works)
    name = Path(file.filename or "").name
    suffix = Path(name).suffix.lower()

    # 2. refuse anything that isn't a PDF or CSV
    if suffix not in (".pdf", ".csv"):
        raise HTTPException(status_code=400, detail="Only .pdf and .csv files are supported")

    # 3. read at most one byte more than allowed, so a huge file can't fill the memory
    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File is too large (limit: {MAX_UPLOAD_MB} MB)")
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):     # a filename can lie, the first bytes can't
        raise HTTPException(status_code=400, detail="This file is not a real PDF")

    # 4. save the upload to a temporary file on disk
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        temp_path = tmp.name
    # the "with" block has ended here, so the file is closed and safe to use

    # 5. process it, and always delete the temp file afterwards
    try:
        n = await ingest_file(temp_path, name)
    except Exception:
        logger.exception("Could not process %s", name)
        raise HTTPException(status_code=422, detail="Could not read this file. Is it damaged or password-protected?")
    finally:
        os.remove(temp_path)

    if n == 0:
        raise HTTPException(status_code=422, detail="No readable text found in this file (a scanned PDF?)")

    # 6. tell the caller what happened
    return {"document": name, "chunks": n}


@app.delete("/documents/{name}")
async def remove_document(name: str):
    removed = await library.delete_document(name)
    if removed == 0:
        raise HTTPException(status_code=404, detail="No such document")
    return {"document": name, "chunks_removed": removed}


@app.post("/documents/restore-samples")
async def restore_samples():
    """Put the sample documents back (replacing their old copies)."""
    return {"chunks": await load_samples()}
