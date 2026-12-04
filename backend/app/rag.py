import asyncio
import re

from anthropic import AsyncAnthropic

from app.config import settings
from app.retrieval import search, TESTS

client = AsyncAnthropic(api_key=settings.anthropic_api_key)

NO_ANSWER = "Not enough information in the provided documents."

SYSTEM_PROMPT = """
You answer questions about engineering documents, using only the numbered sources provided.
State only what the sources say.
Answer exactly what was asked. Counting or listing items that a source shows is fine. Do not add extra totals, estimates or comparisons that the question did not ask for.
When you count items, first list the items you are counting, then state the total.
After every fact, cite the source number in brackets, like [1] for source 1.
If the sources don't contain the answer, reply with only the single word NOT_ENOUGH_INFORMATION. No explanation, no punctuation.
Don't guess, and don't use outside knowledge.
Keep answers short and precise, with units (V, °C, MHz, etc).
"""


def build_user_message(question: str, context: str) -> str:
    return f"Sources:\n{context}\n\nQuestion: {question}"


def format_context(results: list[dict]) -> str:
    """
    Turn search results into numbered "stickers" for Claude, e.g.
    [1] A000067-datasheet.pdf, page 6
    <chunk text>
    The number lets Claude cite a source, and lets us look it up afterwards.
    """
    stickers = []
    for number, r in enumerate(results, start=1):
        if r["page"] is not None:
            place = f"page {r['page']}"
        elif r["row"] is not None:
            place = f"row {r['row']}"
        else:
            place = "whole table"
        stickers.append(f"[{number}] {r['document']}, {place}\n{r['text']}")
    return "\n\n".join(stickers)


def is_abstention(text: str) -> bool:
    """True if Claude's reply starts with the magic word, even if it keeps talking afterwards."""
    return text.strip().startswith("NOT_ENOUGH_INFORMATION")


def extract_citations(text: str, results: list[dict]) -> list[dict]:
    """
    Turn the [1], [3] markers in Claude's answer into real citations.
    Sticker number n belongs to results[n - 1]. Claude never types a document name: we look it up.
    Each citation keeps its sticker number ("ref", so the page can link [n] in the answer to its source)
    and the passage itself ("text", so the page can show it).
    """
    numbers = re.findall(r"\[(\d+)\]", text)      # e.g. ['3', '3', '4']  (strings!)

    citations = []
    seen = set()                                  # numbers we have already used
    for n in numbers:
        number = int(n)                           # '3' -> 3
        if number < 1 or number > len(results):   # Claude cited a sticker that doesn't exist
            continue
        if number in seen:                        # already added this one
            continue
        seen.add(number)

        r = results[number - 1]                   # sticker 1 is index 0
        citations.append({"document": r["document"], "page": r["page"], "row": r["row"],
                          "ref": number, "text": r["text"]})
    return citations


async def answer(question: str, k: int = 8, documents: list[str] | None = None) -> dict:
    """
    The whole RAG step: search -> numbered sources -> Claude -> citations.
    `documents` limits the search to those documents (None = search everything).
    """
    results = await search(question, k, documents)
    if not results:                               # empty library, or the chosen documents don't exist
        return {"answer": NO_ANSWER, "found": False, "citations": [],
                "usage": {"input_tokens": 0, "output_tokens": 0}}

    context = format_context(results)
    response = await client.messages.create(
        model=settings.anthropic_model,
        max_tokens=500,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": build_user_message(question, context)}
        ],
    )
    text = response.content[0].text.strip()
    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    if is_abstention(text):
        return {"answer": NO_ANSWER, "found": False, "citations": [], "usage": usage}
    return {"answer": text, "found": True, "citations": extract_citations(text, results), "usage": usage}


async def main():
    # Ask the 7 spec questions once and print the answers (a quick manual check; the real test is eval/run_eval.py).
    from app.database import engine

    for question, expected in TESTS:
        out = await answer(question)
        print("\nQ:", question)
        print("A:", out["answer"])
        for c in out["citations"]:
            place = f"page {c['page']}" if c["page"] is not None else (f"row {c['row']}" if c["row"] is not None else "whole table")
            print(f"   - {c['document']}, {place}")
        print("   expected from:", expected)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
