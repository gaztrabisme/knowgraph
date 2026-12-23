"""Build a private, isolated study index from the reviewed local registry."""

from hashlib import sha256
import json
import re
from pathlib import Path
from .store import LANGUAGES, directory, build_store, check_vector_model

# Explicitly review a new registry before broadening the index to new works.
REGISTRY_SHA256 = "2a180b42b5c061e1726ebb70908f235c7fe5ae9be745b7110e644a1da84ece33"


def study_rows(data):
    data = data.resolve()

    def read(relative):
        path = data / relative
        if path.resolve() != path:
            raise ValueError("Unexpected source symlink")
        return path.read_bytes()

    contents = read("philosophy/works.json")
    if sha256(contents).hexdigest() != REGISTRY_SHA256:
        raise ValueError("Study registry changed. Review inclusion before rebuilding.")
    registry = json.loads(contents)
    for work in registry["works"]:
        wid = work["work_id"]
        if not re.fullmatch(r"[a-z0-9_-]+", wid) or wid.startswith(
            ("tao-te-ching", "original-library")
        ):
            raise ValueError("Unexpected work in study registry")
        for lang, meta in work["languages"].items():
            if (
                lang not in LANGUAGES
                or meta["status"] != "included"
                or meta.get("derived")
            ):
                continue
            key = f"{wid}.{lang}"
            source = Path("markdown/philosophy") / (key + ".md")
            raw = read(source)
            text = raw.decode()
            revision = sha256(raw).hexdigest()
            doc = json.loads(read(Path("chunks/philosophy") / (key + ".json")))
            if doc["work_id"] != wid or doc["lang"] != lang or doc.get("derived"):
                raise ValueError(f"Unexpected document identity {key}")
            offsets = [i for i, c in enumerate(text) if not c.isspace()]
            compact = re.sub(r"\s+", "", text)
            cursor = 0
            for child in doc["children"]:
                m = child["metadata"]
                if m["work_id"] != wid or m["lang"] != lang or m.get("derived"):
                    raise ValueError("Inconsistent source metadata")
                needle = re.sub(r"\s+", "", child["text"])
                start = compact.find(needle, cursor)
                if start < 0 or not needle:
                    raise ValueError(f"Unmatched passage {child['child_id']}")
                cursor = start + len(needle)
                left, right = offsets[start], offsets[cursor - 1] + 1
                yield (
                    child["child_id"],
                    wid,
                    lang,
                    m["section_key"],
                    m["section_title"],
                    str(doc["edition"]),
                    str(source),
                    revision,
                    left,
                    right,
                    text[left:right],
                )


def build(collection, rows):
    import tempfile
    from .store import MODEL, REVISION, DIM

    path = directory(collection)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(
            "Set KNOWGRAPH_INDEX_DIR to an empty target before rebuilding"
        )
    stage = Path(tempfile.mkdtemp(dir=path.parent, prefix=".stage-"))
    count = build_store(stage, rows)
    manifest = {
        "collection": collection,
        "count": count,
        "model": MODEL,
        "revision": REVISION,
        "dim": DIM,
        "languages": LANGUAGES,
    }
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=2))
    stage.rename(path)
    return count


def encode_batches(collection, size=512):
    """Publish complete vector batches by atomic rename. Resume at batch boundaries."""
    import numpy as np
    from .store import database, embed

    path = directory(collection)
    check_vector_model(path)
    batches = path / "batches"
    batches.mkdir(exist_ok=True)
    with database(path) as db:
        records = db.execute("""SELECT passage_id, text FROM passages
            ORDER BY CASE WHEN work_id='zhuan-falun' THEN 0 ELSE 1 END,
            work_id,lang,start_offset,passage_id""").fetchall()
    for start in range(0, len(records), size):
        rows = records[start : start + size]
        out = batches / f"{start:07d}.npz"
        if out.exists():
            with np.load(out, allow_pickle=False) as saved:
                if saved["ids"].tolist() != [r[0] for r in rows]:
                    raise ValueError("Staged vector batch mismatch")
            continue
        order = sorted(range(len(rows)), key=lambda j: len(rows[j][1]))
        matrix = embed([rows[i][1] for i in order])[np.argsort(order)]
        tmp = out.with_suffix(".partial")
        with tmp.open("wb") as f:
            np.savez(f, ids=[r[0] for r in rows], vectors=matrix)
        tmp.replace(out)
        print(f"{collection} embedded {start + len(rows)}/{len(records)}", flush=True)


