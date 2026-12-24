const PDFJS_URL = "/static/vendor/pdfjs/pdf.min.js?v=4";
const PDFJS_WORKER_URL = "/static/vendor/pdfjs/pdf.worker.min.js?v=4";

let _pdfjsPromise = null;
async function getPdfJs() {
  if (!_pdfjsPromise) {
    _pdfjsPromise = import(PDFJS_URL)
      .catch(async () => {
        const res = await fetch(PDFJS_URL, { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status} fetching ${PDFJS_URL}`);
        const code = await res.text();
        const blobUrl = URL.createObjectURL(new Blob([code], { type: "application/javascript" }));
        return import(blobUrl);
      })
      .then((mod) => {
        mod.GlobalWorkerOptions.workerSrc = PDFJS_WORKER_URL;
        return mod;
      });
  }
  return _pdfjsPromise;
}

const ICONS = {
  all: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M2.5 3.5h11M2.5 8h11M2.5 12.5h11" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
  unfiled: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M2.5 4.5h11v7.5a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1V4.5Zm0 0 1.3-2h8.4l1.3 2" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M5.5 8.5h5" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>`,
  folder: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M2 4.2c0-.7.5-1.2 1.2-1.2h2.7l1.3 1.4H12.8c.7 0 1.2.5 1.2 1.2v6.2c0 .7-.5 1.2-1.2 1.2H3.2c-.7 0-1.2-.5-1.2-1.2V4.2Z" stroke="currentColor" stroke-width="1.3"/></svg>`,
  edit: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M11.4 2.6a1.4 1.4 0 0 1 2 2L5.6 12.4l-2.8.8.8-2.8 7.8-7.8Z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>`,
  trash: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M3 4.5h10M6 4.5V3h4v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  send: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M2.5 8h11m0 0L9.5 4m4 4-4 4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  book: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M3 2.5h4.2c.7 0 1.3.5 1.3 1.2V13.5c0-.5-.5-.9-1.1-.9H3V2.5ZM13 2.5H8.8c-.7 0-1.3.5-1.3 1.2V13.5c0-.5.5-.9 1.1-.9H13V2.5Z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>`,
  doc: `<svg class="ic" viewBox="0 0 16 16" fill="none"><path d="M4 2.5h5.5L12.5 5.5v8H4v-11Z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M6 8h4M6 10.5h3" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>`,
};

const STATUS_LABELS = {
  pending: "待分发",
  queued_for_mcp: "已入队 (IDE/MCP)",
  completed: "已完成",
  failed: "失败",
};

const state = {
  config: null,
  folders: [],
  papers: [],
  activeFolderFilter: { mode: "all", id: null },
  activePaper: null,
  highlights: [],
  relayTasks: [],
  lastRelaySig: "",
  zoom: 1.0,
  pdfRenderGen: 0,
  pdfObserver: null,
  pendingSelection: null,
  mdPreviewMode: true,
  companionSelText: "",
  companionSelPage: null,
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  setTimeout(() => t.classList.add("hidden"), 2800);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch {}
    throw new Error(detail);
  }
  return res.json();
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ==================== TAB NAVIGATION ====================
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

document.querySelectorAll(".right-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".right-tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".right-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`rtab-${btn.dataset.rtab}`).classList.add("active");
  });
});

// ==================== MODAL ====================
function openModal(title, html) {
  $("modal-title").textContent = title;
  $("modal-body").innerHTML = html;
  $("modal-overlay").classList.remove("hidden");
}
function closeModal() {
  $("modal-overlay").classList.add("hidden");
}
$("btn-modal-close").addEventListener("click", closeModal);
$("modal-overlay").addEventListener("click", (e) => {
  if (e.target === $("modal-overlay")) closeModal();
});

// ==================== CONFIG & SETTINGS ====================
async function loadConfig() {
  state.config = await api("/api/config");
  const providers = state.config.ai_providers || [];
  const opts = providers.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join("");
  $("relay-default-ai").innerHTML = opts;
  $("companion-provider").innerHTML = opts;
  if (state.config.default_ai_provider) {
    $("relay-default-ai").value = state.config.default_ai_provider;
  }
  renderSettings();
}

function renderSettings() {
  const cfg = state.config;
  $("cfg-zotero-dir").value = cfg.zotero_data_dir || "";
  if ($("cfg-autosave-share")) {
    $("cfg-autosave-share").checked = Boolean(cfg.auto_save_on_share);
  }
  const container = $("providers-editor");
  container.innerHTML = (cfg.ai_providers || [])
    .map((p, idx) => {
      if (p.kind === "openai_api") {
        return `
          <div class="provider-card" data-idx="${idx}">
            <strong>${escapeHtml(p.name)} (${escapeHtml(p.id)})</strong>
            <label class="muted">Base URL<input class="p-base" value="${escapeHtml(p.base_url || "")}" /></label>
            <label class="muted">Model<input class="p-model" value="${escapeHtml(p.model || "")}" /></label>
            <label class="muted">API Key<input class="p-key" type="password" value="${escapeHtml(p.api_key || "")}" placeholder="sk-..." /></label>
          </div>`;
      }
      if (p.kind === "cli") {
        return `
          <div class="provider-card" data-idx="${idx}">
            <strong>${escapeHtml(p.name)} (${escapeHtml(p.id)})</strong>
            <label class="muted">CLI Command ({prompt} 占位符)<input class="p-cmd" value="${escapeHtml(p.command || "")}" /></label>
          </div>`;
      }
      return `
        <div class="provider-card" data-idx="${idx}">
          <strong>${escapeHtml(p.name)} (${escapeHtml(p.id)})</strong>
          <span class="muted">标准 MCP / REST 队列模式，供 Antigravity / Cursor / Claude Code 主动拉取。</span>
        </div>`;
    })
    .join("");

  $("mcp-config-snippet").textContent = JSON.stringify(
    {
      mcpServers: {
        welithub: {
          command: "python",
          args: ["-m", "welithub.mcp_server"],
          cwd: "/path/to/WeLitHub",
        },
      },
    },
    null,
    2
  );
}

$("btn-save-config").addEventListener("click", async () => {
  const providers = [...(state.config.ai_providers || [])];
  document.querySelectorAll(".provider-card").forEach((card) => {
    const p = providers[Number(card.dataset.idx)];
    if (p.kind === "openai_api") {
      p.base_url = card.querySelector(".p-base").value.trim();
      p.model = card.querySelector(".p-model").value.trim();
      p.api_key = card.querySelector(".p-key").value.trim();
    } else if (p.kind === "cli") {
      p.command = card.querySelector(".p-cmd").value.trim();
    }
  });
  await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ai_providers: providers,
      zotero_data_dir: $("cfg-zotero-dir").value.trim(),
      auto_save_on_share: Boolean($("cfg-autosave-share")?.checked),
    }),
  });
  await loadConfig();
  showToast("配置已保存");
});

