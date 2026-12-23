"""Independent fixtures with synthetic strings only."""

from hashlib import sha256

import numpy as np
import pytest

from knowgraph import sentence_audit as a
from knowgraph import sentence_audit_evidence as proof
from knowgraph import sentence_audit_recovery as rec


def span(start, end, lang="en", **rest):
    return dict(
        work_id="demo",
        chapter_id="section",
        edition="1",
        lang=lang,
        source_sha256="0" * 64,
        start_offset=start,
        end_offset=end,
        kind="prose",
        eligible=True,
        **rest,
    )


def test_union_counts_every_revision_and_only_once():
    ref = span(3, 10)
    other = dict(ref, edition="2")
    assert a.overlap(ref, [span(2, 7), span(4, 9), span(11, 15), other, other]) == (
        6,
        7,
        12,
    )
    assert a.overlap(ref, [dict(ref, source_sha256="1" * 64)]) == (0, 7, 7)
    assert a.overlap(ref, [span(3, 8), span(8, 10)]) == (7, 7, 0)
    with pytest.raises(ValueError):
        a.overlap(ref, [span(4, 4)])


def test_must_improve_both():
    ref = {"a": span(0, 21418)}

    def better(hit, extra):
        return a.score(ref, {"a": [span(0, hit), span(21418, 21418 + extra)]})[
            "both_improve"
        ]

    assert better(9194, 1684)
    assert not better(9193, 100)
    assert not better(9194, 1800)
    assert a.score(ref, {})["precision"] is None


def test_exact_memberships_and_suppressed_clips():
    s = "abcdef ghijkl"
    docs = {"a": span(0, 6), "b": span(7, 13)}
    u = {"u": span(0, 13)}
    source = {a.identity(u["u"]): s}
    rows = [("a", "u", 0, 6), ("b", "u", 7, 13)]
    captured, gaps = a._verify_membership(u, docs, rows, source, source)
    assert captured == {"u": {"a", "b"}} and not gaps
    assert a.visible_members(u, rows, source) == captured
    assert not a.clip_visible(s, "abcde")
    assert a.clip_visible("学习科学", "学习")
    assert not a.clip_visible("学习科学", "学")
    with pytest.raises(ValueError, match="Membership"):
        a._verify_membership(u, docs, rows[:-1], source, source)
    with pytest.raises(ValueError, match="bridge"):
        a._verify_membership(
            u, docs, rows, {a.identity(u["u"]): "abcdef,ghijkl"}, source
        )
    with pytest.raises(ValueError, match="Crossed"):
        a._verify_membership(
            u, dict(docs, b=dict(docs["b"], chapter_id="other")), rows, source, source
        )
    with pytest.raises(ValueError, match="Ineligible"):
        a._verify_membership(
            u, docs, rows, {a.identity(u["u"]): "abcdef \u5b78ghijk"}, source
        )


def test_layout_and_old_rejections_never_project():
    u = {"u": span(0, 4), "v": span(4, 8, "vi")}
    m = {"u": {"a", "c"}, "v": {"b"}}
    pairs = [("u", "v"), ("v", "u")]
    seen = a.projection(u, m, pairs, set(), set(), {"u": {"a"}, "v": {"b"}})
    assert set(seen) == {("a", "vi"), ("b", "en")}
    with pytest.raises(ValueError, match="rejection"):
        a.projection(u, m, pairs, {("c", "b")}, set(), {"u": {"a"}})
    with pytest.raises(ValueError, match="layout"):
        a.projection(u, m, pairs, set(), {"b"})
    assert a.blocked_pairs([("a", "vi")], pairs, m, u) == [("u", "v")]


def test_order_cycle_and_sparse_cartesian_support():
    u = {
        "a": span(0, 1),
        "b": span(1, 2),
        "c": span(2, 3),
        "x": span(0, 1, "vi"),
        "y": span(1, 2, "vi"),
    }
    a.verify_order(u, {"g": [("a", "x"), ("c", "x"), ("c", "y")]}, {"b"})
    with pytest.raises(ValueError, match="gap"):
        a.verify_order(u, {"g": [("a", "x"), ("c", "x")]})
    with pytest.raises(ValueError, match="Disconnected"):
        a.verify_order(u, {"g": [("a", "x"), ("b", "y")]})
    with pytest.raises(ValueError, match="Crossed"):
        a.verify_order(u, {"g": [("a", "y")], "h": [("b", "x")]})


def test_deterministic_strata_exclude_targets_overlapping_pilot():
    docs = {
        "p": span(0, 1),
        "q": span(1, 2),
        "r": span(5, 8, "vi"),
        "s": span(6, 9, "vi"),
        "t": span(9, 11, "vi"),
    }
    before = {("q", "vi"): [docs["t"]]}
    now = {("p", "vi"): [docs["r"]], ("q", "vi"): [docs["s"]]}
    assert a.candidate_sample(docs, now, before, {"r"}) == {}
    got = a.candidate_sample(docs, now, before, set())
    assert got == {("en", "vi", "new"): "p", ("en", "vi", "revised"): "q"}
    assert (
        a.candidate_sample(docs, dict(reversed(list(now.items()))), before, set())
        == got
    )


