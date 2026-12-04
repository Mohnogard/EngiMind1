from functools import lru_cache
from pathlib import Path

from anthropic import AsyncAnthropic

from app.config import settings
from app.extractor import PDFSourceExtractor

client = AsyncAnthropic(api_key=settings.anthropic_api_key)

PROJECT_ROOT = Path(__file__).resolve().parents[2]   # llm.py -> app -> backend -> engiMind
SAMPLE_DIR = PROJECT_ROOT / "documents" / "sample"
PDF_PATH = SAMPLE_DIR / "A000067-datasheet.pdf"
CSV_PATH = SAMPLE_DIR / "ArduinoMegaPinReference.csv"

SYSTEM_PROMPT = """
You answer questions about engineering documents, using only the CONTEXT provided.
State only what the context says.
Answer exactly what was asked. Counting or listing items that the context shows is fine. Do not add extra totals, estimates or comparisons that the question did not ask for.
When you count items, first list the items you are counting, then state the total.
If the context doesn't contain the answer, reply with only the single word NOT_ENOUGH_INFORMATION. No explanation, no punctuation.
Don't guess, and don't use outside knowledge.
Keep answers short and precise, with units (V, °C, MHz, etc).
"""


@lru_cache(maxsize=1)
def load_context() -> str:
    """The whole PDF plus the whole CSV as one big text. Built once, on first use."""
    extractor = PDFSourceExtractor(str(PDF_PATH))
    parts = [f"[{PDF_PATH.name}, page {p['page']}]\n{p['text']}" for p in extractor.extract_text_by_page()]
    parts.append(f"[{CSV_PATH.name}]\n{CSV_PATH.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


async def answer(question: str) -> dict:
    """Whole-document baseline. Same output shape as rag.answer, so the evaluation treats both alike."""
    response = await client.messages.create(
        model=settings.anthropic_model,
        max_tokens=500,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": f"Context:\n{load_context()}\n\nQuestion: {question}"}
        ],
    )
    text = response.content[0].text.strip()
    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    if text.startswith("NOT_ENOUGH_INFORMATION"):
        return {"answer": "Not enough information in the provided documents.",
                "found": False, "citations": [], "usage": usage}
    return {"answer": text, "found": True, "citations": [], "usage": usage}


async def ask_llm(question: str) -> tuple[str, bool]:
    """Kept so /ask-baseline in main.py keeps working unchanged."""
    out = await answer(question)
    return out["answer"], out["found"]