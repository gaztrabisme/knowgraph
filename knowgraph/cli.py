"""Interactive private debrief. The same release policy serves the browser."""

import argparse
import json
import os
import sys

from .partner import Partner, WORK_CHOICES
from .goose import local_only


def render(turn, lang):
    labels = (
        {"auto": "Tự động", "all": "Mọi tác phẩm", "zhuan-falun": "Chuyển Pháp Luân"}
        if lang == "vi"
        else {"auto": "Auto", "all": "All works", "zhuan-falun": "Zhuan Falun"}
    )
    scope = labels[turn["work"]]
    if turn["requested_work"] == "auto":
        scope = labels["auto"] + " → " + scope
    print("\n" + ("Phạm vi" if lang == "vi" else "Search scope") + " · " + scope)
    print(turn["answer"])
    if len(turn["cards"]) > 1:
        print(
            "Cùng mục, chưa xác nhận tương ứng từng đoạn."
            if lang == "vi"
            else "Same section. Paragraph correspondence is unconfirmed."
        )
    for c in turn["cards"]:
        print(
            f"\n[{c['lang']} · {c['passage_id']} · {c['chapter_id']} · {c['edition']}]"
        )
        print(c["text"])
    print(f"\n{turn['status']} · {turn['seconds']:.2f}s · {turn['retries']} retries")
    q = turn["suggestion"]
    if q:
        print(f"/answer {q['id']}    {q['text']}")


def main():
    os.umask(0o077)
    local_only()
    ap = argparse.ArgumentParser(description="Local Study Partner")
    ap.add_argument("--lang", choices=("vi", "en"), default="vi")
    ap.add_argument(
        "--work",
        choices=WORK_CHOICES,
        default="auto",
        help="Auto limits search to Zhuan Falun when the question names it.",
    )
    ap.add_argument(
        "--passages-only",
        action="store_true",
        help="Skip Goose and return only checked source cards.",
    )
    ap.add_argument(
        "--once", help="One debrief question. Prefer stdin for private text."
    )
    args = ap.parse_args()

    def debrief(user, qid=None):
        print(
            "Đang kiểm tra trích dẫn… / Checking passages…", file=sys.stderr, flush=True
        )
        render(
            partner.turn(
                user, args.lang, qid, passages_only=args.passages_only, work=args.work
            ),
            args.lang,
        )

    try:
        partner = Partner()
        mem = partner.memory
        if args.once is not None:
            debrief(args.once)
            return
    except Exception:
        raise SystemExit("Không thể hoàn tất / Local operation failed") from None
    print(
        "Study Partner · /questions · /answer ID TEXT · /history [passage_id] · /consolidate"
    )
    print("/proposals · /approve ID · /reject ID · /quit")
    while True:
        try:
            line = input("\n› ").strip()
            if not line:
                continue
            cmd, _, value = line.partition(" ")
            if cmd == "/quit":
                return
            if cmd == "/questions":
                data = mem.questions()
            elif cmd == "/consolidate":
                data = partner.consolidate()
            elif cmd == "/history":
                data = mem.history(value)
            elif cmd == "/proposals":
                data = mem.proposals()
            elif cmd in ("/approve", "/reject"):
                if not value or not any(p["id"] == value for p in mem.proposals()):
                    raise ValueError("Invalid proposal")
                data = partner.decide(value, cmd == "/approve")
            else:
                qid, _, body = (
                    value.partition(" ") if cmd == "/answer" else (None, None, line)
                )
                debrief(body, qid)
                continue
            print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        except (EOFError, KeyboardInterrupt):
            print()
            return
        except ValueError:
            print("Không hợp lệ / Invalid request")
        except Exception:
            print("Không thể hoàn tất / Local operation failed")


if __name__ == "__main__":
    main()
