"""Offline stdlib tests for the KnowGraph MCP adapter."""

import inspect
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowgraph.mcp_server import register  # noqa: E402


class FakeServer:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorate(function):
            self.tools[function.__name__] = function
            return function

        return decorate


class FakeRetrieval:
    def __init__(self):
        self.calls = []
        self.leak_search = None
        self.search_results = {
            "study_partner": [
                {
                    "collection": "study_partner",
                    "passage_id": "sp-1",
                    "text": "Study partner exact text",
                    "work": "work-a",
                    "chapter": "chapter-a",
                },
                {
                    "collection": "study_partner",
                    "passage_id": "sp-2",
                    "text": "Second study partner passage",
                    "work": "work-a",
                    "chapter": "chapter-a",
                },
            ],
            "demo": [
                {
                    "collection": "demo",
                    "passage_id": "demo-1",
                    "text": "Demo exact text",
                    "work": "work-b",
                    "chapter": "chapter-b",
                }
            ],
        }
        self.chunks = {
            ("study_partner", "sp-1"): self.search_results["study_partner"][0],
            ("study_partner", "sp-2"): self.search_results["study_partner"][1],
            ("demo", "demo-1"): self.search_results["demo"][0],
        }
        for item in self.chunks.values():
            item["lang"] = "en"
        self.chapters = {
            ("study_partner", "work-a", "chapter-a"): list(
                self.search_results["study_partner"]
            ),
            ("demo", "work-b", "chapter-b"): list(self.search_results["demo"]),
        }

    def search(self, query, collection, top_k, language, work):
        self.calls.append(
            {
                "method": "search",
                "query": query,
                "collection": collection,
                "top_k": top_k,
                "language": language,
                "work": work,
            }
        )
        if self.leak_search is not None:
            return self.leak_search
        return list(self.search_results.get(collection, []))[:top_k]

    def read_chunk(self, passage_id, collection):
        self.calls.append(
            {
                "method": "read_chunk",
                "passage_id": passage_id,
                "collection": collection,
            }
        )
        return self.chunks.get((collection, passage_id))

    def get_chapter(self, work_id, chapter_id, collection):
        self.calls.append(
            {
                "method": "get_chapter",
                "work_id": work_id,
                "chapter_id": chapter_id,
                "collection": collection,
            }
        )
        return self.chapters.get((collection, work_id, chapter_id), [])


class FakeGraph:
    def __init__(self):
        self.calls = []
        self.edges = {
            ("study_partner", "concept-a"): [{"edge_id": "e1"}],
            ("demo", "concept-a"): [{"edge_id": "demo-e1"}],
        }
        self.evidence = {
            ("study_partner", "e1"): ["sp-1", "sp-2"],
            ("demo", "demo-e1"): ["demo-1"],
        }
        self.gaps = {
            "study_partner": [{"concept": "gap-a"}],
            "demo": [{"concept": "demo-gap"}],
        }

    def subgraph_around(self, collection, concept):
        self.calls.append(
            {
                "method": "subgraph_around",
                "collection": collection,
                "concept": concept,
            }
        )
        return self.edges.get((collection, concept), [])

    def evidence_for(self, collection, edge_id):
        self.calls.append(
            {
                "method": "evidence_for",
                "collection": collection,
                "edge_id": edge_id,
            }
        )
        return self.evidence.get((collection, edge_id), [])

    def find_gaps(self, collection, concept, visited):
        self.calls.append(
            {
                "method": "find_gaps",
                "collection": collection,
                "concept": concept,
                "visited": visited,
            }
        )
        return self.gaps.get(collection, [])


