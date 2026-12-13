const chat = document.getElementById("chat");
const form = document.getElementById("chatForm");
const question = document.getElementById("question");
const trace = document.getElementById("trace");
const sourceUsed = document.getElementById("sourceUsed");
function escapeHtml(s = "") {
  return s.replace(
    /[&<>'"]/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[
        c
      ],
  );
}
function formatText(s = "") {
  return escapeHtml(s).replace(/\n/g, "<br>");
}
function addMessage(role, text, source = "", citations = []) {
  const wrap = document.createElement("div");
  wrap.className = `message ${role}`;
  const citeHtml = citations.length
    ? `<div class="citations"><strong>Sources</strong><br>${citations.map((c) => (c.url ? `<a href="${escapeHtml(c.url)}" target="_blank" rel="noopener">${escapeHtml(c.title)}</a>` : escapeHtml(c.title))).join("<br>")}</div>`
    : "";
  wrap.innerHTML = `<div class="avatar">AI</div><div class="bubble">${formatText(text)}${source ? `<div class="answer-source">Source: ${escapeHtml(source)}</div>` : ""}${citeHtml}</div>`;
  chat.appendChild(wrap);
  chat.scrollTop = chat.scrollHeight;
}
function renderTrace(items = []) {
  trace.innerHTML = items.length
    ? items
        .map((x) => `<div class="trace-item">${escapeHtml(x)}</div>`)
        .join("")
    : '<div class="empty">No trace.</div>';
}
async function askAgent(q) {
  addMessage("user", q);
  question.value = "";
  renderTrace(["Running LangGraph workflow..."]);
  sourceUsed.textContent = "Running";
  const btn = form.querySelector("button");
  btn.disabled = true;
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Request failed");
    addMessage(
      "assistant",
      data.answer,
      data.source_used,
      data.citations || [],
    );
    renderTrace(data.trace || []);
    sourceUsed.textContent = data.source_used;
  } catch (e) {
    addMessage("assistant", `Error: ${e.message}`);
    renderTrace(["Request failed"]);
    sourceUsed.textContent = "Error";
  } finally {
    btn.disabled = false;
  }
}
form.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = question.value.trim();
  if (q) askAgent(q);
});
document
  .querySelectorAll(".example")
  .forEach((b) =>
    b.addEventListener("click", () => askAgent(b.textContent.trim())),
  );
const modal = document.getElementById("uploadModal");
document.getElementById("openUpload").onclick = () =>
  modal.classList.remove("hidden");
document.getElementById("closeUpload").onclick = () => {
  modal.classList.add("hidden");
  setKeyVisible(false);
};
const adminKey = document.getElementById("adminKey");
const toggleKey = document.getElementById("toggleKey");
function setKeyVisible(visible) {
  adminKey.type = visible ? "text" : "password";
  document.getElementById("eyeOpen").classList.toggle("hidden", visible);
  document.getElementById("eyeOff").classList.toggle("hidden", !visible);
  toggleKey.setAttribute("aria-pressed", String(visible));
  toggleKey.setAttribute("aria-label", visible ? "Hide admin key" : "Show admin key");
}
toggleKey.onclick = () => {
  setKeyVisible(adminKey.type === "password");
  adminKey.focus();
};

const toasts = document.getElementById("toasts");
function showToast(type, title, message, ms = 6000) {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.innerHTML = `<span class="toast-icon">${type === "success" ? "✓" : "✕"}</span><div class="toast-body"><strong>${escapeHtml(title)}</strong>${escapeHtml(message)}</div><button class="toast-close" aria-label="Close">×</button>`;
  const dismiss = () => {
    el.classList.add("leaving");
    setTimeout(() => el.remove(), 200);
  };
  el.querySelector(".toast-close").onclick = dismiss;
  toasts.appendChild(el);
  setTimeout(dismiss, ms);
}

const uploadBtn = document.getElementById("uploadBtn");
const uploadSpinner = document.getElementById("uploadSpinner");
const uploadBtnText = document.getElementById("uploadBtnText");
const uploadStatus = document.getElementById("uploadStatus");
function setUploading(on) {
  uploadBtn.disabled = on;
  uploadSpinner.classList.toggle("hidden", !on);
  uploadBtnText.textContent = on ? "Indexing document..." : "Index Document";
  modal.querySelector(".modal-card").classList.toggle("busy", on);
  uploadStatus.textContent = on ? "This can take a little while for large files." : "";
}

uploadBtn.onclick = async () => {
  const fileInput = document.getElementById("fileInput");
  const file = fileInput.files[0];
  const key = document.getElementById("adminKey").value;
  if (!file) {
    showToast("error", "No file selected", "Choose a file to upload first.");
    return;
  }
  if (!key) {
    showToast("error", "Admin key required", "Enter the admin API key.");
    return;
  }
  setUploading(true);
  const fd = new FormData();
  fd.append("file", file);
  try {
    const r = await fetch("/api/ingest", {
      method: "POST",
      headers: { "X-Admin-Key": key },
      body: fd,
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || `Upload failed (${r.status})`);
    showToast("success", "Document indexed", `${d.file}: ${d.chunks} chunks added.`);
    fileInput.value = "";
    modal.classList.add("hidden");
    setKeyVisible(false);
  } catch (e) {
    showToast("error", "Upload failed", e.message);
  } finally {
    setUploading(false);
  }
};
