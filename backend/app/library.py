"""The document library: what is stored, and removing documents."""

from sqlalchemy import delete, func, select

from app.database import SessionLocal
from app.ingest import SAMPLE_NAMES
from app.models import Chunk


async def list_documents() -> list[dict]:
    """One entry per stored document, with simple counts."""
    stmt = (
        select(
            Chunk.document,
            func.count(),                         # all chunks
            func.count(func.distinct(Chunk.page)),  # pages that have text (PDF)
            func.count(Chunk.row),                # data rows (CSV; the whole-table chunk has no row)
        )
        .group_by(Chunk.document)
        .order_by(Chunk.document)
    )
    async with SessionLocal() as session:
        rows = (await session.execute(stmt)).all()

    documents = []
    for name, chunks, pages, csv_rows in rows:
        is_csv = name.lower().endswith(".csv")
        documents.append({
            "name": name,
            "kind": "csv" if is_csv else "pdf",
            "chunks": chunks,
            "pages": None if is_csv else pages,
            "rows": csv_rows if is_csv else None,
            "is_sample": name in SAMPLE_NAMES,
        })
    return documents


async def delete_document(name: str) -> int:
    """Remove every chunk of one document. Returns how many chunks were removed."""
    async with SessionLocal() as session:
        result = await session.execute(delete(Chunk).where(Chunk.document == name))
        await session.commit()
    return result.rowcount


async def is_empty() -> bool:
    async with SessionLocal() as session:
        first = (await session.execute(select(Chunk.id).limit(1))).first()
    return first is None
