"""Reads the rules and splits them into sections, the unit we search in and cite."""

import re
from dataclasses import dataclass
from pathlib import Path

DOCUMENTS = Path(__file__).parent.parent / "rules"


@dataclass(frozen=True)
class Section:
    document: str  # file name without .md
    document_title: str
    heading: str
    paragraphs: tuple[str, ...]

    @property
    def source(self) -> str:
        """A stable address, such as rules#wildcard."""
        return f"{self.document}#{slug(self.heading)}"

    @property
    def title(self) -> str:
        return f"{self.document_title}: {self.heading}"

    @property
    def text(self) -> str:
        return "\n\n".join(self.paragraphs)


def slug(heading: str) -> str:
    return re.sub(r"[^\w]+", "-", heading.lower()).strip("-")


def parse(name: str, markdown: str) -> list[Section]:
    before, *parts = re.split(r"^## +", markdown, flags=re.MULTILINE)
    title = re.match(r"# +(.+)", before.strip())
    if not title:
        raise ValueError(f"{name}: the first line must be a title that starts with '# '")
    if "\n" in before.strip():
        raise ValueError(f"{name}: text before the first '## ' heading would never be found")
    sections = []
    for part in parts:
        heading, _, body = part.partition("\n")
        paragraphs = tuple(p.strip() for p in re.split(r"\n\s*\n", body) if p.strip())
        if not paragraphs:
            raise ValueError(f"{name}: the section '{heading.strip()}' is empty")
        sections.append(Section(name, title[1].strip(), heading.strip(), paragraphs))
    return sections


def load(folder: Path = DOCUMENTS) -> list[Section]:
    sections = [s for path in sorted(folder.glob("*.md")) for s in parse(path.stem, path.read_text(encoding="utf-8"))]
    if not sections:
        raise ValueError(f"No documents found in {folder}")
    sources = [s.source for s in sections]
    if twice := {s for s in sources if sources.count(s) > 1}:
        raise ValueError(f"Two sections have the same address: {', '.join(sorted(twice))}")
    return sections