$("btn-check-zotero").addEventListener("click", async () => {
  await api("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ zotero_data_dir: $("cfg-zotero-dir").value.trim() }),
  });
  const st = await api("/api/zotero/status");
  $("zotero-status-box").textContent = JSON.stringify(st, null, 2);
});

$("btn-import-zotero").addEventListener("click", async () => {
  const col = prompt("输入要导入的 Zotero 集合名称（留空则导入全部，默认上限 500 篇）：", "");
  if (col === null) return;
  try {
    const res = await api("/api/zotero/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ collection_name: col.trim(), limit: 500 }),
    });
    await loadFolders();
    await loadPapers();
    showToast(`已从 Zotero 导入 ${res.imported} 篇文献`);
  } catch (e) {
    showToast("导入失败: " + e.message);
  }
});

// ==================== FOLDERS (Zotero-style) ====================
async function loadFolders() {
  state.folders = await api("/api/folders");
  renderFolderTree();
  const folderOpts = `<option value="">自动归类 (Inbox)</option>` + state.folders.map((f) => `<option value="${f.id}">${escapeHtml(f.name)}</option>`).join("");
  $("relay-default-folder").innerHTML = folderOpts;
}

function renderFolderTree() {
  const tree = $("folder-tree");
  const isAll = state.activeFolderFilter.mode === "all";
  const isUnfiled = state.activeFolderFilter.mode === "unfiled";
  let html = `
    <div class="folder-item ${isAll ? "active" : ""}" data-mode="all">
      <span class="folder-label">${ICONS.all}<span class="folder-name">全部文献</span></span>
    </div>
    <div class="folder-item ${isUnfiled ? "active" : ""}" data-mode="unfiled">
      <span class="folder-label">${ICONS.unfiled}<span class="folder-name">未分类</span></span>
    </div>
  `;

  function buildNodes(parentId, depth) {
    const children = state.folders.filter((f) => (f.parent_id || null) === parentId);
    for (const f of children) {
      const active = state.activeFolderFilter.mode === "folder" && state.activeFolderFilter.id === f.id;
      html += `
        <div class="folder-item ${active ? "active" : ""}" data-mode="folder" data-id="${f.id}" style="padding-left:${8 + depth * 14}px">
          <span class="folder-label">
            ${ICONS.folder}
            <span class="folder-name">${escapeHtml(f.name)}</span>
            <span class="folder-count">(${f.paper_count || 0})</span>
          </span>
          <span class="folder-actions">
            <button class="icon-btn btn-ren-folder" data-id="${f.id}" title="重命名">${ICONS.edit}</button>
            <button class="icon-btn btn-del-folder" data-id="${f.id}" title="删除">${ICONS.trash}</button>
          </span>
        </div>
      `;
      buildNodes(f.id, depth + 1);
    }
  }
  buildNodes(null, 0);
  tree.innerHTML = html;

  tree.querySelectorAll(".folder-item").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest(".folder-actions")) return;
      const mode = el.dataset.mode;
      state.activeFolderFilter = { mode, id: el.dataset.id ? Number(el.dataset.id) : null };
      renderFolderTree();
      loadPapers();
    });
  });

  tree.querySelectorAll(".btn-ren-folder").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const fid = Number(btn.dataset.id);
      const cur = state.folders.find((x) => x.id === fid);
      const name = prompt("重命名文件夹：", cur?.name || "");
      if (!name || !name.trim()) return;
      await api(`/api/folders/${fid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
      await loadFolders();
      await loadPapers();
    });
  });

  tree.querySelectorAll(".btn-del-folder").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const fid = Number(btn.dataset.id);
      if (!confirm("确定删除该文件夹？（论文文件不会被删除，将转为未分类）")) return;
      await api(`/api/folders/${fid}`, { method: "DELETE" });
      if (state.activeFolderFilter.id === fid) state.activeFolderFilter = { mode: "all", id: null };
      await loadFolders();
      await loadPapers();
    });
  });
}

$("btn-new-folder").addEventListener("click", async () => {
  const name = prompt("新建根文件夹名称：");
  if (!name || !name.trim()) return;
  await api("/api/folders", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name.trim(), parent_id: null }),
  });
  await loadFolders();
});

$("btn-new-subfolder").addEventListener("click", async () => {
  const parentId = state.activeFolderFilter.mode === "folder" ? state.activeFolderFilter.id : null;
  const name = prompt(parentId ? "在当前文件夹下新建子文件夹：" : "新建文件夹名称：");
  if (!name || !name.trim()) return;
  await api("/api/folders", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name.trim(), parent_id: parentId }),
  });
  await loadFolders();
});

// ==================== PAPERS & VAULT ====================
async function loadPapers() {
  const q = $("vault-search").value.trim();
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (state.activeFolderFilter.mode === "folder" && state.activeFolderFilter.id) {
    params.set("folder_id", String(state.activeFolderFilter.id));
  } else if (state.activeFolderFilter.mode === "unfiled") {
    params.set("unfiled", "true");
  }
  state.papers = await api(`/api/papers?${params.toString()}`);
  $("badge-vault").textContent = String(state.papers.length);
  renderPaperList();
}

function renderPaperList() {
  const list = $("vault-paper-list");
  if (!state.papers.length) {
    list.innerHTML = `<div class="muted" style="padding:12px;">暂无符合条件的文献</div>`;
    return;
  }
  list.innerHTML = state.papers
    .map((p) => {
      const active = state.activePaper && state.activePaper.id === p.id;
      const folderTags = (p.folders || [])
        .slice(0, 2)
        .map((f) => `<span class="tag-chip">${escapeHtml(f.name)}</span>`)
        .join("");
      const extraCount = (p.folders || []).length > 2 ? `<span class="tag-chip">+${p.folders.length - 2}</span>` : "";
      return `
        <div class="paper-card ${active ? "active" : ""}" data-id="${p.id}">
          <div class="paper-card-title">${escapeHtml(p.title)}</div>
          <div class="paper-card-meta">
            <span>${escapeHtml(p.year || "-")}</span>
            <span class="${p.has_pdf ? "pdf-flag" : "no-pdf-flag"}">${p.has_pdf ? "PDF" : "缺 PDF"}</span>
            ${p.highlight_count ? `<span>${p.highlight_count} 批注</span>` : ""}
            ${folderTags}${extraCount}
          </div>
        </div>
      `;
    })
    .join("");
  list.querySelectorAll(".paper-card").forEach((el) => {
    el.addEventListener("click", () => selectPaper(Number(el.dataset.id)));
  });
}

$("vault-search").addEventListener("input", () => loadPapers());

$("btn-open-import").addEventListener("click", () => {
  const folderOpts = state.folders.map((f) => `<option value="${f.id}">${escapeHtml(f.name)}</option>`).join("");
  openModal(
    "导入文献到自建仓库",
    `
      <div style="display:flex;flex-direction:column;gap:10px;">
        <label class="field-label">通过 arXiv ID / DOI / 标题导入（自动下载 PDF）：
          <input id="imp-query" placeholder="例如：2406.13352 或 10.48550/arXiv.2406.13352" />
        </label>
        <label class="field-label">目标文件夹：
          <select id="imp-folder">${folderOpts}</select>
        </label>
        <button id="btn-do-imp-id" class="btn btn-primary">解析并导入</button>
        <hr style="border:none;border-top:1px solid var(--border);width:100%;" />
        <label class="field-label">或直接上传本地 PDF：
          <input id="imp-pdf-file" type="file" accept=".pdf" />
        </label>
        <button id="btn-do-imp-pdf" class="btn btn-ghost">上传本地 PDF</button>
      </div>
    `
  );
  $("btn-do-imp-id").addEventListener("click", async () => {
    const val = $("imp-query").value.trim();
    const fid = $("imp-folder").value ? [Number($("imp-folder").value)] : [];
    if (!val) return;
    try {
      const body = val.startsWith("http")
        ? { url: val, folder_ids: fid }
        : /^\d{4}\.\d{4,5}/.test(val)
        ? { arxiv_id: val, folder_ids: fid }
        : val.startsWith("10.")
        ? { doi: val, folder_ids: fid }
        : { title: val, folder_ids: fid };
      const p = await api("/api/papers/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      closeModal();
      await loadFolders();
      await loadPapers();
      await selectPaper(p.id);
      showToast("导入成功");
    } catch (e) {
      showToast("导入失败: " + e.message);
    }
  });
  $("btn-do-imp-pdf").addEventListener("click", async () => {
    const file = $("imp-pdf-file").files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    if ($("imp-folder").value) fd.append("folder_id", $("imp-folder").value);
    const p = await api("/api/papers/upload-pdf", { method: "POST", body: fd });
    closeModal();
    await loadFolders();
    await loadPapers();
    await selectPaper(p.id);
    showToast("PDF 已上传入库");
  });
});

async function selectPaper(paperId) {
  state.activePaper = await api(`/api/papers/${paperId}`);
  state.highlights = state.activePaper.highlights || [];
  renderPaperList();

  $("active-paper-title").textContent = state.activePaper.title;
  const authStr = (state.activePaper.authors || []).slice(0, 3).join(", ");
  $("active-paper-meta").textContent = `${authStr} ${state.activePaper.year || ""} ${state.activePaper.arxiv_id ? "| arXiv:" + state.activePaper.arxiv_id : ""}`;

  $("md-editor").value = state.activePaper.markdown || "";
  renderMarkdownPreview();
  setMdMode(true);
  renderMarginNotes();
  await loadCompanionChat(paperId);
  await renderPdfForPaper(state.activePaper);
}

// ==================== PDF.JS RENDERER + HIGHLIGHTS ====================
async function renderPdfForPaper(paper) {
  const container = $("pdf-pages");
  const empty = $("pdf-empty-state");
  container.innerHTML = "";
  if (!paper.has_pdf) {
    empty.classList.remove("hidden");
    empty.innerHTML = `
      <p>该文献当前尚未关联本地 PDF。</p>
      <button id="btn-fetch-pdf-now" class="btn btn-primary">尝试从 arXiv / 公开链接拉取 PDF</button>
    `;
    $("btn-fetch-pdf-now").addEventListener("click", async () => {
      try {
        await api(`/api/papers/${paper.id}/fetch-pdf`, { method: "POST" });
        await selectPaper(paper.id);
        await loadPapers();
        showToast("PDF 已下载并关联");
      } catch (e) {
        showToast("拉取失败: " + e.message);
      }
    });
    return;
  }

  empty.classList.add("hidden");
  const pdfUrl = `/api/papers/${paper.id}/pdf`;
  const renderGen = ++state.pdfRenderGen;
  if (state.pdfObserver) {
    state.pdfObserver.disconnect();
    state.pdfObserver = null;
  }

  try {
    const pdfjsLib = await getPdfJs();
    if (renderGen !== state.pdfRenderGen) return;
    const pdfDoc = await pdfjsLib.getDocument(pdfUrl).promise;
    if (renderGen !== state.pdfRenderGen) return;

    const dpr = Math.max(window.devicePixelRatio || 1, 2.25);
    const outputScale = Math.min(dpr, 3.5);
    const pageTasks = [];

    for (let pageNum = 1; pageNum <= pdfDoc.numPages; pageNum++) {
      const page = await pdfDoc.getPage(pageNum);
      if (renderGen !== state.pdfRenderGen) return;
      const viewport = page.getViewport({ scale: state.zoom });
      const cssWidth = Math.floor(viewport.width);
      const cssHeight = Math.floor(viewport.height);

      const pageWrap = document.createElement("div");
      pageWrap.className = "pdf-page-wrap";
      pageWrap.dataset.page = String(pageNum);
      pageWrap.style.width = `${cssWidth}px`;
      pageWrap.style.height = `${cssHeight}px`;

      const canvas = document.createElement("canvas");
      canvas.width = Math.floor(viewport.width * outputScale);
      canvas.height = Math.floor(viewport.height * outputScale);
      canvas.style.width = `${cssWidth}px`;
      canvas.style.height = `${cssHeight}px`;
      pageWrap.appendChild(canvas);

      const hlLayer = document.createElement("div");
      hlLayer.className = "hl-layer";
      pageWrap.appendChild(hlLayer);

      const textLayerDiv = document.createElement("div");
      textLayerDiv.className = "textLayer";
      textLayerDiv.style.setProperty("--scale-factor", String(viewport.scale));
      pageWrap.appendChild(textLayerDiv);

      container.appendChild(pageWrap);
      drawHighlightsOnPage(pageWrap, pageNum);

      let rendered = false;
      const renderOnePage = async () => {
        if (rendered || renderGen !== state.pdfRenderGen) return;
        rendered = true;
        const ctx = canvas.getContext("2d", { alpha: false });
        const transform = outputScale !== 1 ? [outputScale, 0, 0, outputScale, 0, 0] : null;
        await page.render({ canvasContext: ctx, transform, viewport }).promise;
        if (renderGen !== state.pdfRenderGen) return;
        const textContent = await page.getTextContent();
        if (renderGen !== state.pdfRenderGen) return;
        const textLayer = new pdfjsLib.TextLayer({
          textContentSource: textContent,
          container: textLayerDiv,
          viewport,
        });
        await textLayer.render();
      };

      pageTasks.push({ pageWrap, renderOnePage });
    }

    // Render first 2 pages immediately, lazy-render remaining pages near viewport
    for (const item of pageTasks.slice(0, 2)) {
      await item.renderOnePage();
    }

    if (pageTasks.length > 2) {
      const obs = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (!entry.isIntersecting) continue;
            const pg = Number(entry.target.dataset.page);
            const task = pageTasks[pg - 1];
            if (task) {
              obs.unobserve(entry.target);
              task.renderOnePage().catch(() => {});
            }
          }
        },
        { root: $("pdf-scroll-container"), rootMargin: "700px 0px" }
      );
      state.pdfObserver = obs;
      for (const item of pageTasks.slice(2)) {
        obs.observe(item.pageWrap);
      }
    }
  } catch (err) {
    empty.classList.remove("hidden");
    empty.innerHTML = `<p>PDF 渲染失败：${escapeHtml(err?.message || String(err))}</p>`;
  }
}

function drawHighlightsOnPage(pageWrap, pageNum) {
  const hlLayer = pageWrap.querySelector(".hl-layer");
  hlLayer.innerHTML = "";
  const pageHls = state.highlights.filter((h) => h.page === pageNum);
  for (const h of pageHls) {
    for (const r of h.rects || []) {
      const box = document.createElement("div");
      box.className = `hl-box ${h.color || "yellow"}`;
      box.style.left = `${r.x * 100}%`;
      box.style.top = `${r.y * 100}%`;
      box.style.width = `${r.w * 100}%`;
      box.style.height = `${r.h * 100}%`;
      box.title = h.note_text || h.selected_text;
      hlLayer.appendChild(box);
    }
  }
}

function redrawAllHighlightOverlays() {
  document.querySelectorAll(".pdf-page-wrap").forEach((pw) => {
    drawHighlightsOnPage(pw, Number(pw.dataset.page));
  });
}

$("pdf-scroll-container").addEventListener("mouseup", () => {
  const sel = window.getSelection();
  const text = sel ? sel.toString().trim() : "";
  if (!text || !state.activePaper || sel.rangeCount === 0) {
    $("selection-popover").classList.add("hidden");
    return;
  }
  const range = sel.getRangeAt(0);
  const anchorEl = range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement;
  const pageWrap = anchorEl?.closest?.(".pdf-page-wrap");
  if (!pageWrap) {
    $("selection-popover").classList.add("hidden");
    return;
  }
  const pageRect = pageWrap.getBoundingClientRect();
  const clientRects = Array.from(range.getClientRects()).filter((r) => r.width > 1 && r.height > 1);
  const normRects = clientRects.map((r) => ({
    x: Math.max(0, (r.left - pageRect.left) / pageRect.width),
    y: Math.max(0, (r.top - pageRect.top) / pageRect.height),
    w: Math.min(1, r.width / pageRect.width),
    h: Math.min(1, r.height / pageRect.height),
  }));

  state.pendingSelection = {
    page: Number(pageWrap.dataset.page),
    selected_text: text,
    rects: normRects,
  };
  const firstRect = clientRects[0] || range.getBoundingClientRect();
  const pop = $("selection-popover");
  pop.style.left = `${Math.max(12, firstRect.left)}px`;
  pop.style.top = `${Math.max(60, firstRect.top - 42)}px`;
  pop.classList.remove("hidden");
});

document.querySelectorAll("#selection-popover .pop-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const sel = state.pendingSelection;
    $("selection-popover").classList.add("hidden");
    if (!sel || !state.activePaper) return;
    const action = btn.dataset.action;
    const color = $("hl-color-select").value;

    if (action === "highlight") {
      const created = await api(`/api/papers/${state.activePaper.id}/highlights`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...sel, color, note_text: "" }),
      });
      state.highlights.push(created);
      redrawAllHighlightOverlays();
      renderMarginNotes();
      showToast("已添加高亮");
    } else if (action === "note") {
      const noteText = prompt("为该高亮添加旁侧批注：", "");
      if (noteText === null) return;
      const created = await api(`/api/papers/${state.activePaper.id}/highlights`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...sel, color, note_text: noteText }),
      });
      state.highlights.push(created);
      redrawAllHighlightOverlays();
      renderMarginNotes();
      showToast("已保存旁侧批注");
    } else if (action === "ask_ai") {
      state.companionSelText = sel.selected_text;
      state.companionSelPage = sel.page;
      $("companion-selection-text").textContent = `已附带 P.${sel.page} 选区 (${sel.selected_text.slice(0, 42)}...)`;
      $("companion-selection-badge").classList.remove("hidden");
      $("companion-context").value = "excerpt";
      document.querySelector('.right-tab[data-rtab="ai"]').click();
      $("companion-input").focus();
    }
    window.getSelection()?.removeAllRanges();
  });
});

$("btn-add-page-note").addEventListener("click", async () => {
  if (!state.activePaper) return;
  const page = Number(prompt("请输入页码：", "1") || "1");
  const noteText = prompt("输入旁侧随手记内容：", "");
  if (!noteText || !noteText.trim()) return;
  const created = await api(`/api/papers/${state.activePaper.id}/highlights`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page,
      selected_text: `(Page ${page} 旁侧随手记)`,
      note_text: noteText.trim(),
      color: $("hl-color-select").value,
      rects: [],
    }),
  });
  state.highlights.push(created);
  renderMarginNotes();
});

$("btn-zoom-in").addEventListener("click", async () => {
  state.zoom = Math.min(2.4, state.zoom + 0.2);
  $("zoom-label").textContent = `${Math.round(state.zoom * 100)}%`;
  if (state.activePaper) await renderPdfForPaper(state.activePaper);
});
$("btn-zoom-out").addEventListener("click", async () => {
  state.zoom = Math.max(0.7, state.zoom - 0.2);
  $("zoom-label").textContent = `${Math.round(state.zoom * 100)}%`;
  if (state.activePaper) await renderPdfForPaper(state.activePaper);
});

function renderMarginNotes() {
  $("margin-count").textContent = String(state.highlights.length);
  const list = $("margin-notes-list");
  if (!state.highlights.length) {
    list.innerHTML = `<div class="muted" style="padding:8px;">在 PDF 中划选文本即可高亮或添加批注。</div>`;
    return;
  }
  list.innerHTML = state.highlights
    .map(
      (h) => `
      <div class="margin-card ${escapeHtml(h.color)}" data-id="${h.id}" data-page="${h.page}">
        <div class="section-header" style="margin-bottom:4px;">
          <strong>P.${h.page}</strong>
          <span>
            <button class="icon-btn btn-edit-hl" data-id="${h.id}" title="编辑批注">${ICONS.edit}</button>
            <button class="icon-btn btn-del-hl" data-id="${h.id}" title="删除">${ICONS.trash}</button>
          </span>
        </div>
        <div class="margin-quote">“${escapeHtml(h.selected_text.slice(0, 180))}”</div>
        ${h.note_text ? `<div class="margin-note-text">${escapeHtml(h.note_text)}</div>` : ""}
      </div>`
    )
    .join("");

  list.querySelectorAll(".margin-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      const pw = document.querySelector(`.pdf-page-wrap[data-page="${card.dataset.page}"]`);
      pw?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  list.querySelectorAll(".btn-edit-hl").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const hid = Number(btn.dataset.id);
      const h = state.highlights.find((x) => x.id === hid);
      const nt = prompt("编辑旁侧批注：", h?.note_text || "");
      if (nt === null) return;
      const upd = await api(`/api/highlights/${hid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note_text: nt }),
      });
      Object.assign(h, upd);
      renderMarginNotes();
    });
  });
  list.querySelectorAll(".btn-del-hl").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const hid = Number(btn.dataset.id);
      await api(`/api/highlights/${hid}`, { method: "DELETE" });
      state.highlights = state.highlights.filter((x) => x.id !== hid);
      redrawAllHighlightOverlays();
      renderMarginNotes();
    });
  });
}

