import contextlib
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from knowgraph.acquisition import AcquisitionError, import_archive, main, review


def sha(data):
    return hashlib.sha256(data).hexdigest()


def line_splitter(text):
    offset = 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        body = line[:-1] if line.endswith("\n") else line
        if body:
            yield {
                "start": offset,
                "end": offset + len(body),
                "text": text[offset : offset + len(body)],
                "kind": "paragraph",
                "title": f"Chapter {number}",
            }
        offset += len(line)


def make_zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return buffer.getvalue()


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.archive = self.tmp / "archive"
        self.archive.mkdir()
        self.out = self.tmp / "out"
        self.rows = []

    def add_row(
        self,
        url,
        lang,
        data,
        fmt="txt",
        status="ok",
        work_id="w1",
        title="Book",
        edition="1",
        kind="book",
        path_sha=None,
        derived=None,
    ):
        actual = sha(data)
        claimed = path_sha or actual
        rel = f"blobs/{claimed}.{fmt}"
        blob = self.archive / rel
        blob.parent.mkdir(exist_ok=True)
        blob.write_bytes(data)
        row = {
            "url": url,
            "lang": lang,
            "kind": kind,
            "work_id": work_id,
            "title": title,
            "edition": edition,
            "format": fmt,
            "status": status,
            "path": rel,
            "sha256": claimed,
        }
        if derived is not None:
            row["derived_markdown"] = derived
        self.rows.append(row)
        return row, actual

    def run_archive(self, splitter=None, extra_lines=()):
        lines = [json.dumps(row, ensure_ascii=False) for row in self.rows] + list(
            extra_lines
        )
        (self.archive / "manifest.jsonl").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        result = import_archive(self.archive, self.out, splitter=splitter)
        audit = [
            json.loads(line)
            for line in (self.out / "audit.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        passages = [
            json.loads(line)
            for line in (self.out / "passages.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        images = [
            json.loads(line)
            for line in (self.out / "images.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        return result, audit, passages, images

    def test_audit_language_offsets_checksum_duplicates_images_and_docs(self):
        source = b"Alpha one.\nBeta two.\n"
        first, raw_hash = self.add_row(
            "https://example.test/one",
            "en",
            source,
            derived={"path": "derived/one.md", "sha256": "a" * 64},
        )
        self.add_row("https://example.test/fr", "fr", b"Bonjour\n")
        self.add_row(
            "https://example.test/blocked", "en", b"Blocked\n", status="blocked"
        )
        self.add_row(
            "https://example.test/bad", "en", b"Not matching\n", path_sha="0" * 64
        )
        self.add_row("https://example.test/empty", "en", b"")
        self.rows.append(dict(first))
        image_data = b"\x89PNG\r\nsynthetic image bytes"
        image_row, image_hash = self.add_row(
            "https://example.test/image.jpg",
            "vi",
            image_data,
            fmt="jpg",
            work_id="w-image",
        )

        result, audit, passages, images = self.run_archive(
            line_splitter, ['{"broken":']
        )

        rows = [entry for entry in audit if entry["type"] == "row"]
        summary = audit[-1]
        self.assertEqual(len(rows), 8)
        self.assertEqual(
            result["reasons"],
            {
                "non-ok": 1,
                "index": 1,
                "unsupported": 1,
                "corrupt": 1,
                "empty": 1,
                "duplicates": 1,
            },
        )
        self.assertEqual(summary["reasons"], result["reasons"])
        self.assertEqual(summary["outcomes"], {"accepted": 1, "image": 1, "skipped": 6})
        self.assertEqual(summary["passages"], 2)
        self.assertEqual(summary["images"], 1)
        self.assertEqual(summary["needs_review"], 1)
        self.assertEqual(len(passages), 2)
        self.assertEqual(len(images), 1)
        source_text = source.decode("utf-8")
        self.assertEqual(
            [passage["text"] for passage in passages], ["Alpha one.", "Beta two."]
        )
        for passage in passages:
            self.assertRegex(passage["passage_id"], r"^[a-z0-9:-]+$")
            self.assertEqual(
                passage["text"],
                source_text[passage["start_offset"] : passage["end_offset"]],
            )
            self.assertEqual(passage["lang"], "en")
            self.assertEqual(passage["edition"], "1")
            self.assertEqual(passage["url"], first["url"])
            self.assertEqual(passage["raw_sha256"], raw_hash)
            self.assertEqual(passage["source"], first["path"])
            self.assertIsNone(passage["member"])
            self.assertIsNone(passage["page"])
            self.assertEqual(passage["source_sha256"], sha(source))
            doc = self.out / "documents" / f"{passage['source_sha256']}.txt"
            self.assertEqual(doc.read_bytes(), source)
        self.assertEqual(len({passage["passage_id"] for passage in passages}), 2)
        self.assertEqual(images[0]["source"], image_row["path"])
        self.assertEqual(images[0]["raw_sha256"], image_hash)
        self.assertEqual(images[0]["url"], image_row["url"])
        self.assertEqual(images[0]["format"], "jpg")
        self.assertFalse(images[0]["scanned"])
        self.assertIsNone(images[0]["page"])
        self.assertTrue(all("derived_markdown" not in passage for passage in passages))
        accepted = next(entry for entry in rows if entry["outcome"] == "accepted")
        self.assertTrue(accepted["needs_review"])
        self.assertTrue(accepted["review_required"])
        self.assertEqual(
            accepted["derived_markdown"],
            {"path": "derived/one.md", "sha256": "a" * 64, "review_required": True},
        )
        self.assertTrue(
            all(
                p.suffix == ".jsonl" or p.suffix == ".txt"
                for p in self.out.rglob("*")
                if p.is_file()
            )
        )
        self.assertFalse(
            any(p.suffix in (".png", ".jpg", ".gif") for p in self.out.rglob("*"))
        )

    def test_output_rejects_existing_and_is_private(self):
        self.add_row(
            "https://example.test/image.png", "en", b"\x89PNG bytes", fmt="png"
        )
        (self.archive / "manifest.jsonl").write_text(
            json.dumps(self.rows[0]) + "\n", encoding="utf-8"
        )
        self.assertEqual(
            main(["--archive", str(self.archive), "--output", str(self.out)]), 0
        )
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o700)
        with self.assertRaises(AcquisitionError):
            import_archive(self.archive, self.out)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                main(["--archive", str(self.archive), "--output", str(self.out)]), 2
            )

    def test_zip_path_traversal_is_corrupt_and_writes_nothing(self):
        bad_zip = make_zip([("../escape.txt", b"bad"), ("inside.txt", b"Good\n")])
        self.add_row("https://example.test/zip", "en", bad_zip, fmt="zip")
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(result["reasons"]["corrupt"], 1)
        self.assertEqual(result["reasons"]["unsupported"], 0)
        self.assertEqual(passages, [])
        self.assertEqual(images, [])
        self.assertFalse((self.tmp / "escape.txt").exists())
        self.assertFalse((self.archive.parent / "escape.txt").exists())
        self.assertEqual(
            sorted(p.name for p in self.out.iterdir() if p.is_file()),
            ["audit.jsonl", "images.jsonl", "passages.jsonl"],
        )
        self.assertEqual(audit[0]["reason"], "corrupt")

    def test_zip_safe_members_metadata_and_docs(self):
        one, two = b"One line.\n", b"Two line.\n"
        archive_data = make_zip([("a.txt", one), ("sub/b.md", two)])
        row, raw_hash = self.add_row(
            "https://example.test/zip", "vi", archive_data, fmt="zip", edition="2"
        )
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(
            result["reasons"],
            {
                key: 0
                for key in (
                    "non-ok",
                    "index",
                    "unsupported",
                    "corrupt",
                    "empty",
                    "duplicates",
                )
            },
        )
        self.assertEqual(images, [])
        self.assertEqual(len(passages), 2)
        self.assertEqual([p["member"] for p in passages], ["a.txt", "sub/b.md"])
        self.assertEqual([p["member_index"] for p in passages], [0, 1])
        self.assertTrue(all(p["page"] is None for p in passages))
        self.assertTrue(
            all(re.match(r"^[a-z0-9:-]+$", p["passage_id"]) for p in passages)
        )
        self.assertEqual(len({p["passage_id"] for p in passages}), 2)
        for passage, original in zip(passages, (one, two)):
            self.assertEqual(passage["source"], row["path"])
            self.assertEqual(passage["raw_sha256"], raw_hash)
            self.assertEqual(passage["source_sha256"], sha(original))
            self.assertEqual(
                passage["text"],
                original.decode()[passage["start_offset"] : passage["end_offset"]],
            )
            self.assertEqual(
                (self.out / "documents" / f"{sha(original)}.txt").read_bytes(), original
            )

    def test_checksum_and_source_symlink_are_rejected(self):
        data = b"real content\n"
        claimed = "0" * 64
        self.add_row("https://example.test/bad", "en", data, path_sha=claimed)
        outside = self.tmp / "outside.txt"
        outside.write_bytes(b"outside\n")
        link_hash = sha(b"outside\n")
        blob = self.archive / "blobs" / f"{link_hash}.txt"
        blob.parent.mkdir(exist_ok=True)
        os.symlink(outside, blob)
        self.rows.append(
            {
                "url": "https://example.test/link",
                "lang": "en",
                "kind": "book",
                "work_id": "w-link",
                "title": "Link",
                "edition": "1",
                "format": "txt",
                "status": "ok",
                "path": f"blobs/{link_hash}.txt",
                "sha256": link_hash,
            }
        )
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(result["reasons"]["corrupt"], 2)
        self.assertEqual(passages, [])
        self.assertEqual(images, [])
        self.assertEqual(
            [entry["reason"] for entry in audit[:-1]], ["corrupt", "corrupt"]
        )

    def test_scanned_pdf_page_becomes_image_without_ocr(self):
        calls = []

        class Page:
            def __init__(self, text):
                self.text = text

            def get_text(self, mode="text", sort=False):
                calls.append(mode)
                return self.text

        class Document:
            page_count = 2

            def load_page(self, index):
                return [Page(""), Page("PDF text\n")][index]

            def close(self):
                pass

        fake_fitz = types.ModuleType("fitz")
        fake_fitz.open = lambda **kwargs: Document()
        data = b"%PDF synthetic bytes"
        row, raw_hash = self.add_row(
            "https://example.test/doc.pdf",
            "zh-Hans",
            data,
            fmt="pdf",
            title="PDF Book",
            edition="3",
        )
        with mock.patch.dict(sys.modules, {"pymupdf": fake_fitz}):
            result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(calls[0], "layout")
        self.assertEqual(result["reasons"]["corrupt"], 0)
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]["scanned"])
        self.assertEqual(images[0]["page"], 1)
        self.assertEqual(images[0]["source"], row["path"])
        self.assertEqual(images[0]["raw_sha256"], raw_hash)
        self.assertEqual(len(passages), 1)
        self.assertEqual(passages[0]["page"], 2)
        self.assertEqual(passages[0]["text"], "PDF text")
        self.assertEqual(passages[0]["source_sha256"], sha(b"PDF text\n"))
        page_text = b"PDF text\n"
        doc_path = self.out / "documents" / f"{sha(page_text)}.txt"
        self.assertEqual(doc_path.read_bytes(), page_text)

    def test_invalid_splitter_slices_are_rejected(self):
        def bad_splitter(text):
            yield {"start": 0, "end": 3, "text": "WRONG", "kind": "p", "title": "Bad"}

        self.add_row("https://example.test/bad-split", "en", b"abc\n")
        result, audit, passages, images = self.run_archive(bad_splitter)
        self.assertEqual(result["reasons"]["corrupt"], 1)
        self.assertEqual(passages, [])
        self.assertEqual(images, [])
        self.assertEqual(audit[0]["reason"], "corrupt")

    def test_stable_source_identity_language_and_edition(self):
        data = b"Same source"
        for lang, ed in (("en", "2025"), ("vi", "2025"), ("vi", "2026"), ("vi", "")):
            self.add_row(
                "https://example.test/same", lang, data, work_id="", edition=ed
            )
        self.rows.append(dict(self.rows[0]))
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(len({p["passage_id"] for p in passages}), 4)
        self.assertTrue(
            all(p["work_id"] and p["edition"] and not p["verified"] for p in passages)
        )
        self.assertEqual(result["reasons"]["duplicates"], 1)

    def test_nested_zip_budgets_and_forks(self):
        nested = make_zip([("safe.txt", b"Only text"), ("old.doc", b"old")])
        self.add_row(
            "https://example.test/nested",
            "vi",
            make_zip([("__MACOSX/._fake.pdf", b"ignored"), ("inside.zip", nested)]),
            fmt="zip",
        )
        self.add_row(
            "https://example.test/escape",
            "vi",
            make_zip([("inside.zip", make_zip([("../evil.txt", b"stop")]))]),
            fmt="zip",
        )
        self.add_row(
            "https://example.test/too-deep",
            "vi",
            make_zip([("inside.zip", make_zip([("another.zip", nested)]))]),
            fmt="zip",
        )
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(len(passages), 1)
        self.assertEqual(passages[0]["member"], "inside.zip!/safe.txt")
        self.assertIn("inside.zip!/old.doc", audit[0]["unsupported_members"])
        self.assertEqual(result["reasons"]["corrupt"], 1)
        self.assertEqual(result["reasons"]["unsupported"], 1)

    def test_no_output_under_archive(self):
        (self.archive / "manifest.jsonl").write_text("")
        with self.assertRaises(AcquisitionError):
            import_archive(self.archive, self.archive / "unsafe")
        self.assertFalse((self.archive / "unsafe").exists())

    def test_quarantine_mixed_script_without_losing_neighbors(self):
        original = "Before\n\u9ad4\nAfter".encode()
        self.add_row("https://example.test/mixed", "zh-Hans", original)
        self.add_row("https://example.test/held", "zh-Hans", "\u9ad4".encode())
        result, audit, passages, images = self.run_archive(line_splitter)
        self.assertEqual(result["script_withheld"], 2)
        self.assertEqual([p["text"] for p in passages], ["Before", "After"])
        self.assertEqual(audit[1]["detail"], "all spans held by script check")
        self.assertEqual(len(list((self.out / "documents").glob("*.txt"))), 1)
        for p in passages:
            doc = (self.out / "documents" / (p["source_sha256"] + ".txt")).read_text()
            self.assertEqual(doc, "Before\n \nAfter")
            self.assertEqual(doc[p["start_offset"] : p["end_offset"]], p["text"])
            self.assertEqual(p["extraction_sha256"], sha(original))

    def test_html_headings_verse_and_blocked_metadata(self):
        self.add_row(
            "https://example.test/book",
            "en",
            b"<html><head><title>Hide</title></head><body><nav>Other</nav><h1>Chapter One</h1><p>   One line<br>  Another</p></body></html>",
            fmt="html",
        )
        self.rows.append(
            dict(url="https://example.test/unavailable", lang="vi", status="blocked")
        )
        result, audit, passages, images = self.run_archive()
        self.assertEqual([p["kind"] for p in passages], ["heading", "poem"])
        self.assertEqual(passages[1]["text"], "   One line\n  Another")
        self.assertEqual(audit[1]["reason"], "non-ok")

    def test_splitter_cannot_hide_text(self):
        self.add_row("https://example.test/bad", "en", b"ABC")

        def truncated(text):
            yield dict(start=0, end=1, text="A", kind="prose", title="")

        result, audit, passages, images = self.run_archive(truncated)
        self.assertFalse(passages)
        self.assertEqual(audit[0]["detail"], "splitter dropped source text")

    def test_read_only_review_cites_unchanged_spans(self):
        source = b"Exact   cited phrase."
        row, digest = self.add_row("https://example.test/review", "vi", source)
        self.run_archive()
        before = {p: p.stat().st_mtime_ns for p in self.tmp.rglob("*")}
        hits = review(self.archive, self.out, "EXACT cited", "vi")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertFalse(hit["verified"])
        self.assertEqual(hit["purpose"], "review_only")
        self.assertEqual(hit["raw_sha256"], digest)
        self.assertEqual(hit["url"], row["url"])
        self.assertEqual(review(self.archive, self.out, "exact", "en"), [])
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.tmp.rglob("*")})
        (self.archive / row["path"]).write_bytes(b"mutated")
        with self.assertRaisesRegex(AcquisitionError, "Raw checksum"):
            review(self.archive, self.out, "exact")
        (self.archive / row["path"]).write_bytes(source)
        (self.out / "documents" / (digest + ".txt")).write_bytes(b"mutated")
        with self.assertRaisesRegex(AcquisitionError, "Document mismatch"):
            review(self.archive, self.out, "exact")

    def test_inline_english_glyphs_are_present_but_never_decoded(self):
        self.add_row(
            "https://en.falundafa.org/eng/sample.htm",
            "en",
            b'<html><body><p>Prefix<img src="../hzpic/ab12.gif"> and <img src="/hzpic/wanzi.gif"> end</p></body></html>',
            fmt="html",
        )
        _, audit, passages, _ = self.run_archive()
        self.assertEqual(passages[0]["text"], "Prefix\ufffc and \ufffc end")
        self.assertEqual(passages[0]["missing_glyphs"], 2)
        self.assertEqual([g["offset"] for g in audit[0]["inline_glyphs"]], [6, 12])
        self.assertEqual(
            audit[0]["inline_glyphs"][0]["url"],
            "https://en.falundafa.org/hzpic/ab12.gif",
        )


if __name__ == "__main__":
    unittest.main()
