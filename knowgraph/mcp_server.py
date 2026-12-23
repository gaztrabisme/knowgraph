"""Lean read-only MCP adapter for KnowGraph retrieval and graph data."""

import os
from pathlib import Path
from typing import Any
from .partner import grounded, simplified, LANGUAGES


def register(
    server: Any,
    retrieval: Any,
    graph: Any,
    memory: Any = None,
    collections: tuple[str, ...] = ("study_partner", "demo"),
) -> None:
    """Register the six read-only KnowGraph tools on ``server``."""
    allowed_collections = frozenset(collections)

    def check_collection(collection: str) -> None:
        if not isinstance(collection, str) or collection not in allowed_collections:
            raise ValueError(f"unknown collection: {collection!r}")

    def check_top_k(top_k: int) -> None:
        if (
            isinstance(top_k, bool)
            or not isinstance(top_k, int)
            or not 1 <= top_k <= 20
        ):
            raise ValueError("top_k must be an integer between 1 and 20")

    def check_row(row: Any, collection: str) -> dict[str, Any]:
        if not isinstance(row, dict):
            raise ValueError("row must be a dict")
        if row.get("collection") != collection:
            raise ValueError("cross-collection row rejected")
        if "passage_id" not in row or "text" not in row:
            raise ValueError("row must contain collection, passage_id, and text")
        if isinstance(row.get("title"), str) and not simplified(row["title"]):
            # Omit optional unsupported metadata. Preserve source and exact body.
            return {key: value for key, value in row.items() if key != "title"}
        return row

    def allowed_script(row: dict[str, Any]) -> bool:
        if (
            row.get("derived")
            or row.get("review_required")
            or row.get("verified", True) is not True
        ):
            return False
        return row.get("lang") in LANGUAGES and all(
            simplified(value) for value in row.values() if isinstance(value, str)
        )

    def check_rows(rows: list[Any], collection: str) -> list[Any]:
        checked = (check_row(row, collection) for row in rows)
        return [row for row in checked if allowed_script(row)]

    def has_history(collection: str) -> bool:
        return collection == "study_partner" and memory is not None

    @server.tool()
    def search(
        query: str,
        top_k: int = 5,
        language: str | None = None,
        work: str | None = None,
        collection: str = "study_partner",
    ) -> dict[str, Any]:
        """Search passages in one collection and report answerability."""
        check_collection(collection)
        check_top_k(top_k)
        if not simplified(query):
            raise ValueError("Unsupported script")
        results = retrieval.search(
            query,
            collection=collection,
            top_k=top_k,
            language=language,
            work=work,
        )
        results = check_rows(results, collection)
        check_answerable = any(
            isinstance(row.get("text"), str)
            and bool(row["text"].strip())
            and bool(row.get("passage_id"))
            and grounded(query, row["text"])
            for row in results
        )
        return {"results": results, "check_answerable": check_answerable}

    @server.tool()
    def read_chunk(
        passage_id: str,
        collection: str = "study_partner",
    ) -> dict[str, Any] | None:
        """Read one passage verbatim from a collection."""
        check_collection(collection)
        row = retrieval.read_chunk(passage_id, collection=collection)
        if row is not None:
            row = check_row(row, collection)
            if row["passage_id"] != passage_id:
                raise ValueError("mismatched passage ID")
            if not allowed_script(row):
                return None
        return row

    @server.tool()
    def get_chapter(
        work_id: str,
        chapter_id: str,
        collection: str = "study_partner",
    ) -> list[Any]:
        """Return a chapter's passages from a collection."""
        check_collection(collection)
        rows = retrieval.get_chapter(work_id, chapter_id, collection=collection)
        return check_rows(rows, collection)

    @server.tool()
    def subgraph_around(
        concept: str,
        collection: str = "study_partner",
    ) -> dict[str, Any]:
        """Return graph edges around a concept and relevant study history."""
        check_collection(collection)
        edges = graph.subgraph_around(collection, concept)
        history = memory.history(concept) if has_history(collection) else []
        return {
            "edges": [item for item in edges if simplified(str(item))],
            "history": [item for item in history if simplified(str(item))],
        }

    @server.tool()
    def evidence_for(
        edge_id: str,
        collection: str = "study_partner",
    ) -> list[Any]:
        """Return the exact evidence passages supporting a graph edge."""
        check_collection(collection)
        rows = []
        for passage_id in graph.evidence_for(collection, edge_id):
            row = read_chunk(passage_id, collection=collection)
            if row is None:
                raise ValueError("Graph evidence passage is missing")
            check_row(row, collection)
            rows.append(row)
        return rows

    @server.tool()
    def find_gaps(
        concept: str,
        collection: str = "study_partner",
    ) -> list[Any]:
        """Find knowledge gaps, using study history as already-visited passages."""
        check_collection(collection)
        visited = []
        if has_history(collection):
            for entry in memory.history() or []:
                if isinstance(entry, dict):
                    visited.extend(entry.get("passage_ids") or [])
                    if entry.get("concept"):
                        visited.append(entry["concept"])
        return [
            item
            for item in graph.find_gaps(collection, concept, visited)
            if simplified(str(item))
        ]


def main() -> None:
    """Load the default storage and serve the read-only tools over stdio."""
    from .goose import local_only

    local_only()
    from mcp.server.mcpserver import MCPServer

    from . import retrieval
    from .graph import Graph

    home = Path(
        os.environ.get(
            "KNOWGRAPH_HOME",
            Path.home() / "Documents" / "Study" / "knowgraph-data",
        )
    )
    home = home.expanduser()
    graph = Graph(home / "graph.sqlite")
    server = MCPServer("knowgraph")
    memory = None
    if os.environ.get("KNOWGRAPH_PRIVATE_HISTORY") == "1":
        from .memory import Memory

        memory = Memory(home / "personal")
    register(server, retrieval, graph, memory=memory)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
