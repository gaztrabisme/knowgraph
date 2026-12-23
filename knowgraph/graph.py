"""A small SQLite-backed graph store with collection-scoped edges."""

from __future__ import annotations

from contextlib import closing, contextmanager
from functools import partial
from types import SimpleNamespace
import sqlite3
import uuid
from pathlib import Path


RELATIONS = frozenset({"broader", "narrower", "related", "context_variant"})
AI_INFERRED = "AI_INFERRED"
CERTIFIED = "CERTIFIED"


class Graph:
    """Store edges and their evidence without merging collections."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    @staticmethod
    def _validate_id(value: str, name: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a nonempty string")

    def _get_connection(self) -> sqlite3.Connection:
        # FastMCP may call successive operations on different threads.
        self.db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.db_path.is_symlink():
            raise ValueError("Unsafe graph path")
        connection = sqlite3.connect(str(self.db_path))
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS edges (
                    collection TEXT NOT NULL,
                    edge_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'AI_INFERRED',
                    PRIMARY KEY (collection, edge_id)
                );

                CREATE UNIQUE INDEX IF NOT EXISTS edges_identity
                    ON edges (collection, source, target, relation);

                CREATE TABLE IF NOT EXISTS evidence (
                    collection TEXT NOT NULL,
                    edge_id TEXT NOT NULL,
                    passage_id TEXT NOT NULL,
                    PRIMARY KEY (collection, edge_id, passage_id),
                    FOREIGN KEY (collection, edge_id)
                        REFERENCES edges (collection, edge_id)
                        ON DELETE CASCADE
                );
                """
            )
            connection.commit()
            return connection
        except Exception:
            connection.close()
            raise

    def add_edge(
        self,
        collection: str,
        source: str,
        target: str,
        relation: str,
        passage_id: str,
    ) -> str:
        """Add an edge identity and one evidence passage, returning its ID.

        The source, target, and relation identify an edge within a collection.
        Additional passages for that edge are evidence, not new edges.
        """
        with self.batch() as writer:
            return writer.add_edge(collection, source, target, relation, passage_id)

    @contextmanager
    def batch(self):
        """All edge and evidence changes in a batch succeed or roll back together."""
        with closing(self._get_connection()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            yield SimpleNamespace(add_edge=partial(self._add_edge, connection))

    def _add_edge(self, connection, collection, source, target, relation, passage_id):
        for value, name in (
            (collection, "collection"),
            (source, "source"),
            (target, "target"),
            (passage_id, "passage_id"),
        ):
            self._validate_id(value, name)
        if not isinstance(relation, str) or relation not in RELATIONS:
            raise ValueError(f"relation must be one of {sorted(RELATIONS)}")

        row = connection.execute(
            """
            SELECT edge_id FROM edges
            WHERE collection = ? AND source = ? AND target = ? AND relation = ?
            """,
            (collection, source, target, relation),
        ).fetchone()
        if row is None:
            edge_id = uuid.uuid4().hex
            connection.execute(
                """
                INSERT INTO edges
                    (collection, edge_id, source, target, relation, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (collection, edge_id, source, target, relation, AI_INFERRED),
            )
        else:
            edge_id = row[0]

        inserted = connection.execute(
            """
            INSERT INTO evidence (collection, edge_id, passage_id)
            VALUES (?, ?, ?)
            ON CONFLICT (collection, edge_id, passage_id) DO NOTHING
            """,
            (collection, edge_id, passage_id),
        )
        if row is not None and inserted.rowcount == 1:
            # An owner decision covers only the reviewed evidence set.
            connection.execute(
                "UPDATE edges SET status=? WHERE collection=? AND edge_id=?",
                (AI_INFERRED, collection, edge_id),
            )
        return edge_id

    def certify(self, collection: str, edge_id: str, *, approved: bool = False) -> bool:
        """Certify an edge only when approved is the literal value True."""
        self._validate_id(collection, "collection")
        self._validate_id(edge_id, "edge_id")
        if approved is not True:
            return False

        with closing(self._get_connection()) as connection, connection:
            row = connection.execute(
                "SELECT 1 FROM edges WHERE collection = ? AND edge_id = ?",
                (collection, edge_id),
            ).fetchone()
            if row is None:
                return False
            connection.execute(
                """
                UPDATE edges SET status = ?
                WHERE collection = ? AND edge_id = ?
                """,
                (CERTIFIED, collection, edge_id),
            )
            return True

    def subgraph_around(self, collection: str, concept: str) -> list[dict]:
        """Return all edges with concept as either endpoint."""
        self._validate_id(collection, "collection")
        self._validate_id(concept, "concept")
        with closing(self._get_connection()) as connection, connection:
            rows = connection.execute(
                """
                SELECT edge_id, source, target, relation, status
                FROM edges
                WHERE collection = ? AND (source = ? OR target = ?)
                ORDER BY edge_id
                """,
                (collection, concept, concept),
            ).fetchall()
        return [
            {
                "edge_id": row[0],
                "source": row[1],
                "target": row[2],
                "relation": row[3],
                "status": row[4],
            }
            for row in rows
        ]

    def evidence_for(self, collection: str, edge_id: str) -> list[str]:
        """Return the exact passage IDs attached to an edge, sorted."""
        self._validate_id(collection, "collection")
        self._validate_id(edge_id, "edge_id")
        with closing(self._get_connection()) as connection, connection:
            rows = connection.execute(
                """
                SELECT passage_id FROM evidence
                WHERE collection = ? AND edge_id = ?
                """,
                (collection, edge_id),
            ).fetchall()
        return sorted(row[0] for row in rows)

    def find_gaps(self, collection: str, concept: str, visited: list[str]) -> list[str]:
        """Return sorted, unvisited one-hop neighbors other than concept."""
        self._validate_id(collection, "collection")
        self._validate_id(concept, "concept")
        visited_set: set[str] = set()
        for value in visited:
            self._validate_id(value, "visited ID")
            visited_set.add(value)

        with closing(self._get_connection()) as connection, connection:
            rows = connection.execute(
                """
                SELECT source, target FROM edges
                WHERE collection = ? AND (source = ? OR target = ?)
                """,
                (collection, concept, concept),
            ).fetchall()

        neighbors: set[str] = set()
        for source, target in rows:
            neighbor = target if source == concept else source
            if neighbor != concept and neighbor not in visited_set:
                neighbors.add(neighbor)
        return sorted(neighbors)

    def close(self) -> None:
        """Compatibility hook. Each operation already closes its own connection."""
