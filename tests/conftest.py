import re

import numpy as np
import pytest
from fake_fpl import TEAM, FakeFpl

from fpl.api import FplApi
from fpl.database import update
from fpl.documents import load
from fpl.tools import Tools


class WordEmbedder:
    """Stands in for the real model: same words give similar vectors. Fast, and needs no download."""

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(512)
        for word in re.findall(r"\w+", text.lower()):
            vector[sum(ord(c) * 31**i for i, c in enumerate(word)) % 512] += 1
        return vector / (np.linalg.norm(vector) or 1)

    def documents(self, texts):
        return np.array([self._vector(t) for t in texts])

    def question(self, text):
        return self._vector(text)


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch, tmp_path):
    """Hides keys and sign-ins on this PC, so that a test can never ask the real Claude and cost money."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "no-sign-in"))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("fpl.api.WAITS", (0, 0))


@pytest.fixture
def fake() -> FakeFpl:
    return FakeFpl()


@pytest.fixture
def make(fake, tmp_path):
    """Fills a new database from the made-up FPL and returns the tools."""

    def build(team: int | None = TEAM) -> Tools:
        path = tmp_path / "fpl.db"
        update(path, FplApi(fake), team)
        return Tools(path, load(), WordEmbedder())

    return build


@pytest.fixture
def tools(make) -> Tools:
    return make()
