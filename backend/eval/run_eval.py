"""Ask every question in cases.json several times, score each answer,
and save everything to eval/results/."""

import argparse
import asyncio
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

from app import llm, rag
from app.chunking import MAX_TOKENS
from app.config import settings
from app.database import engine
from eval.scoring import answer_correct, citation_correct, abstention_correct

HERE = Path(__file__).parent
CASES_FILE = HERE / "cases.json"
RESULTS_DIR = HERE / "results"


async def run_once(case, run_no, k, limit, system):
    """Ask one question once, time it, score it. Returns one result row."""
    async with limit:                              # wait for a free slot
        start = time.perf_counter()
        if system == "rag":
            out = await rag.answer(case["question"], k)
        else:
            out = await llm.answer(case["question"])   # whole-document baseline
        seconds = time.perf_counter() - start

    answer_ok = answer_correct(case, out["answer"])
    abstention_ok = abstention_correct(case, out["found"])
    # The baseline gives no structured citations, so there is nothing to check (None = not applicable)
    citation_ok = citation_correct(case, out["citations"]) if system == "rag" else None
    return {
        "case": case["id"],
        "run": run_no,
        "question": case["question"],
        "answer": out["answer"],
        "found": out["found"],
        "citations": out["citations"],
        "answer_ok": answer_ok,
        "citation_ok": citation_ok,
        "abstention_ok": abstention_ok,
        "spec_ok": answer_ok and abstention_ok and citation_ok is not False,
        "seconds": round(seconds, 2),
        "input_tokens": out["usage"]["input_tokens"],
        "output_tokens": out["usage"]["output_tokens"],
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", choices=["rag", "baseline"], default="rag", help="which system to test")
    parser.add_argument("--runs", type=int, default=3, help="times to ask each question")
    parser.add_argument("--k", type=int, default=8, help="chunks retrieved per question (rag only)")
    parser.add_argument("--only", nargs="*", help="run only these case ids, e.g. --only q3")
    parser.add_argument("--parallel", type=int, default=5, help="how many calls at once")
    args = parser.parse_args()

    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    limit = asyncio.Semaphore(args.parallel)       # ONE shared pool of slots

    is_rag = args.system == "rag"
    prompt = rag.SYSTEM_PROMPT if is_rag else llm.SYSTEM_PROMPT
    settings_used = {
        "system": args.system,
        "when": datetime.now().isoformat(timespec="seconds"),
        "runs_per_question": args.runs,
        "only": args.only,
        "parallel": args.parallel,
        "k": args.k if is_rag else None,
        "chunk_max_tokens": MAX_TOKENS if is_rag else None,
        "llm_model": settings.anthropic_model,
        "prompt_fingerprint": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8],
    }
    print("Settings:", settings_used)

    try:
        tasks = [
            run_once(case, run_no, args.k, limit, args.system)
            for case in cases
            for run_no in range(1, args.runs + 1)
        ]
        rows = await asyncio.gather(*tasks)
    finally:
        await engine.dispose()

    print()
    for case in cases:
        mine = [r for r in rows if r["case"] == case["id"]]
        passed = sum(r["spec_ok"] for r in mine)
        print(f"{case['id']}: {passed}/{len(mine)} runs pass")

    print()
    for run_no in range(1, args.runs + 1):
        mine = [r for r in rows if r["run"] == run_no]
        passed = sum(r["spec_ok"] for r in mine)
        print(f"run {run_no}: {passed}/{len(mine)} questions pass")

    total = sum(r["spec_ok"] for r in rows)
    print(f"\nOverall: {total}/{len(rows)} passed")
    extra_ids = {c["id"] for c in cases if c.get("extra")}
    if extra_ids:                                  # q1-q7 are the spec questions, the rest are extras
        spec_rows = [r for r in rows if r["case"] not in extra_ids]
        print(f"Spec questions only: {sum(r['spec_ok'] for r in spec_rows)}/{len(spec_rows)} passed")
    print(f"Average time per call: {sum(r['seconds'] for r in rows) / len(rows):.2f} s")
    print(f"Tokens: {sum(r['input_tokens'] for r in rows)} in, {sum(r['output_tokens'] for r in rows)} out")

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = RESULTS_DIR / f"{stamp}_{args.system}.json"
    path.write_text(
        json.dumps({"settings": settings_used, "rows": rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nSaved: {path}")


if __name__ == "__main__":
    asyncio.run(main())