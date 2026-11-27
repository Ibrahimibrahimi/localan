const $ = s => document.querySelector(s);
const L = window.LANSHARE;
let state = { files: [], posts: [], users: [], folders: [], tags: [], file_tags: [],
  reactions: [], comments: [], messages: [], link_meta: [], unseen: { file: [], post: [] }, me: {} };
let filter = { q: "", folder: null, tag: null, unseen: false };
let selected = new Set();
let lightList = [], lightAt = 0, commentTarget = null, busy = false;

const esc = s => { const d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; };
const attr = s => esc(s).replace(/"/g, "&quot;").replace(/'/g, "&#39;");
const size = n => n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB"
  : n < 1073741824 ? (n / 1048576).toFixed(1) + " MB" : (n / 1073741824).toFixed(2) + " GB";
const ago = iso => { const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "just now"; if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago"; return new Date(iso).toLocaleDateString(); };
const icon = n => { const e = n.split(".").pop().toLowerCase();
  if (["png", "jpg", "jpeg", "gif", "webp", "svg"].includes(e)) return "🖼️";
  if (["mp4", "mov", "mkv", "webm"].includes(e)) return "🎬";
  if (["mp3", "wav", "flac", "m4a", "ogg"].includes(e)) return "🎵";
  if (["zip", "rar", "7z", "tar", "gz"].includes(e)) return "🗜️";
  if (["pdf", "doc", "docx", "txt", "md"].includes(e)) return "📄";
  return "📦"; };
const imageFile = f => /\.(png|jpe?g|gif|webp)$/i.test(f.name);
const inlineFile = f => /\.(png|jpe?g|gif|webp|pdf|mp3|wav|m4a|ogg|mp4|webm|mov)$/i.test(f.name);
const safeUrl = u => { try { const x = new URL(u, location.origin);
  return ["http:", "https:"].includes(x.protocol) ? x.href : "#"; } catch { return "#"; } };
const tagsFor = fid => state.file_tags.filter(t => t.file_id === fid).map(t => t.name);
const userById = id => state.users.find(u => u.id === id);

function toast(msg, type = "info") {
  const t = document.createElement("div");
  t.className = `alert alert-${type} text-sm py-2 shadow`; t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), 3500);
}
const canDelete = o => state.me.admin || state.me.id === o;

