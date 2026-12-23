"use strict";
const $ = (id) => document.getElementById(id), panel = $("panel"), sheet = $("sheet");
const words = {
  newChat: ["Cuộc trò chuyện mới", "New conversation"],
  bookmarks: ["Đã đánh dấu", "Bookmarks"],
  library: ["Sổ tay", "Notebook"],
  reflections: ["Suy ngẫm của tôi", "My reflections"],
  settings: ["Cài đặt", "Settings"],
  logout: ["Đăng xuất", "Sign out"],
  recent: ["Gần đây", "Recent"],
  menu: ["Danh sách", "Menu"],
  close: ["Đóng", "Close"],
  cancel: ["Hủy", "Cancel"],
  findChat: ["Tìm trong lịch sử…", "Search history…"],
  talk: ["Trò chuyện", "Chat"],
  find: ["Tra cứu", "Search"],
  scope: ["Phạm vi", "Search scope"],
  auto: ["Tự động", "Auto"],
  all: ["Mọi tác phẩm", "All works"],
  "zhuan-falun": ["Chuyển Pháp Luân", "Zhuan Falun"],
  filters: ["Tuỳ chọn", "Options"],
  send: ["Gửi", "Send"],
  vi: ["Tiếng Việt", "Vietnamese"],
  en: ["Tiếng Anh", "English"],
  "zh-Hans": ["Trung giản thể", "Simplified Chinese"],
  legacy: ["Bản gốc", "Original"],
  structure: ["Cấu trúc", "Structure"],
  hybrid: ["Ngữ cảnh", "Context"],
  profile: ["Cách tra cứu", "Search profile"],
  helpful: ["Hữu ích", "Helpful"],
  missing: ["Thiếu ý", "Missing detail"],
  irrelevant: ["Không liên quan", "Irrelevant"],
  context: ["Thiếu ngữ cảnh", "Missing context"],
  wrong_source: ["Sai nguồn", "Wrong source"],
  correction: ["Sửa ý", "Correct"],
  segmentation: ["Ngắt đoạn", "Passage boundary"],
  ranking: ["Thứ tự", "Ranking"],
  alignment: ["Ghép bản", "Alignment"],
  intent: ["Hiểu sai ý", "Intent"],
  response: ["Câu trả lời", "Response"],
  quality: ["Chất lượng", "Quality"],
  feedback: ["Phản hồi", "Feedback"],
  delete: ["Xóa", "Delete"],
  empty: ["Chưa có mục nào.", "Nothing here yet."],
  saved: ["Đã lưu.", "Saved."],
  save: ["Lưu", "Save"],
  details: ["Vị trí nguồn", "Source details"],
  trace: ["Nhật ký xử lý", "Trace"],
  replay: ["Chạy lại", "Replay"],
  reply: ["Trả lời", "Reply"],
  admin: ["Góp ý thử nghiệm", "Tester review"],
  privacy: ["Quyền riêng tư", "Privacy"],
  clear: ["Xóa dữ liệu của tôi", "Delete my data"],
};
let lang = "vi",
  state = null,
  session = 0,
  locked = false,
  working = false,
  filterTimer = null,
  queryNo = 0,
  modalNo = 0;
let turns = [],
  marks = [],
  cid = null,
  target = null,
  search = false,
  profile = "legacy",
  english = false,
  chinese = false,
  install = null;
const L = (vi, en) => lang === "vi" ? vi : en, t = (k) => words[k] ? L(...words[k]) : k;
const local = () => state?.mode === "local" && state.role === "owner";
const tester = () => state?.role === "tester";
const accepted = () =>
  !!state && (!tester() || state.consent === true && state.consent_version === "full-review-v2");
const item = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text != null) e.textContent = String(text);
  if (cls) e.className = cls;
  return e;
};
const p = (text) => item("p", text),
  small = (text) => item("small", text),
  row = (...children) => {
    const e = item("div", null, "actions");
    e.append(...children);
    return e;
  };