// ==================== FOLDER ASSIGNMENT & ZOTERO PUSH ====================
$("btn-assign-folders").addEventListener("click", () => {
  if (!state.activePaper) return;
  const curIds = new Set((state.activePaper.folders || []).map((f) => f.id));
  const checkboxes = state.folders
    .map(
      (f) =>
        `<label style="display:flex;align-items:center;gap:8px;margin-bottom:6px;font-size:13px;">
          <input type="checkbox" class="chk-pf" value="${f.id}" ${curIds.has(f.id) ? "checked" : ""} style="width:auto;" />
          <span>${escapeHtml(f.name)}</span>
        </label>`
    )
    .join("");
  openModal(
    "分配所属文件夹（支持多选）",
    `${checkboxes}<button id="btn-save-pf" class="btn btn-primary" style="margin-top:10px;">保存分类</button>`
  );
  $("btn-save-pf").addEventListener("click", async () => {
    const fids = Array.from(document.querySelectorAll(".chk-pf:checked")).map((c) => Number(c.value));
    state.activePaper = await api(`/api/papers/${state.activePaper.id}/folders`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_ids: fids }),
    });
    closeModal();
    await loadFolders();
    await loadPapers();
    showToast("分类已更新");
  });
});

$("btn-push-zotero").addEventListener("click", async () => {
  if (!state.activePaper) return;
  const col = prompt("推送到 Zotero 的哪个分类（Collection）？", "WeLitHub");
  if (col === null) return;
  try {
    const res = await api(`/api/papers/${state.activePaper.id}/push-zotero`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ collection_name: col.trim() || "WeLitHub" }),
    });
    showToast(`已推送至 Zotero (${res.collection})`);
  } catch (e) {
    showToast("推送失败: " + e.message);
  }
});

