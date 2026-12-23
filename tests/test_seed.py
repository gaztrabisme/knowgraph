import unittest

from knowgraph.seed import seed


class FakeGraph:
    """Small idempotent graph double; edge IDs are strings."""

    def __init__(self):
        self.calls = []
        self.edges = {}

    def add_edge(self, collection, left_id, right_id, kind, evidence):
        call = (collection, left_id, right_id, kind, evidence)
        self.calls.append(call)
        if call not in self.edges:
            self.edges[call] = f"edge-{len(self.edges)}"
        return self.edges[call]


def row(
    passage_id,
    start_offset=0,
    work_id="work",
    chapter_id="chapter",
    edition="edition",
    lang="en",
):
    return {
        "passage_id": passage_id,
        "work_id": work_id,
        "chapter_id": chapter_id,
        "edition": edition,
        "lang": lang,
        "start_offset": start_offset,
    }


class SeedTests(unittest.TestCase):
    def test_count_order_and_evidence(self):
        graph = FakeGraph()
        rows = [row("p3", 2), row("p1", 1), row("p2", 1)]

        self.assertEqual(seed(graph, "demo", iter(rows)), 2)
        self.assertEqual(
            graph.calls,
            [
                ("demo", "p1", "p2", "related", "p1"),
                ("demo", "p1", "p2", "related", "p2"),
                ("demo", "p2", "p3", "related", "p2"),
                ("demo", "p2", "p3", "related", "p3"),
            ],
        )

    def test_no_cross_scope_edges(self):
        graph = FakeGraph()
        rows = [
            row("a"),
            row("b", 1),
            row("c", lang="fr"),
            row("d", edition="other"),
            row("e", chapter_id="other"),
            row("f", work_id="other"),
        ]

        self.assertEqual(seed(graph, "study_partner", rows), 1)
        self.assertEqual(
            graph.calls,
            [
                ("study_partner", "a", "b", "related", "a"),
                ("study_partner", "a", "b", "related", "b"),
            ],
        )

    def test_repeated_seed_is_idempotent(self):
        graph = FakeGraph()
        rows = [row("a"), row("b", 1), row("c", 2)]

        self.assertEqual(seed(graph, "demo", rows), 2)
        edges = dict(graph.edges)
        self.assertEqual(seed(graph, "demo", rows), 2)
        self.assertEqual(graph.edges, edges)
        self.assertEqual(len(graph.edges), 4)
        self.assertTrue(
            all(isinstance(edge_id, str) for edge_id in graph.edges.values())
        )

    def test_invalid_rows_and_duplicates_do_not_write(self):
        invalid_inputs = [
            [row("a"), row("b", 1), row("", 2)],
            [row("a"), row("b", 1), row("a", 2)],
            [row("a"), row("b", 1), row("c", "2")],
            [row("a"), row("b", 1), row("c", True)],
        ]
        for rows in invalid_inputs:
            with self.subTest(rows=rows):
                graph = FakeGraph()
                with self.assertRaises(ValueError):
                    seed(graph, "demo", rows)
                self.assertEqual(graph.calls, [])


if __name__ == "__main__":
    unittest.main()


def test_exclusions_do_not_create_bridges():
    graph = FakeGraph()
    rows = [row("first", 1), dict(row("blocked", 2), blocked=True), row("last", 3)]
    assert seed(graph, "study_partner", rows) == 0
    assert not graph.calls
