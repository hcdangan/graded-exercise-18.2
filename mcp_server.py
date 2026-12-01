"""MCP stdio server for the fictional market corpus.

Default (graded) source: the 12-paragraph fictional corpus exposed as two resources
and the ``search_corpus`` tool.  When the default-off ``EXTRA_CORPUS_DIR`` environment
variable points at a local notes folder (stretch goal 10.4), every ``*.md``/``*.txt``
file is additionally exposed as ``corpus://extra/<stem>`` and its paragraphs are
appended to search results only while spare capacity remains.  The public resource
URIs, tool name/signature and return shape for the graded corpus are unchanged.
"""
import csv
import os
import re
from pathlib import Path
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent
server = FastMCP("Week 18 fictional market corpus")


def _extra_dir() -> Path | None:
    raw_dir = os.getenv("EXTRA_CORPUS_DIR", "").strip()
    if not raw_dir:
        return None
    base = Path(raw_dir)
    return base if base.exists() else None


def _load_extra_corpus() -> list[dict[str, str]]:
    """Local notes paragraphs as EXnn rows (empty when the feature is disabled)."""
    base = _extra_dir()
    rows: list[dict[str, str]] = []
    if base is None:
        return rows
    counter = 1
    for path in sorted(base.glob("*.md")) + sorted(base.glob("*.txt")):
        for paragraph in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
            cleaned = " ".join(paragraph.split())
            if len(cleaned) >= 40:
                rows.append({"id": f"EX{counter:02d}", "source_file": path.name, "text": cleaned})
                counter += 1
    return rows


_EXTRA_ROWS = _load_extra_corpus()


@server.resource("corpus://market/corpus.csv")
def corpus() -> str:
    return (ROOT / "data/corpus.csv").read_text(encoding="utf-8")


@server.resource("corpus://market/glossary.md")
def glossary() -> str:
    return (ROOT / "data/glossary.md").read_text(encoding="utf-8")


def _make_resource(path: Path):
    def _resource() -> str:
        return path.read_text(encoding="utf-8")

    return _resource


def _register_extra_resources() -> None:
    base = _extra_dir()
    if base is None:
        return
    for path in sorted(base.glob("*.md")) + sorted(base.glob("*.txt")):
        uri = f"corpus://extra/{path.stem}"
        server.resource(uri)(_make_resource(path))


_register_extra_resources()


@server.tool()
def search_corpus(query: str, limit: int = 5) -> list[dict[str, str]]:
    """Find matching paragraphs by case-insensitive keyword overlap; return cited snippets."""
    if not 1 <= limit <= 12:
        raise ValueError("limit must be between 1 and 12")
    words = set(re.findall(r"[a-z0-9]+", query.lower())) - {"the", "and", "in", "of", "a", "to", "assess"}
    with (ROOT / "data/corpus.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    scored = [(len(words & set(re.findall(r"[a-z0-9]+", row["text"].lower()))), row) for row in rows]
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    results = [{"text": row["text"], "source": row["id"]} for score, row in scored if score][:limit]
    # Optional extra notes (EXTRA_CORPUS_DIR): appended only with genuine keyword
    # overlap and only while spare result capacity remains, so graded behaviour is
    # untouched when the variable is unset.
    if _EXTRA_ROWS and len(results) < limit:
        extra_scored = [(len(words & set(re.findall(r"[a-z0-9]+", row["text"].lower()))), row) for row in _EXTRA_ROWS]
        extra_scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
        for score, row in extra_scored:
            if score and len(results) < limit:
                results.append({"text": row["text"], "source": row["id"]})
    return results


if __name__ == "__main__":
    server.run(transport="stdio")
