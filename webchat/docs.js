// Workspaces of the chat: the person's documents, cut into pieces with their vectors, kept in this browser. The vectors
// come from imurd's small embedding server (docsearch.py, CFG.embed); a conversation of a workspace answers from the
// pieces closest to the question, each fact with the number of its piece. Loaded before app.js: its names are used
// here only inside functions.
"use strict";

const PIECE = 1200; // characters of a piece: a paragraph or a few, an article of a law
const OVERLAP = 300; // a short last paragraph also opens the next piece, so a thought cut in two is found whole
const FOUND = 6; // pieces given to the model with a question
const BATCH = 8; // pieces per request to the embedding server
const QUERY = "Instruct: Given a question, retrieve passages of the documents that answer it\nQuery: ";
// An article, a chapter or a section opens a new piece and names the place of the pieces after it.
const HEADING = /^\s*((?:Статья|Глава|Раздел|Часть|Article|Chapter|Section|§)\s*[\dIVXLC]+[\w.-]*)/i;

// Text of the files: plain text, HTML, Word (docx) and PDF (pdf.js, in vendor/).
async function readFile(file) {
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf")) return readPdf(file);
  if (name.endsWith(".docx")) return [{ text: await readDocx(file), where: "" }];
  if (/\.html?$/.test(name)) {
    const doc = new DOMParser().parseFromString(await file.text(), "text/html");
    for (const n of doc.querySelectorAll("script, style, noscript")) n.remove();
    return [{ text: doc.body ? doc.body.innerText || doc.body.textContent : "", where: "" }];
  }
  if (/\.(txt|md|markdown|csv|json|xml|rtf|log|ini|ya?ml)$/.test(name) || file.type.startsWith("text/")) {
    return [{ text: await file.text(), where: "" }];
  }
  throw new Error(say("docUnknown", { f: file.name }));
}
let pdfjs = null;
async function readPdf(file) {
  if (!pdfjs) {
    pdfjs = await import("./vendor/pdf.js");
    pdfjs.GlobalWorkerOptions.workerSrc = "vendor/pdf.worker.js";
  }
  const pdf = await pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise;
  const pages = [];
  for (let i = 1; i <= pdf.numPages; i++) {
    const content = await (await pdf.getPage(i)).getTextContent();
    const text = content.items.map((t) => t.str + (t.hasEOL ? "\n" : "")).join("");
    pages.push({ text, where: say("docPage", { n: i }) });
  }
  if (!pages.some((p) => p.text.trim())) throw new Error(say("docScan", { f: file.name }));
  return pages;
}
// A docx is a zip: its text is in word/document.xml, a paragraph per w:p.
async function readDocx(file) {
  const xml = await unzip(new Uint8Array(await file.arrayBuffer()), "word/document.xml");
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  return [...doc.getElementsByTagNameNS(W, "p")]
    .map((p) => [...p.getElementsByTagNameNS(W, "t")].map((t) => t.textContent).join(""))
    .join("\n\n");
}
async function unzip(bytes, wanted) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error("zip");
  let at = view.getUint32(end + 16, true);
  for (let i = 0, n = view.getUint16(end + 10, true); i < n; i++) {
    const method = view.getUint16(at + 10, true), size = view.getUint32(at + 20, true);
    const nameLength = view.getUint16(at + 28, true), extra = view.getUint16(at + 30, true);
    const comment = view.getUint16(at + 32, true), local = view.getUint32(at + 42, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength));
    if (name === wanted) {
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
      const data = bytes.subarray(start, start + size);
      if (method === 0) return new TextDecoder().decode(data);
      const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
      return await new Response(stream).text();
    }
    at += 46 + nameLength + extra + comment;
  }
  throw new Error("zip: " + wanted);
}

