// The chat of imurd AI: conversations kept in this browser (IndexedDB), answers streamed from llama-server's
// OpenAI API on the same address. No build step and no internet: the libraries are in vendor/.
"use strict";

const CFG = Object.assign({ lang: "ru", system: "", model: "", photo: " (photo)", web: false, exaKey: "", embed: null }, window.IMURD || {});
const TEXT = {
  ru: {
    new: "＋ Новый разговор", search: "Поиск по разговорам", today: "Сегодня", yesterday: "Вчера", week: "За неделю",
    older: "Раньше", hello: "Чем помочь?", ask: "Напишите сообщение…", copy: "Копировать", copied: "Скопировано",
    again: "Ещё раз", edit: "Изменить", save: "Отправить", cancel: "Отмена", rename: "Переименовать",
    remove: "Удалить", sure: "Удалить разговор «{t}»?", title: "Новое название:", think: "Размышления",
    thinking: "Размышляет…", stopped: "Остановлено.", noModels: "Сервер не отвечает: запустите чат из Искина (клавиша c).",
    photoModel: "Для фото выбрана модель {m}.", noPhoto: "Эта модель не читает фото: в Искине нужна модель с файлом mmproj.",
    hint: "Enter — отправить, Shift+Enter — новая строка. Всё работает на этом компьютере.",
    hintWeb: "Enter — отправить, Shift+Enter — новая строка. Поиск в интернете включён: запросы уходят в Exa.",
    theme: { auto: "Тема: как в системе", light: "Тема: светлая", dark: "Тема: тёмная" },
    tokens: "{n} ток. · {s} ток/с", error: "Ошибка: ", attach: "Прикрепить фото", hide: "Скрыть список",
    brand: "Искин", show: "Показать список", send: "Отправить", stop: "Остановить",
    web: "Интернет", webOn: "Поиск в интернете включён: модель сама ищет через Exa, запросы и адреса страниц уходят туда.",
    webOff: "Поиск в интернете выключен: всё остаётся на этом компьютере.", searched: "Искал: «{q}»",
    read: "Читал: {u}", steps: "Интернет: {n}", offline: "Нет связи с поиском Exa: нужен интернет.",
    limit: "Бесплатный лимит поиска Exa исчерпан. Подождите несколько минут или впишите свой ключ Exa в settings.json: \"exa_key\". Ключ бесплатный: dashboard.exa.ai/api-keys.",
    badKey: "Ключ Exa не подошёл: проверьте \"exa_key\" в settings.json.",
    view: "Просмотр", code: "Код", open: "Открыть в панели", lines: "{n} строк", page: "Страница", picture: "Рисунок",
    doc: "Документ", close: "Закрыть", save: "Скачать", prev: "Предыдущий", next: "Следующий", writing: "пишется…",
    spaces: "Рабочие области", spaceNew: "Новая рабочая область", spaceName: "Название рабочей области:",
    spaceDefault: "Мои документы", spaceRemove: "Удалить рабочую область «{t}» и её документы из чата? Разговоры останутся, файлы на диске не тронуты.",
    spaceChats: "Разговоры", spaceHint: "Добавьте документы и спросите о них: ответ будет по ним, со ссылками на фрагменты. PDF, Word (docx), TXT, Markdown, HTML.",
    docs: "Документы", docAdd: "＋ Файлы", docFolder: "＋ Папка", docNone: "Документов пока нет. Добавьте файлы или перетащите их сюда.",
    docPieces: "{n} фрагм.", docReading: "Читаю {i}/{n}: {f}…", docIndexing: "Индексирую {i}/{n}: {f} · {p}/{all}",
    docReady: "Готово. Документов: {n}.", docFailed: "Не прочитаны:", docEmpty: "{f}: текста нет",
    docUnknown: "{f}: такой формат не читается", docScan: "{f}: в PDF нет текста (скан?), его нужно распознать",
    docRemove: "Убрать документ «{f}» из рабочей области?", docPage: "стр. {n}", docSources: "Документы: {n} фрагм.",
    docServer: "Поиск по документам не ответил:", docNoServer: "Поиск по документам не запущен: откройте чат из Искина (клавиша c), он предложит скачать модель поиска.",
  },
  en: {
    new: "＋ New chat", search: "Search chats", today: "Today", yesterday: "Yesterday", week: "This week",
    older: "Older", hello: "How can I help?", ask: "Write a message…", copy: "Copy", copied: "Copied",
    again: "Retry", edit: "Edit", save: "Send", cancel: "Cancel", rename: "Rename", remove: "Delete",
    sure: "Delete the chat “{t}”?", title: "New title:", think: "Thinking", thinking: "Thinking…",
    stopped: "Stopped.", noModels: "The server does not answer: open the chat from Iskin (key c).",
    photoModel: "Model {m} picked for the photo.", noPhoto: "This model does not read photos: Iskin needs a model with its mmproj file.",
    hint: "Enter to send, Shift+Enter for a new line. Everything runs on this computer.",
    hintWeb: "Enter to send, Shift+Enter for a new line. Web search is on: the queries go to Exa.",
    theme: { auto: "Theme: system", light: "Theme: light", dark: "Theme: dark" },
    tokens: "{n} tok · {s} tok/s", error: "Error: ", attach: "Attach a photo", hide: "Hide the list",
    brand: "Iskin", show: "Show the list", send: "Send", stop: "Stop",
    web: "Web", webOn: "Web search is on: the model searches through Exa itself, the queries and page addresses go there.",
    webOff: "Web search is off: everything stays on this computer.", searched: "Searched: “{q}”",
    read: "Read: {u}", steps: "Web: {n}", offline: "No connection to Exa search: the internet is needed.",
    limit: "Exa's free search limit is used up. Wait a few minutes or put your own Exa key in settings.json: \"exa_key\". The key is free: dashboard.exa.ai/api-keys.",
    badKey: "The Exa key did not work: check \"exa_key\" in settings.json.",
    view: "Preview", code: "Code", open: "Open in the panel", lines: "{n} lines", page: "Page", picture: "Picture",
    doc: "Document", close: "Close", save: "Download", prev: "Previous", next: "Next", writing: "writing…",
    spaces: "Workspaces", spaceNew: "New workspace", spaceName: "Name of the workspace:", spaceDefault: "My documents",
    spaceRemove: "Delete the workspace “{t}” and its documents from the chat? The conversations stay, the files on the disk are not touched.",
    spaceChats: "Conversations", spaceHint: "Add documents and ask about them: the answer comes from them, with links to the pieces. PDF, Word (docx), TXT, Markdown, HTML.",
    docs: "Documents", docAdd: "＋ Files", docFolder: "＋ Folder", docNone: "No documents yet. Add files or drop them here.",
    docPieces: "{n} pieces", docReading: "Reading {i}/{n}: {f}…", docIndexing: "Indexing {i}/{n}: {f} · {p}/{all}",
    docReady: "Done. Documents: {n}.", docFailed: "Not read:", docEmpty: "{f}: no text",
    docUnknown: "{f}: this format is not read", docScan: "{f}: the PDF has no text (a scan?), it needs recognition first",
    docRemove: "Remove the document “{f}” from the workspace?", docPage: "p. {n}", docSources: "Documents: {n} pieces",
    docServer: "The document search did not answer:", docNoServer: "The document search is not running: open the chat from Iskin (key c), it offers to download the search model.",
  },
};
const T = TEXT[CFG.lang] || TEXT.en;
const say = (key, args = {}) => (T[key] || key).replace(/\{(\w+)\}/g, (_, k) => args[k] ?? "");
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