// ==================== MARKDOWN NOTES ====================
function renderMarkdownPreview() {
  const txt = $("md-editor").value;
  const parser = window.marked?.parse || window.marked;
  if (typeof parser === "function") {
    $("md-preview").innerHTML = parser(txt || "");
  } else {
    $("md-preview").textContent = txt;
  }
}

function setMdMode(preview) {
  state.mdPreviewMode = Boolean(preview);
  if (state.mdPreviewMode) {
    renderMarkdownPreview();
    $("md-editor").classList.add("hidden");
    $("md-preview").classList.remove("hidden");
    $("btn-md-preview-mode")?.classList.add("active");
    $("btn-md-edit-mode")?.classList.remove("active");
  } else {
    $("md-editor").classList.remove("hidden");
    $("md-preview").classList.add("hidden");
    $("btn-md-preview-mode")?.classList.remove("active");
    $("btn-md-edit-mode")?.classList.add("active");
  }
}

$("btn-md-preview-mode")?.addEventListener("click", () => setMdMode(true));
$("btn-md-edit-mode")?.addEventListener("click", () => setMdMode(false));

$("btn-save-md").addEventListener("click", async () => {
  if (!state.activePaper) return;
  await api(`/api/papers/${state.activePaper.id}/markdown`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content: $("md-editor").value }),
  });
  renderMarkdownPreview();
  showToast("Markdown 笔记已保存");
});