const date = (s) => s ? new Date(s).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" }) : "";
const path = {
  menu: "M3 6h18M3 12h15M3 18h12",
  pen: "M15 5l4 4M4 20l4-1L21 6l-4-4L4 15z",
  bookmark: "M6 3h12v18l-6-4-6 4z",
  book: "M2 4q6-1 10 2 4-3 10-2v16q-6-1-10 2-4-3-10-2zM12 6v16",
  settings: "M3 6h7m5 0h6M3 12h3m5 0h10M3 18h11m4 0h3M10 4v4h5V4zM6 10v4h5v-4zM14 16v4h4v-4z",
  sliders: "M3 7h7m5 0h6M3 17h3m5 0h10M10 5v4h5V5zM6 15v4h5v-4z",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 018 0v3m-4 5v2",
  logout: "M10 3H4v18h6M9 12h12m-4-4 4 4-4 4",
  up: "M12 20V4M5 11l7-7 7 7",
  check: "M4 12l5 5L20 6",
  more: "M5 12h14m-5-5 5 5-5 5",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (
    const [k, v] of Object.entries({
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": "1.8",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    })
  ) svg.setAttribute(k, v);
  const shape = document.createElementNS(svg.namespaceURI, "path");
  shape.setAttribute("d", path[name]);
  svg.append(shape);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach((e) => e.append(icon(e.dataset.icon)));
function btn(label, action, cls = "") {
  const b = item("button", label, cls);
  b.type = "button";
  b.onclick = () => guard(action, b);
  return b;
}
function notice(msg = "", error = false) {
  const n = $(sheet.open ? "sheetNotice" : "notice");
  n.setAttribute("role", error ? "alert" : "status");
  n.textContent = msg;
  if (sheet.open && msg) sheet.scrollTop = 0;
}
function errorText(e) {
  if (e.status === 422 || e.status === 409) {
    return L(
      "Kiểm tra nội dung hoặc mở lại mục này. Nguồn có thể đã thay đổi.",
      "Check your entry or reopen this item. The source may have changed.",
    );
  }
  if (e.status === 429) {
    return L("Đang có nhiều yêu cầu. Vui lòng thử lại sau.", "Too many requests. Please try later.");
  }
  return L(
    "Chưa thể hoàn tất. Kiểm tra kết nối và lịch sử trước khi thử lại.",
    "Unable to finish. Check your connection and history before retrying.",
  );
}
async function guard(action, b) {
  if (locked) return;
  if (b) b.disabled = true;
  const start = session;
  try {
    await action();
  } catch (e) {
    if (start === session && !locked && e?.name !== "AbortError") notice(errorText(e), true);
  } finally {
    if (b && start === session) b.disabled = false;
  }
}
function overlay(title, ...children) {
  delete sheet.dataset.admin;
  side(false);
  modalNo++;
  $("sheetTitle").textContent = title;
  $("sheetNotice").textContent = "";
  panel.replaceChildren(...children);
  $("dismiss").hidden = !accepted();
  if (!sheet.open) sheet.showModal();
  sheet.scrollTop = 0;
}
function close() {
  modalNo++;
  sheet.close();
  panel.replaceChildren();
  $("sheetNotice").textContent = "";
}
sheet.oncancel = (e) => {
  if (!accepted()) e.preventDefault();
};
sheet.onclose = () => {
  if (!sheet.open) panel.replaceChildren();
};
$("dismiss").onclick = close;
function side(open) {
  $("sidebar").classList.toggle("shown", open);
  $("menu").setAttribute("aria-expanded", String(open));
  $("shade").hidden = !open;
  document.querySelector("main").inert = open;
  if (open) $("hideSide").focus();
}
$("menu").onclick = () => side(true);
$("hideSide").onclick = $("shade").onclick = () => side(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("shade").hidden) side(false);
});
matchMedia("(min-width:841px)").onchange = () => side(false);
function seal(text) {
  document.documentElement.removeAttribute("data-suspended");
  locked = true;
  session++;
  queryNo++;
  clearTimeout(filterTimer);
  state = null;
  turns = [];
  marks = [];
  target = cid = null;
  working = false;
  close();
  side(false);
  $("frame").hidden = true;
  $("locked").hidden = false;
  for (
    const id of [
      "conversations",
      "chat",
      "panel",
      "notice",
      "sheetNotice",
      "sheetTitle",
      "space",
      "privacy",
      "count",
    ]
  ) $(id).replaceChildren();
  $("message").value = $("filter").value = "";
  $("reply").hidden = true;
  $("reply").querySelector("span").textContent = "";
  $("lockText").textContent = text;
  $("retry").hidden = false;
}
$("retry").onclick = () => location.reload();
const expired = () =>
  seal(L("Phiên đã hết hạn. Đăng nhập lại để tiếp tục.", "Session ended. Sign in again to continue."));
async function api(route, body) {
  const started = session;
  const out = await fetch("/api/" + route, {
    cache: "no-store",
    credentials: "same-origin",
    redirect: "manual",
    referrerPolicy: "no-referrer",
    ...(body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Study-Token": state.token },
      body: JSON.stringify(body),
    }),
  });
  if (started !== session) throw new DOMException("Stale", "AbortError");
  if (
    [401, 403].includes(out.status) || state?.mode === "gateway" && out.status === 503 ||
    out.type === "opaqueredirect" || out.ok && !out.headers.get("content-type")?.includes("application/json")
  ) {
    expired();
    throw Error();
  }
  if (!out.ok) throw Object.assign(Error(), { status: out.status });
  const obj = await out.json();
  if (started !== session) throw new DOMException("Stale", "AbortError");
  return obj;
}
async function logout() {
  if (state?.mode !== "gateway") return;
  try {
    await api("logout", {});
  } finally {
    seal(t("logout"));
    location.replace("/cdn-cgi/access/logout");
  }
}
$("logout").onclick = () => guard(logout);
window.addEventListener("pagehide", () => seal(""));
window.addEventListener("pageshow", (e) => {
  if (e.persisted) location.reload();
});
async function recheck() {
  const start = session, token = state?.token;
  if (!token || locked || document.hidden || state.mode !== "gateway") return;
  try {
    const s = await api("state");
    if (start === session) {
      if (
        s.token !== token || s.role !== state.role || s.consent !== state.consent ||
        s.consent_version !== state.consent_version
      ) expired();
      else if (!document.hidden) document.documentElement.removeAttribute("data-suspended");
    }
  } catch {
    if (start === session) expired();
  }
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden && state?.mode === "gateway") document.documentElement.dataset.suspended = "true";
  if (document.hidden && local() && sheet.dataset.admin === "active") close();
  if (!document.hidden) recheck();
});
setInterval(recheck, 60000);
function translate() {
  document.documentElement.lang = lang;
  $("lang").value = lang;
  document.querySelectorAll("[data-i]").forEach((e) => e.textContent = t(e.dataset.i));
  document.querySelectorAll("[data-label]").forEach((e) => {
    e.title = t(e.dataset.label);
    e.setAttribute("aria-label", e.title);
  });
  $("filter").placeholder = t("findChat");
  $("space").textContent = local()
    ? L("Trên máy này", "On this Mac")
    : L("Không gian cá nhân", "Your workspace");
  $("privacy").textContent = tester()
    ? L(
      "Phiên thử nghiệm · Chủ dự án có thể xem dữ liệu của bạn.",
      "Test workspace · The project owner can review your data.",
    )
    : L(
      "Đối chiếu với nguyên văn trước khi ghi nhận.",
      "Check each passage against the source before relying on it.",
    );
  $("library").hidden = !local();
  $("logout").hidden = state?.mode !== "gateway";
  $("count").textContent = ((state?.questions || []).length + (state?.proposals || []).length) || "";
  $("talk").setAttribute("aria-pressed", String(!search));
  $("find").setAttribute("aria-pressed", String(search));
  $("heading").textContent = search
    ? L("Tìm lại một đoạn văn", "Find a passage")
    : L("Hôm nay bạn muốn đọc gì?", "What would you like to read?");
  $("intro").textContent = search
    ? L(
      "Tìm bằng một cụm từ bạn nhớ. Kết quả kèm xuất xứ và các đoạn liền kề.",
      "Start with a phrase you remember. Inspect its source and nearby paragraphs.",
    )
    : L(
      "Bắt đầu với một câu hỏi, một từ bạn muốn hiểu rõ hơn hoặc một đoạn muốn đọc lại.",
      "Begin with a question, a word to explore or a passage to revisit.",
    );
  $("suggestions").replaceChildren(
    ...L(["Tâm tính", "Nhìn vào trong", "Từ bi"], ["Compassion", "Looking within", "Forbearance"]).map((s) =>
      btn(s, () => {
        $("message").value = s;
        resize();
        $("message").focus();
      })
    ),
  );
  $("message").placeholder = target?.type === "correct"
    ? L("Hãy nói rõ ý bạn muốn tìm…", "Clarify what you meant…")
    : search
    ? L("Nhập từ hoặc cụm từ…", "Enter a term or phrase…")
    : L("Viết câu hỏi hoặc điều bạn đang suy ngẫm…", "Ask a question or share a thought…");
  $("message").setAttribute("aria-label", $("message").placeholder);
  $("activeFilters").textContent = [english, chinese, profile !== "legacy"].filter(Boolean).length || "";
}
function resize() {
  $("message").rows = Math.min(
    6,
    Math.max(2, $("message").value.split("\n").length, Math.ceil($("message").value.length / 60)),
  );
}
$("message").oninput = resize;
function chooseMode(value) {
  if (working) return;
  search = value;
  translate();
}
$("talk").onclick = () => chooseMode(false);
$("find").onclick = () => chooseMode(true);
$("lang").onchange = () => {
  lang = $("lang").value;
  translate();
  render();
  if (accepted()) guard(loadHistory);
};
function setTarget(type = null, d = null, card = null) {
  target = type ? { type, d, card } : null;
  $("reply").hidden = !target;
  $("reply").querySelector("span").textContent = target
    ? ((type === "correct" ? t("correction") : t("reply")) + " · " + (card?.title || d.user || d.text))
    : "";
  if (type === "clarification") search = false;
  translate();
  if (target) $("message").focus();
}
$("cancel").onclick = () => setTarget();
async function loadHistory() {
  const id = ++queryNo;
  const obj = await api("conversations", { query: $("filter").value.trim() });
  if (id !== queryNo) return;
  const list = obj.conversations.map((c) => {
    const b = btn(c.title, () => openChat(c.id), "recent");
    b.title = c.title;
    b.setAttribute("aria-current", String(cid === c.id));
    return b;
  });
  $("conversations").replaceChildren(...(list.length ? list : [small(t("empty"))]));
}
$("filter").oninput = () => {
  clearTimeout(filterTimer);
  queryNo++;
  filterTimer = setTimeout(() => guard(loadHistory), 250);
};
function reset() {
  if (working) return;
  cid = null;
  turns = [];
  $("message").value = "";
  resize();
  setTarget();
  side(false);
  render();
  notice();
  for (const b of $("conversations").children) b.removeAttribute("aria-current");
  $("message").focus();
}
$("restart").onclick = $("add").onclick = reset;
async function openChat(id) {
  if (working) return;
  const data = await api("conversation", { conversation_id: id });
  if (working) return;
  close();
  side(false);
  cid = data.id;
  turns = data.turns;
  $("message").value = "";
  resize();
  setTarget();
  notice();
  render();
  $("thread").scrollTop = $("thread").scrollHeight;
  await loadHistory();
}
function layout(title, children) {
  const box = item("section", null, "box");
  if (title) box.append(item("h3", title));
  box.append(...children);
  return box;
}
function details(title, children) {
  const el = item("details");
  el.append(item("summary", title), ...children);
  return el;
}
function textarea(placeholder, max = 1500) {
  const input = item("textarea");
  input.rows = 4;
  input.maxLength = max;
  input.placeholder = placeholder;
  input.setAttribute("aria-label", placeholder);
  input.spellcheck = false;
  input.autocomplete = "off";
  return input;
}
function check(label, value) {
  const input = item("input");
  input.type = "checkbox";
  input.checked = value;
  const row = item("label");
  row.append(input, label);
  return { row, input };
}
const reference = (d, c) => ({
  conversation_id: d.conversation_id,
  turn_id: d.turn_id,
  ...(c ? { passage_id: c.passage_id } : {}),
});
const marked = (d, c) => marks.some((r) => r.turn_id === d.turn_id && r.card.passage_id === c.passage_id);
function cite(c) {
  const range = "[" + c.start_offset + ", " + c.end_offset + ")";
  const info = [
    c.work_id,
    c.chapter_id,
    c.edition,
    c.passage_id || c.unit_id,
    range,
    "SHA-256 " + c.source_sha256,
    c.url,
  ].filter(Boolean);
  return details(t("details"), [item("div", info.join("\n"), "facts")]);
}
function reading(c) {
  const quote = item("blockquote", c.text, "reading");
  quote.lang = c.lang;
  return quote;
}
function exchange(group) {
  const quote = reading(group);
  const words = Array.from(group.text);
  const bounds = [group.question_start, group.question_end, group.answer_start, group.answer_end];
  if (group.group_kind !== "qa" || !bounds.every(Number.isInteger)) return [quote];
  const [a, b, c, d] = bounds.map((n) => n - group.start_offset);
  if (!(0 <= a && a < b && b <= c && c < d && d <= words.length)) return [quote];
  const span = (lo, hi) => words.slice(lo, hi).join("");
  const question = item("mark", span(a, b)), answer = item("span", span(c, d), "answerText");
  quote.replaceChildren(span(0, a), question, span(b, c), answer, span(d));
  return [
    small(
      L(
        "Phần tô vàng là câu hỏi. Đường viền xanh đánh dấu câu trả lời.",
        "Yellow marks the question. Green marks the answer.",
      ),
    ),
    quote,
  ];
}
function focusQuote(c, d) {
  const quote = reading(c);
  if (d.focus_passage_id !== c.passage_id) return quote;
  const terms = (d.terms || []).filter((x) => typeof x === "string" && x.length && c.text.includes(x));
  if (!terms.length) return quote;
  let rest = c.text;
  quote.replaceChildren();
  while (rest) {
    const candidates = terms.map((text) => ({ text, start: rest.indexOf(text) })).filter((x) => x.start >= 0);
    candidates.sort((a, b) => a.start - b.start || b.text.length - a.text.length);
    if (!candidates.length) {
      quote.append(rest);
      break;
    }
    const { text, start } = candidates[0];
    quote.append(rest.slice(0, start), item("mark", text));
    rest = rest.slice(start + text.length);
  }
  return quote;
}
function heading(c) {
  const info = item("div");
  info.append(item("span", t(c.lang), "label"), item("h3", c.title || c.work_id));
  if (c.section && c.section !== c.title) info.append(small(c.section));
  else if (c.chapter_id && c.chapter_id !== c.work_id) info.append(small(c.chapter_id));
  return info;
}
async function contextView(d, c) {
  overlay(
    L("Ngữ cảnh & đối chiếu", "Context & comparison"),
    p(L("Đang kiểm tra nguồn…", "Checking source…")),
  );
  const id = modalNo;
  const data = await api("context", reference(d, c));
  if (id !== modalNo) return;
  const src = data.source;
  if (
    !["passage_id", "source_sha256", "text", "start_offset", "end_offset", "edition"].every((k) =>
      src[k] === c[k]
    )
  ) throw Error();
  panel.replaceChildren(heading(src));
  const attached = (label, card) => details(label, [reading(card), cite(card)]);
  if (data.before) panel.append(attached(L("Đoạn trước", "Previous passage"), data.before));
  const group = data.group;
  const same = group?.text === src.text && group?.start_offset === src.start_offset;
  panel.append(...(same ? exchange(group) : [reading(src)]), cite(src));
  if (data.after) panel.append(attached(L("Đoạn sau", "Next passage"), data.after));
  if (data.parent && data.parent.text !== src.text && data.parent.text !== group?.text) {
    panel.append(attached(L("Đọc cả phần", "Read the section"), data.parent));
  }
  if (group?.text && !same) {
    const name = group.group_kind === "qa"
      ? L("Câu hỏi và phần trả lời", "Question and response")
      : L("Đọc phần thơ", "Read the verse section");
    panel.append(details(name, [...exchange(group), cite(group)]));
  }
  const matches = data.parallels || [];
  panel.append(item("h3", L("Đối chiếu ngôn ngữ", "Compare languages")));
  if (!matches.length) {
    panel.append(
      p(L(
        "Không có đoạn đối chiếu cho lựa chọn này. Bật thêm ngôn ngữ ở Tuỳ chọn cho lượt tiếp theo.",
        "No comparison here. Enable additional languages in Options for future turns.",
      )),
    );
  } else {panel.append(
      p(L(
        "Đây là các đoạn có thể liên quan. Phạm vi và ý nghĩa có thể khác nhau.",
        "These passages may overlap. Scope and meaning may differ.",
      )),
    );}
  for (const other of matches) {
    if (other.confirmed !== false || !["proposed", "partial"].includes(other.status)) continue;
    const excerpt = Array.from(src.text).slice(
      other.source_start - src.start_offset,
      other.source_end - src.start_offset,
    ).join("");
    const note = other.cross_work
      ? L("Khác tác phẩm", "Different publication")
      : other.status === "partial"
      ? L("Một phần", "Partial")
      : L("Gợi ý", "Suggested");
    panel.append(
      layout(t(other.lang) + " · " + note + " · " + other.relation, [
        p(excerpt),
        reading(other),
        cite(other),
      ]),
    );
  }
}
async function bookmarks() {
  marks = (await api("bookmarks")).bookmarks;
}
function showBookmarks() {
  overlay(t("bookmarks"), ...marks.map((r) => cardView(r, r.card, true)));
  if (!marks.length) panel.append(p(t("empty")));
}
function feedback(d, c) {
  const el = details(t("feedback"), []);
  el.className = "feedback";
  const buttons = row();
  const flags = c
    ? ["helpful", "irrelevant", "context", "wrong_source", "segmentation", "ranking", "alignment"]
    : ["helpful", "irrelevant", "missing", "intent", "response", "quality"];
  for (const flag of flags) {
    const b = btn(t(flag), async () => {
      if (b.getAttribute("aria-pressed") === "true") return;
      await api("feedback", { ...reference(d, c), flag });
      (d.feedback ??= []).push({ flag, passage_id: c?.passage_id });
      b.setAttribute("aria-pressed", "true");
      notice(t("saved"));
    });
    b.setAttribute(
      "aria-pressed",
      String(
        (d.feedback || []).some((f) => f.flag === flag && (f.passage_id || null) === (c?.passage_id || null)),
      ),
    );
    buttons.append(b);
  }
  buttons.append(btn(t("correction"), () => setTarget("correct", d, c)));
  el.append(buttons);
  return el;
}
function cardView(d, c, inSaved = false) {
  const box = item("section", null, "card");
  const top = item("div", null, "titleRow");
  const isMarked = marked(d, c);
  const save = btn("", async () => {
    const save = !marked(d, c);
    await api("bookmark", { ...reference(d, c), save });
    if (save) marks.push({ ...reference(d, c), card: c });
    else marks = marks.filter((r) => r.turn_id !== d.turn_id || r.card.passage_id !== c.passage_id);
    render();
    if (inSaved) showBookmarks();
  }, "icon");
  save.setAttribute("aria-pressed", String(isMarked));
  save.title = isMarked ? L("Bỏ đánh dấu", "Remove bookmark") : L("Đánh dấu", "Bookmark");
  save.setAttribute("aria-label", save.title);
  save.append(icon(isMarked ? "check" : "bookmark"));
  top.append(heading(c), save);
  const actions = row(btn(L("Ngữ cảnh & đối chiếu", "Context & comparison"), () => contextView(d, c)));
  if (inSaved) actions.append(btn(L("Mở trò chuyện", "Open chat"), () => openChat(d.conversation_id)));
  else actions.append(feedback(d, c));
  box.append(top, focusQuote(c, d), cite(c), actions);
  return box;
}
async function trace(d) {
  if (!local()) return;
  const ref = { conversation_id: d.conversation_id, trace_id: d.trace_id };
  const log = await api("trace", ref);
  const rerun = btn(t("replay"), async () => {
    if (working || !confirm(L("Chạy lại và thêm một lượt mới?", "Replay and append a new turn?"))) return;
    notice(L("Đang chạy lại…", "Replaying…"));
    const r = await api("replay", ref);
    close();
    append(r);
  });
  const del = btn(t("delete"), async () => {
    if (!confirm(L("Xóa vĩnh viễn nhật ký lượt này?", "Permanently delete this trace?"))) return;
    await api("trace/delete", ref);
    d.trace_id = null;
    close();
    render();
  }, "danger");
  overlay(
    t("trace"),
    small(date(log.created_at)),
    p(L("Xử lý trong ", "Completed in ") + log.latencies.total_ms + " ms"),
    row(rerun, del),
    item(
      "pre",
      JSON.stringify(
        {
          status: log.status,
          config: log.config,
          latencies: log.latencies,
          provider: log.provider,
          retries: log.retries,
          errors: log.errors,
          citations: log.citations,
          candidates: log.candidates,
        },
        null,
        2,
      ),
    ),
  );
}
function turnView(d) {
  const box = item("article", null, "turn");
  box.append(item("p", d.user, "user"));
  const top = item("div", null, "line");
  const scope = (d.requested_work === "auto" ? t("auto") + " → " : "") + t(d.work || "all");
  top.append(item("span", scope, "label"), small(t(d.profile || "legacy") + " · " + date(d.created_at)));
  box.append(top, item("p", d.answer, "answer"));
  if (d.status === "pending" && !working) {
    box.append(btn(L("Tiếp tục suy ngẫm", "Resume reflection"), async () => {
      const started = session;
      setBusy(true);
      try {
        await completeTurn(d);
      } finally {
        if (started === session) {
          setBusy(false);
          render();
        }
      }
    }));
  }
  if (d.status === "provider_unavailable") {
    box.append(small(L("Mô hình cục bộ chưa sẵn sàng.", "Local model unavailable.")));
  }
  if (d.status === "provider_timeout") {
    box.append(
      small(
        L(
          "Mô hình phản hồi quá chậm. Chỉ hiển thị trích dẫn đã kiểm tra.",
          "The local model timed out. Only checked passages are shown.",
        ),
      ),
    );
  }
  if (d.status === "provider_busy") {
    box.append(
      small(
        L(
          "Mô hình đang bận. Chỉ hiển thị trích dẫn đã kiểm tra.",
          "The local model is busy. Only checked passages are shown.",
        ),
      ),
    );
  }
  if (d.status === "invalid_choice") {
    box.append(
      small(
        L(
          "Không thể kiểm chứng gợi ý. Chỉ hiển thị trích dẫn.",
          "The suggestion could not be verified. Only checked passages are shown.",
        ),
      ),
    );
  }
  if (d.status === "index_unavailable") {
    box.append(
      small(L("Chưa thể mở chỉ mục. Thử lại sau.", "The index is unavailable. Please retry later.")),
    );
  }
  for (const c of d.cards || []) box.append(cardView(d, c));
  if (d.reflections?.length) {
    box.append(details(
      L("Gợi nhớ từ ghi chép của bạn", "From your reflections"),
      d.reflections.map((note) => p(note.text)),
    ));
  }
  const foot = item("footer");
  if (d.turn_id) {
    foot.append(
      btn(t("reply"), () => setTarget("reply", d)),
      btn(t("correction"), () => setTarget("correct", d)),
      feedback(d),
    );
    if (local() && d.trace_id) foot.append(btn(t("trace"), () => trace(d)));
  }
  if (d.suggestion && local()) {
    foot.append(btn(t("reply") + " · " + d.suggestion.text, () => setTarget("clarification", d.suggestion)));
  }
  box.append(foot);
  return box;
}
function render() {
  $("welcome").hidden = !!turns.length;
  $("chat").replaceChildren(...turns.map(turnView));
  if (cid) {
    $("chat").append(btn(L("Xóa cuộc trò chuyện", "Delete conversation"), async () => {
      const id = cid;
      if (
        !confirm(
          L(
            "Xóa cuộc trò chuyện, đánh dấu và phản hồi đi kèm?",
            "Delete this chat, its bookmarks and feedback?",
          ),
        )
      ) return;
      await api("conversation/delete", { conversation_id: id });
      if (cid === id) reset();
      await Promise.all([loadHistory(), bookmarks()]);
    }, "plain danger"));
  }
}
function append(data) {
  cid = data.conversation_id ?? cid;
  turns.push(data);
  setTarget();
  render();
  $("chat").querySelector(".turn:last-of-type")?.scrollIntoView({ block: "start" });
}
function setBusy(active) {
  working = active;
  for (const id of ["send", "message", "options", "work", "talk", "find", "lang", "restart", "add", "menu"]) {
    $(id).disabled = active;
  }
  for (const button of $("chat").querySelectorAll("button")) button.disabled = active;
  $("sidebar").inert = active;
  $("form").setAttribute("aria-busy", String(active));
}
async function completeTurn(initial) {
  const started = session;
  const label = L("Đã có nguồn. Đang soạn câu hỏi…", "Sources ready. Preparing a question…");
  notice(label);
  let elapsed = 0;
  const progress = setInterval(() => {
    if (started === session) notice(label + " " + (++elapsed) + " s");
  }, 1000);
  try {
    const response = await api("continue", reference(initial));
    if (
      response.turn_id !== initial.turn_id || response.conversation_id !== cid ||
      response.status === "pending" || response.cards?.length !== initial.cards.length ||
      response.cards.some((c, i) =>
        ["passage_id", "source_sha256", "start_offset", "end_offset", "text"].some((k) =>
          c[k] !== initial.cards[i][k]
        )
      )
    ) throw Error();
    const index = turns.findIndex((d) => d.turn_id === initial.turn_id);
    if (index < 0) throw Error();
    turns[index] = response;
    render();
    notice();
  } finally {
    clearInterval(progress);
  }
}
$("form").onsubmit = async (ev) => {
  ev.preventDefault();
  if (locked || working || !accepted()) return;
  const text = $("message").value.trim();
  if (!text) return;
  setBusy(true);
  const started = session, summary = L("Đang tìm và kiểm tra nguồn…", "Finding and checking sources…");
  notice(summary);
  let elapsed = 0;
  const clock = setInterval(() => {
    if (started === session) notice(summary + " " + (++elapsed) + " s");
  }, 1000);
  try {
    let data;
    if (target?.type === "correct") {
      const result = await api("feedback", {
        ...reference(target.d, target.card),
        text,
        flag: "correction",
        refine: true,
        defer: true,
      });
      data = result.turn;
      if (!data) {
        notice(L("Bạn muốn tìm từ hoặc đoạn nào?", "What word or passage did you mean?"));
        return;
      }
    } else {
      data = await api(search ? "search" : "turn", {
        text,
        lang,
        work: $("work").value,
        profile,
        conversation_id: cid,
        reply_to: target?.type === "reply" ? target.d.turn_id : null,
        include_english: english,
        include_chinese: chinese,
        passages_only: search,
        defer: !search && target?.type !== "clarification",
        clarification_id: target?.type === "clarification" ? target.d.id : null,
      });
    }
    $("message").value = "";
    resize();
    notice();
    append({ ...data, user: data.user || text });
    clearInterval(clock);
    if (data.status === "pending") {
      setBusy(true);
      await completeTurn(data);
    }
    await loadHistory();
  } catch (e) {
    if (!locked) notice(errorText(e), true);
  } finally {
    clearInterval(clock);
    if (started === session) {
      setBusy(false);
      if (turns.at(-1)?.status === "pending") render();
      if (innerWidth > 800) $("message").focus({ preventScroll: true });
    }
  }
};
$("message").onkeydown = (e) => {
  if (!e.isComposing && e.key === "Enter" && !e.shiftKey && !matchMedia("(pointer:coarse)").matches) {
    e.preventDefault();
    $("form").requestSubmit();
  }
};
function options() {
  const label = item("label", t("profile")), profiles = item("select");
  for (const name of state.profiles || ["legacy"]) profiles.add(new Option(t(name), name));
  profiles.id = "profile";
  profiles.value = profile;
  label.append(profiles);
  const en = check(t("en"), english), zh = check(t("zh-Hans"), chinese);
  const apply = () => {
    english = en.input.checked;
    chinese = zh.input.checked;
    profile = profiles.value;
    translate();
    close();
  };
  overlay(
    t("filters"),
    label,
    p(L(
      "Khi đọc ngữ cảnh, hiện thêm các đoạn có thể liên quan bằng",
      "When reading context, also look for possible matches in",
    )),
    en.row,
    zh.row,
    small(
      L(
        "Áp dụng cho lượt tiếp theo. Các đoạn đối chiếu chưa được xác nhận tương ứng.",
        "For future turns. Suggested matches have not been certified.",
      ),
    ),
    row(btn(L("Áp dụng", "Apply"), apply, "primary")),
  );
}
$("options").onclick = options;
$("saved").onclick = () =>
  guard(async () => {
    await bookmarks();
    showBookmarks();
  });
