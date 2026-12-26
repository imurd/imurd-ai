// The chat of imurd AI: conversations kept in this browser (IndexedDB), answers streamed from llama-server's
// OpenAI API on the same address. No build step and no internet: the libraries are in vendor/.
"use strict";

const CFG = Object.assign({ lang: "ru", system: "", model: "", photo: " (photo)" }, window.IMURD || {});
const TEXT = {
  ru: {
    new: "＋ Новый разговор", search: "Поиск по разговорам", today: "Сегодня", yesterday: "Вчера", week: "За неделю",
    older: "Раньше", hello: "Чем помочь?", ask: "Напишите сообщение…", copy: "Копировать", copied: "Скопировано",
    again: "Ещё раз", edit: "Изменить", save: "Отправить", cancel: "Отмена", rename: "Переименовать",
    remove: "Удалить", sure: "Удалить разговор «{t}»?", title: "Новое название:", think: "Размышления",
    thinking: "Размышляет…", stopped: "Остановлено.", noModels: "Сервер не отвечает: запустите чат из imurd (клавиша c).",
    photoModel: "Для фото выбрана модель {m}.", noPhoto: "Эта модель не читает фото: в imurd нужна модель с файлом mmproj.",
    hint: "Enter — отправить, Shift+Enter — новая строка. Всё работает на этом компьютере.",
    theme: { auto: "Тема: как в системе", light: "Тема: светлая", dark: "Тема: тёмная" },
    tokens: "{n} ток. · {s} ток/с", error: "Ошибка: ", attach: "Прикрепить фото", hide: "Скрыть список",
    show: "Показать список", send: "Отправить", stop: "Остановить",
  },
  en: {
    new: "＋ New chat", search: "Search chats", today: "Today", yesterday: "Yesterday", week: "This week",
    older: "Older", hello: "How can I help?", ask: "Write a message…", copy: "Copy", copied: "Copied",
    again: "Retry", edit: "Edit", save: "Send", cancel: "Cancel", rename: "Rename", remove: "Delete",
    sure: "Delete the chat “{t}”?", title: "New title:", think: "Thinking", thinking: "Thinking…",
    stopped: "Stopped.", noModels: "The server does not answer: open the chat from imurd (key c).",
    photoModel: "Model {m} picked for the photo.", noPhoto: "This model does not read photos: imurd needs a model with its mmproj file.",
    hint: "Enter to send, Shift+Enter for a new line. Everything runs on this computer.",
    theme: { auto: "Theme: system", light: "Theme: light", dark: "Theme: dark" },
    tokens: "{n} tok · {s} tok/s", error: "Error: ", attach: "Attach a photo", hide: "Hide the list",
    show: "Show the list", send: "Send", stop: "Stop",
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

// Storage: one record per conversation.
const store = {
  db: null,
  open() {
    return new Promise((ok, fail) => {
      const r = indexedDB.open("imurd-chat", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("chats", { keyPath: "id" });
      r.onsuccess = () => ok((this.db = r.result));
      r.onerror = () => fail(r.error);
    });
  },
  run(mode, work) {
    return new Promise((ok, fail) => {
      const t = this.db.transaction("chats", mode);
      const r = work(t.objectStore("chats"));
      t.oncomplete = () => ok(r && r.result);
      t.onerror = () => fail(t.error);
    });
  },
  all() { return this.run("readonly", (s) => s.getAll()); },
  put(chat) { return this.run("readwrite", (s) => s.put(chat)); },
  del(id) { return this.run("readwrite", (s) => s.delete(id)); },
};

const state = { chats: [], chat: null, models: [], busy: null, images: [] };

// Markdown: marked, then DOMPurify; links open beside the chat.
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") { node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer"); }
});
function markdown(target, text) {
  target.innerHTML = DOMPurify.sanitize(marked.parse(text || "", { gfm: true }));
  for (const code of target.querySelectorAll("pre > code")) {
    const pre = code.parentElement;
    const lang = ((code.className.match(/language-([\w+#.-]+)/) || [])[1] || "").toLowerCase();
    const box = el("div", "code");
    const bar = el("div", "bar");
    bar.append(el("span", "", lang || "text"));
    const copy = el("button", "", T.copy);
    copy.type = "button";
    copy.onclick = () => copyText(code.textContent, copy);
    bar.append(copy);
    pre.replaceWith(box);
    box.append(bar, pre);
    if (lang && hljs.getLanguage(lang)) hljs.highlightElement(code);
  }
}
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
    row.append(el("span", "", c.title));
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
  document.title = state.chat ? state.chat.title + " · imurd AI" : "imurd AI";
}

// The conversation.
function openChat(chat) {
  if (state.busy) state.busy.abort();
  state.chat = chat;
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
    const body = el("div", "body");
    markdown(body, m.content);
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
function note(text) { $("note").textContent = text || T.hint; }

// Sending and the streamed answer.
async function send(text) {
  const images = state.images.splice(0);
  renderAttached();
  if (!text.trim() && !images.length) return;
  if (!state.chat) {
    const now = Date.now();
    state.chat = { id: now.toString(36) + Math.random().toString(36).slice(2, 6), title: "", created: now, updated: now, messages: [] };
    state.chats.push(state.chat);
  }
  const chat = state.chat;
  if (!chat.title) chat.title = (text.trim() || "📷").replace(/\s+/g, " ").slice(0, 48);
  chat.messages.push({ role: "user", content: text, images });
  renderMessages();
  renderTitle();
  await answer(chat.messages.length);
}
function apiMessages(messages) {
  const out = CFG.system ? [{ role: "system", content: CFG.system }] : [];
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
    const r = await fetch("/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, messages: apiMessages(chat.messages.slice(0, at)), stream: true }),
      signal: control.signal,
    });
    if (!r.ok) {
      const body = await r.text();
      let text = body;
      try { text = JSON.parse(body).error.message; } catch { /* the plain text */ }
      throw new Error(text || r.status + " " + r.statusText);
    }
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
        if (chunk.timings && chunk.timings.predicted_n) {
          m.stats = { n: chunk.timings.predicted_n, s: chunk.timings.predicted_per_second.toFixed(1) };
        }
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
  if (state.chat === chat) { cancelAnimationFrame(drawn); fillMessage(view, m, at); }
  renderList();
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
  $("new-chat").textContent = T.new;
  $("search").placeholder = T.search;
  $("hello").textContent = T.hello;
  $("input").placeholder = T.ask;
  $("attach").title = T.attach;
  $("hide-side").title = T.hide;
  $("show-side").title = T.show;
  $("send").title = T.send;
  $("stop").title = T.stop;
  note();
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
  document.ondrop = (e) => { e.preventDefault(); form.classList.remove("drop"); addImages([...e.dataTransfer.files]); };
  await store.open();
  state.chats = await store.all();
  // An answer cut by a closed page stays as it was, marked as done.
  for (const c of state.chats) for (const m of c.messages) if (m.role === "assistant") m.done = true;
  renderList();
  openChat(null);
  await loadModels();
}
start();
