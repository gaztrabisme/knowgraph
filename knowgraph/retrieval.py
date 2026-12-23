"""Collection-scoped retrieval. Similarity never establishes translation equivalence."""

from contextlib import closing
import atexit
from functools import lru_cache
import os
import sqlite3
from threading import RLock

from .store import (
    COLUMNS,
    LANGUAGES,
    database,
    directory,
    embed,
    keywords,
    check_vector_model,
)

_lock = RLock()


def _fetch(collection, predicate, params):
    path = directory(collection)
    if not (path / "corpus.duckdb").is_file():
        return []
    with database(path) as db:
        records = db.execute(
            "SELECT * FROM passages WHERE " + predicate, params
        ).fetchall()
    return [dict(zip(COLUMNS, row), collection=collection) for row in records]


def read_chunk(passage_id, *, collection="study_partner"):
    rows = _fetch(collection, "passage_id=?", [passage_id])
    return rows[0] if rows else None


def get_chapter(work_id, chapter_id, *, collection="study_partner"):
    return _fetch(
        collection,
        "work_id=? AND chapter_id=? ORDER BY lang,start_offset",
        [work_id, chapter_id],
    )


def lexical(path, query, language, work, limit):
    tokens = list(dict.fromkeys(keywords(query)))[:64]
    if not tokens:
        return []
    predicate = "terms MATCH ?"
    params = [" OR ".join(f'"{t}"' for t in tokens)]
    for key, val in (("lang", language), ("work", work)):
        if val is not None:
            predicate += f" AND {key}=?"
            params.append(val)
    uri = (path / "lexical.sqlite").absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return [
            r[0]
            for r in db.execute(
                "SELECT pid FROM terms WHERE "
                + predicate
                + " ORDER BY rank, pid LIMIT ?",
                [*params, limit],
            )
        ]


@lru_cache(maxsize=4)
def _vectors(path):
    from qdrant_client import QdrantClient

    client = QdrantClient(path=str(path), force_disable_check_same_thread=True)
    atexit.register(client.close)
    return client


def _dense(client, vector, language, work, limit):
    from qdrant_client import models

    cond = [
        models.FieldCondition(key=key, match=models.MatchValue(value=v))
        for key, v in (("lang", language), ("work_id", work))
        if v is not None
    ]
    hits = client.query_points(
        "passages",
        query=vector.tolist(),
        limit=limit,
        query_filter=models.Filter(must=cond) if cond else None,
        with_payload=True,
    ).points
    return [p.payload["passage_id"] for p in hits]


def _merge(collection, lists, mode, k):
    scores = {}
    for ids in lists:
        for rank, pid in enumerate(ids, 1):
            scores[pid] = scores.get(pid, 0) + 1 / (60 + rank)
    chosen = sorted(scores, key=lambda pid: (-scores[pid], pid))[:k]
    if not chosen:
        return []
    found = {
        r["passage_id"]: r
        for r in _fetch(collection, "passage_id IN (SELECT unnest(?))", [chosen])
    }
    return [dict(found[pid], score=scores[pid], retrieval_mode=mode) for pid in chosen]


@lru_cache(maxsize=2)
def _ranker(name):
    from sentence_transformers import CrossEncoder

    repo, commit = {
        "bge": ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"),
        "ettin": (
            "cross-encoder/ettin-reranker-150m-v1",
            "025501c4e0f9bbeb4c5b198318e0089ff061cc14",
        ),
    }[name]
    return CrossEncoder(
        repo,
        revision=commit,
        local_files_only=True,
        trust_remote_code=False,
        device=os.environ.get("KNOWGRAPH_RANK_DEVICE", "cpu"),
        max_length=512,
    )


def _rerank(pool, query, variant, query_language):
    if not pool or variant == "off":
        return [dict(row, reranker="off") for row in pool]
    english = (variant == "ascii" and query.isascii()) or (
        variant == "language"
        and query_language == "en"
        and all(r["lang"] == "en" for r in pool)
    )
    name = "ettin" if english else "bge"
    docs = [r["title"] + "\n" + " ".join(r["text"].split()) for r in pool]
    with _lock:
        result = _ranker(name).rank(query, docs, batch_size=8, show_progress_bar=False)
    ids = [int(r["corpus_id"]) for r in result]
    if sorted(ids) != list(range(len(pool))):
        raise ValueError("Reranker returned an invalid permutation")
    return [
        dict(pool[i], reranker=name, rerank_score=float(item["score"]))
        for item, i in zip(result, ids, strict=True)
    ]


def search(
    query,
    *,
    collection="study_partner",
    top_k=5,
    language=None,
    work=None,
    reranker=None,
    query_language=None,
):
    """Retrieve by text, or by a PIL image through EmbeddingGemma's vision encoder."""
    if not 1 <= top_k <= 100:
        raise ValueError("top_k must be 1–100")
    variant = (
        os.environ.get("KNOWGRAPH_RERANKER", "off") if reranker is None else reranker
    )
    if variant not in ("off", "bge", "ascii", "language"):
        raise ValueError("Choose reranker off, bge, ascii or language")
    if language == "zh":
        language = "zh-Hans"
    if language is not None and language not in LANGUAGES:
        return []
    path = directory(collection)
    if not (path / "manifest.json").is_file():
        return []
    image = not isinstance(query, str)
    if image:
        from PIL import Image

        if not isinstance(query, Image.Image):
            raise TypeError("Expected text or a PIL image")
    elif not query.strip():
        return []
    depth = max(top_k, min(40, max(30, top_k * 8)))
    lists = [] if image else [lexical(path, query, language, work, depth)]
    mode = "lexical_only"
    vector_path = path / "qdrant"
    if not (vector_path / "ready.json").is_file() and work in (None, "zhuan-falun"):
        vector_path = path / "qdrant-main"
    if (vector_path / "ready.json").is_file():
        check_vector_model(path)
        try:
            with _lock:
                client = _vectors(vector_path)
                q = embed([query], query=True, vision=image)[0]
                lists.append(_dense(client, q, language, work, depth))
            mode = "image" if image else "hybrid"
            if vector_path.name == "qdrant-main":
                mode += "_main_vectors_only"
        except (RuntimeError, OSError):
            if image:
                raise
            mode = "lexical_only_vector_unavailable"
    elif image:
        raise RuntimeError("Image retrieval needs the completed vector index")
    if image:
        variant = "off"
    pool = _merge(collection, lists, mode, top_k if variant == "off" else depth)
    return _rerank(pool, query, variant, query_language)[:top_k]