// Pieces: paragraphs gathered up to PIECE characters, a heading starts a new one and names their place.
function cut(sections) {
  const pieces = [];
  for (const section of sections) {
    let place = "", text = "", last = "";
    const flush = () => {
      if (text.trim()) pieces.push({ text: text.trim(), where: [section.where, place].filter(Boolean).join(" · ") });
      text = last.length < OVERLAP ? last : "";
    };
    const paragraphs = section.text.replace(/\r/g, "").split(/\n\s*\n|\n(?=\s*(?:Статья|Глава|Article|Chapter|§)\s)/i);
    for (let p of paragraphs) {
      p = p.replace(/[ \t]+/g, " ").trim();
      if (!p) continue;
      const heading = p.match(HEADING);
      if (heading) { flush(); text = ""; place = heading[1].replace(/\s+/g, " ").replace(/[.:]$/, ""); }
      // A paragraph longer than a piece is cut at the ends of its sentences.
      while (p.length > PIECE * 1.5) {
        const stop = Math.max(p.lastIndexOf(". ", PIECE), PIECE / 2);
        if (text) flush();
        text = p.slice(0, stop + 1);
        last = "";
        flush();
        p = p.slice(stop + 1).trim();
      }
      if (text && text.length + p.length > PIECE) flush();
      text += (text ? "\n\n" : "") + p;
      last = p;
    }
    last = "";
    flush();
  }
  return pieces;
}

async function embed(texts, signal) {
  const r = await fetch(CFG.embed + "/v1/embeddings", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ input: texts, encoding_format: "float" }),
  });
  if (!r.ok) throw new Error(say("docServer") + " " + r.status);
  const data = (await r.json()).data;
  return data.sort((a, b) => a.index - b.index).map((d) => unit(d.embedding));
}
function unit(v) {
  const out = Float32Array.from(v);
  let n = 0;
  for (const x of out) n += x * x;
  n = Math.sqrt(n) || 1;
  for (let i = 0; i < out.length; i++) out[i] /= n;
  return out;
}

// The workspaces and their pieces, read once per workspace.
const spaces = { list: [], pieces: new Map(), busy: false };
async function spacePieces(id) {
  if (!spaces.pieces.has(id)) spaces.pieces.set(id, await store.index("pieces", "space", id));
  return spaces.pieces.get(id);
}
async function addFiles(space, files) {
  if (spaces.busy) return;
  if (!CFG.embed) { spaceNote(T.docNoServer); return; }
  spaces.busy = true;
  const list = [...files].filter((f) => !f.type.startsWith("image/"));
  const failed = [];
  try {
    for (const [i, file] of list.entries()) {
      spaceNote(say("docReading", { i: i + 1, n: list.length, f: file.name }));
      const name = file.webkitRelativePath || file.name;
      const same = space.docs.find((d) => d.name === name);
      if (same && same.size === file.size && same.modified === file.lastModified) continue;
      let pieces;
      try { pieces = cut(await readFile(file)); } catch (e) { failed.push(file.name + ": " + e.message); continue; }
      if (!pieces.length) { failed.push(say("docEmpty", { f: file.name })); continue; }
      const doc = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), name, size: file.size,
        modified: file.lastModified, pieces: pieces.length, added: Date.now() };
      const records = [];
      for (let at = 0; at < pieces.length; at += BATCH) {
        spaceNote(say("docIndexing", { i: i + 1, n: list.length, f: file.name, p: Math.min(at + BATCH, pieces.length), all: pieces.length }));
        const vectors = await embed(pieces.slice(at, at + BATCH).map((p) => p.text));
        vectors.forEach((vec, k) => {
          const p = pieces[at + k];
          records.push({ id: doc.id + ":" + (at + k), space: space.id, doc: doc.id, n: at + k, text: p.text, where: p.where, vec });
        });
      }
      // A changed file replaces its older pieces.
      if (same) await removeDoc(space, same, true);
      await store.putAll("pieces", records);
      space.docs.push(doc);
      space.updated = Date.now();
      await store.put(space, "spaces");
      spaces.pieces.delete(space.id);
      renderSpace();
    }
    spaceNote(failed.length ? T.docFailed + " " + failed.join("; ") : say("docReady", { n: space.docs.length }));
  } catch (e) {
    spaceNote(T.error + e.message + (/fetch|network/i.test(e.message) ? " " + T.docNoServer : ""));
  } finally {
    spaces.busy = false;
    renderSpace();
  }
}
async function removeDoc(space, doc, quiet) {
  if (!quiet && !confirm(say("docRemove", { f: doc.name }))) return;
  const pieces = await store.index("pieces", "space", space.id);
  await store.delAll("pieces", pieces.filter((p) => p.doc === doc.id).map((p) => p.id));
  space.docs = space.docs.filter((d) => d.id !== doc.id);
  await store.put(space, "spaces");
  spaces.pieces.delete(space.id);
  if (!quiet) renderSpace();
}