class FakeMemory:
    def __init__(self):
        self.calls = []
        self.history_by_concept = {
            "concept-a": [
                {"passage_ids": ["sp-1", "sp-2"]},
                {"passage_ids": ["sp-3"], "concept": "rain"},
                {"other": "ignored"},
            ],
            "concept-b": [],
        }

    def history(self, concept=""):
        self.calls.append(concept)
        if not concept:
            return [
                entry for rows in self.history_by_concept.values() for entry in rows
            ]
        return self.history_by_concept.get(concept, [])


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        self.retrieval = FakeRetrieval()
        self.graph = FakeGraph()
        self.memory = FakeMemory()
        register(
            self.server,
            self.retrieval,
            self.graph,
            memory=self.memory,
        )
        self.tools = self.server.tools

    def test_registers_exact_six_typed_tools_with_defaults(self):
        self.assertEqual(
            set(self.tools),
            {
                "search",
                "read_chunk",
                "get_chapter",
                "subgraph_around",
                "evidence_for",
                "find_gaps",
            },
        )
        search_sig = inspect.signature(self.tools["search"])
        self.assertEqual(search_sig.parameters["top_k"].default, 5)
        self.assertEqual(search_sig.parameters["language"].default, None)
        self.assertEqual(search_sig.parameters["work"].default, None)
        self.assertEqual(search_sig.parameters["collection"].default, "study_partner")
        self.assertIs(search_sig.parameters["top_k"].annotation, int)
        self.assertIs(search_sig.parameters["query"].annotation, str)
        for name in self.tools:
            signature = inspect.signature(self.tools[name])
            self.assertEqual(
                signature.parameters["collection"].default, "study_partner"
            )

    def test_unknown_collection_rejected_before_any_io(self):
        calls = [
            ("search", lambda: self.tools["search"]("q", collection="other")),
            (
                "read_chunk",
                lambda: self.tools["read_chunk"]("sp-1", collection="other"),
            ),
            (
                "get_chapter",
                lambda: self.tools["get_chapter"](
                    "work-a", "chapter-a", collection="other"
                ),
            ),
            (
                "subgraph_around",
                lambda: self.tools["subgraph_around"]("concept-a", collection="other"),
            ),
            (
                "evidence_for",
                lambda: self.tools["evidence_for"]("e1", collection="other"),
            ),
            (
                "find_gaps",
                lambda: self.tools["find_gaps"]("concept-a", collection="other"),
            ),
        ]
        for name, call in calls:
            with self.subTest(tool=name):
                with self.assertRaises(ValueError):
                    call()
        self.assertEqual(self.retrieval.calls, [])
        self.assertEqual(self.graph.calls, [])
        self.assertEqual(self.memory.calls, [])

    def test_disallowed_script_is_hidden_across_read_paths(self):
        row = self.retrieval.chunks["study_partner", "sp-1"]
        row.update(lang="zh-Hans", text="氣")
        tools = self.tools
        self.assertIsNone(tools["read_chunk"]("sp-1"))
        self.assertEqual(len(tools["search"]("Study partner")["results"]), 1)
        self.assertEqual(len(tools["get_chapter"]("work-a", "chapter-a")), 1)
        with self.assertRaisesRegex(ValueError, "missing"):
            tools["evidence_for"]("e1")
        with self.assertRaisesRegex(ValueError, "script"):
            tools["search"]("氣")

    def test_optional_unsupported_title_never_mutates_source(self):
        row = self.retrieval.chunks["study_partner", "sp-1"]
        row.update(title="氣")
        self.assertNotIn("title", self.tools["read_chunk"]("sp-1"))
        self.assertEqual(row["title"], "氣")

    def test_search_forwards_arguments_and_checks_answerable(self):
        result = self.tools["search"](
            "Study partner",
            top_k=2,
            language="en",
            work="work-a",
            collection="study_partner",
        )
        self.assertEqual(
            self.retrieval.calls,
            [
                {
                    "method": "search",
                    "query": "Study partner",
                    "collection": "study_partner",
                    "top_k": 2,
                    "language": "en",
                    "work": "work-a",
                }
            ],
        )
        self.assertEqual(
            result["results"], self.retrieval.search_results["study_partner"]
        )
        self.assertIs(result["check_answerable"], True)

    def test_search_answerable_false_when_empty_or_text_missing(self):
        result = self.tools["search"]("none", collection="demo", top_k=1)
        self.assertEqual(result["results"][0]["collection"], "demo")
        self.assertIs(result["check_answerable"], False)

        self.retrieval.search_results["demo"] = [
            {
                "collection": "demo",
                "passage_id": "demo-empty",
                "text": "   ",
            }
        ]
        result = self.tools["search"]("empty", collection="demo")
        self.assertIs(result["check_answerable"], False)

        self.retrieval.search_results["demo"] = []
        result = self.tools["search"]("none", collection="demo")
        self.assertEqual(result["results"], [])
        self.assertIs(result["check_answerable"], False)

    def test_search_top_k_bounds_rejected_before_io(self):
        for top_k in (0, -1, 21, 100, True, "5"):
            with self.subTest(top_k=top_k):
                with self.assertRaises(ValueError):
                    self.tools["search"]("q", top_k=top_k)
        self.assertEqual(self.retrieval.calls, [])

        self.tools["search"]("q", top_k=1)
        self.tools["search"]("q", top_k=20)
        self.assertEqual([call["top_k"] for call in self.retrieval.calls], [1, 20])

    def test_cross_collection_search_row_rejected(self):
        self.retrieval.leak_search = [
            {
                "collection": "demo",
                "passage_id": "demo-1",
                "text": "leaked",
            }
        ]
        with self.assertRaises(ValueError):
            self.tools["search"]("q", collection="study_partner")

    def test_read_chunk_forwards_dict_and_missing_verbatim(self):
        expected = self.retrieval.chunks[("study_partner", "sp-1")]
        row = self.tools["read_chunk"]("sp-1")
        self.assertIs(row, expected)
        self.assertIsNone(self.tools["read_chunk"]("missing"))
        self.assertEqual(self.retrieval.calls[-1]["collection"], "study_partner")

        demo_row = self.tools["read_chunk"]("demo-1", collection="demo")
        self.assertIs(demo_row, self.retrieval.chunks[("demo", "demo-1")])

    def test_read_and_evidence_reject_substituted_passage(self):
        self.retrieval.chunks[("study_partner", "sp-1")] = self.retrieval.chunks[
            ("study_partner", "sp-2")
        ]
        with self.assertRaises(ValueError):
            self.tools["read_chunk"]("sp-1")
        with self.assertRaises(ValueError):
            self.tools["evidence_for"]("e1")

    def test_answerability_requires_passage_id(self):
        self.retrieval.search_results["demo"] = [
            {
                "collection": "demo",
                "id": "other",
                "passage_id": "",
                "text": "unverifiable",
            }
        ]
        self.assertFalse(
            self.tools["search"]("term", collection="demo")["check_answerable"]
        )

    def test_read_chunk_rejects_cross_collection_row(self):
        self.retrieval.chunks[("study_partner", "leak")] = {
            "collection": "demo",
            "passage_id": "demo-1",
            "text": "leaked",
        }
        with self.assertRaises(ValueError):
            self.tools["read_chunk"]("leak", collection="study_partner")

    def test_get_chapter_forwards_list_and_isolates_collection(self):
        expected = self.retrieval.chapters[("demo", "work-b", "chapter-b")]
        result = self.tools["get_chapter"]("work-b", "chapter-b", collection="demo")
        self.assertEqual(result, expected)
        self.assertEqual(
            self.retrieval.calls[-1],
            {
                "method": "get_chapter",
                "work_id": "work-b",
                "chapter_id": "chapter-b",
                "collection": "demo",
            },
        )
        self.assertEqual(self.tools["get_chapter"]("w", "c", "demo"), [])

    def test_get_chapter_rejects_cross_collection_row(self):
        self.retrieval.chapters[("study_partner", "w", "c")] = [
            {
                "collection": "demo",
                "passage_id": "demo-1",
                "text": "leaked",
            }
        ]
        with self.assertRaises(ValueError):
            self.tools["get_chapter"]("w", "c", collection="study_partner")

    def test_subgraph_history_only_for_study_partner_with_injected_memory(self):
        result = self.tools["subgraph_around"]("concept-a")
        self.assertEqual(
            result,
            {
                "edges": [{"edge_id": "e1"}],
                "history": self.memory.history_by_concept["concept-a"],
            },
        )
        self.assertEqual(
            self.graph.calls[-1],
            {
                "method": "subgraph_around",
                "collection": "study_partner",
                "concept": "concept-a",
            },
        )
        self.assertEqual(self.memory.calls, ["concept-a"])

        demo_result = self.tools["subgraph_around"]("concept-a", collection="demo")
        self.assertEqual(demo_result["edges"], [{"edge_id": "demo-e1"}])
        self.assertEqual(demo_result["history"], [])
        self.assertEqual(self.memory.calls, ["concept-a"])

    def test_subgraph_history_empty_without_memory(self):
        server = FakeServer()
        register(server, self.retrieval, self.graph)
        result = server.tools["subgraph_around"]("concept-a")
        self.assertEqual(result["history"], [])

    def test_missing_evidence_blocks_partial_result(self):
        self.graph.evidence["study_partner", "e1"].insert(1, "absent")
        with self.assertRaisesRegex(ValueError, "missing"):
            self.tools["evidence_for"]("e1")

    def test_evidence_for_returns_exact_rows(self):
        result = self.tools["evidence_for"]("e1")
        self.assertEqual(len(result), 2)
        self.assertIs(result[0], self.retrieval.chunks[("study_partner", "sp-1")])
        self.assertIs(result[1], self.retrieval.chunks[("study_partner", "sp-2")])
        self.assertEqual(
            [call["passage_id"] for call in self.retrieval.calls], ["sp-1", "sp-2"]
        )
        self.assertEqual(
            self.graph.calls[-1],
            {
                "method": "evidence_for",
                "collection": "study_partner",
                "edge_id": "e1",
            },
        )

        self.assertEqual(self.tools["evidence_for"]("missing-edge"), [])

    def test_evidence_for_rejects_cross_collection_row(self):
        self.retrieval.chunks[("study_partner", "demo-1")] = self.retrieval.chunks[
            ("demo", "demo-1")
        ]
        self.graph.evidence[("study_partner", "leak-edge")] = ["demo-1"]
        with self.assertRaises(ValueError):
            self.tools["evidence_for"]("leak-edge")

    def test_find_gaps_flattens_study_history_only_when_injected(self):
        self.tools["find_gaps"]("concept-a")
        self.assertEqual(
            self.graph.calls[-1],
            {
                "method": "find_gaps",
                "collection": "study_partner",
                "concept": "concept-a",
                "visited": ["sp-1", "sp-2", "sp-3", "rain"],
            },
        )
        self.assertEqual(self.memory.calls, [""])

        self.tools["find_gaps"]("concept-a", collection="demo")
        self.assertEqual(
            self.graph.calls[-1]["visited"],
            [],
        )
        self.assertEqual(
            self.graph.calls[-1]["collection"],
            "demo",
        )
        self.assertEqual(self.memory.calls, [""])

    def test_find_gaps_without_memory_uses_empty_visited(self):
        server = FakeServer()
        register(server, self.retrieval, self.graph)
        server.tools["find_gaps"]("concept-a")
        self.assertEqual(self.graph.calls[-1]["visited"], [])


