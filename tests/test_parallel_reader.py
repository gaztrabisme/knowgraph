"""Synthetic publication, filtering, evidence and provenance checks."""

from copy import deepcopy
from hashlib import sha256
import json
from urllib.parse import unquote

import pytest

from knowgraph import parallel_reader as reader
from knowgraph import pilot_review as ui


def sample():
    texts = (
        "Một vườn hoa.",
        "A garden. </script><script>alert(1)</script>",
        "花园。",
        "DO-NOT-PUBLISH",
    )
    records = []
    for i, (lang, value) in enumerate(
        zip((*reader.LANGS, "zh-Hans"), texts, strict=True)
    ):
        source = dict(
            work_id="garden",
            passage_id=f"id #{i}",
            lang=lang,
            chapter_id="start",
            edition="2025",
            source_sha256="e" * 64,
            start_offset=10,
            end_offset=10 + len(value),
            text=value,
            eligible=i < 3,
        )
        records.append(
            dict(
                source=source,
                group_id="group",
                slots={
                    code: dict(
                        status="uncertain",
                        reason="weak_evidence",
                        targets=[],
                        evidence=[],
                        certified=False,
                    )
                    for code in reader.LANGS
                    if code != lang
                },
            )
        )
    vi, en, zh, _ = records
    for r, other in ((vi, en), (en, vi)):
        target = deepcopy(other["source"])
        r["slots"][target["lang"]].update(
            status="partial",
            reason="anchored_window",
            targets=[target],
            evidence=[dict(target_id=target["passage_id"], relation="1:1")],
        )
        r["slots"]["zh-Hans"].update(status="withheld", reason="semantic_conflict")
    zh["slots"]["vi"].update(status="uncertain", reason="layout_duplicate")
    return records


def example():
    records = sample()
    rows = {
        r["source"]["passage_id"]: (str(i), r["source"].copy())
        for i, r in enumerate(records[:3])
    }
    deck = dict(
        schema=ui.SCHEMA,
        deck="1" * 64,
        vietnamese_sha256="2" * 64,
        sources_sha256="3" * 64,
        cards=[
            dict(
                passages=[
                    dict(id=str(i), basis="native" if not i else "machine")
                    for i in range(3)
                ]
            )
        ],
    )
    titles = {"garden": {"vi": "Vườn hoa", "en": "A garden", "zh-Hans": "花园"}}
    return records, titles, deck, rows


def test_reader_private_and_replay(tmp_path, monkeypatch):
    args = example()
    records, titles, deck, rows = args
    result = reader.build(tmp_path, *args)
    assert result == dict(
        total=4,
        visible=3,
        works=1,
        withheld_sources=1,
        partial=2,
        uncertain=2,
        withheld=2,
        pilot_links=3,
    )
    out = tmp_path / "alignment"
    manifest = json.loads((out / "reader.json").read_text())
    path = next((out / "books" / manifest["revision"]).glob("*.html"))
    assert sha256(path.read_bytes()).hexdigest() == manifest["files"][path.name]
    assert reader.build(tmp_path, *args) == result
    for p in tmp_path.rglob("*"):
        assert not p.stat().st_mode & 0o077
        if p.suffix == ".html":
            content = p.read_text()
            assert "DO-NOT-PUBLISH" not in content and "id #3" not in content
            assert "connect-src 'none'" in content and "sha256-" in content
            assert "<script>alert" not in content and "<!--" not in content
    page = json.loads(path.read_text().split('id="data">')[1].split("</script>")[0])
    assert page["rows"][1]["text"] == records[1]["source"]["text"]
    assert page["rows"][0]["slots"]["en"]["links"] == [[1, "1:1"]]
    assert not page["rows"][0]["slots"]["zh-Hans"]["links"]
    monkeypatch.setattr(reader, "_original_deck", lambda _: (deck, rows))
    linked = reader.linked_view(tmp_path, deck)
    assert "links" not in deck
    for pid, (token, _) in rows.items():
        href, anchor = linked["links"][token].split("#")
        assert unquote(anchor) == pid
        assert (tmp_path / "pilot" / href.split("?")[0]).resolve() == path
    path.write_text("changed")
    with pytest.raises(ValueError):
        reader.linked_view(tmp_path, deck)
    with pytest.raises(ValueError):
        reader.build(tmp_path, *args)


@pytest.mark.parametrize(
    "fault",
    [
        "target",
        "cross",
        "certified",
        "relation",
        "withheld",
        "uncertain",
        "script",
        "offset",
        "pilot",
        "duplicate",
    ],
)
def test_reader_rejects_unsafe_evidence(tmp_path, fault):
    records, titles, deck, rows = example()
    slot = records[0]["slots"]["en"]
    if fault == "target":
        slot["targets"][0]["text"] = "Near miss"
    elif fault == "cross":
        slot["targets"][0]["work_id"] = "other"
    elif fault == "certified":
        slot["certified"] = True
    elif fault == "relation":
        slot["evidence"][0]["relation"] = "not direct"
    elif fault == "withheld":
        records[1]["source"]["eligible"] = False
    elif fault == "uncertain":
        slot.update(status="uncertain", reason="sequence_conflict")
    elif fault == "script":
        records[2]["source"].update(text="龍門。")
    elif fault == "offset":
        records[2]["source"]["end_offset"] += 1
    elif fault == "pilot":
        rows["id #1"][1]["edition"] = "other"
    elif fault == "duplicate":
        records.append(records[2].copy())
    with pytest.raises(ValueError):
        reader.build(tmp_path, records, titles, deck, rows)
    assert not (tmp_path / "alignment/index.html").exists()