// Storage: one record per conversation; the workspaces and the pieces of their documents (docs.js) beside them.
const store = {
  db: null,
  open() {
    return new Promise((ok, fail) => {
      const r = indexedDB.open("imurd-chat", 2);
      r.onupgradeneeded = () => {
        const db = r.result;
        if (!db.objectStoreNames.contains("chats")) db.createObjectStore("chats", { keyPath: "id" });
        if (!db.objectStoreNames.contains("spaces")) db.createObjectStore("spaces", { keyPath: "id" });
        if (!db.objectStoreNames.contains("pieces")) db.createObjectStore("pieces", { keyPath: "id" }).createIndex("space", "space");
      };
      r.onsuccess = () => ok((this.db = r.result));
      r.onerror = () => fail(r.error);
    });
  },
  run(name, mode, work) {
    return new Promise((ok, fail) => {
      const t = this.db.transaction(name, mode);
      const r = work(t.objectStore(name));
      t.oncomplete = () => ok(r && r.result);
      t.onerror = () => fail(t.error);
    });
  },
  all(name = "chats") { return this.run(name, "readonly", (s) => s.getAll()); },
  put(item, name = "chats") { return this.run(name, "readwrite", (s) => s.put(item)); },
  del(id, name = "chats") { return this.run(name, "readwrite", (s) => s.delete(id)); },
  index(name, index, value) { return this.run(name, "readonly", (s) => s.index(index).getAll(value)); },
  putAll(name, items) { return this.run(name, "readwrite", (s) => { for (const i of items) s.put(i); }); },
  delAll(name, ids) { return this.run(name, "readwrite", (s) => { for (const i of ids) s.delete(i); }); },
};

const state = { chats: [], chat: null, models: [], busy: null, images: [], web: CFG.web, space: null };

