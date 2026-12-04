import asyncio

from sqlalchemy import select

from app.database import SessionLocal, engine
from app.models import Chunk
from app.embeddings import model


async def search(question: str, k: int = 8, documents: list[str] | None = None) -> list[dict]:
    """
    Turn the question into a vector, then ask the database for the k chunks whose vectors are closest
    to it (smallest cosine distance = most similar meaning). If `documents` is given, only chunks
    from those documents are considered. Returns one dictionary per chunk:
    document, page, row, text and distance.
    """
    # 1. turn the question into a vector (a plain list of 384 numbers).
    #    encode() is heavy CPU work, so it runs in a helper thread and the server stays responsive.
    question_vector = await asyncio.to_thread(model.encode, question)

    # 2. build the query
    distance = Chunk.embedding.cosine_distance(question_vector)
    stmt = select(Chunk, distance).order_by(distance).limit(k)
    if documents:
        stmt = stmt.where(Chunk.document.in_(documents))

    # 3. run it
    async with SessionLocal() as session:
        result = await session.execute(stmt)
        rows = result.all()      # a list of (chunk, distance) pairs

    # 4. turn each pair into a dictionary: document, page, row, text, distance
    results = []
    for chunk, dist in rows:
        results.append({
            "document": chunk.document,
            "page": chunk.page,
            "row": chunk.row,
            "text": chunk.text,
            "distance": dist,
        })
    return results


# The 7 spec questions with the place where each answer lives: (document, pages), or None if no answer exists.
TESTS = [
    ("What is the operating temperature range of the Arduino Mega 2560?", ("A000067-datasheet.pdf", {6})),
    ("Which power rails does the Arduino Mega 2560 provide on its pin headers?", ("A000067-datasheet.pdf", {11})),
    ("How many PWM-capable pins does the Arduino Mega 2560 have?",        ("ArduinoMegaPinReference.csv", None)),
    ("How many digital I/O pins does the Arduino Mega 2560 have?",        ("A000067-datasheet.pdf", {1})),
    ("How many analog input pins does the Arduino Mega 2560 have?",       ("A000067-datasheet.pdf", {1})),
    ("What microcontroller does the Arduino Mega 2560 use?",              ("A000067-datasheet.pdf", {1, 2})),
    ("How does pin 17 of the Arduino Mega compare to pin 17 of the Arduino Nano?", None),
]


def is_hit(result: dict, expected: tuple) -> bool:
    """
    Did this search result come from the place where the answer lives?
    "expected" is (document, pages): the document name and the set of pages that hold the answer.
    """
    document, pages = expected
    if result["document"] != document:
        return False
    if document.endswith(".csv"):
        return result["row"] is None          # must be the whole-table chunk
    return result["page"] in pages


if __name__ == "__main__":
    # Search-only tools (no Claude calls, no cost).
    #   python -m app.retrieval                     scoreboard: where does the right chunk rank for each test question?
    #   python -m app.retrieval "my question" ...   show which pages the search finds for your own questions

    import sys

    async def try_questions(questions):
        for question in questions:
            print("\nQ:", question)
            for rank, r in enumerate(await search(question), start=1):
                place = f"p{r['page']}" if r["page"] is not None else f"row {r['row']}"
                print(f"   {rank}  {r['distance']:.3f}  {r['document']}  {place} | {r['text'][:60]!r}")
        await engine.dispose()

    async def main():
        hits = 0
        scored = 0
        for question, expected in TESTS:
            print("\nQ:", question)
            results = await search(question)
            if expected is None:
                print("   (nothing should match: top 5 shown for reference)")
            else:
                scored += 1
                found = None
                for rank, r in enumerate(results, start=1):
                    if found is None and is_hit(r, expected):
                        found = rank
                if found:
                    hits += 1
                    print(f"   HIT at rank {found}")
                else:
                    print("   MISS")

            for rank, r in enumerate(results[:5], start=1):
                print(f"   {rank}  {r['distance']:.3f}  {r['document']}  p{r['page']}  row {r['row']} | {r['text'][:70]!r}")

        print(f"\nHits: {hits}/{scored}")
        await engine.dispose()

    asyncio.run(try_questions(sys.argv[1:]) if len(sys.argv) > 1 else main())