def test_private_path(tmp_path):
    (tmp_path / "alignment").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        reader.build(tmp_path, *example())


def test_cli_never_uses_research_snapshot(tmp_path, monkeypatch):
    import sys
    from knowgraph import parallel_corpus

    _, titles, deck, rows = example()
    calls = []

    def denied(*, home, release):
        calls.append((home, release))
        raise ValueError("Missing digest")

    monkeypatch.setattr(sys, "argv", ["reader"])
    monkeypatch.setattr(sys, "addaudithook", lambda _: None)
    monkeypatch.setattr(reader.os, "umask", lambda _: None)
    monkeypatch.setattr(reader, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(reader, "_original_deck", lambda _: (deck, rows))
    monkeypatch.setattr(reader, "_titles", lambda: titles)
    monkeypatch.setattr(parallel_corpus, "iter_records", denied)
    with pytest.raises(SystemExit, match="Cannot verify"):
        reader.main()
    assert calls == [(tmp_path, True)] and not list(tmp_path.iterdir())


def test_grade_provenance():
    _, _, deck, _ = example()
    lookup = {str(i): ("case", str(i)) for i in range(3)}
    packet = {k: v for k, v in deck.items() if k != "cards"}
    deck["reader_sha256"] = "a" * 64
    packet.update(
        view="vi-linked",
        reader_sha256=deck["reader_sha256"],
        parallel_ids=["1"],
        evidence={"0": "original", "1": "machine", "2": "machine"},
        ratings=[dict(id=i, grade=2, flag=False) for i in lookup],
    )
    result = ui.compare(packet, deck, lookup, ({}, {}))
    assert result["parallel_rows"] == 1
    assert set(result["comparisons_by_evidence"]) == {
        "original",
        "machine_parallel",
        "machine",
    }
    for bad in [
        dict(parallel_ids=x) for x in (["0"], ["1", "1"], ["unknown"], True)
    ] + [{"reader_sha256": "stale"}, {"view": "vi-sources"}]:
        with pytest.raises(ValueError):
            ui.compare({**packet, **bad}, deck, lookup, ({}, {}))


def test_linked_comparison_cli(tmp_path, monkeypatch, capsys):
    from knowgraph import pilot_judge

    records, titles, deck, rows = example()
    reader.build(tmp_path, records, titles, deck, rows)
    folder = tmp_path / "pilot"
    ui._write(folder / "version.txt", "b" * 64)
    monkeypatch.setattr(reader, "_original_deck", lambda _: (deck, rows))
    monkeypatch.setattr(ui, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(ui, "load_version", lambda _: {"verified_registry": True})
    monkeypatch.setattr(
        pilot_judge, "load_result", lambda h, v, a: dict(model=pilot_judge.MODELS[a])
    )
    lookup = {token: ("case", pid) for pid, (token, _) in rows.items()}
    votes = [{key: dict(grade=2) for key in lookup.values()}] * 2
    monkeypatch.setattr(ui, "prepare", lambda d, r: ({}, {}, lookup, votes, []))
    monkeypatch.setattr(ui, "source_view", lambda h, page, d, keys: deck)
    path = folder / "test.json"
    monkeypatch.setattr(ui.sys, "argv", ["pilot_review", "--ratings", str(path)])
    monkeypatch.setattr(ui.sys, "addaudithook", lambda f: None)
    monkeypatch.setattr(ui.os, "umask", lambda m: None)
    packet = {k: v for k, v in deck.items() if k != "cards"}
    packet.update(
        view="vi-linked",
        reader_sha256=reader.linked_view(tmp_path, deck)["reader_sha256"],
        parallel_ids=["1"],
        evidence={"0": "original", "1": "machine", "2": "machine"},
        ratings=[dict(id=i, grade=2, flag=i == "2") for i in lookup],
    )
    ui._write(path, json.dumps(packet))
    ui.main()
    result = json.loads(capsys.readouterr().out)
    assert (
        result["rated"] == 2
        and result["withheld"] == 1
        and result["parallel_rows"] == 1
    )
    assert result["comparisons_by_evidence"]["machine_parallel"]["nemo"]["paired"] == 1
    assert len(list(folder.glob("comparison-*.json"))) == 1
    packet["reader_sha256"] = "f" * 64
    ui._write(path, json.dumps(packet))
    with pytest.raises(SystemExit):
        ui.main()
    assert len(list(folder.glob("comparison-*.json"))) == 1