function notebook() {
  if (!local()) return;
  const questions = state.questions.map((q) =>
    btn(q.text, () => {
      close();
      setTarget("clarification", q);
    })
  );
  const history = [...state.history].reverse().map((h) =>
    layout(date(h.valid_from), [
      p(h.note),
      details(t("details"), [small(date(h.recorded_at)), ...(h.passage_ids || []).map(small)]),
    ])
  );
  async function change(route, body) {
    const r = await api(route, body);
    if (!r.ok) throw Error();
    await freshState();
    notebook();
    notice(t("saved"));
  }
  const pending = state.proposals.map((v) =>
    layout(v.kind, [
      item("pre", v.diff),
      row(
        btn(L("Chấp nhận", "Approve"), () => change("decide", { id: v.id, approve: true })),
        btn(L("Từ chối", "Reject"), () => change("decide", { id: v.id, approve: false })),
      ),
    ])
  );
  overlay(
    t("library"),
    btn(L("Cập nhật sổ tay", "Consolidate notes"), () => change("consolidate", {}), "primary"),
  );
  for (
    const [label, list] of [[L("Câu hỏi mở", "Open questions"), questions], [
      L("Thay đổi chờ duyệt", "Pending proposals"),
      pending,
    ], [L("Lịch sử ghi chép", "Reflection history"), history]]
  ) {
    panel.append(item("h3", label), ...(list.length ? list : [small(t("empty"))]));
  }
}
$("library").onclick = () =>
  guard(async () => {
    await freshState();
    notebook();
  });
