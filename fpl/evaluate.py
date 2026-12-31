"""Measures how often the right section is found, so that a change can be judged by numbers."""

import json
from pathlib import Path

from fpl.search import BEST_METHOD, METHODS, SearchIndex

QUESTIONS = Path(__file__).parent.parent / "rules" / "questions.json"


def load_questions(path: Path = QUESTIONS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def places(index: SearchIndex, questions: list[dict], method: str) -> list[int | None]:
    """For each question, the place of the right section in the ranking. None if it is not there."""
    result = []
    for q in questions:
        ranking = [s.source for s in index.search(q["question"], limit=len(index.sections), method=method)]
        result.append(ranking.index(q["source"]) + 1 if q["source"] in ranking else None)
    return result


def share(found: list[int | None], top: int) -> float:
    return sum(1 for place in found if place and place <= top) / len(found)


def report(index: SearchIndex, questions: list[dict]) -> str:
    found = {m: places(index, questions, m) for m in METHODS}
    lines = [f"{len(questions)} questions, {len(index.sections)} sections", "", "method     first  top 4"]
    lines += [f"{m:<9}  {share(f, 1):>5.0%}  {share(f, 4):>5.0%}" for m, f in found.items()]
    missed = [(q, p) for q, p in zip(questions, found[BEST_METHOD], strict=True) if not p or p > 4]
    if missed:
        lines += ["", f"Not in the top 4 with {BEST_METHOD}:"]
        lines += [f"  place {p or '-'}: {q['question']} ({q['source']})" for q, p in missed]
    return "\n".join(lines)


def check_answers(questions: dict, ask, limit: int) -> str:
    """Two things a computer can check: is the right section cited, and is nothing cited when there is no answer?"""
    lines, right = [], 0
    expected = [(q["question"], q["source"]) for q in questions["answerable"][:limit]]
    expected += [(q, None) for q in questions["unanswerable"][:limit]]
    for question, source in expected:
        cited = {address for address, _ in ask(question).sources}
        ok = source in cited if source else not cited
        right += ok
        lines.append(f"{'ok   ' if ok else 'WRONG'}  {question}  ->  {', '.join(sorted(cited)) or 'no source'}")
    return "\n".join([*lines, "", f"{right} of {len(expected)} as expected"])