def direct_edges():
    u = {"p": span(0, 6), "q": span(0, 6, "vi")}
    bid = a.stable_id("b", ["p", "q"])
    r = {
        "relation": "1:1",
        "cosine": 1.0,
        "margin": 1.0,
        "reverse_margin": 1.0,
        "neighbor_score": 0,
        "block_id": bid,
    }
    e = {
        (x, y): dict(r, unit_id=x, target_id=y, target_lang=u[y]["lang"])
        for x, y in (("p", "q"), ("q", "p"))
    }
    s = {
        (x, k): (
            ("missing", "language_absent")
            if k == "zh-Hans"
            else ("proposed", "direct_anchor")
        )
        for x, v in u.items()
        for k in a.old.LANGS - {v["lang"]}
    }
    return u, e, s


def test_check_evidence_and_reverse():
    u, e, s = direct_edges()
    v = {k: np.array([1.0, 0.0]) for k in u}
    blocks = a.edge_checks(e, u, s, v, set())
    proof.verify_pair(["p"], ["q"], blocks, e, set(u), set(), v, {})
    with pytest.raises(ValueError, match="endpoints"):
        a.edge_checks(e, u, s, v, {"p"})
    e["p", "q"]["margin"] = 0.1
    with pytest.raises(ValueError, match="rival"):
        proof.verify_pair(["p"], ["q"], blocks, e, set(u), set(), v, {})
    with pytest.raises(ValueError, match="reverse"):
        a.edge_checks(e, u, s, v, set())
    del e["q", "p"]
    with pytest.raises(ValueError, match="reciprocal"):
        a.edge_checks(e, u, s, v, set())


def test_weak_singleton_gate_even_though_seed():
    u, e, s = direct_edges()
    for r in e.values():
        r["cosine"] = 0.73
    with pytest.raises(ValueError, match="Weak direct"):
        a.edge_checks(e, u, s, None, set())


def test_quarantine_propagates_both_directions(tmp_path):
    u, e, s = direct_edges()
    anchor = e["p", "q"]["block_id"]
    kept, slots, blocked = a.release_view(
        e, s, [["q", "p"]], {"w": {"left_block": anchor, "right_block": "b"}}
    )
    assert not kept and blocked == {anchor, "w"}
    assert slots["p", "vi"] == slots["q", "en"] == ("withheld", "independent_review")
    folder = tmp_path.resolve()
    digest = a.quarantine(folder, "a" * 64, [("p", "q")], True)
    assert a.quarantine(folder, "a" * 64, [("p", "q")]) == digest
    with pytest.raises(ValueError, match="quarantine"):
        a.quarantine(folder, "b" * 64, [("p", "q")])


@pytest.mark.parametrize(
    "url",
    [
        "https://vn.minghui.org@example.org/path",
        "https://vn.minghui.org/x?q=test",
        "http://vn.minghui.org/path",
        "https://vn.minghui.org:443/a",
        "https://vn.minghui.org/a\\test",
    ],
)
def test_publisher_rejects_unapproved_origins(url):
    with pytest.raises(ValueError):
        rec.publisher(url)


def test_source_signatures_and_recovery_bounds():
    u = {"x": span(1, 8)}
    doc = " xin chào"
    d = dict(u["x"], text=doc)
    with pytest.raises(ValueError, match="tail"):
        a.expanded_sources({}, u, {}, {"demo": d})
    with pytest.raises(ValueError, match="sentence ID"):
        a.source_checks(u, {}, {a.identity(d): doc}, set())
    with pytest.raises(ValueError):
        rec.check_text("Phần thử nghiệm " * 12 + "<script>")
    with pytest.raises(ValueError):
        rec.check_text("Phần thử nghiệm " * 12 + "https://example.org/")
    with pytest.raises(ValueError):
        rec.check_text("Phần thử nghiệm " * 12 + "\u81fa")


def test_archive_symlink_or_public_file(tmp_path):
    p = tmp_path.resolve() / "x"
    p.write_bytes(b"sample")
    p.chmod(0o644)
    with pytest.raises(ValueError):
        a.file_digest(p)
    p.chmod(0o600)
    assert a.file_digest(p) == sha256(b"sample").hexdigest()
    other = p.parent / "other"
    other.symlink_to(p)
    with pytest.raises(ValueError):
        a.file_digest(other)