$("btn-export-hl-md").addEventListener("click", async () => {
  if (!state.activePaper) return;
  const res = await api(`/api/papers/${state.activePaper.id}/export-highlights-to-md`, { method: "POST" });
  $("md-editor").value = res.content;
  renderMarkdownPreview();
  showToast(`已将 ${res.exported} 条高亮/旁侧批注汇入 Markdown`);
});

// ==================== AI COMPANION ====================
async function loadCompanionChat(paperId) {
  const msgs = await api(`/api/papers/${paperId}/companion`);
  const box = $("companion-chat");
  if (!msgs.length) {
    box.innerHTML = `<div class="muted">选中高亮或直接输入问题，让 AI 结合论文内容为你解析。</div>`;
    return;
  }
  box.innerHTML = msgs
    .map(
      (m) => `
      <div class="chat-msg ${escapeHtml(m.role)}">
        <div>${escapeHtml(m.content)}</div>
        ${
          m.role === "assistant"
            ? `<div style="margin-top:6px;"><button class="btn btn-ghost btn-sm btn-append-md" data-txt="${escapeHtml(m.content)}">写入 MD 笔记</button></div>`
            : ""
        }
      </div>`
    )
    .join("");
  box.querySelectorAll(".btn-append-md").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const txt = btn.dataset.txt;
      $("md-editor").value = $("md-editor").value.trimEnd() + `\n\n## AI 伴读记录\n\n${txt}\n`;
      if (state.activePaper) {
        await api(`/api/papers/${state.activePaper.id}/markdown`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content: $("md-editor").value }),
        });
      }
      renderMarkdownPreview();
      showToast("已写入 Markdown 笔记");
    });
  });
  box.scrollTop = box.scrollHeight;
}