// The pieces closest to the question: the cosine of the vectors, and a little for the words of the question found
// as they are (an article's number, a name), which vectors alone miss.
async function findPieces(spaceId, question) {
  const pieces = await spacePieces(spaceId);
  if (!pieces.length) return [];
  const [q] = await embed([QUERY + question]);
  const words = [...new Set(question.toLowerCase().match(/[\p{L}\d]{4,}|\d+/gu) || [])];
  const scored = pieces.map((p) => {
    let s = 0;
    for (let i = 0; i < q.length; i++) s += q[i] * p.vec[i];
    if (words.length) {
      const text = (p.where + " " + p.text).toLowerCase();
      s += 0.08 * (words.filter((w) => text.includes(w)).length / words.length);
    }
    return { p, s };
  });
  scored.sort((a, b) => b.s - a.s);
  const space = spaces.list.find((s) => s.id === spaceId);
  return scored.slice(0, FOUND).map(({ p, s }, i) => ({
    n: i + 1, doc: (space && (space.docs.find((d) => d.id === p.doc) || {}).name) || "?", where: p.where, text: p.text,
    score: Math.round(s * 100) / 100,
  }));
}
function sourcesSystem(sources) {
  return "Answer only from the fragments of the person's documents below. After each fact put the number of its "
    + "fragment in square brackets, like [2]. If the fragments do not hold the answer, say plainly that the documents "
    + "do not answer it, and do not answer from your own knowledge. Quote the exact words when they matter.\n\n"
    + sources.map((s) => "[" + s.n + "] " + s.doc + (s.where ? " — " + s.where : "") + "\n" + s.text).join("\n\n");
}

// What the answer was given: folded above it, each piece opens in the panel.
function sourcesView(sources) {
  const d = el("details", "steps");
  d.append(el("summary", "", say("docSources", { n: sources.length })));
  for (const s of sources) {
    const row = el("div", "step source");
    const a = el("a", "", "[" + s.n + "] " + s.doc + (s.where ? " · " + s.where : ""));
    a.href = "#";
    a.onclick = (e) => { e.preventDefault(); openSource(s); };
    row.append(a, el("div", "what", s.text.slice(0, 160) + (s.text.length > 160 ? "…" : "")));
    d.append(row);
  }
  return d;
}
function openSource(s) {
  openArtifact({ kind: "source", lang: "", title: "[" + s.n + "] " + s.doc + (s.where ? " · " + s.where : ""), text: s.text });
}
// [2] in the answer becomes a button that opens its piece.
function linkCitations(body, sources) {
  if (!sources || !sources.length) return;
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) if (/\[\d+(?:\s*,\s*\d+)*\]/.test(walker.currentNode.textContent) && !walker.currentNode.parentElement.closest("code, pre")) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const frag = document.createDocumentFragment();
    let rest = node.textContent;
    for (let m; (m = rest.match(/\[(\d+(?:\s*,\s*\d+)*)\]/));) {
      frag.append(rest.slice(0, m.index));
      for (const n of m[1].split(/\s*,\s*/)) {
        const s = sources.find((x) => x.n === Number(n));
        if (!s) { frag.append("[" + n + "]"); continue; }
        const b = el("button", "cite", n);
        b.type = "button";
        b.title = s.doc + (s.where ? " · " + s.where : "");
        b.onclick = () => openSource(s);
        frag.append(b);
      }
      rest = rest.slice(m.index + m[0].length);
    }
    frag.append(rest);
    node.replaceWith(frag);
  }
}

