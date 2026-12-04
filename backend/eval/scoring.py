"""Grading helpers for the evaluation: is the answer right, are the citations
right, and did the system say "not enough information" when it should."""

import re


def strip_markers(text):
    """Remove citation markers like [3], so a marker can never be mistaken for a number in the answer."""
    return re.sub(r"\[\d+\]", "", text)


def contains_fact(fact, text):
    """True if `fact` appears in `text` on its own, not inside a longer number.
    '5' matches '5 V' but not '15 mA', '3.5 V' or '5.2'."""
    fact = fact.lower().replace("−", "-")   # unicode minus sign -> normal minus
    text = text.lower().replace("−", "-")
    pattern = r"(?<!\d)(?<!\d\.)" + re.escape(fact) + r"(?!\d)(?!\.\d)"
    return re.search(pattern, text) is not None


def answer_correct(case, answer_text):
    """Every required fact must appear in the answer.
    A fact may also be a list of alternative spellings, e.g. ["3V3", "3.3 V"]: any one of them is enough."""
    text = strip_markers(answer_text)
    for fact in case["must_contain"]:
        options = fact if isinstance(fact, list) else [fact]
        if not any(contains_fact(option, text) for option in options):
            return False
    return True


def citation_correct(case: dict, citations: list[dict]) -> bool:
    """Answerable question: at least one citation points to the right place. Unanswerable: no citations at all."""
    if not case["answerable"]:
        return citations == []

    expected = case["expected_sources"]
    for c in citations:
        if c["document"] != expected["document"]:
            continue                                  # wrong document, look at the next citation
        pages = expected.get("pages")                 # the CSV case has no pages
        if pages is None or c["page"] in pages:
            return True
    return False                                      # none of the citations matched


def abstention_correct(case: dict, found: bool) -> bool:
    """The system should answer exactly when the question is answerable."""
    return found == case["answerable"]


if __name__ == "__main__":
    # Offline self-test: hand-made "fake answers" with a known right verdict.
    # No Claude calls, no database. It checks the grader, not the system.
    import json
    from pathlib import Path

    cases = {c["id"]: c for c in json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))}
    PDF, CSV = "A000067-datasheet.pdf", "ArduinoMegaPinReference.csv"
    cite = lambda doc, page=None, row=None: {"document": doc, "page": page, "row": row}

    # (case, answer text, found, citations, expect answer_ok, expect citation_ok, expect abstention_ok)
    FAKES = [
        ("q1", "The range is -40 °C to 85 °C [1].",         True,  [cite(PDF, 6)],                 True,  True,  True),
        ("q1", "The range is -20 °C to 70 °C [1].",         True,  [cite(PDF, 6)],                 False, True,  True),   # wrong numbers
        ("q1", "The range is -40 °C to 85 °C [1].",         True,  [cite(PDF, 18)],                True,  False, True),   # right answer, wrong page
        ("q1", "The range is -40 °C to 85 °C [1][2].",      True,  [cite(PDF, 18), cite(PDF, 6)],  True,  True,  True),   # extra citation is OK (lenient)
        ("q1", "The operating temperature is −40°C to 85°C [1]", True, [cite(PDF, 6)],        True,  True,  True),   # unicode minus, no spaces
        ("q2", "The header provides +3V3 and +5V power rails [1].", True, [cite(PDF, 11)],         True,  True,  True),
        ("q2", "It provides 3.3 V and 5 V [2].",            True,  [cite(PDF, 11)],                True,  True,  True),   # alternative spelling
        ("q2", "It provides 3.3 V and 15 mA [1].",          True,  [cite(PDF, 11)],                False, True,  True),   # "5" inside "15" must not count
        ("q2", "Not enough information.",                   False, [],                             False, False, False),  # abstaining on an answerable question
        ("q3", "15 PWM-capable pins [1].",                  True,  [cite(CSV)],                    True,  True,  True),
        ("q3", "15 PWM-capable pins [1].",                  True,  [cite(PDF, 1)],                 True,  False, True),   # right answer, wrong document
        ("q4", "54 digital I/O pins [3].",                  True,  [cite(PDF, 1)],                 True,  True,  True),
        ("q6", "It uses the ATmega2560 [4].",               True,  [cite(PDF, 1), cite(PDF, 8)],   True,  True,  True),
        ("q7", "Not enough information.",                   False, [],                             True,  True,  True),   # correct abstention
        ("q7", "Pin 17 on the Nano is a digital pin [2].",  True,  [cite(PDF, 5)],                 True,  False, False),  # hallucinated answer
        ("q7", "Pin 17 on the Nano behaves like the Mega [1]", True, [cite(PDF, 6)],               True,  False, False),
        ("q8", "VIN accepts 7 to 12 V [1].",                True,  [cite(PDF, 6)],                 True,  True,  True),
        ("q8", "VIN accepts 7.0 V to 12 V [1].",            True,  [cite(PDF, 6)],                 True,  True,  True),
        ("q8", "VIN accepts 7 to 20 V [1].",                True,  [cite(PDF, 6)],                 False, True,  True),
        ("q9", "It runs at 16 MHz [1].",                    True,  [cite(PDF, 1)],                 True,  True,  True),
        ("q10", "The board has 4 UARTs [1].",               True,  [cite(PDF, 1)],                 True,  True,  True),
        ("q11", "Not enough information.",                  False, [],                             True,  True,  True),
        ("q11", "It costs about $45 [1].",                  True,  [cite(PDF, 2)],                 True,  False, False),  # invented price
    ]

    bad = 0
    for cid, text, found, cits, exp_a, exp_c, exp_b in FAKES:
        case = cases[cid]
        got = (answer_correct(case, text), citation_correct(case, cits), abstention_correct(case, found))
        ok = got == (exp_a, exp_c, exp_b)
        bad += not ok
        print("PASS" if ok else "FAIL", cid, "got", got, "expected", (exp_a, exp_c, exp_b))
    print(f"\n{len(FAKES) - bad}/{len(FAKES)} fake cases behave as expected")

    assert contains_fact("5", "gives 5 V and 3.3 V")
    assert not contains_fact("5", "gives 3.3 V and 15 mA")
    assert not contains_fact("5", "about 3.5 V")
    assert contains_fact("3.3", "outputs 3.3 V.")
    assert not contains_fact("3.3", "outputs 3.35 V")
    assert contains_fact("-40", "from −40°C to 85°C")
    assert contains_fact("85", "to 85°C")
    assert not contains_fact("85", "to 850 degrees")
    assert not answer_correct({"must_contain": ["5"]}, "It gives 3.3 V [5].")      # the [5] marker is not a number
    assert answer_correct({"must_contain": [["3V3", "3.3 V"]]}, "It gives 3.3 V [5].")
    print("contains_fact OK")
    raise SystemExit(1 if bad else 0)