document.querySelectorAll(".preset-chips .chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    $("companion-input").value = chip.dataset.prompt;
  });
});

$("btn-clear-sel-ctx").addEventListener("click", () => {
  state.companionSelText = "";
  state.companionSelPage = null;
  $("companion-selection-badge").classList.add("hidden");
});

$("btn-companion-send").addEventListener("click", async () => {
  if (!state.activePaper) return showToast("请先选择一篇论文");
  const promptText = $("companion-input").value.trim();
  if (!promptText) return;
  $("btn-companion-send").disabled = true;
  try {
    await api(`/api/papers/${state.activePaper.id}/companion`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider_id: $("companion-provider").value,
        prompt: promptText,
        context_mode: $("companion-context").value,
        selected_text: state.companionSelText,
        page: state.companionSelPage,
      }),
    });
    $("companion-input").value = "";
    await loadCompanionChat(state.activePaper.id);
  } catch (e) {
    showToast("发送失败: " + e.message);
  } finally {
    $("btn-companion-send").disabled = false;
  }
});

// ==================== RELAY HUB ====================
function relayTasksSignature(tasks) {
  return (tasks || []).map((t) => `${t.id}:${t.status}:${t.result_paper_id || ""}:${t.updated_at || ""}`).join("|");
}

async function loadRelayTasks(opts = {}) {
  const { silent = false } = opts;
  const st = $("relay-status-filter").value;
  const tasks = await api(`/api/relay/tasks${st ? "?status=" + encodeURIComponent(st) : ""}`);
  const prevIds = new Set((state.relayTasks || []).map((t) => t.id));
  const sig = relayTasksSignature(tasks);
  const changed = sig !== state.lastRelaySig;

  state.relayTasks = tasks;
  state.lastRelaySig = sig;
  $("badge-relay").textContent = String(state.relayTasks.filter((t) => t.status === "pending").length);

  if (changed || !silent) {
    renderRelayTasks();
    if (silent) {
      const added = tasks.filter((t) => !prevIds.has(t.id));
      if (added.length > 0) {
        await loadFolders();
        await loadPapers();
        showToast(`收到 ${added.length} 条新的转发文献`);
      }
    }
  }
}

