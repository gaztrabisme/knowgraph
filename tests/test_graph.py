import tempfile
import unittest
from pathlib import Path

from knowgraph.graph import Graph


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.graph = Graph(Path(self.tempdir.name) / "graph.sqlite")
        self.addCleanup(self.tempdir.cleanup)
        self.addCleanup(self.graph.close)

    def test_graph_reopens_safely_across_worker_threads(self):
        from concurrent.futures import ThreadPoolExecutor

        graph = Graph(Path(self.tempdir.name) / "new" / "private" / "graph.sqlite")
        with ThreadPoolExecutor(4) as pool:
            ids = list(
                pool.map(
                    lambda i: graph.add_edge("c", "a", "b", "related", str(i)), range(8)
                )
            )
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(graph.evidence_for("c", ids[0]), list("01234567"))

    def test_same_names_are_isolated_by_collection(self):
        alpha_edge = self.graph.add_edge(
            "alpha", "shared", "target", "related", "passage"
        )
        beta_edge = self.graph.add_edge(
            "beta", "shared", "target", "related", "passage"
        )

        self.assertNotEqual(alpha_edge, beta_edge)
        self.assertEqual(self.graph.evidence_for("alpha", alpha_edge), ["passage"])
        self.assertEqual(self.graph.evidence_for("beta", beta_edge), ["passage"])

        self.assertTrue(self.graph.certify("alpha", alpha_edge, approved=True))
        alpha_status = self.graph.subgraph_around("alpha", "shared")[0]["status"]
        beta_status = self.graph.subgraph_around("beta", "shared")[0]["status"]
        self.assertEqual(alpha_status, "CERTIFIED")
        self.assertEqual(beta_status, "AI_INFERRED")

    def test_duplicate_insert_is_idempotent(self):
        edge_id = self.graph.add_edge("c", "a", "b", "related", "p1")

        self.assertEqual(self.graph.add_edge("c", "a", "b", "related", "p1"), edge_id)
        self.assertEqual(len(self.graph.subgraph_around("c", "a")), 1)
        self.assertEqual(self.graph.evidence_for("c", edge_id), ["p1"])

    def test_multiple_evidence_passages_are_preserved_and_sorted(self):
        edge_id = self.graph.add_edge("c", "a", "b", "related", "p2")

        self.assertEqual(self.graph.add_edge("c", "a", "b", "related", "p1"), edge_id)
        self.assertEqual(self.graph.add_edge("c", "a", "b", "related", "p2"), edge_id)
        self.assertEqual(self.graph.evidence_for("c", edge_id), ["p1", "p2"])

    def test_certification_requires_literal_true(self):
        edge_id = self.graph.add_edge("c", "a", "b", "related", "p1")

        for approved in (False, 1, "true", None):
            with self.subTest(approved=approved):
                self.assertFalse(self.graph.certify("c", edge_id, approved=approved))
                status = self.graph.subgraph_around("c", "a")[0]["status"]
                self.assertEqual(status, "AI_INFERRED")

        self.assertTrue(self.graph.certify("c", edge_id, approved=True))
        self.assertEqual(self.graph.subgraph_around("c", "a")[0]["status"], "CERTIFIED")
        self.assertEqual(self.graph.evidence_for("c", edge_id), ["p1"])
        self.assertFalse(self.graph.certify("c", edge_id, approved=False))
        self.assertEqual(self.graph.subgraph_around("c", "a")[0]["status"], "CERTIFIED")

    def test_certification_is_collection_scoped(self):
        edge_id = self.graph.add_edge("c", "a", "b", "related", "p1")

        self.assertFalse(self.graph.certify("other", edge_id, approved=True))
        self.assertEqual(
            self.graph.subgraph_around("c", "a")[0]["status"], "AI_INFERRED"
        )

    def test_new_evidence_resets_approval_but_replay_does_not(self):
        key = self.graph.add_edge("c", "a", "b", "related", "p1")
        self.assertTrue(self.graph.certify("c", key, approved=True))
        self.graph.add_edge("c", "a", "b", "related", "p1")
        self.assertEqual(self.graph.subgraph_around("c", "a")[0]["status"], "CERTIFIED")
        self.graph.add_edge("c", "a", "b", "related", "p2")
        self.assertEqual(
            self.graph.subgraph_around("c", "a")[0]["status"], "AI_INFERRED"
        )

    def test_find_gaps_filters_visited_and_starting_concept(self):
        self.graph.add_edge("c", "root", "z", "related", "p1")
        self.graph.add_edge("c", "b", "root", "narrower", "p2")
        self.graph.add_edge("c", "root", "a", "broader", "p3")
        self.graph.add_edge("c", "root", "root", "context_variant", "p4")
        self.graph.add_edge("c", "x", "y", "related", "p5")
        # A second relation to z must not produce a duplicate neighbor.
        self.graph.add_edge("c", "root", "z", "context_variant", "p6")

        self.assertEqual(self.graph.find_gaps("c", "root", ["a"]), ["b", "z"])
        self.assertEqual(self.graph.find_gaps("c", "root", ["a", "b", "z"]), [])

    def test_validation_rejects_empty_ids_and_unknown_relations(self):
        with self.assertRaises(ValueError):
            self.graph.add_edge("", "a", "b", "related", "p1")
        with self.assertRaises(ValueError):
            self.graph.add_edge("c", "", "b", "related", "p1")
        with self.assertRaises(ValueError):
            self.graph.add_edge("c", "a", "b", "unknown", "p1")
        with self.assertRaises(ValueError):
            self.graph.evidence_for("c", "")


if __name__ == "__main__":
    unittest.main()
