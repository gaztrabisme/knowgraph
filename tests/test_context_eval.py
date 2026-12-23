from collections import defaultdict
import pytest
from knowgraph import context_eval as e


def target():
    return dict(
        start=4, end=10, text="spring", language="vi", work="notes", source_sha256="a"
    )


def hit(a, b, doc="a"):
    return dict(
        start_offset=a,
        end_offset=b,
        text="the spring rain"[a:b],
        lang="vi",
        work_id="notes",
        source_sha256=doc,
    )


def test_union_does_not_count_two_clips_as_complete():
    obs = e.coverage(target(), [hit(0, 7), hit(6, 11), hit(0, 14, "b")])
    assert obs == dict(complete=False, excess=None, coverage=1, union=True)
    assert e.coverage(target(), [hit(0, 7)] * 2)["coverage"] == 0.5
    assert e.coverage(target(), [hit(0, 15), hit(4, 11)])["excess"] == 1
    assert not e.coverage(target(), [hit(4, 10, "b")])["complete"]
    assert e.coverage(target(), [])["coverage"] == 0


def test_reject_shift_and_ineligible():
    for change in (
        dict(recovered=True),
        dict(text="sprinG"),
        dict(lang="en"),
        dict(end_offset=11),
    ):
        with pytest.raises(ValueError):
            e.coverage(target(), [{**hit(4, 10), **change}])


def test_protected_interval_or_text():
    u = dict(
        unit_id="safe", start_offset=4, end_offset=10, text="Spring", source_sha256="a"
    )
    forbidden = defaultdict(list, a=[(0, 4), (10, 11)])
    assert e.eligible(u, (set(), forbidden, set()))
    assert not e.eligible(u, ({"safe"}, forbidden, set()))
    assert not e.eligible(u, (set(), forbidden, {"spring"}))
    forbidden["a"].append((9, 11))
    assert not e.eligible(u, (set(), forbidden, set()))


def test_no_promotion_on_boundary_win_or_language_loss():
    rows = []
    for lang in e.LANGS:
        for group in ("cross", "boundary", "structure", "prose"):
            r = dict(language=lang, group=group)
            for arm in e.ARMS:
                full = group != "boundary" or arm == "hybrid"
                r[arm] = dict(
                    complete=full,
                    excess=20 if full else None,
                    coverage=int(full),
                    union=full,
                    ms=1.0,
                )
            rows.append(r)
    assert not e.summarize(rows)["eligible"]
    for arm in e.ARMS[:-1]:
        rows[0][arm].update(complete=False, coverage=0, excess=None)
    assert e.summarize(rows)["eligible"]
    rows[4]["hybrid"]["complete"] = False
    assert not e.summarize(rows)["eligible"]


def test_private_lock(tmp_path):
    file = tmp_path / "f"
    first = e.write(file, dict(v=1))
    assert first == e.write(file, dict(v=1)) and file.stat().st_mode & 0o777 == 0o400
    with pytest.raises(ValueError):
        e.write(file, dict(v=2))
