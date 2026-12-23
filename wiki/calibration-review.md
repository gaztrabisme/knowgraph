# English and Vietnamese originals in context

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Sample](calibration-sample.md) · [Audit](calibration-audit.md) · [Sentence reader](sentence-reader.md)

## Đối chiếu Anh – Việt

Trên điện thoại, mở bản mới `review-en-vi.html` trong thư mục riêng `~/Documents/Study/knowgraph-data/calibration/`. Tệp `review-vi.html` trong cùng thư mục có nội dung giống hệt. Nếu máy còn lưu trang cũ, dùng tên mới. Cả hai tệp đều chạy ngoại tuyến.

1. **Gợi ý trước** giữ nguyên hai cặp đầu của danh sách đọc tiếng Việt trước đây. **Tất cả** mở đủ 12 cặp. Chỉ có bản gốc tiếng Anh và tiếng Việt. Phần tiếng Trung dành cho người đối chiếu đa ngôn ngữ.
2. Đọc hai phần tô vàng và xem các dòng trước, sau. Bấm **Đủ ngữ cảnh** để đọc nguyên đoạn chứa câu và hai đoạn liền kề ở cả hai bên. Bấm **Xếp dọc** nếu muốn đọc từng bản rộng hơn. **Vị trí nguồn** cho biết ấn bản, địa chỉ, mã nguồn và vị trí chính xác.
3. Xét xem hai phần tô vàng có tương ứng về nội dung trong ngữ cảnh này không. Chọn **Trọn ý** khi ý và các chi tiết chính đều khớp, **Một phần** khi chỉ có một phần chung, **Khác ý** khi không có ý chính chung hoặc **Chưa rõ** nếu chưa đủ căn cứ. Bạn có thể chọn **Để sau**. Không cần chấm văn phong dịch.
4. Chọn **Lưu JSON** trước khi đóng. Kiểm tra thư mục tải xuống và giữ riêng tệp `doi-chieu-3f293bc7588e.json`. Dùng **Mở tệp** để tiếp tục trên một trong hai trang mới. Nếu đã có lựa chọn trên trang, chỉ xác nhận thay thế khi muốn dùng nội dung trong tệp.

Nếu đã lưu `gop-y-*.json`, hãy mở tệp đó trong trang cũ `review-vi-v1.html`. Trang mới hỏi trực tiếp về sự tương ứng giữa hai bản gốc. Lựa chọn từ trang trước không chuyển sang trang mới.

## Evidence and limits

The [context reconstruction](../knowgraph/calibration_context.py) verified 24 original targets and 72 literal paragraphs against the source revisions. Eighteen sides use directly archived publisher pages, four use pages verified through their index and two use recovered May Markdown. Five sides have a distinct chapter name. Nineteen show the work once with a standalone label. The linked superscript for one numeric footnote is absent in the normalized text of a neighboring paragraph. Its source details flag that difference. Text retains the archived wording and offsets, while prose displays with normal browser whitespace.

The [builder](../knowgraph/calibration_review_en_vi.py) checks the previous file hash, the pinned original evidence, the report and both highlighted boundaries against the original Unicode intervals. Each interval starts at zero and excludes its end. The English column comes first. The twelve pair IDs and their order are unchanged, including the two suggestions. The same highlighted excerpt appears within its paragraph when expanded. The default view previews nearby text and uses ellipses where cropped.

The two new pages contain no Chinese pairs, machine aids, model votes or suggested answers. The page uses an embedded stylesheet and script with a restrictive hash policy. Source addresses appear as inert text. The offline export contains only the schema, evidence version, anonymous IDs and choices. These voluntary judgments cannot certify a passage or automatically approve a label. No response is required.

The earlier M6.2 permission covered BPPC and Claude Max Sonnet 5.6 solely for the blinded public pairs, six synthetic controls and common rubric. The 50-case pilot had its own approval. Neither permission continues beyond its packet. Source locators, added paragraphs and feedback stay local under the [ordinary provider rules](lanes.md).

Exclude every calibration case from future 300-case sampling. Read the pinned `calibration/private.json` mapping and exclude all 72 public source unit IDs across languages, their text and overlapping source intervals. Exclude the six controls and derived feedback. The historical ingestion and evaluation paths remain unchanged. Verify enforcement with a planted collision before sampling. This precondition remains open.

## Replay and saved answers

From the project root, these commands reconstruct the context, verify the two matching pages and check a saved export. Validation only prints aggregate counts. Adjust the last argument to the local file location.

```sh
export PYTHONPATH=.venv/site-packages
py=../knowledge-base/.venv/bin/python
"$py" -B -m knowgraph.calibration_context
"$py" -B -m knowgraph.calibration_review
"$py" -B -m knowgraph.calibration_review --validate "$HOME/Downloads/doi-chieu-3f293bc7588e.json"
```

The two new HTML files have SHA-256 `04c7d33ed5bb1961cd05903e050af6211367df3165245777c83c17d20e9f2d57`. The builder refuses unexpected destination bytes and checks the archive copy before replacing the earlier path. Browser and CLI validation reject duplicate IDs, stale versions and unknown choices. Only use an unchanged downloaded file for browser resume.

The archived `review-vi-v1.html` has SHA-256 `36f629e148304d72bfc0fd396129944c38c4c2bbc2e82260ae7b1d11ae483938`. The earlier presentation included 24 original Vietnamese sides, ten provisional same-work references and 38 machine aids from local Qwen4. These belong only to the archived version. To validate a previous file, use `"$py" -B -m knowgraph.calibration_review --legacy --validate /absolute/path/to/previous-export.json`. All normal replay and validation commands work offline without model requests. No grades are written.
