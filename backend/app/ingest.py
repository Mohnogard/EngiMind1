import asyncio
from pathlib import Path

from sqlalchemy import delete

from app.extractor import PDFSourceExtractor             # PDFExtractor
from app.chunking import chunk_pdf_pages, chunk_csv_rows # chunking functions
from app.database import SessionLocal, engine            # engine and Session factory
from app.models import Chunk                             # chunk format
from app.embeddings import model, count_tokens           # the embedding model and its token counter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = PROJECT_ROOT / "documents" / "sample"

# The documents the project ships with: (file, name shown to the user, one-line description for CSVs).
SAMPLES = [
    (SAMPLE_DIR / "A000067-datasheet.pdf", "A000067-datasheet.pdf", ""),
    (SAMPLE_DIR / "ArduinoMegaPinReference.csv", "ArduinoMegaPinReference.csv",
     "Complete pin table of the Arduino Mega 2560 (all 54 pins), including which pins are PWM capable."),
]
SAMPLE_NAMES = {name for _, name, _ in SAMPLES}

MAX_TABLE_CHARS = 60_000   # the whole-table chunk of a CSV is sent to Claude in full, so keep it bounded


def prepare(path, document_name: str, description: str):
    """
    The slow, CPU-heavy part: cut the file into chunks and turn them into vectors.
    It is a normal (not async) function so that ingest_file can run it in a helper thread.
    Returns (chunks, vectors).
    """
    suffix = Path(path).suffix.lower()

    # 1. cut the file into chunks (the type decides which cutter to use)
    if suffix == ".pdf":
        pages = PDFSourceExtractor(path).extract_text_by_page()
        chunks = chunk_pdf_pages(pages, document_name, count_tokens)
    elif suffix == ".csv":
        description = description or f"All rows of the table in {document_name}."
        chunks = chunk_csv_rows(path, document_name, description)
        for c in chunks:
            if c["row"] is None and len(c["text"]) > MAX_TABLE_CHARS:      # the whole-table chunk
                c["text"] = c["text"][:MAX_TABLE_CHARS] + "\n[table cut here: it is too long]"
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    if not chunks:
        return [], []

    # 2. turn all the chunk texts into vectors in one go
    vectors = model.encode([c["text"] for c in chunks])
    return chunks, vectors


async def ingest_file(path, document_name: str, description: str = "") -> int:
    """
    Chunk, embed and store one PDF or CSV. Returns how many chunks were stored.
    Uploading the same name again replaces the old version.
    """
    # the heavy work runs in a helper thread, so the server keeps answering other requests meanwhile
    chunks, vectors = await asyncio.to_thread(prepare, path, document_name, description)

    if not chunks:
        return 0        # nothing readable in the file; leave any old rows alone

    # 3. replace this document's old rows with the new ones as one unit
    async with SessionLocal() as session:
        await session.execute(delete(Chunk).where(Chunk.document == document_name))
        session.add_all([
            Chunk(
                document=c["document"],
                page=c["page"],
                row=c["row"],
                text=c["text"],
                embedding=v.tolist(),
            )
            for c, v in zip(chunks, vectors)
        ])
        await session.commit()

    return len(chunks)


async def load_samples() -> int:
    """(Re)load the sample documents. Returns the number of chunks stored."""
    total = 0
    for path, name, description in SAMPLES:
        if Path(path).exists():
            total += await ingest_file(path, name, description)
    return total


async def main():
    print(f"stored {await load_samples()} chunks from the sample documents")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