function renderRelayTasks() {
  const list = $("relay-tasks-list");
  if (!state.relayTasks.length) {
    list.innerHTML = `<div class="empty-state">中转队列暂无待处理条目，上传聊天记录包或粘贴论文链接即可开始。</div>`;
    return;
  }
  const providers = state.config?.ai_providers || [];
  const folderOpts = `<option value="">自动归类 (Inbox)</option>` + state.folders.map((f) => `<option value="${f.id}">${escapeHtml(f.name)}</option>`).join("");

  list.innerHTML = state.relayTasks
    .map((t) => {
      const aiOpts = providers
        .map((p) => `<option value="${escapeHtml(p.id)}" ${p.id === t.target_ai ? "selected" : ""}>${escapeHtml(p.name)}</option>`)
        .join("");
      const statusLabel = STATUS_LABELS[t.status] || t.status;
      return `
        <div class="relay-task-card" data-id="${t.id}">
          <div class="task-top">
            <div>
              <div class="task-title">${escapeHtml(t.candidate_title || "未命名条目")}</div>
              <div class="task-meta">
                <span>发送人：${escapeHtml(t.sender || "-")}</span>
                <span>来源：${escapeHtml(t.source_group || "-")}</span>
                ${t.arxiv_id ? `<span>arXiv:${escapeHtml(t.arxiv_id)}</span>` : ""}
              </div>
            </div>
            <span class="status-badge status-${escapeHtml(t.status)}">${escapeHtml(statusLabel)}</span>
          </div>
          <div class="task-controls">
            <select class="t-ai select-sm">${aiOpts}</select>
            <select class="t-save select-sm">
              <option value="vault" ${t.save_target === "vault" ? "selected" : ""}>保存到 WeLitHub 仓库</option>
              <option value="zotero" ${t.save_target === "zotero" ? "selected" : ""}>保存到 Zotero</option>
              <option value="both" ${t.save_target === "both" ? "selected" : ""}>两处同时保存</option>
            </select>
            <select class="t-folder select-sm">${folderOpts}</select>
          </div>
          <input class="t-prompt" type="text" value="${escapeHtml(t.custom_prompt || "")}" placeholder="可选：给该 AI 的附加提示词（例如：重点总结实验与防御机制）" />
          <div class="row-actions">
            <button class="btn btn-primary btn-sm btn-dispatch">${ICONS.send}<span>分发处理</span></button>
            ${t.result_paper_id ? `<button class="btn btn-ghost btn-sm btn-open-paper" data-pid="${t.result_paper_id}">${ICONS.book}<span>打开精读</span></button>` : ""}
            ${t.ai_response ? `<button class="btn btn-ghost btn-sm btn-view-resp">${ICONS.doc}<span>查看输出</span></button>` : ""}
            <button class="btn btn-danger-ghost btn-sm btn-del-task">移除</button>
          </div>
        </div>
      `;
    })
    .join("");

  list.querySelectorAll(".relay-task-card").forEach((card) => {
    const tid = Number(card.dataset.id);
    const t = state.relayTasks.find((x) => x.id === tid);
    if (t?.target_folder_id) {
      card.querySelector(".t-folder").value = String(t.target_folder_id);
    }
    card.querySelector(".btn-dispatch").addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "处理中...";
      try {
        const res = await api(`/api/relay/tasks/${tid}/dispatch`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            target_ai: card.querySelector(".t-ai").value,
            save_target: card.querySelector(".t-save").value,
            target_folder_id: card.querySelector(".t-folder").value ? Number(card.querySelector(".t-folder").value) : null,
            custom_prompt: card.querySelector(".t-prompt").value.trim(),
          }),
        });
        await loadRelayTasks();
        await loadFolders();
        await loadPapers();
        showToast(`已分发完成 (${res.dispatch?.status || "ok"})`);
      } catch (err) {
        showToast("分发失败: " + err.message);
      } finally {
        btn.disabled = false;
      }
    });
    card.querySelector(".btn-open-paper")?.addEventListener("click", async (e) => {
      const pid = Number(e.currentTarget.dataset.pid);
      document.querySelector('.nav-btn[data-tab="vault"]').click();
      await selectPaper(pid);
    });
    card.querySelector(".btn-view-resp")?.addEventListener("click", () => {
      openModal(
        "AI 响应 / IDE MCP 提示词包",
        `<pre class="code-box" style="max-height:420px;">${escapeHtml(t.ai_response || t.error_msg || "")}</pre>`
      );
    });
    card.querySelector(".btn-del-task").addEventListener("click", async () => {
      await api(`/api/relay/tasks/${tid}`, { method: "DELETE" });
      await loadRelayTasks();
    });
  });
}