// The sidebar's workspaces and the page of one: its documents, its conversations, the field to ask.
function renderSpaces() {
  const box = $("spaces");
  box.textContent = "";
  for (const s of [...spaces.list].sort((a, b) => b.updated - a.updated)) {
    const row = el("div", "chat space" + (state.space === s.id ? " on" : ""));
    row.append(el("span", "", "📁 " + s.name));
    const rename = el("button", "", "✎");
    rename.title = T.rename;
    rename.onclick = async (e) => {
      e.stopPropagation();
      const t = prompt(T.spaceName, s.name);
      if (t && t.trim()) { s.name = t.trim(); await store.put(s, "spaces"); renderSpaces(); renderSpace(); renderList(); }
    };
    const remove = el("button", "", "✕");
    remove.title = T.remove;
    remove.onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(say("spaceRemove", { t: s.name }))) return;
      const pieces = await store.index("pieces", "space", s.id);
      await store.delAll("pieces", pieces.map((p) => p.id));
      await store.del(s.id, "spaces");
      spaces.list = spaces.list.filter((x) => x.id !== s.id);
      spaces.pieces.delete(s.id);
      // Its conversations stay, as ordinary ones.
      for (const c of state.chats.filter((c) => c.space === s.id)) { delete c.space; await store.put(c); }
      if (state.space === s.id) openSpace(null);
      renderSpaces();
      renderList();
    };
    row.append(rename, remove);
    row.onclick = () => openSpace(s.id);
    box.append(row);
  }
}
async function newSpace() {
  const name = prompt(T.spaceName, T.spaceDefault);
  if (!name || !name.trim()) return;
  const now = Date.now();
  const s = { id: "s" + now.toString(36), name: name.trim(), created: now, updated: now, docs: [] };
  spaces.list.push(s);
  await store.put(s, "spaces");
  openSpace(s.id);
}
function openSpace(id) {
  if (state.busy) state.busy.abort();
  closePanel();
  if (!spaces.busy) spaceNote("");
  state.space = id;
  state.chat = null;
  renderSpaces();
  renderSpace();
  renderMessages();
  renderList();
  renderTitle();
  $("input").focus();
}
function currentSpace() {
  const id = state.chat ? state.chat.space : state.space;
  return id ? spaces.list.find((s) => s.id === id) || null : null;
}
function renderSpace() {
  const s = state.chat ? null : currentSpace();
  $("main").classList.toggle("in-space", !!s);
  $("space").hidden = !s;
  const tag = $("space-tag");
  const owner = currentSpace();
  tag.hidden = !owner;
  if (owner) {
    tag.textContent = "📁 " + owner.name;
    tag.onclick = () => openSpace(owner.id);
  }
  if (!s) return;
  $("space-name").textContent = s.name;
  const docs = $("space-docs");
  docs.textContent = "";
  for (const d of [...s.docs].sort((a, b) => a.name.localeCompare(b.name))) {
    const row = el("div", "doc-row");
    row.append(el("span", "", d.name), el("small", "", say("docPieces", { n: d.pieces })));
    const x = el("button", "", "✕");
    x.title = T.remove;
    x.onclick = () => removeDoc(s, d);
    row.append(x);
    docs.append(row);
  }
  if (!s.docs.length) docs.append(el("p", "muted", T.docNone));
  const chats = $("space-chats");
  chats.textContent = "";
  for (const c of state.chats.filter((c) => c.space === s.id).sort((a, b) => b.updated - a.updated)) {
    const row = el("div", "chat");
    row.append(el("span", "", c.title));
    row.onclick = () => openChat(c);
    chats.append(row);
  }
  if (!CFG.embed) spaceNote(T.docNoServer);
  $("space-add").disabled = $("space-folder").disabled = spaces.busy || !CFG.embed;
}
function spaceNote(text) { $("space-note").textContent = text || ""; }

async function setupSpaces() {
  $("spaces-title").textContent = T.spaces;
  $("new-space").title = T.spaceNew;
  $("new-space").onclick = newSpace;
  $("space-add").textContent = T.docAdd;
  $("space-folder").textContent = T.docFolder;
  $("space-docs-title").textContent = T.docs;
  $("space-chats-title").textContent = T.spaceChats;
  $("space-hint").textContent = T.spaceHint;
  $("space-add").onclick = () => $("space-files").click();
  $("space-folder").onclick = () => $("space-dir").click();
  for (const id of ["space-files", "space-dir"]) {
    $(id).onchange = () => { const s = currentSpace(); if (s) addFiles(s, $(id).files); $(id).value = ""; };
  }
  spaces.list = await store.all("spaces");
}