async function api(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (opts.method && !["GET", "HEAD"].includes(opts.method)) headers["X-CSRF-Token"] = L.csrf;
  opts.headers = headers;
  const r = await fetch(url, opts);
  let j = {};
  try { j = await r.json(); } catch {}
  if (r.status === 401) { location.href = "/login"; return null; }
  if (!r.ok) { toast(j.error || "Something went wrong.", "error"); return null; }
  return j;
}
const jsonPost = (url, method, data) => api(url, { method,
  headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

async function refresh() {
  const j = await api("/api/state");
  if (!j) return;
  state = Object.assign(state, j);
  const box = $("#clipboardBox");
  if (box.value !== state.clipboard && document.activeElement !== box) box.value = state.clipboard;
  render();
}

function render() {
  renderRecipientPickers();
  renderFilters();
  renderFiles();
  renderPosts();
  renderChat();
  renderPeople();
  renderShares();
  const meter = $("#navAvatar");
  if (meter) meter.style.background = state.me.avatar_color || "#2f5bea";
}

function renderPeople() {
  $("#peopleBadge").textContent = `${state.users.length} ${state.users.length === 1 ? "person" : "people"}`;
  $("#peopleTip").dataset.tip = state.users.map(u => u.username).join(", ");
}

function renderRecipientPickers() {
  for (const id of ["uploadRecipients", "postRecipients"]) {
    const select = $("#" + id);
    if (!select) continue;
    select.innerHTML = state.users.filter(u => u.id !== state.me.id)
      .map(u => `<option value="${u.id}">${esc(u.username)}</option>`).join("");
  }
}

function renderFilters() {
  const chips = [`<button class="btn btn-xs ${!filter.folder && !filter.tag && !filter.unseen ? "btn-primary" : "btn-ghost"}" data-act="all">All</button>`];
  if (state.unseen.file.length || state.unseen.post.length)
    chips.push(`<button class="btn btn-xs ${filter.unseen ? "btn-warning" : "btn-ghost"}" data-act="unseen">New</button>`);
  chips.push(...state.folders.map(f => `<button class="btn btn-xs ${filter.folder === f.id ? "btn-primary" : "btn-ghost"}" data-act="folder" data-id="${f.id}">📁 ${esc(f.name)}</button>`));
  chips.push(...state.tags.map(t => `<button class="btn btn-xs ${filter.tag === t.id ? "btn-secondary" : "btn-ghost"}" data-act="tag" data-id="${t.id}">#${esc(t.name)}</button>`));
  $("#filterChips").innerHTML = chips.join("");
}

function visibleFiles() {
  const q = filter.q.toLowerCase();
  return state.files.filter(f => (!q || f.name.toLowerCase().includes(q))
    && (!filter.folder || f.folder_id === filter.folder)
    && (!filter.tag || tagsFor(f.id).some(n => n.toLowerCase() === (state.tags.find(t => t.id === filter.tag) || {}).name?.toLowerCase()))
    && (!filter.unseen || state.unseen.file.includes(f.id)));
}

const menu = (id, kind, row) => `<details class="dropdown dropdown-end">
  <summary class="btn btn-xs btn-ghost">⋯</summary>
  <ul class="dropdown-content menu z-20 bg-base-100 rounded-box shadow border border-base-300 w-52 p-2 text-sm">
    ${kind === "file" ? `<li><button data-act="rename" data-kind="${kind}" data-id="${id}">Rename</button></li>
    <li><button data-act="folder" data-kind="${kind}" data-id="${id}">Move to folder…</button></li>
    <li><button data-act="tags" data-id="${id}">Edit tags…</button></li>` : ""}
    <li><button data-act="visibility" data-kind="${kind}" data-id="${id}">Set visibility…</button></li>
    ${kind === "post" ? `<li><button data-act="pin" data-id="${id}">${row.pinned ? "Unpin" : "Pin"}</button></li>` : ""}
    <li><button data-act="share" data-kind="${kind}" data-id="${id}">Create guest link</button></li>
    <li><button class="text-error" data-act="delete" data-kind="${kind}" data-id="${id}">Delete</button></li>
  </ul></details>`;

function reactionsHtml(kind, id) {
  const mine = state.reactions.filter(r => r.item_type === kind && r.item_id === id);
  return `<button class="btn btn-xs btn-ghost" data-act="react" data-kind="${kind}" data-id="${id}" title="Like">👍 ${mine.length || ""}</button>`;
}

function renderFiles() {
  const files = visibleFiles();
  $("#fileCount").textContent = state.files.length;
  $("#files").innerHTML = files.length ? files.map(f => `
    <li class="flex items-center gap-3 py-3">
      <input type="checkbox" class="checkbox checkbox-sm file-check" data-check="${f.id}" ${selected.has(f.id) ? "checked" : ""}>
      ${imageFile(f) ? `<img src="/thumb/${f.id}.jpg" class="w-12 h-12 object-cover rounded-lg" alt="">` : `<span class="text-2xl">${icon(f.name)}</span>`}
      <div class="flex-1 min-w-0">
        <div class="flex items-center gap-1 flex-wrap">
          <a href="/files/${f.id}" class="font-medium truncate hover:text-primary">${esc(f.name)}</a>
          ${state.unseen.file.includes(f.id) ? '<span class="badge badge-warning badge-xs">new</span>' : ""}
        </div>
        <p class="text-xs text-slate-500">${size(f.size)} · ${esc(f.owner)} · ${ago(f.created)} · ${f.downloads || 0} downloads${f.folder && state.folders.some(x => x.id === f.folder_id) ? " · 📁 " + esc(f.folder) : ""}</p>
        <p class="text-xs flex flex-wrap gap-1 mt-1">${tagsFor(f.id).map(t => `<span class="badge badge-ghost badge-xs">#${esc(t)}</span>`).join("")}
          ${f.visibility !== "public" ? `<span class="badge badge-info badge-xs">${esc(f.visibility)}</span>` : ""}</p>
      </div>
      <div class="flex items-center gap-1">
        ${inlineFile(f) ? `<button class="btn btn-sm btn-ghost" data-act="preview" data-id="${f.id}" title="Preview">👁</button>` : ""}
        <a href="/files/${f.id}" class="btn btn-sm btn-ghost" title="Download">⬇</a>
        ${reactionsHtml("file", f.id)}
        <button class="btn btn-xs btn-ghost" data-act="comments" data-kind="file" data-id="${f.id}">💬 ${state.comments.filter(c => c.item_type === "file" && c.item_id === f.id).length || ""}</button>
        ${canDelete(f.owner_id) ? menu(f.id, "file", f) : ""}
      </div>
    </li>`).join("") : `<li class="py-8 text-center text-slate-500 text-sm">${state.files.length ? "Nothing matches these filters." : "No files yet. Drop one above to get started."}</li>`;
  const count = selected.size;
  $("#bulkBar").classList.toggle("hidden", !count);
  $("#bulkCount").textContent = `${count} selected`;
}

function postBody(p) {
  const meta = state.link_meta.find(m => m.url === p.body);
  if (p.kind === "link") {
    const card = meta && (meta.title || meta.image) ? `<div class="flex gap-2 items-center">
      ${meta.image ? `<img src="${attr(safeUrl(meta.image))}" class="w-14 h-14 object-cover rounded" alt="" onerror="this.remove()">` : ""}
      <div><div class="font-medium">${esc(meta.title || p.body)}</div><div class="text-xs text-slate-500 line-clamp-2">${esc(meta.description || "")}</div></div></div>` : esc(p.body);
    return `<a href="${attr(safeUrl(p.body))}" target="_blank" rel="noopener noreferrer" class="link link-primary break-all block">${card}</a>`;
  }
  if (p.kind === "code") return `<pre><code>${esc(p.body)}</code></pre>`;
  if (p.kind === "markdown") return `<div class="prose prose-sm max-w-none">${p.html || ""}</div>`;
  return `<p class="whitespace-pre-wrap break-words">${esc(p.body)}</p>`;
}

function renderPosts() {
  const posts = state.posts.filter(p => !filter.unseen || state.unseen.post.includes(p.id));
  $("#posts").innerHTML = posts.length ? posts.map(p => `
    <article class="card bg-base-100 border border-base-300 ${p.pinned ? "border-l-4 border-l-warning" : ""}">
      <div class="card-body p-4 gap-2">
        <div class="flex items-center gap-2 text-xs text-slate-500 flex-wrap">
          ${p.pinned ? '<span class="badge badge-warning badge-sm">pinned</span>' : ""}
          <span class="badge ${p.kind === "link" ? "badge-info" : "badge-ghost"} badge-sm">${esc(p.kind)}</span>
          <span class="flex-1">${esc(p.owner)} · ${ago(p.created)}</span>
          ${state.unseen.post.includes(p.id) ? '<span class="badge badge-warning badge-xs">new</span>' : ""}
          <button class="btn btn-xs btn-ghost" data-act="copy" data-id="${p.id}">Copy</button>
          ${reactionsHtml("post", p.id)}
          <button class="btn btn-xs btn-ghost" data-act="comments" data-kind="post" data-id="${p.id}">💬 ${state.comments.filter(c => c.item_type === "post" && c.item_id === p.id).length || ""}</button>
          ${canDelete(p.owner_id) ? menu(p.id, "post", p) : ""}
        </div>
        <div class="text-sm break-words">${postBody(p)}</div>
      </div>
    </article>`).join("") : `<div class="text-center text-slate-500 text-sm py-6">Nothing shared yet.</div>`;
  document.querySelectorAll("#posts pre code").forEach(el => {
    const highlighted = hljs.highlightAuto(el.textContent);
    el.innerHTML = highlighted.value; el.classList.add("hljs");
  });
}

function appendChat(m) {
  const list = $("#chat");
  const empty = list.querySelector(".chat-empty"); if (empty) empty.remove();
  const li = document.createElement("li");
  li.innerHTML = `<span class="font-semibold text-primary">${esc(m.username || userById(m.user_id)?.username || "?")}</span>: ${esc(m.body)} <span class="text-xs text-slate-400">${ago(m.created)}</span>`;
  list.appendChild(li);
  list.scrollTop = list.scrollHeight;
  while (list.children.length > 100) list.removeChild(list.firstChild);
}
function renderChat() {
  const list = $("#chat");
  list.innerHTML = state.messages.length ? "" : '<li class="chat-empty text-slate-500">No messages yet.</li>';
  [...state.messages].reverse().forEach(appendChat);
}

async function renderShares() {
  const j = await api("/api/shares"); if (!j) return;
  $("#shareList").innerHTML = j.shares.length ? j.shares.map(s => `
    <li class="flex items-center gap-2 py-1">
      <a class="link link-primary truncate flex-1" href="${attr(location.origin + "/s/" + s.token)}" target="_blank" rel="noopener">${esc(s.label)}</a>
      <span class="text-xs text-slate-400">${s.downloads || 0}</span>
      <button class="btn btn-xs btn-ghost" data-act="copy-link" data-token="${attr(s.token)}">Copy</button>
      <button class="btn btn-xs btn-ghost text-error" data-act="delete-share" data-token="${attr(s.token)}">✕</button>
    </li>`).join("") : '<li class="text-slate-500">No guest links yet.</li>';
}

function progress(label) {
  const wrap = document.createElement("div");
  wrap.className = "text-left";
  wrap.innerHTML = `<div class="flex justify-between text-xs mb-1"><span>${esc(label)}</span><span class="pct">0%</span></div>
    <progress class="progress progress-primary w-full h-2" value="0" max="100"></progress>`;
  $("#uploadStatus").appendChild(wrap);
  return { bar: wrap.querySelector("progress"), pct: wrap.querySelector(".pct"), done: () => wrap.remove() };
}

async function uploadSimple(files) {
  const data = new FormData();
  files.forEach(f => data.append("files", f));
  const folder = $("#uploadFolder").value, expires = $("#uploadExpiry").value, visibility = $("#uploadVisibility").value;
  if (folder) data.append("folder_id", folder);
  if (expires) data.append("expires", expires);
  data.append("visibility", visibility);
  const recipients = $("#uploadRecipients");
  if (visibility === "selected") [...recipients.selectedOptions].forEach(o => data.append("recipients", o.value));
  const p = progress(`${files.length} file(s)`);
  const r = await fetch("/api/files", { method: "POST", headers: { "X-CSRF-Token": L.csrf }, body: data });
  p.done();
  if (!r.ok) toast("Upload failed.", "error");
  else toast(`Shared ${files.length} file(s)`, "success");
}

async function uploadChunked(file) {
  const key = `lanshare:upload:${file.name}:${file.size}`;
  const p = progress(file.name + " (large file)");
  let sid = sessionStorage.getItem(key);
  try {
    let init = await jsonPost("/api/uploads/init", "POST", { name: file.name, size: file.size,
      folder_id: $("#uploadFolder").value || null, expires: $("#uploadExpiry").value || null,
      session_id: sid });
    if (!init) return;
    sid = init.id; sessionStorage.setItem(key, sid);
    let offset = init.offset;
    while (offset < file.size) {
      const chunk = file.slice(offset, offset + init.chunk_size);
      const res = await fetch(`/api/uploads/${encodeURIComponent(sid)}`, { method: "PUT",
        headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": L.csrf }, body: chunk });
      if (!res.ok) throw new Error("chunk failed at " + offset);
      const j = await res.json();
      offset = j.received;
      const pct = Math.round(offset / file.size * 100);
      p.bar.value = pct; p.pct.textContent = pct + "%";
    }
    const done = await jsonPost(`/api/uploads/${encodeURIComponent(sid)}/complete`, "POST", {});
    if (done) { sessionStorage.removeItem(key); toast(`${file.name} shared`, "success"); }
  } catch (e) {
    toast(`Upload paused: ${file.name}. Drop it again to resume.`, "error");
  } finally { p.done(); }
}

async function uploadFiles(list) {
  if (!list || !list.length || busy) return;
  busy = true;
  const files = [...list];
  for (const f of files) {
    if (f.size > 20 * 1024 * 1024) await uploadChunked(f);
    else await uploadSimple([f]);
  }
  busy = false;
  refresh();
}

async function sharePost() {
  const body = $("#postBody").value.trim(); if (!body) return;
  const data = { body, kind: $("#postKind").value, expires: $("#postExpiry").value,
    visibility: $("#postVisibility").value, recipients: [...$("#postRecipients").selectedOptions].map(o => Number(o.value)) };
  if (await jsonPost("/api/posts", "POST", data)) { $("#postBody").value = ""; refresh(); }
}

let socket = null;
function initSocket() {
  socket = io({ transports: ["websocket", "polling"] });
  socket.on("connect", () => { $("#socketState").textContent = "live"; $("#socketState").className = "badge badge-success badge-sm"; refresh(); });
  socket.on("disconnect", () => { $("#socketState").textContent = "offline"; $("#socketState").className = "badge badge-warning badge-sm"; });
  socket.on("state:changed", () => refresh());
  socket.on("notify", p => toast(p.message));
  socket.on("chat:new", appendChat);
  socket.on("clipboard:changed", p => { if (document.activeElement !== $("#clipboardBox")) $("#clipboardBox").value = p.body; });
}

function openComments(kind, id) {
  commentTarget = { kind, id };
  const list = state.comments.filter(c => c.item_type === kind && c.item_id === id);
  $("#commentList").innerHTML = list.length ? list.map(c => `<li class="py-1">
    <span class="font-semibold">${esc(c.owner)}</span>: ${esc(c.body)}
    ${canDelete(c.user_id) ? `<button class="btn btn-xs btn-ghost" data-act="delete-comment" data-id="${c.id}">✕</button>` : ""}</li>`).join("")
    : '<li class="text-slate-500">No comments yet.</li>';
  $("#commentsModal").showModal();
}

function openLightbox(id) {
  lightList = visibleFiles().filter(imageFile).map(f => f.id);
  lightAt = Math.max(0, lightList.indexOf(id));
  showLight();
  $("#lightbox").showModal();
}
function showLight() {
  const f = state.files.find(x => x.id === lightList[lightAt]);
  if (!f) return;
  $("#lightImage").src = `/preview/${f.id}`;
  $("#lightName").textContent = `${f.name} (${lightAt + 1}/${lightList.length})`;
}

document.addEventListener("click", async e => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const act = b.dataset.act, id = Number(b.dataset.id), kind = b.dataset.kind;
  const headers = { "Content-Type": "application/json" };
  if (["all", "unseen"].includes(act)) {
    filter = { q: filter.q, folder: null, tag: null, unseen: act === "unseen" }; render(); return;
  }
  if (act === "folder" || act === "tag") {
    filter[act] = filter[act] === id ? null : id; render(); return;
  }
  if (act === "preview") return openLightbox(id);
  if (act === "react") return jsonPost("/api/reactions", "POST", { item_type: kind, item_id: id, emoji: "👍" }).then(refresh);
  if (act === "comments") return openComments(kind, id);
  if (act === "copy") {
    const p = state.posts.find(x => x.id === id); if (!p) return;
    try { await navigator.clipboard.writeText(p.body); toast("Copied", "success"); }
    catch { toast("Clipboard unavailable", "error"); } return;
  }
  if (act === "copy-link") {
    try { await navigator.clipboard.writeText(location.origin + "/s/" + b.dataset.token); toast("Link copied", "success"); } catch {} return;
  }
  if (act === "delete-share") { if (await api(`/api/shares/${encodeURIComponent(b.dataset.token)}`, { method: "DELETE" })) refresh(); return; }
  if (act === "delete") {
    if (!confirm("Delete this item for everyone?")) return;
    if (await api(`/api/${kind === "file" ? "files" : "posts"}/${id}`, { method: "DELETE" })) refresh(); return;
  }
  if (act === "pin") {
    const post = state.posts.find(x => x.id === id);
    if (await jsonPost(`/api/posts/${id}`, "PATCH", { pinned: !(post && post.pinned) })) refresh(); return;
  }
  if (act === "rename") {
    const row = (kind === "file" ? state.files : state.posts).find(x => x.id === id);
    const name = prompt("New name", row?.name || row?.body || ""); if (!name) return;
    const url = `/api/${kind === "file" ? "files" : "posts"}/${id}`;
    if (await jsonPost(url, "PATCH", kind === "file" ? { name } : { body: name })) refresh(); return;
  }
  if (act === "folder") {
    const name = prompt("Folder name (leave empty for no folder)"); if (name === null) return;
    const j = await jsonPost("/api/folders", "POST", { name });
    if (j && name) {
      const found = (await api("/api/state")).folders.find(f => f.name === name);
      if (found && await jsonPost(`/api/files/${id}`, "PATCH", { folder_id: found.id })) refresh();
    } else if (j && await jsonPost(`/api/files/${id}`, "PATCH", { folder_id: null })) refresh();
    return;
  }
  if (act === "tags") {
    const current = tagsFor(id).join(", ");
    const names = prompt("Tags (comma separated)", current); if (names === null) return;
    if (await jsonPost(`/api/files/${id}/tags`, "POST", { tags: names.split(",").map(n => n.trim()).filter(Boolean) })) refresh(); return;
  }
  if (act === "visibility") {
    const vis = prompt("Visibility: public, private, or selected", "public"); if (!vis) return;
    const recipients = vis === "selected" ? (prompt("User IDs (comma separated)") || "").split(",").map(Number) : [];
    const url = `/api/${kind === "file" ? "files" : "posts"}/${id}`;
    if (await jsonPost(url, "PATCH", { visibility: vis, recipients })) refresh(); return;
  }
  if (act === "share") {
    const password = prompt("Optional password for guests") || "";
    const expires = prompt("Expiry: 3600 (1h), 86400 (1d), 604800 (1w), or leave empty") || "";
    const j = await jsonPost("/api/shares", "POST", { item_type: kind, item_id: id, password, expires });
    if (j) { try { await navigator.clipboard.writeText(j.url); } catch {} toast(j.url, "success"); refresh(); }
    return;
  }
  if (act === "delete-comment") {
    if (await api(`/api/comments/${id}`, { method: "DELETE" })) { openComments(commentTarget.kind, commentTarget.id); refresh(); } return;
  }
  if (act === "mark-read") {
    const items = [...state.unseen.file.map(id => ({ type: "file", id })), ...state.unseen.post.map(id => ({ type: "post", id }))];
    if (items.length && await jsonPost("/api/seen", "POST", { items })) refresh(); return;
  }
  if (act === "bulk-clear") { selected.clear(); render(); return; }
  if (act === "bulk-zip") {
    if (!selected.size) return;
    location.href = `/api/files/zip?ids=${[...selected].join(",")}`; return;
  }
});

document.addEventListener("change", async e => {
  const t = e.target;
  if (t.matches(".file-check")) {
    const id = Number(t.dataset.check);
    t.checked ? selected.add(id) : selected.delete(id); renderFiles(); return;
  }
  if (t.id === "uploadVisibility" || t.id === "postVisibility") {
    $("#" + (t.id === "uploadVisibility" ? "uploadRecipients" : "postRecipients"))
      .classList.toggle("hidden", t.value !== "selected");
  }
  if (t.id === "postKind" && t.value === "link") {
    const url = $("#postBody").value.trim();
    const meta = /^https?:\/\/\S+$/.test(url) ? await jsonPost("/api/linkmeta", "POST", { url }) : null;
    $("#linkPreview").classList.toggle("hidden", !meta);
    if (meta) $("#linkPreview").innerHTML = `<div class="alert alert-info text-xs">${esc(meta.title || "Link detected")}</div>`;
  }
});

$("#search").oninput = e => { filter.q = e.target.value.toLowerCase(); renderFiles(); };
$("#picker").onchange = e => { uploadFiles(e.target.files); e.target.value = ""; };
$("#drop").onclick = e => { if (e.target.tagName !== "SELECT") $("#picker").click(); };
["dragenter", "dragover"].forEach(ev => $("#drop").addEventListener(ev, e => { e.preventDefault(); $("#drop").classList.add("drop-active"); }));
["dragleave", "drop"].forEach(ev => $("#drop").addEventListener(ev, e => { e.preventDefault(); $("#drop").classList.remove("drop-active"); }));
$("#drop").addEventListener("drop", e => uploadFiles(e.dataTransfer.files));
document.addEventListener("paste", e => {
  const files = [...(e.clipboardData?.items || [])].filter(i => i.type.startsWith("image/"))
    .map(i => i.getAsFile()).filter(Boolean);
  if (files.length) { e.preventDefault(); uploadFiles(files); }
});
$("#postBtn").onclick = sharePost;
$("#postBody").addEventListener("keydown", e => { if (e.ctrlKey && e.key === "Enter") sharePost(); });
$("#chatBtn").onclick = async () => {
  const input = $("#chatInput"), body = input.value.trim(); if (!body) return;
  if (await jsonPost("/api/chat", "POST", { body })) input.value = "";
};
$("#chatInput").addEventListener("keydown", e => { if (e.key === "Enter") $("#chatBtn").click(); });
$("#clipboardSave").onclick = async () => { if (await jsonPost("/api/clipboard", "PUT", { body: $("#clipboardBox").value })) toast("Clipboard synced", "success"); };
$("#commentForm").onsubmit = async e => {
  e.preventDefault();
  const body = $("#commentBody").value.trim(); if (!body || !commentTarget) return;
  if (await jsonPost(`/api/comments/${commentTarget.kind}/${commentTarget.id}`, "POST", { body })) {
    $("#commentBody").value = ""; refresh();
  }
};
$("#lightPrev").onclick = () => { lightAt = (lightAt - 1 + lightList.length) % lightList.length; showLight(); };
$("#lightNext").onclick = () => { lightAt = (lightAt + 1) % lightList.length; showLight(); };
$("#qrBtn").onclick = () => {
  $("#qrImage").src = "/qr.png?url=" + encodeURIComponent(location.origin);
  $("#qrUrl").textContent = L.lan_url;
  $("#qrModal").showModal();
};
initSocket();
refresh();
setInterval(() => { if (!socket || !socket.connected) refresh(); }, 15000);