class MainTests(unittest.TestCase):
    def test_main_loads_env_graph_and_runs_stdio_without_memory(self):
        class FakeFastMCP:
            instances = []

            def __init__(self, name):
                self.name = name
                self.tools = {}
                self.run_calls = []
                FakeFastMCP.instances.append(self)

            def tool(self):
                def decorate(function):
                    self.tools[function.__name__] = function
                    return function

                return decorate

            def run(self, transport="stdio"):
                self.run_calls.append(transport)

        graph_paths = []

        class FakeGraph:
            def __init__(self, path):
                graph_paths.append(path)

            def subgraph_around(self, collection, concept):
                return []

            def evidence_for(self, collection, edge_id):
                return []

            def find_gaps(self, collection, concept, visited):
                return []

        fake_retrieval = types.ModuleType("knowgraph.retrieval")
        fake_graph = types.ModuleType("knowgraph.graph")
        fake_graph.Graph = FakeGraph
        fake_mcp = types.ModuleType("mcp")
        fake_mcp.__path__ = []
        fake_mcp_server = types.ModuleType("mcp.server")
        fake_mcp_server.__path__ = []
        fake_fastmcp_module = types.ModuleType("mcp.server.mcpserver")
        fake_fastmcp_module.MCPServer = FakeFastMCP

        from knowgraph import mcp_server

        modules = {
            "mcp": fake_mcp,
            "mcp.server": fake_mcp_server,
            "mcp.server.mcpserver": fake_fastmcp_module,
            "knowgraph.retrieval": fake_retrieval,
            "knowgraph.graph": fake_graph,
        }
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch("knowgraph.goose.local_only"),
        ):
            with mock.patch.dict(
                os.environ, {"KNOWGRAPH_HOME": tmpdir, "KNOWGRAPH_PRIVATE_HISTORY": "0"}
            ):
                with mock.patch.dict(sys.modules, modules):
                    mcp_server.main()
        self.assertEqual(graph_paths, [Path(tmpdir) / "graph.sqlite"])
        self.assertEqual(len(FakeFastMCP.instances), 1)
        server = FakeFastMCP.instances[0]
        self.assertEqual(server.name, "knowgraph")
        self.assertEqual(server.run_calls, ["stdio"])
        self.assertEqual(len(server.tools), 6)
        self.assertEqual(server.tools["subgraph_around"]("term")["history"], [])


if __name__ == "__main__":
    unittest.main()