def vector_client(path, *, work=None, destination=None):
    """Construct an isolated Qdrant index. Full coverage is required for publication."""
    import numpy as np
    from qdrant_client import QdrantClient, models
    from .store import database, DIM

    check_vector_model(path)
    with database(path) as db:
        rows = db.execute(
            "SELECT passage_id, work_id, lang FROM passages WHERE ? IS NULL OR work_id=?",
            [work, work],
        ).fetchall()
    lookup = {pid: (wid, lang) for pid, wid, lang in rows}
    if not lookup:
        raise ValueError("No documents for vector index")
    client = (
        QdrantClient(path=str(destination)) if destination else QdrantClient(":memory:")
    )
    client.create_collection(
        "passages",
        vectors_config=models.VectorParams(size=DIM, distance=models.Distance.COSINE),
    )
    seen = set()
    for batch in sorted((path / "batches").glob("*.npz")):
        with np.load(batch, allow_pickle=False) as data:
            ids = data["ids"].tolist()
            vectors = data["vectors"]
        if (
            vectors.shape != (len(ids), DIM)
            or not np.isfinite(vectors).all()
            or (np.abs(np.linalg.norm(vectors, axis=1) - 1) > 0.1).any()
        ):
            client.close()
            raise ValueError("Invalid vector batch")
        payloads, values = [], []
        for pid, v in zip(ids, vectors, strict=True):
            if pid not in lookup:
                continue
            if pid in seen:
                raise ValueError("Duplicate vector ID")
            seen.add(pid)
            wid, lang = lookup[pid]
            payloads.append(dict(passage_id=pid, work_id=wid, lang=lang))
            values.append(v.tolist())
        if payloads:
            end = len(seen)
            client.upsert(
                "passages",
                points=models.Batch(
                    ids=list(range(end - len(values), end)),
                    vectors=values,
                    payloads=payloads,
                ),
            )
        if len(seen) == len(lookup):
            break
    if len(seen) != len(lookup):
        client.close()
        raise ValueError(f"Incomplete vectors {len(seen)} of {len(lookup)}")
    return client


def publish_vectors(collection, *, main_only=False):
    import tempfile

    path = directory(collection)
    destination = Path(tempfile.mkdtemp(dir=path, prefix=".qdrant-"))
    work = "zhuan-falun" if main_only else None
    client = vector_client(path, work=work, destination=destination)
    count = client.count("passages", exact=True).count
    client.close()
    (destination / "ready.json").write_text(json.dumps({"count": count, "work": work}))
    destination.rename(path / ("qdrant-main" if main_only else "qdrant"))
    return count


def demo_rows():
    docs = [
        "A sundial shows local solar time through the shadow of a gnomon.",
        "A barometer measures atmospheric pressure.",
    ]
    for i, text in enumerate(docs, 1):
        yield (
            f"demo-{i}",
            "instruments",
            "en",
            "tools",
            "Instruments",
            "1",
            "demo",
            sha256(text.encode()).hexdigest(),
            0,
            len(text),
            text,
        )


def audit_sources(data):
    """Replay exact source matches, then count script exclusions without printing text."""
    from collections import Counter
    from .partner import simplified
    from .store import database

    path = directory("study_partner")
    with database(path) as db:
        stored = {
            row[0]: row for row in db.execute("SELECT * FROM passages").fetchall()
        }
    by_lang, excluded = Counter(), {}
    files, works = set(), set()
    for row in study_rows(data):
        if stored.pop(row[0], None) != row:
            raise ValueError("Missing or changed passage")
        by_lang[row[2]] += 1
        files.add(row[6])
        works.add(row[1])
        if not simplified(row[-1]):
            excluded[row[0]] = row[2]
    if stored:
        raise ValueError("Unexpected passage")
    return {
        "files": len(files),
        "works": len(works),
        "passages": dict(by_lang),
        "script_review": dict(Counter(excluded.values())),
    }, frozenset(excluded)


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("../knowledge-base/data"))
    parser.add_argument(
        "--collection", choices=("study_partner", "demo"), default="study_partner"
    )
    parser.add_argument("--lexical-only", action="store_true")
    parser.add_argument(
        "--profile",
        choices=("legacy", "contextual"),
        default="legacy",
        help="Opt in to the separate study context experiment with frozen boundary records.",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="Verify study source text and count script warnings",
    )
    args = parser.parse_args()
    name = args.collection
    if args.profile == "contextual":
        if name != "study_partner" or args.lexical_only:
            parser.error(
                "The contextual comparison requires all study retrieval inputs"
            )
        import os
        import sys
        from . import contextual, contextual_index, parallel_corpus

        os.umask(0o077)
        sys.addaudithook(parallel_corpus._offline)
        result = contextual.audit() if args.audit else contextual_index.build()
        print(json.dumps(result, sort_keys=True))
        return
    if args.audit:
        if name != "study_partner" or args.lexical_only:
            parser.error("--audit only applies to the existing study_partner index")
        summary, _ = audit_sources(args.data)
        print(json.dumps(summary, sort_keys=True))
        return
    if not directory(name).exists():
        rows = demo_rows() if name == "demo" else study_rows(args.data)
        print("passages", build(name, rows))
    if (
        not args.lexical_only
        and not (directory(name) / "qdrant" / "ready.json").exists()
    ):
        encode_batches(name)
        print("vectors", publish_vectors(name))


if __name__ == "__main__":
    main()