$("btn-relay-ingest").addEventListener("click", async () => {
  const txt = $("relay-textarea").value.trim();
  if (!txt) return showToast("请先粘贴聊天记录或论文链接");
  const res = await api("/api/relay/ingest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      raw_text: txt,
      source_group: $("relay-source-group").value.trim() || "WebUI Paste",
      sender_filter: $("relay-sender-filter").value.trim(),
      fetch_web_hints: $("relay-fetch-hints").checked,
      target_ai: $("relay-default-ai").value,
      save_target: $("relay-default-save").value,
      target_folder_id: $("relay-default-folder").value ? Number($("relay-default-folder").value) : null,
    }),
  });
  $("relay-textarea").value = "";
  await loadRelayTasks();
  showToast(`已解析出 ${res.tasks.length} 条文献任务`);
});

async function handleRelayFileUpload(file) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("sender_filter", $("relay-sender-filter").value.trim());
  fd.append("fetch_web_hints", String($("relay-fetch-hints").checked));
  fd.append("target_ai", $("relay-default-ai").value);
  fd.append("save_target", $("relay-default-save").value);
  if ($("relay-default-folder").value) fd.append("target_folder_id", $("relay-default-folder").value);
  const res = await api("/api/relay/upload", { method: "POST", body: fd });
  await loadRelayTasks();
  showToast(`从 ${file.name} 解析出 ${res.tasks.length} 条任务`);
}

$("relay-file-input").addEventListener("change", (e) => {
  if (e.target.files[0]) handleRelayFileUpload(e.target.files[0]);
});
const dz = $("relay-dropzone");
dz.addEventListener("dragover", (e) => {
  e.preventDefault();
  dz.classList.add("dragover");
});
dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
dz.addEventListener("drop", (e) => {
  e.preventDefault();
  dz.classList.remove("dragover");
  if (e.dataTransfer.files[0]) handleRelayFileUpload(e.dataTransfer.files[0]);
});
$("btn-refresh-relay").addEventListener("click", () => loadRelayTasks());
$("relay-status-filter").addEventListener("change", () => loadRelayTasks());

// ==================== BOOTSTRAP ====================
(async function init() {
  try {
    await loadConfig();
    await loadFolders();
    await loadPapers();
    await loadRelayTasks();
    if (state.papers.length > 0) {
      const preferred = state.papers.find((p) => p.has_pdf) || state.papers[0];
      await selectPaper(preferred.id);
    }
  } catch (err) {
    showToast("初始化加载失败: " + (err?.message || String(err)));
  }

  // Auto-poll incoming forwards from Windows Share Target / inbox
  setInterval(() => {
    if (document.visibilityState !== "visible") return;
    loadRelayTasks({ silent: true }).catch(() => {});
  }, 2500);
})();