def test_supplemental_strata_exclude_main_draw():
    docs = {str(i): span(i * 2, i * 2 + 1) for i in range(10)}
    now = {
        (pid, "vi"): [
            dict(
                span(2, 8, "vi"),
                chapter_id="recovered-demo",
                work_id="other" if i % 2 else "demo",
            )
        ]
        for i, pid in enumerate(docs)
    }
    got = a.candidate_sample(docs, now, {}, set(), supplement=True)
    assert {t[2] for t in got} == {"new", "cross", "recovered"}
    assert len(set(got.values())) == 3


def test_rendered_pages_are_inert_and_checked():
    from pathlib import Path
    from knowgraph.parallel_reader import render
    from knowgraph.sentence_audit_reader import _page

    for name in ("book", "index"):
        template = (
            Path(a.__file__).parent / f"sentence_reader_{name}.html"
        ).read_text()
        payload = {"field": "</script><script>alert(1)</script>"}
        raw = render(template, payload).encode()
        assert _page(raw) == payload
        with pytest.raises(ValueError):
            _page(raw.replace(b"connect-src", b"lost-src"))
        with pytest.raises(ValueError):
            _page(raw.replace(b"\\u003c", b"<"))
        with pytest.raises(ValueError):
            _page(raw.replace(b"<script>", b"<script>alert(1)"))


def test_vector_replay_excludes_unused_shards(tmp_path):
    from knowgraph.store import DIM

    root = tmp_path.resolve()
    folder = root / "sentences/vectors"
    folder.mkdir(parents=True)
    one = span(0, 7)
    texts = {a.identity(one): "sampled"}
    key = a._evidence_key("sampled", 0, 7)
    path = folder / (sha256(key.encode()).hexdigest() + ".npz")
    vector = np.zeros((1, DIM), np.float32)
    vector[0, 0] = 1.0
    (folder / "stale.npz").write_bytes(b"not a readable embedding")
    np.savez(path, ids=[key], vectors=vector)
    path.chmod(0o400)
    assert a.evidence_vectors(root, {"u": one}, texts)["u"][0] == 1.0
    path.chmod(0o600)
    np.savez(path, ids=["stale"], vectors=vector)
    with pytest.raises(ValueError, match="manifest"):
        a.evidence_vectors(root, {"u": one}, texts)


def test_projected_denominator_keeps_recoveries_separate():
    docs = {
        "a": span(0, 12),
        "b": span(12, 17),
        "c": dict(span(0, 10, "vi"), chapter_id="recovered-book"),
    }
    prior = {("a", "vi"): [span(10, 30, "vi")], ("b", "vi"): [span(30, 35, "vi")]}
    new = {
        ("a", "vi"): [span(12, 30, "vi")],
        ("a", "zh-Hans"): [span(10, 20, "zh-Hans")],
        ("c", "en"): [span(4, 9)],
    }
    assert a.retained_access(prior, new, docs) == dict(
        earlier_slots=2,
        current_slots=2,
        retained=1,
        gained=1,
        lost=1,
        recovered_sources=1,
        new_to_recovery=0,
        revised_extents=1,
    )


def test_window_replay_requires_straddling_correct_anchors():
    left = list("abc")
    right = list("wxyz")
    units = {
        uid: span(i, i + 1, lang)
        for seq, lang in ((left, "en"), (right, "vi"))
        for i, uid in enumerate(seq)
    }
    vectors = {u: v for u, v in zip(left, np.eye(4))}
    vectors.update(w=vectors["a"], z=vectors["c"])
    for name, sign in [("x", 1), ("y", -1)]:
        vectors[name] = np.array([0, 0.68, 0, sign * np.sqrt(1 - 0.68**2)])
    blocks = {"l": [("a", "w")], "m": [("b", "x"), ("b", "y")], "r": [("c", "z")]}
    windows = {
        "m": dict(
            left_block="l",
            right_block="r",
            margin=1.0,
            reverse_margin=1.0,
            pooled_cosine=1.0,
        )
    }
    edges = {}
    for bid, pairs in blocks.items():
        for uv in pairs:
            sim = 0.68 if bid == "m" else 1.0
            edges[uv] = dict(
                margin=sim,
                reverse_margin=sim,
                cosine=sim,
                neighbor_score=1 if bid == "m" else 0,
                relation="1:N" if bid == "m" else "1:1",
            )
    proof.verify_pair(left, right, blocks, edges, set(units), set(), vectors, windows)
    proof.pooled(left, right, blocks, windows, set(), units, vectors)
    windows["m"]["margin"] = 0.4
    with pytest.raises(ValueError, match="pooled"):
        proof.pooled(left, right, blocks, windows, set(), units, vectors)
    windows["m"]["left_block"] = "r"
    with pytest.raises(ValueError, match="flanks"):
        proof.pooled(left, right, blocks, windows, set(), units, vectors)


def test_clipped_guard_also_rejects_small_unsafe_content():
    u = {"a": span(0, 9)}
    with pytest.raises(ValueError, match="Unsafe clip"):
        a.visible_members(u, [("p", "a", 1, 2)], {a.identity(u["a"]): "a\u5b78testing"})
