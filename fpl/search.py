"""Finds the sections that fit a question.

Vector search compares meaning, so "skipper" finds "captain". Keyword search and a mix of
the two are here as well, so that they can be compared. See evaluate.py for the numbers.
"""

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np

from fpl.documents import Section

MODEL = "BAAI/bge-small-en-v1.5"
MODEL_FOLDER = Path.home() / ".cache" / "fpl-assistant"
METHODS = ("keywords", "vectors", "hybrid")
BEST_METHOD = "vectors"  # measured, see docs/details.md

STOP_WORDS = frozenset(
    "a an and are as at be before by can do does for from get have how i if in is it my not of on or "
    "the there this to we what when where who will with you your".split()
)


class LocalEmbedder:
    """Turns text into vectors on this PC. The model (67 MB) is downloaded the first time."""

    def __init__(self) -> None:
        from fastembed import TextEmbedding  # slow import, so only when it is needed

        self.model = TextEmbedding(MODEL, cache_dir=str(MODEL_FOLDER))

    def documents(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self.model.passage_embed(texts)))

    def question(self, text: str) -> np.ndarray:
        return next(iter(self.model.query_embed(text)))


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if w not in STOP_WORDS]


class KeywordIndex:
    """BM25: rare words count more, and long sections get no advantage from their length."""

    def __init__(self, texts: Iterable[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.counts = [Counter(words(t)) for t in texts]
        self.k1, self.b = k1, b
        self.average = sum(c.total() for c in self.counts) / len(self.counts)
        self.found_in = Counter(word for c in self.counts for word in c)

    def scores(self, question: str) -> np.ndarray:
        return np.array([sum(self._score(word, c) for word in set(words(question))) for c in self.counts])

    def _score(self, word: str, count: Counter) -> float:
        n = self.found_in[word]
        rarity = math.log(1 + (len(self.counts) - n + 0.5) / (n + 0.5))
        length = 1 - self.b + self.b * count.total() / self.average
        return rarity * count[word] * (self.k1 + 1) / (count[word] + self.k1 * length)


def combine(*rankings: list[int], k: int = 60) -> list[int]:
    """Reciprocal rank fusion: uses only the positions, since the two kinds of scores cannot be compared."""
    points: Counter = Counter()
    for ranking in rankings:
        for place, item in enumerate(ranking, start=1):
            points[item] += 1 / (k + place)
    return sorted(points, key=lambda item: (-points[item], item))


class SearchIndex:
    def __init__(self, sections: list[Section], embedder: Callable | None = None) -> None:
        self.sections = sections
        self.embedder = embedder or LocalEmbedder()
        texts = [f"{s.title}\n{s.text}" for s in sections]
        self.keywords = KeywordIndex(texts)
        self.vectors = self.embedder.documents(texts)

    def search(self, question: str, limit: int = 4, method: str = BEST_METHOD) -> list[Section]:
        if method not in METHODS:
            raise ValueError(f"Unknown method {method}")
        rankings = []
        if method != "vectors":
            scores = self.keywords.scores(question)
            rankings.append([int(i) for i in np.argsort(-scores, kind="stable") if scores[i] > 0])
        if method != "keywords":
            scores = self.vectors @ self.embedder.question(question)
            rankings.append([int(i) for i in np.argsort(-scores, kind="stable")])
        return [self.sections[i] for i in combine(*rankings)[:limit]]