async function notes() {
  const data = (await api("reflections")).reflections;
  const input = textarea(L("Viết một suy ngẫm muốn ghi nhớ…", "Write a reflection to remember…"));
  const save = btn(t("save"), async () => {
    if (!input.value.trim()) return;
    await api("reflection", { text: input.value.trim() });
    await notes();
    notice(t("saved"));
  }, "primary");
  overlay(
    t("reflections"),
    p(L(
      "Chỉ ghi lại điều bạn chọn lưu. Nội dung liên quan có thể xuất hiện ở các lượt sau của riêng bạn. Xóa để ngừng gợi nhớ.",
      "Only notes you save here can resurface in your future conversations. Delete a note to stop its recall.",
    )),
  );
  if (tester()) {
    panel.append(
      p(L("Chủ dự án có thể đọc các suy ngẫm này.", "The project owner can read these reflections.")),
    );
  }
  panel.append(input, row(save));
  for (const n of data) {
    const del = btn(t("delete"), async () => {
      if (!confirm(L("Xóa suy ngẫm này và ngừng gợi nhớ?", "Delete this reflection and stop its recall?"))) {
        return;
      }
      await api("reflection/delete", { id: n.id });
      for (const d of turns) d.reflections = d.reflections?.filter((r) => r.id !== n.id);
      render();
      await notes();
    }, "danger");
    panel.append(layout(date(n.created_at), [item("p", n.text, "reflection"), row(del)]));
  }
}
$("reflections").onclick = () => guard(notes);
const consentingVersion = "full-review-v2";
function explain() {
  const lines = L([
    "Đăng nhập bằng Google. Kết nối HTTPS kết thúc tại Cloudflare nên Cloudflare có thể xử lý dữ liệu trên đường truyền. Mô hình AI chạy và dữ liệu được lưu trên máy Mac.",
    "Chủ dự án có thể xem toàn bộ dữ liệu thử nghiệm của bạn trên máy Mac để cải thiện sản phẩm. Bao gồm hồ sơ, tùy chọn, hội thoại, câu trả lời, trích dẫn, đánh dấu, phản hồi, ghi chú, suy ngẫm đã lưu và nhật ký kỹ thuật.",
    "Những người đọc khác không xem được nội dung của bạn. Tài liệu nguồn dùng chung. Không công khai ghi chép, không dùng suy ngẫm của bạn để trả lời người khác. Dữ liệu lưu trên máy Mac và người quản trị máy có thể truy cập.",
    "Nhật ký kỹ thuật chi tiết được giữ 30 ngày. Hội thoại, chỉnh sửa và suy ngẫm được lưu đến khi bạn xóa. Chỉ các suy ngẫm bạn chủ động lưu mới được gợi lại ở những lượt sau.",
    "Bạn có thể rút lại đồng ý trong Cài đặt. Việc đó dừng sử dụng ứng dụng và quyền xem qua bảng quản trị. Để xóa dữ liệu đã lưu, chọn Xóa dữ liệu của tôi.",
  ], [
    "Sign-in uses Google. Cloudflare terminates HTTPS and may process data in transit. AI inference and storage run on the Mac.",
    "The project owner can review all your test data locally on the Mac to improve this product. This includes your profile, preferences, chats, responses, citations, bookmarks, feedback, notes, saved reflections and technical traces.",
    "Readers share source materials. Other readers cannot see your entries. Your notes are never public and your reflections are never used to answer another reader. Data is stored on the Mac, where its administrator can access it.",
    "Detailed traces are kept for 30 days. Chats, corrections and reflections remain until you delete them. Only reflections you explicitly save can resurface in your later conversations.",
    "Withdraw consent in Settings to stop using the app and disable access through the owner dashboard. Use Delete my data to remove existing data.",
  ]);
  const ul = item("ul");
  for (const line of lines) ul.append(item("li", line));
  return ul;
}
async function consent(accept) {
  if (!tester() || state.consent_version !== consentingVersion) throw Error();
  if (
    !accept && accepted() &&
    !confirm(L("Rút lại đồng ý và dừng phiên thử nghiệm?", "Withdraw consent and end your test session?"))
  ) return;
  const r = await api("consent", { accept, version: consentingVersion });
  if (r.consent !== accept) throw Error();
  if (accept) {
    close();
    await boot();
  } else {seal(
      L("Bạn chưa đồng ý. Phiên thử nghiệm đã dừng.", "Consent is off. Your test session has ended."),
    );}
}
async function erase() {
  if (
    !tester() ||
    !confirm(
      L(
        "Xóa toàn bộ hội thoại, phản hồi, đánh dấu, suy ngẫm, hồ sơ và tùy chọn của bạn? Không thể hoàn tác.",
        "Delete all your chats, feedback, bookmarks, reflections, profile and preferences? This cannot be undone.",
      ),
    )
  ) return;
  await api("account/delete", { confirm: true });
  seal(L("Đã xóa dữ liệu. Mở lại để bắt đầu.", "Data deleted. Reload to begin again."));
}
function disclosure() {
  overlay(
    L("Trước khi bắt đầu", "Before you begin"),
    btn(L("English", "Tiếng Việt"), () => {
      lang = lang === "vi" ? "en" : "vi";
      translate();
      disclosure();
    }),
    small(L("Cuộn xuống để đồng ý hoặc từ chối.", "Scroll down to accept or decline.")),
    item("h3", L("Chia sẻ dữ liệu để cải thiện sản phẩm", "Sharing for product improvement")),
    explain(),
    small(consentingVersion),
  );
  const agree = btn(L("Tôi đồng ý và tiếp tục", "Agree and continue"), () => consent(true), "primary");
  const decline = btn(L("Không đồng ý", "Decline"), () => consent(false));
  decline.id = "decline";
  agree.id = "accept";
  panel.append(row(agree, decline), row(btn(t("logout"), logout), btn(t("clear"), erase, "danger")));
}
function insights(data) {
  const list = item("div", null, "actions");
  for (const { flag, count } of data) list.append(item("span", t(flag) + " · " + count, "label"));
  if (!data.length) list.append(small(t("empty")));
  return list;
}
function readerName(r) {
  return r.preferences?.display_name || L("Người đọc ", "Reader ") + r.id.slice(0, 6);
}
async function adminReader(reader) {
  if (!local()) return;
  const r = await api("admin/reader", { id: reader.id });
  overlay(
    readerName(r),
    btn(L("← Tổng quan", "← Overview"), admin, "plain"),
    small(L("Đồng ý lúc ", "Consented ") + date(r.consent.at)),
    insights(r.insights),
  );
  sheet.dataset.admin = "active";
  panel.append(details(t("settings"), [item("pre", JSON.stringify(r.preferences, null, 2))]));
  panel.append(row(btn(L("Kiểm tra phản hồi", "Replay feedback"), async () => {
    notice(L("Đang kiểm tra…", "Checking…"));
    const result = await api("admin/replay", { id: r.id });
    await adminReader(r);
    notice(L("Đề xuất ", "Proposed ") + result.proposed + " · " + L("Tạm giữ ", "Held ") + result.held);
  })));
  for (const entry of r.cases || []) {
    const record = async (approve) => {
      const out = await api("admin/decision", { id: r.id, case_id: entry.id, approve });
      if (!out.ok) throw Error();
      await adminReader(r);
    };
    panel.append(
      layout(entry.proposal, [
        small(L("Chỉ ghi quyết định cho trường hợp này.", "Record a decision for this case only.")),
        item("pre", JSON.stringify(entry.observed, null, 2)),
        row(
          btn(L("Chấp nhận", "Approve"), () => record(true)),
          btn(L("Từ chối", "Reject"), () => record(false)),
        ),
      ]),
    );
  }
  panel.append(
    item("h3", t("reflections")),
    ...r.reflections.map((n) => layout(date(n.created_at), [p(n.text)])),
  );
  panel.append(
    item("h3", t("bookmarks")),
    ...r.bookmarks.map(({ card: c }) => details(c.title || c.work_id, [reading(c), cite(c)])),
  );
  panel.append(item("h3", t("talk")));
  for (const chat of r.conversations) {
    const thread = details(chat.title, []);
    panel.append(thread);
    for (const d of chat.turns) {
      const box = layout(date(d.created_at), [item("p", d.user, "user"), p(d.answer)]);
      for (const c of d.cards) box.append(details(c.title || c.work_id, [reading(c), cite(c)]));
      for (const f of d.feedback) {
        box.append(p([t(f.flag), f.text, f.passage_id].filter(Boolean).join(" · ")));
      }
      if (d.trace) box.append(details(t("trace"), [item("pre", JSON.stringify(d.trace, null, 2))]));
      thread.append(box);
    }
  }
}
async function admin() {
  if (!local()) return;
  const data = await api("admin", {});
  overlay(
    t("admin"),
    p(L(
      "Chỉ hiển thị người đang đồng ý. Số lượt phản hồi để cải thiện sản phẩm.",
      "Only currently consenting testers appear here. Feedback counts are for product improvement.",
    )),
    insights(data.insights),
  );
  sheet.dataset.admin = "active";
  if (data.recurring?.length) {
    panel.append(item("h3", L("Vấn đề lặp lại", "Recurring issues")));
    for (const entry of data.recurring) {
      panel.append(
        p([
          t(entry.category),
          entry.count + " " + L("lượt", "reports"),
          entry.readers + " " + L("người đọc", "readers"),
        ].join(" · ")),
      );
    }
  }
  for (const r of data.readers) {
    panel.append(
      layout(readerName(r), [
        p([
          r.turns + " " + t("talk"),
          r.feedback + " " + t("feedback"),
          r.reflections + " " + t("reflections"),
        ].join(" · ")),
        small(date(r.updated_at)),
        row(btn(L("Xem chi tiết", "View details"), () => adminReader(r))),
      ]),
    );
  }
}
function settings() {
  const name = item("input");
  name.maxLength = 70;
  name.autocomplete = "off";
  name.value = state.preferences?.display_name || "";
  name.placeholder = L("Tên hiển thị, không bắt buộc", "Display name, optional");
  name.setAttribute("aria-label", name.placeholder);
  const save = btn(L("Lưu tuỳ chọn hiện tại", "Save current defaults"), async () => {
    const r = await api("preferences", {
      display_name: name.value.trim(),
      lang,
      profile,
      work: $("work").value,
      passages_only: search,
      include_chinese: chinese,
      include_english: english,
    });
    state.preferences = r.preferences;
    notice(t("saved"));
  }, "primary");
  overlay(
    t("settings"),
    name,
    p(
      [
        t(lang),
        t(search ? "find" : "talk"),
        t($("work").value),
        t(profile),
        chinese ? t("zh-Hans") : "",
        english ? t("en") : "",
      ].filter(Boolean).join(" · "),
    ),
    row(save),
  );
  if (install) {
    panel.append(btn(L("Cài ứng dụng", "Install app"), async () => {
      const prompt = install;
      install = null;
      await prompt.prompt();
      settings();
    }));
  } else {panel.append(
      item(
        "p",
        L(
          "Để cài trên điện thoại, chọn Thêm vào màn hình chính trong trình duyệt. Cần kết nối khi sử dụng.",
          "Use Add to Home Screen in your browser to install on mobile. A connection is required.",
        ),
        "sub",
      ),
    );}
  if (tester()) {
    panel.append(
      item("h3", t("privacy")),
      explain(),
      small(consentingVersion),
      row(
        btn(L("Rút lại đồng ý", "Withdraw consent"), () => consent(false)),
        btn(t("clear"), erase, "danger"),
      ),
    );
  }
  if (local()) {
    panel.append(
      item("h3", L("Chỉ trên máy này", "Local Mac only")),
      row(
        btn(t("admin"), admin),
        btn(L("Xóa mọi nhật ký xử lý", "Purge my traces"), async () => {
          if (
            !confirm(L("Xóa vĩnh viễn mọi nhật ký xử lý của bạn?", "Permanently delete all your traces?"))
          ) return;
          const out = await api("trace/purge", {});
          for (const d of turns) d.trace_id = null;
          render();
          notice(L("Đã xóa ", "Deleted ") + out.deleted);
        }, "danger"),
      ),
    );
  }
  if (state.mode === "gateway") panel.append(row(btn(t("logout"), logout)));
}
$("settings").onclick = settings;
async function freshState() {
  const next = await api("state");
  if (
    !["owner", "tester"].includes(next.role) || !["gateway", "local"].includes(next.mode) || !next.token ||
    (next.mode === "local" && next.role !== "owner") ||
    (next.role === "tester" && next.consent_version !== consentingVersion) ||
    state && (next.token !== state.token || next.role !== state.role || next.mode !== state.mode)
  ) {
    expired();
    throw Error();
  }
  state = next;
}
async function boot() {
  locked = false;
  try {
    await freshState();
    if (!accepted()) {
      translate();
      disclosure();
      return;
    }
    const pref = state.preferences || {};
    if (["vi", "en"].includes(pref.lang)) lang = pref.lang;
    search = pref.passages_only === true;
    profile = state.profiles.includes(pref.profile) ? pref.profile : "legacy";
    english = pref.include_english === true;
    chinese = pref.include_chinese === true;
    $("work").value = pref.work || "auto";
    translate();
    render();
    setBusy(false);
    $("locked").hidden = true;
    $("frame").hidden = false;
    await Promise.all([loadHistory(), bookmarks()]);
  } catch (e) {
    if (!locked) seal(errorText(e));
  }
}
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  install = e;
});
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/worker.js", { updateViaCache: "none" }).catch(() => {});
}
boot();
