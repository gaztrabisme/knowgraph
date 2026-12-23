"""Build structural edges for inferred reading neighbors only."""

import argparse
import os
from pathlib import Path

_FIELDS = (
    "passage_id",
    "work_id",
    "chapter_id",
    "edition",
    "lang",
    "start_offset",
)
_GROUP_FIELDS = _FIELDS[1:-1]


def seed(graph, collection, rows):
    """Add related edges between consecutive passages within each scope."""
    groups = {}
    seen = set()

    # Validate the complete input before making any graph writes.
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each row must be a dict")
        for field in _FIELDS[:-1]:
            if not isinstance(row.get(field), str) or not row[field]:
                raise ValueError(f"{field} must be a nonempty string")
        offset = row.get("start_offset")
        if type(offset) is not int or offset < 0:
            raise ValueError("start_offset must be an int")
        passage_id = row["passage_id"]
        if passage_id in seen:
            raise ValueError(f"duplicate passage_id: {passage_id}")
        seen.add(passage_id)
        key = tuple(row[field] for field in _GROUP_FIELDS)
        groups.setdefault(key, []).append(row)

    count = 0
    for key in sorted(groups):
        group = sorted(
            groups[key], key=lambda row: (row["start_offset"], row["passage_id"])
        )
        for left, right in zip(group, group[1:]):
            if left.get("blocked") or right.get("blocked"):
                continue
            left_id = left["passage_id"]
            right_id = right["passage_id"]
            graph.add_edge(collection, left_id, right_id, "related", left_id)
            graph.add_edge(collection, left_id, right_id, "related", right_id)
            count += 1
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collection", choices=("study_partner", "demo"), default="study_partner"
    )
    args = parser.parse_args(argv)
    os.umask(0o077)
    collection = args.collection

    from .graph import Graph
    from .partner import simplified, LANGUAGES
    from .store import database, directory

    with database(directory(collection)) as db:
        tuples = db.execute(
            "SELECT passage_id,work_id,chapter_id,edition,lang,start_offset,text FROM passages"
        ).fetchall()
    rows = [
        dict(
            zip(_FIELDS, row[:-1], strict=True),
            blocked=row[4] not in LANGUAGES or not simplified(row[-1]),
        )
        for row in tuples
    ]
    graph = Graph(
        Path(
            os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data")
        ).expanduser()
        / "graph.sqlite"
    )
    try:
        with graph.batch() as writer:
            count = seed(writer, collection, rows)
        print(collection, count, "inferred neighbor pairs")
    finally:
        graph.close()


if __name__ == "__main__":
    main()