// Markdown: marked, then DOMPurify; links open beside the chat.
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") { node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer"); }
});
function markdown(target, text, done = true, plain = false) {
  target.innerHTML = DOMPurify.sanitize(marked.parse(text || "", { gfm: true }));
  if (plain) {
    for (const code of target.querySelectorAll("pre > code")) {
      const lang = ((code.className.match(/language-([\w+#.-]+)/) || [])[1] || "").toLowerCase();
      if (lang && hljs.getLanguage(lang)) hljs.highlightElement(code);
    }
    return;
  }
  for (const code of target.querySelectorAll("pre > code")) {
    const pre = code.parentElement;
    const lang = ((code.className.match(/language-([\w+#.-]+)/) || [])[1] || "").toLowerCase();
    const box = el("div", "code");
    const bar = el("div", "bar");
    bar.append(el("span", "", lang || "text"));
    const text = code.textContent;
    const kind = artifactKind(lang, text);
    if (kind && kind !== "code") { pre.replaceWith(artifactCard({ lang, text, kind }, done)); continue; }
    if (kind === "code") {
      const open = el("button", "", T.open);
      open.type = "button";
      open.onclick = () => openArtifact({ lang, text, kind });
      bar.append(open);
    }
    const copy = el("button", "", T.copy);
    copy.type = "button";
    copy.onclick = () => copyText(text, copy);
    bar.append(copy);
    pre.replaceWith(box);
    box.append(bar, pre);
    if (lang && hljs.getLanguage(lang)) hljs.highlightElement(code);
  }
}

// The panel on the right, as Claude's artifacts: a page or a picture shown live, a document read, long code apart.
// Pages run in a sandboxed frame without the chat's origin: they cannot read the conversations.
const LONG = 40; // lines of code that get their own place in the panel
function artifactKind(lang, text) {
  if (lang === "html" || (!lang && /^\s*<!doctype html|^\s*<html[\s>]/i.test(text))) return "html";
  if (lang === "svg" || ((lang === "xml" || !lang) && /^\s*(<\?xml[^>]*>\s*)?<svg[\s>]/i.test(text))) return "svg";
  if ((lang === "markdown" || lang === "md") && text.split("\n").length >= 8) return "doc";
  if (text.split("\n").length >= LONG) return "code";
  return null;
}
function artifactTitle(a) {
  if (a.title) return a.title;
  const found = a.kind === "html" ? a.text.match(/<title[^>]*>([^<]*)<\/title>/i)
    : a.kind === "doc" ? a.text.match(/^#{1,3}\s+(.+)$/m) : a.kind === "svg" ? a.text.match(/<title[^>]*>([^<]*)<\/title>/i) : null;
  const name = { html: T.page, svg: T.picture, doc: T.doc }[a.kind] || a.lang || "code";
  return (found && found[1].trim()) || name;
}
function artifactCard(a, done) {
  const card = el("div", "card");
  card.artifact = a;
  const icon = el("span", "kind", { html: "▣", svg: "◐", doc: "☰" }[a.kind] || "{}");
  const text = el("span");
  text.append(el("b", "", artifactTitle(a)),
    el("small", "", ({ html: T.page, svg: T.picture, doc: T.doc }[a.kind]) + " · " + (done ? say("lines", { n: a.text.split("\n").length }) : T.writing)));
  card.append(icon, text);
  card.onclick = () => openArtifact(a);
  if (panel.shown && panel.shown.text === a.text) card.classList.add("on");
  return card;
}
const panel = { shown: null, tab: "view" };
function allArtifacts() {
  // In the order of the conversation: the cards, and the long code blocks by their open buttons.
  const found = [];
  for (const c of $("messages").querySelectorAll(".card, .code")) {
    if (c.artifact) found.push(c.artifact);
    else if (c.querySelector(".bar button") && c.querySelector(".bar button").textContent === T.open) {
      const code = c.querySelector("code");
      found.push({ lang: (c.querySelector(".bar span") || {}).textContent, text: code.textContent, kind: "code" });
    }
  }
  return found;
}
function openArtifact(a, tab) {
  panel.shown = a;
  panel.tab = tab || (a.kind === "code" ? "code" : "view");
  $("panel").hidden = false;
  renderPanel();
}
function closePanel() {
  panel.shown = null;
  $("panel").hidden = true;
  $("art-body").textContent = "";
  for (const c of document.querySelectorAll(".card.on")) c.classList.remove("on");
}
function renderPanel() {
  const a = panel.shown;
  if (!a) return;
  const list = allArtifacts();
  const at = list.findIndex((x) => x.text === a.text);
  $("art-count").textContent = list.length > 1 ? (at + 1) + "/" + list.length : "";
  $("art-prev").hidden = $("art-next").hidden = list.length < 2;
  $("art-prev").disabled = at <= 0;
  $("art-next").disabled = at < 0 || at >= list.length - 1;
  $("art-title").textContent = artifactTitle(a);
  $("art-view").hidden = $("art-code").hidden = a.kind === "code" || a.kind === "source";
  $("art-view").classList.toggle("on", panel.tab === "view");
  $("art-code").classList.toggle("on", panel.tab === "code");
  for (const c of document.querySelectorAll(".card")) c.classList.toggle("on", c.artifact && c.artifact.text === a.text);
  const body = $("art-body");
  body.textContent = "";
  if (a.kind === "source") {
    // A piece of a document the answer was given: its text as it was found.
    body.append(el("div", "doc source-text", a.text));
  } else if (panel.tab === "code" || a.kind === "code") {
    const pre = el("pre");
    const code = el("code", a.lang ? "language-" + a.lang : "", a.text);
    pre.append(code);
    body.append(pre);
    const lang = a.kind === "svg" ? "xml" : a.kind === "doc" ? "markdown" : a.lang;
    if (lang && hljs.getLanguage(lang)) hljs.highlightElement(code);
  } else if (a.kind === "doc") {
    const doc = el("div", "doc msg assistant");
    const inner = el("div", "body");
    markdown(inner, a.text, true, true);
    doc.append(inner);
    body.append(doc);
  } else {
    const frame = el("iframe");
    frame.sandbox = "allow-scripts allow-forms allow-modals allow-popups";
    frame.srcdoc = a.kind === "svg"
      ? "<!doctype html><meta charset=utf-8><body style=\"margin:0;display:grid;place-items:center;min-height:100vh\">" + a.text
      : a.text;
    body.append(frame);
  }
}
function saveArtifact(a) {
  const ext = { html: "html", svg: "svg", doc: "md" }[a.kind] || EXT[a.lang] || "txt";
  const name = artifactTitle(a).replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 60) || "imurd";
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([a.text], { type: "text/plain;charset=utf-8" }));
  link.download = name + "." + ext;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const EXT = {
  python: "py", py: "py", javascript: "js", js: "js", typescript: "ts", ts: "ts", json: "json", css: "css", bash: "sh",
  sh: "sh", powershell: "ps1", ps1: "ps1", c: "c", cpp: "cpp", "c++": "cpp", csharp: "cs", "c#": "cs", cs: "cs",
  java: "java", go: "go", rust: "rs", rs: "rs", sql: "sql", yaml: "yaml", yml: "yaml", toml: "toml", xml: "xml",
  php: "php", ruby: "rb", rb: "rb", kotlin: "kt", swift: "swift", lua: "lua", jsx: "jsx", tsx: "tsx", vue: "vue",
};
function copyText(text, button) {
  navigator.clipboard.writeText(text).then(() => {
    const was = button.textContent;
    button.textContent = T.copied;
    setTimeout(() => (button.textContent = was), 1200);
  });
}

// The list of conversations, by day.
function group(time) {
  const day = 864e5, start = new Date().setHours(0, 0, 0, 0);
  if (time >= start) return T.today;
  if (time >= start - day) return T.yesterday;
  if (time >= start - 6 * day) return T.week;
  return T.older;
}
function renderList() {
  const box = $("chats");
  box.textContent = "";
  const q = $("search").value.trim().toLowerCase();
  const shown = state.chats
    .filter((c) => !q || c.title.toLowerCase().includes(q) || c.messages.some((m) => (m.content || "").toLowerCase().includes(q)))
    .sort((a, b) => b.updated - a.updated);
  let last = null;
  for (const c of shown) {
    const g = group(c.updated);
    if (g !== last) { box.append(el("h4", "", g)); last = g; }
    const row = el("div", "chat" + (state.chat && state.chat.id === c.id ? " on" : ""));
    const space = c.space && spaces.list.find((s) => s.id === c.space);
    row.append(el("span", "", (space ? "📁 " : "") + c.title));
    if (space) row.title = space.name;
    const rename = el("button", "", "✎");
    rename.title = T.rename;
    rename.onclick = (e) => {
      e.stopPropagation();
      const t = prompt(T.title, c.title);
      if (t && t.trim()) { c.title = t.trim(); store.put(c); renderList(); renderTitle(); }
    };
    const remove = el("button", "", "✕");
    remove.title = T.remove;
    remove.onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(say("sure", { t: c.title }))) return;
      await store.del(c.id);
      state.chats = state.chats.filter((x) => x.id !== c.id);
      if (state.chat && state.chat.id === c.id) openChat(null);
      renderList();
    };
    row.append(rename, remove);
    row.onclick = () => openChat(c);
    box.append(row);
  }
}
function renderTitle() {
  $("chat-title").textContent = state.chat ? state.chat.title : "";
  document.title = state.chat ? state.chat.title + " · " + T.brand : T.brand;
}

// The conversation.
function openChat(chat) {
  if (state.busy) state.busy.abort();
  closePanel();
  state.chat = chat;
  state.space = chat ? chat.space || null : null;
  renderSpaces();
  renderSpace();
  renderMessages();
  renderList();
  renderTitle();
  $("input").focus();
}
function renderMessages() {
  const box = $("messages");
  box.textContent = "";
  const chat = state.chat;
  $("main").classList.toggle("empty", !chat || !chat.messages.length);
  if (!chat) return;
  chat.messages.forEach((m, i) => box.append(messageView(m, i)));
  box.scrollTop = box.scrollHeight;
}
function messageView(m, i) {
  const view = el("div", "msg " + m.role);
  view.dataset.index = i;
  fillMessage(view, m, i);
  return view;
}
function fillMessage(view, m, i) {
  view.textContent = "";
  const chat = state.chat;
  const actions = el("div", "actions");
  const button = (text, act) => {
    const b = el("button", "", text);
    b.type = "button";
    b.onclick = () => act(b);
    actions.append(b);
  };
  if (m.role === "user") {
    for (const src of m.images || []) { const img = el("img"); img.src = src; view.append(img); }
    if (m.content) view.append(el("div", "body", m.content));
    button(T.copy, (b) => copyText(m.content, b));
    button(T.edit, () => editMessage(view, i));
  } else {
    if (m.reasoning) {
      const d = el("details", "think");
      d.append(el("summary", "", m.done || m.content ? T.think : T.thinking), el("div", "", m.reasoning));
      view.append(d);
    }
    if (m.sources && m.sources.length) view.append(sourcesView(m.sources));
    if (m.steps && m.steps.length) view.append(stepsView(m.steps));
    const body = el("div", "body");
    markdown(body, m.content, m.done);
    linkCitations(body, m.sources);
    if (!m.done) body.classList.add("cursor");
    view.append(body);
    if (m.error) view.append(el("p", "error", T.error + m.error));
    if (m.done) {
      button(T.copy, (b) => copyText(m.content, b));
      if (i === chat.messages.length - 1) button(T.again, () => answer(i));
      if (m.stats) actions.append(el("span", "stat", say("tokens", m.stats)));
    }
  }
  view.append(actions);
}
function editMessage(view, i) {
  const m = state.chat.messages[i];
  view.textContent = "";
  const box = el("div", "edit");
  const area = el("textarea");
  area.value = m.content;
  const row = el("div");
  const cancel = el("button", "", T.cancel);
  const save = el("button", "primary", T.save);
  cancel.onclick = () => fillMessage(view, m, i);
  save.onclick = () => {
    if (!area.value.trim()) return;
    m.content = area.value;
    state.chat.messages.length = i + 1;
    renderMessages();
    answer(i + 1);
  };
  row.append(cancel, save);
  box.append(area, row);
  view.append(box);
  area.focus();
}

// The models of the router, the chosen one first as imurd lists them.
async function loadModels() {
  const select = $("model");
  try {
    const r = await fetch("/v1/models");
    state.models = ((await r.json()).data || []).map((m) => m.id);
  } catch {
    state.models = [];
  }
  select.textContent = "";
  for (const id of state.models) select.append(new Option(id, id));
  const kept = localStorage.getItem("imurd.model");
  select.value = state.models.includes(kept) ? kept : state.models.includes(CFG.model) ? CFG.model : state.models[0] || "";
  if (!state.models.length) note(T.noModels);
}
function photoModel(id) {
  if (id.endsWith(CFG.photo)) return id;
  return state.models.includes(id + CFG.photo) ? id + CFG.photo : null;
}
function note(text) { $("note").textContent = text || (state.web ? T.hintWeb : T.hint); }

// What the model did on the web: folded like the thinking, its sources as links.
function stepsView(steps) {
  const d = el("details", "steps");
  d.append(el("summary", "", say("steps", { n: steps.map((s) => s.query ? "«" + s.query + "»" : s.url).join(", ") })));
  for (const s of steps) {
    const row = el("div", "step");
    row.append(el("div", "what", s.query ? say("searched", { q: s.query }) : say("read", { u: s.url })));
    if (s.error) row.append(el("div", "error", s.error));
    for (const src of s.sources || []) {
      const a = el("a", "", src.title || src.url);
      a.href = src.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.title = src.url;
      row.append(a);
    }
    d.append(row);
  }
  return d;
}

// Web search through Exa's MCP server, which answers browsers itself (Access-Control-Allow-Origin: *).
const EXA = "https://mcp.exa.ai/mcp";
const TOOLS = [
  { type: "function", function: {
    name: "web_search", description: "Search the web. Returns pages with their title, URL, date and highlights.",
    parameters: { type: "object", properties: { query: { type: "string", description: "What to search for" } }, required: ["query"] },
  } },
  { type: "function", function: {
    name: "web_fetch", description: "Read the text of one web page by its URL.",
    parameters: { type: "object", properties: { url: { type: "string", description: "The page's URL" } }, required: ["url"] },
  } },
];
const ROUNDS = 6; // searches and readings in one answer; the last round answers without tools
const KEEP = 8000; // characters of one result for the model, its context is small
async function exa(tool, args, signal) {
  const headers = { "Content-Type": "application/json", Accept: "application/json, text/event-stream" };
  if (CFG.exaKey) headers["x-api-key"] = CFG.exaKey;
  let raw;
  try {
    const r = await fetch(EXA, {
      method: "POST", headers, signal,
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: tool, arguments: args } }),
    });
    raw = await r.text();
    if (r.status === 429) throw new Error(T.limit);
    if (r.status === 401) throw new Error(T.badKey);
  } catch (e) {
    if (e.name === "AbortError" || e.message === T.limit || e.message === T.badKey) throw e;
    throw new Error(T.offline);
  }
  // A JSON body or server-sent events with one.
  for (const chunk of [raw, ...raw.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim())]) {
    let reply;
    try { reply = JSON.parse(chunk); } catch { continue; }
    const result = reply.result || {};
    const text = reply.error ? String(reply.error.message || reply.error)
      : (result.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n");
    if (reply.error || result.isError) {
      if (/rate limit|\b429\b/i.test(text)) throw new Error(T.limit);
      if (/\b401\b|invalid api key/i.test(text)) throw new Error(T.badKey);
      throw new Error("Exa: " + text.slice(0, 300));
    }
    return text;
  }
  throw new Error("Exa: " + raw.slice(0, 200));
}
// Exa's result list: blocks split by "---", each with Title: and URL:.
function sources(text) {
  const found = [];
  for (const block of text.split(/\n\s*---\s*\n/)) {
    const url = block.match(/^URL:\s*(\S+)/m);
    if (!url) continue;
    const title = block.match(/^Title:\s*(.+)$/m);
    found.push({ url: url[1], title: title ? title[1].trim() : url[1] });
  }
  return found;
}
// One call of the model: the step for the person, the text for the model.
async function runTool(call, signal) {
  let args = {};
  try { args = JSON.parse(call.function.arguments || "{}"); } catch { /* the model's broken arguments */ }
  const step = call.function.name === "web_fetch" ? { url: String(args.url || "") } : { query: String(args.query || "") };
  try {
    if (call.function.name === "web_fetch") {
      if (!/^https?:\/\//.test(step.url)) throw new Error("web_fetch needs a full http(s) URL");
      const text = await exa("web_fetch_exa", { urls: [step.url], maxCharacters: KEEP }, signal);
      step.sources = [{ url: step.url, title: (text.match(/^Title:\s*(.+)$/m) || [])[1] || step.url }];
      return { step, text: text.slice(0, KEEP) };
    }
    if (call.function.name !== "web_search" || !step.query) throw new Error("unknown tool or empty query");
    const text = await exa("web_search_exa", { query: step.query, numResults: 5 }, signal);
    step.sources = sources(text);
    return { step, text: text.slice(0, KEEP) };
  } catch (e) {
    if (e.name === "AbortError") throw e;
    step.error = e.message;
    return { step, text: "Error: " + e.message };
  }
}
function webSystem() {
  return "Today is " + new Date().toISOString().slice(0, 10) + ". You can search the web with web_search and read a page with "
    + "web_fetch: use them for recent facts, news, prices, versions or anything you are not sure of. Cite the pages you used "
    + "as Markdown links. Do not search for what you know well.";
}

// Sending and the streamed answer.
async function send(text) {
  const images = state.images.splice(0);
  renderAttached();
  if (!text.trim() && !images.length) return;
  if (!state.chat) {
    const now = Date.now();
    state.chat = { id: now.toString(36) + Math.random().toString(36).slice(2, 6), title: "", created: now, updated: now, messages: [] };
    if (state.space) state.chat.space = state.space;
    state.chats.push(state.chat);
  }
  const chat = state.chat;
  if (!chat.title) chat.title = (text.trim() || "📷").replace(/\s+/g, " ").slice(0, 48);
  chat.messages.push({ role: "user", content: text, images });
  renderMessages();
  renderTitle();
  renderSpace();
  await answer(chat.messages.length);
}
// The page shows a complete page or picture live beside the chat: the model is told to give one whole file.
const ARTIFACTS = "When asked for a web page, an app, a game, a chart or a drawing, give one complete self-contained HTML file "
  + "(or SVG) in a single code block: it is shown live beside the chat. Keep scripts and styles inside the file, without "
  + "links to other sites: the computer may be offline.";
function apiMessages(messages, web, sources) {
  const system = [CFG.system, ARTIFACTS, web ? webSystem() : "", sources ? sourcesSystem(sources) : ""].filter(Boolean).join("\n\n");
  const out = system ? [{ role: "system", content: system }] : [];
  for (const m of messages) {
    if (m.role === "user" && m.images && m.images.length) {
      out.push({ role: "user", content: [
        ...(m.content ? [{ type: "text", text: m.content }] : []),
        ...m.images.map((url) => ({ type: "image_url", image_url: { url } })),
      ] });
    } else if (m.content) {
      out.push({ role: m.role, content: m.content });
    }
  }
  return out;
}
async function answer(at) {
  const chat = state.chat;
  chat.messages.length = at;
  let model = $("model").value;
  if (chat.messages.some((m) => m.images && m.images.length)) {
    const photo = photoModel(model);
    if (!photo) { note(T.noPhoto); }
    else if (photo !== model) { model = photo; $("model").value = photo; note(say("photoModel", { m: photo })); }
  }
  const m = { role: "assistant", content: "", reasoning: "", done: false, model };
  chat.messages.push(m);
  const box = $("messages");
  const view = messageView(m, at);
  box.append(view);
  box.scrollTop = box.scrollHeight;
  const control = new AbortController();
  state.busy = control;
  busy(true);
  let drawn = 0;
  const draw = () => {
    if (drawn) return;
    drawn = requestAnimationFrame(() => {
      drawn = 0;
      const near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
      fillMessage(view, m, at);
      if (near) box.scrollTop = box.scrollHeight;
    });
  };
  try {
    const web = state.web;
    // A conversation of a workspace: the pieces of its documents closest to the question, the last two questions
    // together so that "and in the second chapter?" is found too.
    if (chat.space) {
      if (!CFG.embed) throw new Error(T.docNoServer);
      const asked = chat.messages.slice(0, at).filter((x) => x.role === "user").slice(-2).map((x) => x.content);
      m.sources = await findPieces(chat.space, asked.join("\n"));
      draw();
    }
    const history = apiMessages(chat.messages.slice(0, at), web, m.sources);
    for (let round = 1; ; round++) {
      const body = { model, messages: history, stream: true };
      if (web && round < ROUNDS) body.tools = TOOLS;
      const calls = await stream(body, m, draw, control.signal);
      if (!calls.length || round >= ROUNDS) break;
      // The model's calls, then their results: for the model only, the person sees the steps.
      history.push({ role: "assistant", content: m.content, tool_calls: calls });
      m.content = "";
      for (const call of calls) {
        const done = await runTool(call, control.signal);
        (m.steps = m.steps || []).push(done.step);
        history.push({ role: "tool", tool_call_id: call.id, content: done.text });
        draw();
      }
    }
    splitThinking(m);
  } catch (e) {
    if (e.name === "AbortError") m.error = T.stopped;
    else m.error = e.message;
  }
  m.done = true;
  if (state.busy === control) state.busy = null;
  busy(false);
  chat.updated = Date.now();
  await store.put(chat);
  if (state.chat === chat) {
    cancelAnimationFrame(drawn);
    fillMessage(view, m, at);
    // A new page or picture opens by itself, as at Claude; an open panel follows the newest one.
    const cards = view.querySelectorAll(".card");
    if (cards.length) openArtifact(cards[cards.length - 1].artifact);
    else if (panel.shown) renderPanel();
  }
  renderList();
}
// One streamed reply of llama-server: text and thinking into m, the tool calls it asked for returned.
async function stream(body, m, draw, signal) {
  const r = await fetch("/v1/chat/completions", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal,
  });
  if (!r.ok) {
    const text = await r.text();
    let message = text;
    try { message = JSON.parse(text).error.message; } catch { /* the plain text */ }
    throw new Error(message || r.status + " " + r.statusText);
  }
  const calls = [];
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    rest += decoder.decode(value, { stream: true });
    const lines = rest.split("\n");
    rest = lines.pop();
    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (!data || data === "[DONE]") continue;
      const chunk = JSON.parse(data);
      const delta = (chunk.choices && chunk.choices[0] && chunk.choices[0].delta) || {};
      if (delta.reasoning_content) m.reasoning += delta.reasoning_content;
      if (delta.content) m.content += delta.content;
      for (const t of delta.tool_calls || []) {
        const call = (calls[t.index || 0] = calls[t.index || 0] || { id: "", type: "function", function: { name: "", arguments: "" } });
        if (t.id) call.id = t.id;
        if (t.function && t.function.name) call.function.name += t.function.name;
        if (t.function && t.function.arguments) call.function.arguments += t.function.arguments;
      }
      if (chunk.timings && chunk.timings.predicted_n) {
        m.stats = { n: chunk.timings.predicted_n, s: chunk.timings.predicted_per_second.toFixed(1) };
      }
      draw();
    }
  }
  return calls.filter(Boolean).map((c, i) => ({ ...c, id: c.id || "call" + i }));
}
// A model whose thinking came inside the text (<think>…</think>) rather than apart.
function splitThinking(m) {
  const found = m.content.match(/^\s*<think>([\s\S]*?)<\/think>\s*/);
  if (found) { m.reasoning += found[1]; m.content = m.content.slice(found[0].length); }
}
function busy(on) {
  $("send").hidden = on;
  $("stop").hidden = !on;
}

// Photos: the clip, a paste or a drop; kept as data URLs with the message.
function addImages(files) {
  for (const f of files) {
    if (!f.type.startsWith("image/")) continue;
    const r = new FileReader();
    r.onload = () => { state.images.push(r.result); renderAttached(); };
    r.readAsDataURL(f);
  }
}
function renderAttached() {
  const box = $("attached");
  box.textContent = "";
  state.images.forEach((src, i) => {
    const f = el("figure");
    const img = el("img");
    img.src = src;
    const x = el("button", "", "✕");
    x.type = "button";
    x.onclick = () => { state.images.splice(i, 1); renderAttached(); };
    f.append(img, x);
    box.append(f);
  });
}

// The theme: as the system, light or dark.
function applyTheme(theme) {
  localStorage.setItem("imurd.theme", theme);
  if (theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  $("code-light").media = theme === "auto" ? "(prefers-color-scheme: light)" : theme === "light" ? "all" : "not all";
  $("code-dark").media = theme === "auto" ? "(prefers-color-scheme: dark)" : theme === "dark" ? "all" : "not all";
  $("theme").textContent = T.theme[theme];
}

async function start() {
  document.documentElement.lang = CFG.lang;
  $("brand").textContent = T.brand;
  $("new-chat").textContent = T.new;
  $("search").placeholder = T.search;
  $("hello").textContent = T.hello;
  $("input").placeholder = T.ask;
  $("attach").title = T.attach;
  $("hide-side").title = T.hide;
  $("show-side").title = T.show;
  $("send").title = T.send;
  $("art-view").textContent = T.view;
  $("art-code").textContent = T.code;
  for (const [id, key] of [["art-copy", "copy"], ["art-save", "save"], ["art-close", "close"], ["art-prev", "prev"], ["art-next", "next"]]) $(id).title = T[key];
  $("art-view").onclick = () => { panel.tab = "view"; renderPanel(); };
  $("art-code").onclick = () => { panel.tab = "code"; renderPanel(); };
  $("art-close").onclick = closePanel;
  $("art-copy").onclick = () => panel.shown && copyText(panel.shown.text, $("art-copy"));
  $("art-save").onclick = () => panel.shown && saveArtifact(panel.shown);
  const step = (by) => {
    const list = allArtifacts();
    const at = list.findIndex((x) => x.text === panel.shown.text);
    if (list[at + by]) openArtifact(list[at + by], list[at + by].kind === "code" ? "code" : panel.tab);
  };
  $("art-prev").onclick = () => step(-1);
  $("art-next").onclick = () => step(1);
  $("stop").title = T.stop;
  applyTheme(localStorage.getItem("imurd.theme") || "auto");
  $("theme").onclick = () => {
    const order = ["auto", "light", "dark"];
    applyTheme(order[(order.indexOf(localStorage.getItem("imurd.theme") || "auto") + 1) % 3]);
  };
  const side = (hidden) => { $("app").classList.toggle("no-side", hidden); localStorage.setItem("imurd.side", hidden ? "hidden" : ""); };
  side(localStorage.getItem("imurd.side") === "hidden");
  $("hide-side").onclick = () => side(true);
  $("show-side").onclick = () => side(false);
  $("new-chat").onclick = () => openChat(null);
  $("search").oninput = renderList;
  $("model").onchange = () => localStorage.setItem("imurd.model", $("model").value);
  // The web switch: imurd's web option gives the first value, then the person's own choice in this browser.
  const kept = localStorage.getItem("imurd.web");
  if (kept) state.web = kept === "on";
  const web = (on) => {
    state.web = on;
    $("web").classList.toggle("on", on);
    $("web").title = on ? T.webOn : T.webOff;
    $("web").setAttribute("aria-pressed", on);
  };
  $("web").textContent = "🌐 " + T.web;
  web(state.web);
  note();
  $("web").onclick = () => { web(!state.web); localStorage.setItem("imurd.web", state.web ? "on" : "off"); note(); };
  const input = $("input");
  const grow = () => { input.style.height = "auto"; input.style.height = input.scrollHeight + "px"; };
  input.oninput = grow;
  input.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
  };
  $("composer").onsubmit = (e) => {
    e.preventDefault();
    if (state.busy) return;
    const text = input.value;
    input.value = "";
    grow();
    send(text);
  };
  $("stop").onclick = () => state.busy && state.busy.abort();
  $("attach").onclick = () => $("file").click();
  $("file").onchange = () => { addImages($("file").files); $("file").value = ""; };
  input.onpaste = (e) => addImages([...e.clipboardData.files]);
  const form = $("composer");
  document.ondragover = (e) => { e.preventDefault(); form.classList.add("drop"); };
  document.ondragleave = () => form.classList.remove("drop");
  document.ondrop = (e) => {
    e.preventDefault();
    form.classList.remove("drop");
    const files = [...e.dataTransfer.files];
    // Documents dropped on a workspace go into it; pictures are attached to the message as before.
    const space = currentSpace();
    if (space && files.some((f) => !f.type.startsWith("image/"))) addFiles(space, files);
    addImages(files);
  };
  await store.open();
  await setupSpaces();
  state.chats = await store.all();
  // An answer cut by a closed page stays as it was, marked as done.
  for (const c of state.chats) for (const m of c.messages) if (m.role === "assistant") m.done = true;
  renderList();
  openChat(null);
  await loadModels();
}
start();
