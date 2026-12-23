"""Immutable evidence storage. Vector indexes are disposable derivatives."""

from functools import lru_cache
from contextlib import closing
import os
import json
from pathlib import Path
import re
import sqlite3

import duckdb

# Retrieval is always local, including library startup and optional telemetry.
os.environ.update(
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
)

LANGUAGES = ("en", "vi", "zh-Hans")
MODEL = "google/embeddinggemma-2"
REVISION = "914f7f89142e33e77833254d9c9b90c3cef7303b"
DIM = 768
COLUMNS = (
    "passage_id",
    "work_id",
    "lang",
    "chapter_id",
    "title",
    "edition",
    "source",
    "source_sha256",
    "start_offset",
    "end_offset",
    "text",
)
SCHEMA = """CREATE TABLE passages (
 passage_id VARCHAR PRIMARY KEY, work_id VARCHAR NOT NULL, lang VARCHAR NOT NULL,
 chapter_id VARCHAR NOT NULL, title VARCHAR, edition VARCHAR, source VARCHAR,
 source_sha256 VARCHAR, start_offset BIGINT, end_offset BIGINT, text VARCHAR NOT NULL
)"""


def index_root():
    home = Path(
        os.environ.get("KNOWGRAPH_HOME", "~/Documents/Study/knowgraph-data")
    ).expanduser()
    return Path(os.environ.get("KNOWGRAPH_INDEX_DIR", home / "index")).expanduser()


def directory(collection):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", collection):
        raise ValueError("Invalid collection")
    path = index_root() / collection
    if path.is_symlink():
        raise ValueError("Collection directory cannot be a symbolic link")
    if path.exists():
        for name in (
            "manifest.json",
            "corpus.duckdb",
            "lexical.sqlite",
            "batches",
            "qdrant",
            "qdrant-main",
        ):
            if (path / name).is_symlink():
                raise ValueError("Collection artifact cannot be a symbolic link")
        manifest = path / "manifest.json"
        if manifest.is_file():
            data = json.loads(manifest.read_bytes())
            if data.get("collection") != collection:
                raise ValueError("Collection identity mismatch")
    return path


def check_vector_model(path):
    data = json.loads((path / "manifest.json").read_bytes())
    if (data.get("model"), data.get("revision"), data.get("dim")) != (
        MODEL,
        REVISION,
        DIM,
    ):
        raise ValueError("Rebuild vectors with the current embedding model")


def database(path):
    return duckdb.connect(
        str(path / "corpus.duckdb"), read_only=True, config={"threads": 2}
    )


def keywords(text):
    # Keep accent distinctions. Include Han unigrams and bigrams for unspaced text.
    parts = re.findall(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", text.casefold())
    for part in parts:
        if "\u3400" <= part[0] <= "\u9fff":
            yield from part
            yield from (part[i : i + 2] for i in range(len(part) - 1))
        else:
            yield part


def build_store(path, rows):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    with duckdb.connect(str(path / "corpus.duckdb"), config={"threads": 2}) as db:
        db.execute(SCHEMA)
        db.execute("BEGIN")
        with closing(sqlite3.connect(path / "lexical.sqlite")) as lex, lex:
            lex.execute(
                "CREATE VIRTUAL TABLE terms USING fts5(pid UNINDEXED, work UNINDEXED, lang UNINDEXED, tokens, tokenize='unicode61 remove_diacritics 0')"
            )
            batch = []

            def flush():
                if batch:
                    # One vectorized insert per batch avoids per-row transactions.
                    db.execute(
                        "INSERT INTO passages SELECT "
                        + ",".join("unnest(?)" for _ in COLUMNS),
                        [list(vals) for vals in zip(*batch)],
                    )
                    lex.executemany(
                        "INSERT INTO terms VALUES (?,?,?,?)",
                        (
                            (r[0], r[1], r[2], " ".join(keywords(r[4] + " " + r[-1])))
                            for r in batch
                        ),
                    )
                    batch.clear()

            for row in rows:
                if row[2] not in LANGUAGES or not row[-1].strip():
                    raise ValueError("Disallowed language or empty passage")
                batch.append(row)
                if len(batch) == 512:
                    flush()
            flush()
        db.execute("COMMIT")
        count = db.execute("SELECT count(*) FROM passages").fetchone()[0]
        if not count:
            raise ValueError("Empty collection")
        return count


@lru_cache(maxsize=2)
def encoder(vision=False):
    import torch
    from sentence_transformers import SentenceTransformer

    device = os.environ.get(
        "KNOWGRAPH_DEVICE", "mps" if torch.backends.mps.is_available() else "cpu"
    )
    config = {"audio_config": None}
    if not vision:
        config["vision_config"] = None
    return SentenceTransformer(
        MODEL,
        revision=REVISION,
        device=device,
        local_files_only=True,
        trust_remote_code=False,
        model_kwargs={
            "dtype": torch.bfloat16 if device == "mps" else torch.float32,
            "attn_implementation": "sdpa",
        },
        config_kwargs=config,
    ).eval()


def embed(items, *, query=False, vision=False):
    import numpy as np

    if vision:
        inputs = [{"image": image} for image in items]
        options = {}
    else:
        inputs = [" ".join(t.split()) for t in items]
        # The multimodal tokenizer must never interpret raw text as media.
        markers = ("<|image|>", "<|video|>", "<|audio|>")
        if any(m in t for m in markers for t in inputs):
            raise ValueError("Unexpected media token in text")
        options = {"prompt_name": "SearchQuery" if query else "Document"}
    vectors = encoder(vision).encode(
        inputs,
        batch_size=16,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
        **options,
    )
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.shape != (len(items), DIM) or not np.isfinite(vectors).all():
        raise ValueError("Invalid embedding")
    # BF16 normalization can drift by several parts per thousand. Qdrant
    # normalizes for cosine scoring, but image cache dot products also need
    # a unit vector. Validate first and finish normalization in float32.
    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    if (np.abs(lengths - 1) > 0.1).any():
        raise ValueError("Invalid embedding")
    return vectors / lengths
