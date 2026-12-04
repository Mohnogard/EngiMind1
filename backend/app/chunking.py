from app.extractor import PDFSourceExtractor
from pathlib import Path
from collections import Counter
import csv
import re

MAX_TOKENS = 200   # safely below the model's 256 limit

# A page-number footer STARTS the line, e.g. "11 / 34 Arduino ..." or "Page 3 of 10".
# (Anchoring it to the start matters: "1907/2006" or a date inside a normal sentence is real content.)
FOOTER_PATTERN = re.compile(r"^\s*(page\s+)?\d+\s*(/|of)\s*\d+(?!\.?\d)", re.IGNORECASE)


def find_repeated_lines(pages: list[dict]) -> set[str]:
    """
    Running headers, like the product name printed at the top of every page, carry no information
    and only add noise to the search. A line that appears on at least half of the pages (and on at
    least 4 of them) is treated as a running header. This works for any document, not just one datasheet.
    """
    seen = Counter()
    for content in pages:
        lines_on_this_page = {line.strip() for line in content["text"].splitlines() if line.strip()}
        for line in lines_on_this_page:      # a set, so a line counts once per page
            seen[line] += 1
    needed = max(4, len(pages) / 2)
    return {line for line, count in seen.items() if count >= needed}


def split_lines(text: str, count_tokens, max_tokens: int = MAX_TOKENS, skip_lines=frozenset()) -> list[str]:
    """
    Group whole lines of one page into pieces of at most max_tokens tokens.
    Footers and running headers are dropped. Lines are never cut in half.
    """
    pieces = []
    current = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if FOOTER_PATTERN.match(line):
            continue
        if stripped in skip_lines:
            continue
        candidate = current + "\n" + line if current else line
        if current and count_tokens(candidate) > max_tokens:
            pieces.append(current)    # adding this line would overflow: save the box
            current = line            # and start a new one
        else:
            current = candidate       # it still fits: keep filling
    if current:
        pieces.append(current)
    return pieces


def is_mostly_chinese(text: str, threshold: float = 0.05) -> bool:
    chinese = sum(1 for ch in text if "一" <= ch <= "鿿")
    return chinese / max(len(text), 1) > threshold


def chunk_pdf_pages(pages: list[dict], document: str, count_tokens, max_tokens: int = MAX_TOKENS) -> list[dict]:
    """
    Cut every page into chunks of at most max_tokens tokens, keeping the page number for citations.
    The embedding model only understands English, so translated (Chinese) pages are skipped, but only
    when most of the document is NOT Chinese. A document that is entirely Chinese is kept as it is.
    """
    skip_lines = find_repeated_lines(pages)
    chinese_flags = [is_mostly_chinese(content["text"]) for content in pages]
    skip_chinese = sum(chinese_flags) <= len(pages) / 2

    chunks = []
    for content, is_chinese in zip(pages, chinese_flags):
        if is_chinese and skip_chinese:
            continue
        for piece in split_lines(content["text"], count_tokens, max_tokens, skip_lines):
            chunks.append({
                "document": document,
                "page": content["page"],
                "row": None,
                "text": piece
            })
    return chunks


"""
Opens the csv
does through each row (index = row number), for the content, it goes through the row content, "key" is the title of the column, and "value"
is the value of the item in that row from that column, in this case, the column names are the pin numbers, labels, functions, etc, it inserts 
the keys and their values into the list "row_pairs", then joins them into a string with ";" as the seperator indicator, and appends that string
into the result. It then appends everything into finalResult, in addition to an extra entry called "finalTable", which is a chunk of the entire 
csv table
"""
def chunk_csv_rows(csv_path, document:str, description: str = "") -> list[dict]:
    with open(str(csv_path), mode='r', encoding="utf-8-sig", newline="") as csvfile:
        reader = csv.DictReader(csvfile)
        result = {}
        finalTable = {"document":document, "page":None, "row":None, "text":""}
        finalResult = []
        table=[]
        for index, row in enumerate(reader, start=2):
            result["document"]=document
            result["page"]=None
            result["row"]=(index)

            row_pairs = [f"{key}: {value}" for key, value in row.items() if value and value.strip()]
            formatted_row = "; ".join(row_pairs)
            result["text"]=formatted_row
            table.append(formatted_row)
            finalResult.append(result)
            result = {}
        finalTable["text"] = (description + "\n" if description else "") + "\n".join(table)
        finalResult.append(finalTable)
    return(finalResult)


if __name__ == "__main__":
    # Quick look at how the sample datasheet gets cut (loads the embedding model, so it takes a moment).
    from app.embeddings import count_tokens

    PROJECT_ROOT = Path(__file__).resolve().parents[2]   # chunking.py -> app -> backend -> engiMind
    PDF_PATH = PROJECT_ROOT / "documents" / "sample" / "A000067-datasheet.pdf"

    pages = PDFSourceExtractor(PDF_PATH).extract_text_by_page()
    chunks = chunk_pdf_pages(pages, "A000067-datasheet.pdf", count_tokens)
    print("running headers dropped:", find_repeated_lines(pages))
    print("chunks:", len(chunks), "| longest:", max(count_tokens(c["text"]) for c in chunks), "tokens")
    print(chunks[0])
