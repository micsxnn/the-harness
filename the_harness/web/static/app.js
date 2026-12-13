/* The Harness — local web interface. No build step, no framework: the app keeps
   a single source of truth and renders it.  */
"use strict";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, children = []) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "html") node.innerHTML = value;
    else if (key === "style") node.setAttribute("style", value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (key === "dataset") Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of [].concat(children)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
};
const svg = (paths, cls = "") => {
  const NS = "http://www.w3.org/2000/svg";
  const node = document.createElementNS(NS, "svg");
  if (cls) node.setAttribute("class", cls);
  node.setAttribute("viewBox", "0 0 24 24");
  node.setAttribute("aria-hidden", "true");
  for (const d of [].concat(paths)) {
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d);
    node.append(path);
  }
  return node;
};

let layoutNarrow = null;

const state = {
  data: null,
  messages: [],
  streaming: null,
  events: null,
  seq: 0,
  busy: false,
  selectionElements: [],
  autoScroll: true,
  lastPlan: null,
  editingProvider: null,
  folderPath: null,
  runningTools: new Set(),
  openTools: new Set(),
  openPopover: null,
  openTip: null,
  prefs: null,
};

/* ------------------------------------------------------------------ requests */
async function api(path, body, method) {
  const options = {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: { "X-Harness": "1", Accept: "application/json" },
    credentials: "same-origin",
  };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const text = await response.text();
  let payload = {};
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    payload = { error: text.slice(0, 300) };
  }
  if (!response.ok) {
    const error = new Error(payload.error || response.statusText || "falha na requisição");
    error.status = response.status;
    throw error;
  }
  return payload;
}

function toast(message, kind = "") {
  const node = el("div", { class: "toast " + kind, text: message });
  $("toasts").append(node);
  setTimeout(() => {
    node.style.opacity = "0";
    node.style.transition = "opacity .2s, transform .2s";
    node.style.transform = "translateY(4px)";
    setTimeout(() => node.remove(), 220);
  }, kind === "error" ? 5200 : 3000);
}

function report(error) {
  console.error(error);
  toast(error && error.message ? error.message : String(error), "error");
}

/* --------------------------------------------------------------- formatting */
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (c) => ESCAPES[c]);

function inline(text) {
  let out = escapeHtml(text);
  const codes = [];
  out = out.replace(/`([^`]+)`/g, (_, code) => {
    codes.push(code);
    return "\u0000" + (codes.length - 1) + "\u0001";
  });
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer noopener">$1</a>');
  return out.replace(/\u0000(\d+)\u0001/g, (_, index) => "<code>" + codes[Number(index)] + "</code>");
}

function renderMarkdown(source) {
  const lines = String(source || "").split("\n");
  const parts = [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (/^\s*```/.test(line)) {
      const body = [];
      index += 1;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) {
        body.push(lines[index]);
        index += 1;
      }
      index += 1;
      parts.push(
        '<div class="code-wrap"><button class="copy-code" type="button">copiar</button><pre><code>' +
          escapeHtml(body.join("\n")) +
          "</code></pre></div>"
      );
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const level = Math.min(heading[1].length + 1, 5);
      parts.push("<h" + level + ">" + inline(heading[2]) + "</h" + level + ">");
      index += 1;
      continue;
    }
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items = [];
      while (index < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[index])) {
        items.push("<li>" + inline(lines[index].replace(/^\s*([-*+]|\d+\.)\s+/, "")) + "</li>");
        index += 1;
      }
      parts.push(ordered ? "<ol>" + items.join("") + "</ol>" : "<ul>" + items.join("") + "</ul>");
      continue;
    }
    if (/^\s*>/.test(line)) {
      const quote = [];
      while (index < lines.length && /^\s*>/.test(lines[index])) {
        quote.push(inline(lines[index].replace(/^\s*>\s?/, "")));
        index += 1;
      }
      parts.push("<blockquote>" + quote.join("<br>") + "</blockquote>");
      continue;
    }
    if (/^\s*(---|\*\*\*)\s*$/.test(line)) {
      parts.push("<hr>");
      index += 1;
      continue;
    }
    if (!line.trim()) {
      index += 1;
      continue;
    }
    const paragraph = [];
    while (
      index < lines.length &&
      lines[index].trim() &&
      !/^\s*([-*+]|\d+\.)\s+/.test(lines[index]) &&
      !/^\s*#/.test(lines[index]) &&
      !/^\s*```/.test(lines[index])
    ) {
      paragraph.push(inline(lines[index]));
      index += 1;
    }
    parts.push("<p>" + paragraph.join("<br>") + "</p>");
  }
  return parts.join("");
}

const formatBytes = (bytes) => {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(bytes < 10240 ? 1 : 0) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
};

const formatTime = (value) => {
  const date = value ? new Date(value) : new Date();
  if (Number.isNaN(date.getTime())) return "";
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" });
};

const TOOL_TITLES = {
  read: "Ler arquivo",
  write: "Escrever arquivo",
  edit: "Editar arquivo",
  list: "Listar pasta",
  glob: "Buscar arquivos",
  grep: "Buscar conteúdo",
  bash: "Terminal",
  webfetch: "Buscar na web",
  todo: "Plano",
  browser: "Navegador",
  preview: "Preview",
  theme: "Tema",
};
const TOOL_ICONS = {
  read: ["M7 4h7l4 4v12H7z", "M14 4v4h4"],
  write: ["M5 19l3-3 9-9 3 3-9 9z", "M14 7l3 3"],
  edit: ["M5 19l3-3 9-9 3 3-9 9z"],
  list: ["M3 7h6l2 2h10v9H3z"],
  glob: ["M4 6h7l2 2h7v10H4z", "M9 12h6"],
  grep: ["M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z", "m16 16 4 4"],
  bash: ["M4 6h16v12H4z", "m7 10 2 2-2 2", "M12 14h4"],
  webfetch: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z", "M3.5 12h17"],
  todo: ["M9 5h11M9 12h11M9 19h11", "m4 5 1.5 1.5L7.5 4"],
  browser: ["M4 6h16v12H4z", "M4 9h16"],
  preview: ["M3 5h18v14H3z", "m10 9 5 3-5 3z"],
  theme: ["M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2s-1-1.5-1-2.5 1-1.5 2-1.5h2a4 4 0 0 0 4-4c0-4.4-4-8-9-8Z"],
};

function toolSummary(name, input) {
  if (!input) return "";
  if (name === "bash") return String(input.command || "").split("\n")[0];
  if (name === "read" || name === "write" || name === "edit" || name === "list") return String(input.path || "");
  if (name === "glob" || name === "grep") return [input.pattern, input.path].filter(Boolean).join(" · ");
  if (name === "webfetch") return String(input.url || "");
  if (name === "browser") return String(input.url || input.action || "");
  if (name === "preview") return String(input.target || input.path || "");
  if (name === "todo") return Array.isArray(input.items) ? input.items.length + " itens" : "";
  if (name === "theme") return String(input.action || "");
  return "";
}

/* --------------------------------------------------------------- rendering */
function render() {
  if (state.data) $("app").classList.toggle("is-running", !!state.data.running);
  renderHeader();
  renderSessions();
  renderThread();
  renderComposer();
  renderWorkspace();
}

function renderHeader() {
  const data = state.data;
  if (!data) return;
  const session = data.session || {};
  const title = session.title || "Nova sessão";
  $("sessionTitle").textContent = title;
  document.title = title === "Nova sessão" ? "The Harness" : title + " — The Harness";
  const provider = (data.providers || []).find((p) => p.id === data.active_provider);
  const model = data.active_model || "sem modelo";
  $("sessionSub").textContent = (provider ? provider.name : "sem provedor") + " · " + model;
  $("modelLabel").textContent = model;
  $("modelDot").className = "status-dot" + (provider && provider.has_key ? " ready" : "");
  $("workspaceName").textContent = data.config.workspace_name || "workspace";
  $("workspaceChip").title = data.config.workspace || "";
  $("appVersion").textContent = "v" + ((data.app && data.app.version) || "0");
  $("providerState").textContent = provider && provider.has_key ? "provedor pronto" : "sem chave de API";
  $("planButton").classList.toggle("on", !!data.config.plan_mode);
  renderAccess(data.config.approval || "ask");
  renderContext(data.config);
  applyTheme(data.config.custom_theme_record);
}

const ACCESS = {
  ask: { label: "Aprovar", title: "Perguntar antes de cada ferramenta" },
  auto: { label: "Automático", title: "Ferramentas automáticas dentro do workspace" },
  full: { label: "Acesso total", title: "Acesso a qualquer caminho do computador" },
};

function renderAccess(level) {
  const info = ACCESS[level] || ACCESS.ask;
  $("accessButton").dataset.level = level;
  $("accessLabel").textContent = info.label;
  $("accessButton").title = info.title;
  document.querySelectorAll("#accessMenu [data-level]").forEach((item) =>
    item.classList.toggle("active", item.dataset.level === level)
  );
}

function formatTokens(value) {
  if (!value) return "0";
  return value >= 1000 ? (value / 1000).toFixed(value >= 10000 ? 0 : 1) + "k" : String(value);
}

function contextNumbers(config) {
  const budget = Number(config.context_budget) || 60000;
  const usage = config.last_usage || {};
  const prompt = Number(usage.prompt_tokens) || 0;
  const completion = Number(usage.completion_tokens) || 0;
  const steps = Number(usage.steps) || 0;
  const cached = Number(usage.cached_tokens) || 0;
  return { budget, prompt, completion, steps, cached, ratio: budget > 0 ? Math.min(1, prompt / budget) : 0 };
}

function renderContext(config) {
  const { budget, prompt, completion, steps, cached, ratio } = contextNumbers(config);
  const fill = $("contextFill");
  fill.style.width = (ratio * 100).toFixed(1) + "%";
  fill.className = ratio > 0.9 ? "danger" : ratio > 0.75 ? "warn" : "";
  $("contextText").textContent = Math.round(ratio * 100) + "%";
  $("tipPercent").textContent = Math.round(ratio * 100) + "%";
  $("tipUsed").textContent = formatTokens(prompt) + " tokens";
  $("tipBudget").textContent = formatTokens(budget) + " tokens";
  $("tipSteps").textContent = steps ? steps + (steps === 1 ? " passo" : " passos") : "—";
  $("tipOutput").textContent = completion ? formatTokens(completion) + " tokens" : "—";
  const cachedRow = $("tipCachedRow");
  if (cachedRow) {
    cachedRow.hidden = !cached;
    $("tipCached").textContent = formatTokens(cached) + " tokens";
  }
  $("tipHint").textContent =
    ratio > 0.9
      ? "Muito cheio: a próxima mensagem compacta o histórico antes de seguir."
      : ratio > 0.75
        ? "Acima de 75%: o histórico começa a ser resumido automaticamente."
        : "Sobra espaço; o agente só compacta quando o contexto aperta.";
}

function renderSessions() {
  const data = state.data;
  if (!data) return;
  const query = ($("sessionSearch").value || "").trim().toLowerCase();
  const sessions = (data.sessions || []).filter((item) => !query || String(item.title || "").toLowerCase().includes(query));
  const activeId = data.session && data.session.id;
  $("sessionList").replaceChildren(
    ...sessions.map((item) =>
      el("div", { class: "session-row" + (item.id === activeId ? " active" : ""), dataset: { id: item.id } }, [
        el("button", { class: "session-main", type: "button", title: item.title || "", onclick: () => openSession(item.id) }, [
          el("span", { class: "session-title", text: item.title || "Sem título" }),
          el("span", {
            class: "session-sub",
            text: [item.model || "", formatTime(item.updated || item.created)].filter(Boolean).join(" · "),
          }),
        ]),
        el("div", { class: "session-actions" }, [
          el("button", {
            title: "Renomear",
            "aria-label": "Renomear",
            onclick: (event) => { event.stopPropagation(); renameSession(item); },
          }, [svg(["M4 20h4l10-10-4-4L4 16z"])]),
          el("button", {
            title: "Excluir",
            "aria-label": "Excluir",
            onclick: (event) => { event.stopPropagation(); deleteSession(item); },
          }, [svg(["M5 7h14", "M9 7V5h6v2", "M7 7l1 12h8l1-12"])]),
        ]),
      ])
    )
  );
  $("sidebarEmpty").hidden = sessions.length > 0;
}

const assistantLabel = () =>
  el("div", { class: "msg-label" }, [
    el("span", { class: "avatar" }, [svg(["M4 7.5 12 3l8 4.5v9L12 21l-8-4.5z"])]),
    "assistente",
  ]);

function renderThread() {
  const items = [];
  for (const message of state.messages) {
    if (!message || !message.role) continue;
    if (message.role === "user") {
      items.push(el("div", { class: "message user" }, [el("div", { class: "bubble", text: String(message.content || "") })]));
    } else if (message.role === "assistant") {
      if (message.content) {
        items.push(
          el("div", { class: "message assistant" }, [
            assistantLabel(),
            el("div", { class: "assistant-body", html: renderMarkdown(message.content) }),
          ])
        );
      }
      for (const call of message.tool_calls || []) items.push(toolCard(call));
    } else if (message.role === "tool") {
      items.push(toolResultCard(message));
    } else if (message.role === "notice") {
      items.push(
        el("div", { class: "notice" }, [
          svg(["M12 4 2.5 20h19z", "M12 10v5", "M12 17.5h.01"]),
          el("div", { html: inline(message.content || "") }),
        ])
      );
    } else if (message.role === "error") {
      items.push(el("div", { class: "error-card", text: message.content || "Erro" }));
    } else if (message.role === "approval" && message.content) {
      items.push(approvalCard(message.content));
    }
  }
  if (state.streaming !== null) {
    items.push(
      el("div", { class: "message assistant" }, [
        assistantLabel(),
        el("div", { class: "assistant-body streaming", text: state.streaming || "…" }),
      ])
    );
  }
  const open = new Set(
    [...$("thread").querySelectorAll(".tool-card[open]")].map((node) => node.dataset.call || node.dataset.result)
  );
  $("emptyState").hidden = items.length > 0;
  $("thread").replaceChildren(...items);
  /* O transcript é redesenhado a cada delta de streaming. Sem isto, um cartão
     de ferramenta aberto fecharia sozinho no meio da leitura. */
  for (const node of $("thread").querySelectorAll(".tool-card")) {
    const id = node.dataset.call || node.dataset.result;
    if (id && (state.openTools.has(id) || open.has(id))) node.open = true;
  }
  if (items.length && state.autoScroll) {
    const wrap = $("threadWrap");
    wrap.scrollTop = wrap.scrollHeight;
  }
}

function toolCard(call) {
  const name = call.function ? call.function.name : call.name;
  const raw = call.function ? call.function.arguments : call.arguments;
  let input = {};
  try {
    input = typeof raw === "string" ? JSON.parse(raw || "{}") : raw || {};
  } catch {
    input = { raw: raw };
  }
  const id = call.id || "";
  const running = state.runningTools.has(id);
  const answered = state.messages.some((m) => m && m.role === "tool" && m.tool_call_id === id);
  return el("details", { class: "tool-card", dataset: { call: id } }, [
    el("summary", {}, [
      el("span", { class: "tool-icon" }, [svg(TOOL_ICONS[name] || TOOL_ICONS.bash)]),
      el("span", { class: "tool-name", text: TOOL_TITLES[name] || name || "ferramenta" }),
      el("span", { class: "tool-arg", text: toolSummary(name, input) }),
      el("span", { class: "tool-state" + (running ? "" : answered ? " ok" : ""), text: running ? "executando" : answered ? "ok" : "aguardando" }),
    ]),
    el("div", { class: "tool-body" }, [
      el("div", { class: "tool-block" }, [
        el("label", { text: "entrada" }),
        el("pre", { text: JSON.stringify(input, null, 2) }),
      ]),
    ]),
  ]);
}

function findCall(id) {
  for (const message of state.messages) {
    for (const call of (message && message.tool_calls) || []) {
      if (call.id === id) return call;
    }
  }
  return null;
}

function toolResultCard(message) {
  const id = message.tool_call_id || "";
  const parent = findCall(id);
  const name = parent && parent.function ? parent.function.name : "ferramenta";
  const content = typeof message.content === "string" ? message.content : JSON.stringify(message.content, null, 2);
  const failed = message.ok === false;
  return el("details", { class: "tool-card", dataset: { result: id } }, [
    el("summary", {}, [
      el("span", { class: "tool-icon" }, [svg(TOOL_ICONS[name] || TOOL_ICONS.bash)]),
      el("span", { class: "tool-name", text: "Resultado" }),
      el("span", { class: "tool-arg", text: (TOOL_TITLES[name] || name) + " · " + String(content).length + " caracteres" }),
      el("span", { class: "tool-state " + (failed ? "err" : "ok"), text: failed ? "falhou" : "ok" }),
    ]),
    el("div", { class: "tool-body" }, [
      el("div", { class: "tool-block" }, [el("pre", { text: String(content).slice(0, 8000) })]),
    ]),
  ]);
}

function approvalCard(request) {
  const label = TOOL_TITLES[request.tool] || request.tool || "ferramenta";
  return el("div", { class: "approval" }, [
    el("div", { class: "approval-head" }, [svg(["M12 4 2.5 20h19z", "M12 10v5"]), "Aprovar " + label + "?"]),
    el("pre", { text: stringify(request.arguments || request.detail || {}).slice(0, 2000) }),
    el("div", { class: "approval-actions" }, [
      el("button", { class: "mini-btn", type: "button", onclick: () => approve(request.id, "deny") }, ["Recusar"]),
      el("button", { class: "mini-btn", type: "button", onclick: () => approve(request.id, "always") }, ["Sempre permitir"]),
      el("button", { class: "mini-btn primary", type: "button", onclick: () => approve(request.id, "allow") }, ["Permitir"]),
    ]),
  ]);
}

function renderComposer() {
  const running = !!(state.data && state.data.running);
  $("stopButton").hidden = !running;
  $("sendButton").hidden = running;
  $("sendButton").disabled = running || state.busy;
  const plan = state.lastPlan;
  if (plan && Array.isArray(plan.items) && plan.items.length) {
    $("planPanel").hidden = false;
    const done = plan.items.filter((item) => item.status === "completed").length;
    $("planCount").textContent = done + " de " + plan.items.length + " concluídas";
    $("planList").replaceChildren(
      ...plan.items.map((item) => el("li", { class: item.status || "", text: item.content || item.text || "" }))
    );
  } else {
    $("planPanel").hidden = true;
  }
  const selection = state.selectionElements || [];
  $("selectionCount").textContent = selection.length + (selection.length === 1 ? " selecionado" : " selecionados");
  $("finishSelection").disabled = selection.length === 0;
  $("selectionHint").hidden = selection.length === 0;
  $("selectionHint").textContent = selection.length ? selection.length + " elemento(s) do preview prontos para enviar" : "";
}

/* -------------------------------------------------------------- workspace */
async function loadTree(path = "", container = null) {
  const target = container || $("tree");
  if (!container) target.replaceChildren(el("div", { class: "tree-loading", text: "Carregando…" }));
  try {
    const listing = await api("/api/tree?path=" + encodeURIComponent(path));
    if (!container) {
      $("treeRoot").textContent = listing.name || "workspace";
      $("treePath").textContent = listing.path ? "/" + listing.path : "";
    }
    const rows = listing.entries.map((entry) => {
      if (entry.type === "dir") {
        const children = el("div", { class: "tree-children", hidden: true });
        const row = el("button", { class: "tree-row", type: "button", role: "treeitem", dataset: { path: entry.path }, title: entry.name }, [
          el("span", { class: "tree-caret" }, [svg(["M9 6l6 6-6 6"])]),
          el("span", { class: "tree-icon folder" }, [svg(["M3 7h6l2 2h10v9H3z"])]),
          el("span", { class: "tree-name", text: entry.name }),
        ]);
        const node = el("div", { class: "tree-node" }, [row, children]);
        row.addEventListener("click", async () => {
          const open = node.classList.toggle("open");
          children.hidden = !open;
          if (open && !children.dataset.loaded) {
            children.dataset.loaded = "1";
            await loadTree(entry.path, children);
          }
        });
        return node;
      }
      const extension = (entry.name.split(".").pop() || "").toLowerCase();
      const html = ["html", "htm", "svg", "xhtml"].includes(extension);
      const row = el("button", {
        class: "tree-row",
        type: "button",
        role: "treeitem",
        title: html ? "Abrir no preview" : "Ler arquivo",
        onclick: () => (html ? openPreview(entry.path) : openFile(entry.path, row)),
      }, [
        el("span", { class: "tree-caret" }),
        el("span", { class: "tree-icon" }, [svg(["M7 4h7l4 4v12H7z", "M14 4v4h4"])]),
        el("span", { class: "tree-name", text: entry.name }),
        el("span", { class: "tree-size", text: formatBytes(entry.size) }),
      ]);
      return el("div", { class: "tree-node" }, [row]);
    });
    target.replaceChildren(...rows);
    if (!container) $("tree").dataset.loaded = "1";
    if (!rows.length) target.replaceChildren(el("div", { class: "tree-loading", text: "Pasta vazia." }));
  } catch (error) {
    report(error);
  }
}

async function openFile(path, row) {
  try {
    const file = await api("/api/file?path=" + encodeURIComponent(path));
    document.querySelectorAll(".tree-row.active").forEach((node) => node.classList.remove("active"));
    if (row) row.classList.add("active");
    $("fileEmpty").hidden = true;
    $("filesPane").classList.add("has-file");
    $("fileContent").hidden = false;
    $("fileName").textContent = file.name;
    $("fileMeta").textContent = [formatBytes(file.size), file.truncated ? "truncado" : ""].filter(Boolean).join(" · ");
    $("fileCode").textContent = file.content
      .split("\n")
      .slice(0, 5000)
      .map((line, index) => String(index + 1).padStart(4, " ") + "  " + line)
      .join("\n");
    $("openInPreview").onclick = () => openPreview(file.path);
    showPanel(true);
    setPanelTab("files");
  } catch (error) {
    report(error);
  }
}

function previewSrc(preview) {
  if (!preview) return "";
  /* Sites externos passam por /origin: a moldura fica no mesmo host do app e o
     site roda num iframe sem acesso ao cookie. Fechar o painel mantém a sessão. */
  if (preview.kind === "url" && preview.url) return "/origin?url=" + encodeURIComponent(preview.url);
  return preview.url || "";
}

async function openPreview(target) {
  if (!target) return;
  try {
    const preview = await api("/api/preview", { target });
    applyPreview(preview);
    showPanel(true);
    setPanelTab("preview");
  } catch (error) {
    report(error);
  }
}

function applyPreview(preview) {
  const frame = $("previewFrame");
  if (!preview) {
    frame.removeAttribute("src");
    $("previewEmpty").hidden = false;
    $("openExternal").hidden = true;
    return;
  }
  const src = previewSrc(preview);
  if (frame.getAttribute("src") !== src) frame.setAttribute("src", src);
  $("previewUrl").value = preview.kind === "url" ? preview.url || "" : preview.path || "";
  $("previewEmpty").hidden = true;
  $("openExternal").hidden = preview.kind !== "url";
  $("openExternal").href = preview.url || "";
  $("openExternal").target = "_blank";
  $("openExternal").rel = "noreferrer noopener";
  $("previewNote").hidden = preview.kind !== "url";
}

function renderWorkspace() {
  const data = state.data;
  if (!data) return;
  if (data.preview) applyPreview(data.preview);
  state.selectionElements = data.selection || [];
  renderSelection();
}

function renderSelection() {
  $("selectionList").replaceChildren(
    ...(state.selectionElements || []).map((item, index) =>
      el("div", { class: "selection-item" }, [
        el("b", { text: "[#" + (index + 1) + "]" }),
        el("code", { text: "<" + (item.tag || "?") + "> " + (item.selector || "") }),
      ])
    )
  );
}

/* ------------------------------------------------------------------- theme */
/* Cada variável do CSS vem de uma cor do tema; o que o tema não define cai
   na paleta do tema escuro. Assim nenhuma superfície fica com a cor antiga. */
const THEME_VARS = {
  "--bg": "window",
  "--chrome": "chrome",
  "--sidebar": "sidebar",
  "--surface": "content",
  "--surface-2": "card",
  "--surface-3": "field",
  "--field": "field",
  "--code": "code",
  "--text": "text",
  "--muted": "secondary",
  "--muted-2": "tertiary",
  "--border": "border",
  "--border-strong": "border_strong",
  "--accent": "accent",
  "--user-text": "user_text",
  "--danger": "danger",
  "--ok": "success",
  "--warn": "warning",
};

function relativeLuminance(color) {
  const value = String(color || "").trim();
  const match = /^#([0-9a-f]{6})$/i.exec(value) || /^#([0-9a-f]{3})$/i.exec(value);
  if (!match) return 0;
  let hex = match[1];
  if (hex.length === 3) hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
  const channels = [0, 2, 4].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function hexAlpha(color, alpha) {
  const value = String(color || "").trim();
  if (/^#([0-9a-f]{6})$/i.test(value)) return value + alpha;
  if (/^#([0-9a-f]{3})$/i.test(value)) {
    const [, r, g, b] = value;
    return "#" + r + r + g + g + b + b + alpha;
  }
  return value || "transparent";
}

function readableInk(color, lightInk = "#f5f8fb", darkInk = "#101418") {
  const base = relativeLuminance(color);
  const white = 1.05 / (base + 0.05);
  const dark = (base + 0.05) / (relativeLuminance(darkInk) + 0.05);
  return white >= dark ? lightInk : darkInk;
}

function storedMode() {
  try {
    const saved = localStorage.getItem("harness.mode");
    if (saved === "light" || saved === "dark") return saved;
  } catch (error) {
    /* modo privado: segue a preferência do sistema */
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(record) {
  const root = document.documentElement;
  const colors = (record && record.colors) || null;
  for (const variable of Object.keys(THEME_VARS)) root.style.removeProperty(variable);
  ["--accent-soft", "--accent-border", "--accent-2", "--glow-1", "--glow-2", "--accent-ink",
   "--code-ink", "--on-indigo", "--on-indigo-muted", "--composer-bg", "--composer-ink", "--pattern"]
    .forEach((name) => root.style.removeProperty(name));
  root.dataset.themeName = "";
  root.dataset.mode = storedMode();
  if (!colors) {
    root.style.removeProperty("--user-bubble");
    root.style.removeProperty("--user-text");
    root.style.removeProperty("--bg-image");
    root.style.removeProperty("--bg-wash");
    root.dataset.photo = "off";
    return;
  }
  for (const [variable, key] of Object.entries(THEME_VARS)) {
    if (colors[key]) root.style.setProperty(variable, colors[key]);
  }
  if (colors.window) {
    const base01 = relativeLuminance(colors.window);
    root.style.setProperty("--user-bubble", base01 > 0.45
      ? hexAlpha(colors.text || "#0b0d12", "10")
      : hexAlpha(colors.text || "#ffffff", "0f"));
    root.style.setProperty("--user-text", colors.text || (base01 > 0.45 ? "#0b0d12" : "#eef0f5"));
  }
  if (colors.text && colors.window) {
    const dark = relativeLuminance(colors.window) < 0.45;
    document.documentElement.dataset.mode = dark ? "dark" : "light";
  }
  if (colors.accent) {
    root.style.setProperty("--accent-soft", hexAlpha(colors.accent, "24"));
    root.style.setProperty("--accent-border", hexAlpha(colors.accent, "66"));
    root.style.setProperty("--glow-1", hexAlpha(colors.accent, "1f"));
    root.style.setProperty("--glow-2", hexAlpha(colors.accent, "12"));
    root.style.setProperty("--accent-ink", readableInk(colors.accent, "#ffffff", "#0b1016"));
  }
  if (colors.code) {
    root.style.setProperty("--code-ink", readableInk(colors.code, "#f1ebdd", "#101418"));
  }
  if (colors.sidebar) {
    const ink = readableInk(colors.sidebar, "#f5f0e4", "#1a1712");
    root.style.setProperty("--on-indigo", ink);
    root.style.setProperty("--on-indigo-muted", hexAlpha(ink, "b8"));
    root.style.setProperty("--composer-bg", colors.sidebar);
    root.style.setProperty("--composer-ink", ink);
  }
  if (colors.card || colors.content) {
    root.style.setProperty("--pattern", colors.card || colors.content);
  }
  applyBackground(record);
}

/* A edição clara e a noturna são o mesmo livro em duas luzes. Temas do agente
   continuam mandando enquanto estiverem aplicados. */
function toggleThemeMode() {
  if (state.data && state.data.config && state.data.config.custom_theme_record) {
    toast("Tema personalizado ativo. Volte à edição padrão para alternar a luz.");
    return;
  }
  const next = document.documentElement.dataset.mode === "dark" ? "light" : "dark";
  document.documentElement.dataset.mode = next;
  try {
    localStorage.setItem("harness.mode", next);
  } catch (error) {
    /* segue só nesta aba */
  }
  renderThemeGrid();
}

/* Foto de fundo + color cast. O véu (background_dim 0-0.85) escurece a foto
   até o texto continuar legível; as superfícies da interface ficam translúcidas
   para a foto aparecer nas bordas sem atravessar a leitura. */
function applyBackground(record) {
  const root = document.documentElement;
  const image = record && record.background_image;
  const colors = (record && record.colors) || {};
  if (!image) {
    root.style.removeProperty("--bg-image");
    root.style.removeProperty("--bg-wash");
    root.style.removeProperty("--photo-fade");
    root.dataset.photo = "off";
    return;
  }
  const dim = Math.min(0.85, Math.max(0, Number(record.background_dim ?? 0.2)));
  const base = colors.window || "#08090c";
  const light = isLightColor(base);
  if (record.background_url) {
    root.style.setProperty("--bg-image", 'url("' + String(record.background_url).replace(/"/g, "%22") + '")');
  } else {
    root.style.setProperty("--bg-image", 'url("/api/background?theme=' + encodeURIComponent(record.id || "") + '")');
  }
  // tema claro: o véu não escurece, ele lava a foto no tom do papel
  const top = (light ? 0.22 : 0.30) + dim * 0.55;
  const bottom = (light ? 0.34 : 0.45) + dim * 0.5;
  root.style.setProperty(
    "--bg-wash",
    "linear-gradient(" + hexAlpha(base, clamp01(top)) + ", " + hexAlpha(base, clamp01(bottom)) + ")"
  );
  // quanto a superfície se abre para a foto aparecer
  root.style.setProperty("--photo-fade", light ? "0.20" : "0.12");
  root.dataset.photo = "on";
}

/* ------------------------------------------------------------------ events */
function stringify(value) {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function refreshThread() {
  const wrap = $("threadWrap");
  state.autoScroll = wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight < 140;
  renderThread();
}

function setRunning(running) {
  if (state.data) state.data.running = running;
  $("app").classList.toggle("is-running", !!running);
  renderComposer();
}

function pushMessage(message) {
  if (!message) return;
  if (message.role === "assistant" && message.content) state.messages.push(message);
}

function handleEvent(event) {
  if (!event || typeof event.type !== "string") return;
  if (event.seq) state.seq = Math.max(state.seq, event.seq);
  switch (event.type) {
    case "run_start":
      state.streaming = null;
      state.runningTools.clear();
      setRunning(true);
      refreshThread();
      break;
    case "user_message":
      state.messages.push({ role: "user", content: event.text || event.content || "" });
      refreshThread();
      break;
    case "assistant_start":
      state.streaming = "";
      refreshThread();
      break;
    case "assistant_delta":
      state.streaming = (state.streaming || "") + (event.text || "");
      refreshThread();
      break;
    case "reasoning_delta":
      if (state.data && state.data.config.show_reasoning) {
        state.streaming = (state.streaming || "") + (event.text || "");
        refreshThread();
      }
      break;
    case "assistant_done": {
      const message = event.message || { role: "assistant", content: state.streaming || "" };
      state.streaming = null;
      if (message && (message.content || (message.tool_calls || []).length)) state.messages.push(message);
      for (const call of (message && message.tool_calls) || []) if (call.id) state.runningTools.add(call.id);
      refreshThread();
      break;
    }
    case "tool_start":
      if (event.id) state.runningTools.add(event.id);
      refreshThread();
      break;
    case "tool_end":
      if (event.id) state.runningTools.delete(event.id);
      if (event.message) state.messages.push(event.message);
      else if (event.result !== undefined) {
        state.messages.push({
          role: "tool",
          tool_call_id: event.id,
          content: stringify(event.result),
          ok: event.ok !== false,
        });
      }
      refreshThread();
      break;
    case "approval_request":
      state.messages.push({ role: "approval", content: event });
      refreshThread();
      break;
    case "approval_resolved":
      state.messages = state.messages.filter((m) => !(m.role === "approval" && m.content && m.content.id === event.id));
      refreshThread();
      break;
    case "usage":
      if (state.data && event.usage) state.data.config.last_usage = event.usage;
      renderHeader();
      if (state.openTip === "contextTip") showTip("contextTip", $("contextMeter"));
      break;
    case "context_retry":
      if (state.data && event.budget) state.data.config.context_budget = event.budget;
      renderHeader();
      break;
    case "notice":
      state.messages.push({ role: "notice", content: event.text || event.message || "" });
      refreshThread();
      break;
    case "error":
      state.messages.push({ role: "error", content: event.text || event.message || "Erro" });
      setRunning(false);
      state.streaming = null;
      refreshThread();
      break;
    case "run_done":
      setRunning(false);
      state.runningTools.clear();
      state.streaming = null;
      state.messages = state.messages.filter((m) => m.role !== "approval");
      refreshThread();
      break;
    case "plan":
      state.lastPlan = event.plan || event;
      renderComposer();
      break;
    case "preview_open":
      applyPreview(event.target);
      showPanel(true);
      setPanelTab("preview");
      break;
    case "preview_cleared":
      applyPreview(null);
      break;
    case "selection_changed":
      state.selectionElements = event.elements || [];
      renderSelection();
      renderComposer();
      break;
    case "theme_options":
      if (state.data) state.data.theme_options = event.options || [];
      renderThemeOptions();
      openModal("themeModal");
      break;
    case "theme_apply":
      if (state.data) state.data.config.custom_theme_record = event.theme;
      applyTheme(event.theme);
      toast("Tema aplicado: " + ((event.theme && event.theme.name) || "personalizado"));
      break;
    case "config_changed":
      if (state.data && event.config) state.data.config = event.config;
      renderHeader();
      break;
    case "session_updated":
    case "session_opened":
      refresh();
      break;
    default:
      break;
  }
}

function connect() {
  if (state.events) state.events.close();
  const source = new EventSource("/api/events?since=" + state.seq);
  state.events = source;
  source.onmessage = (message) => {
    try {
      handleEvent(JSON.parse(message.data));
    } catch (error) {
      console.error("evento inválido", error);
    }
  };
  source.onerror = () => {
    if (source.readyState === EventSource.CLOSED) setTimeout(connect, 1500);
  };
}

/* ------------------------------------------------------------------- data */
function findPlan(messages) {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    for (const call of (message && message.tool_calls) || []) {
      const name = call.function ? call.function.name : call.name;
      if (name !== "todo") continue;
      try {
        const args = typeof call.function.arguments === "string" ? JSON.parse(call.function.arguments || "{}") : call.function.arguments;
        if (args && Array.isArray(args.items) && args.items.length) return { items: args.items };
      } catch {
        /* argumentos inválidos: ignora */
      }
    }
  }
  return null;
}

function adopt(data) {
  state.data = data;
  /* O snapshot é autoritativo: só escutamos eventos depois da sequência que
     ele já contém. Sem isto, um preview_open/theme_options antigo reabriria
     gavetas e modais a cada boot. */
  state.seq = Math.max(state.seq || 0, Number(data.seq) || 0);
  state.messages = data.session && Array.isArray(data.session.messages) ? data.session.messages.slice() : [];
  state.lastPlan = findPlan(state.messages);
  state.selectionElements = data.selection || [];
  if (data.config) applyTheme(data.config.custom_theme_record);
}

async function refresh() {
  try {
    adopt(await api("/api/state"));
    render();
    if (!$("settingsModal").hidden) renderSettings();
    renderThemeOptions();
  } catch (error) {
    report(error);
  }
}

/* ---------------------------------------------------------------- actions */
async function send() {
  const input = $("input");
  let text = input.value.trim();
  if (!text || state.busy) return;
  if (state.selectionElements.length && state.data && state.data.selection_text) {
    text = text + "\n\n" + state.data.selection_text;
    try {
      await api("/api/selection/clear", {});
    } catch (error) {
      report(error);
    }
    state.selectionElements = [];
    if (state.data) state.data.selection_text = "";
  }
  state.busy = true;
  renderComposer();
  try {
    await api("/api/run", { text });
    input.value = "";
    autosize();
    state.autoScroll = true;
    await refresh();
  } catch (error) {
    report(error);
  } finally {
    state.busy = false;
    renderComposer();
  }
}

async function openSession(id) {
  try {
    await api("/api/session/open", { id });
    state.openTools.clear();
    if (drawerOpen("sidebar")) setCollapsed("sidebar", true);
    await refresh();
  } catch (error) {
    report(error);
  }
}

async function newSession() {
  try {
    await api("/api/session/new", {});
    if (drawerOpen("sidebar")) setCollapsed("sidebar", true);
    state.streaming = null;
    state.runningTools.clear();
    state.openTools.clear();
    state.lastPlan = null;
    await refresh();
    $("input").focus();
  } catch (error) {
    report(error);
  }
}

async function renameSession(item) {
  const title = window.prompt("Novo título da sessão", item.title || "");
  if (!title || title.trim() === item.title) return;
  try {
    await api("/api/session/rename", { id: item.id, title: title.trim() });
    await refresh();
  } catch (error) {
    report(error);
  }
}

async function deleteSession(item) {
  if (!window.confirm("Excluir a sessão “" + (item.title || "sem título") + "”?")) return;
  try {
    await api("/api/session/delete", { id: item.id });
    await refresh();
  } catch (error) {
    report(error);
  }
}

async function stop() {
  try {
    await api("/api/stop", {});
  } catch (error) {
    report(error);
  }
}

async function approve(id, decision) {
  try {
    await api("/api/approval", { id, decision });
    state.messages = state.messages.filter((m) => !(m.role === "approval" && m.content && m.content.id === id));
    refreshThread();
  } catch (error) {
    report(error);
  }
}

async function setApproval(level) {
  const current = (state.data && state.data.config.approval) || "ask";
  /* o menu some no instante do clique — a decisão não deixa nada aberto */
  closePopover("accessMenu");
  if (level === current) return;
  if (level === "full" && current !== "full") {
    const ok = await confirmAction({
      title: "Ativar acesso total?",
      text:
        "Com o acesso total o agente pode ler, escrever e executar comandos em qualquer pasta do computador, " +
        "não só no workspace. Use só quando confiar no que vai pedir — dá para voltar quando quiser.",
      accept: "Ativar acesso total",
      cancel: "Manter " + (ACCESS[current] || ACCESS.ask).label.toLowerCase(),
    });
    if (!ok) return;
  }
  try {
    const data = await api("/api/settings", { approval: level });
    if (state.data) state.data.config = data.config;
    renderHeader();
    renderSettings();
    toast((ACCESS[level] || ACCESS.ask).title);
  } catch (error) {
    report(error);
  }
}


/* Ajustes: o modal precisa do estado carregado; abrir antes disso deixava a
   lista de provedores e o grid de temas vazios (parecia "sem conteúdo"). */
async function openSettings(tab) {
  if (!state.data) {
    try {
      await refresh();
    } catch (error) {
      report(error);
    }
  }
  renderSettings();
  openModal("settingsModal");
  if (tab) switchSettingsTab(tab);
}

/* Diálogo de confirmação reaproveitado por ações destrutivas. */
let confirmResolve = null;

function confirmAction({ title, text, accept, cancel }) {
  $("confirmTitle").textContent = title;
  $("confirmText").textContent = text;
  $("confirmAccept").textContent = accept || "Confirmar";
  $("confirmCancel").textContent = cancel || "Cancelar";
  openModal("confirmModal");
  $("confirmAccept").focus();
  return new Promise((resolve) => {
    confirmResolve = resolve;
  });
}

function settleConfirm(value) {
  const resolve = confirmResolve;
  confirmResolve = null;
  closeModal("confirmModal");
  if (resolve) resolve(value);
}

/* Abre acima do gatilho quando cabe; abaixo quando o topo da tela acabaria. */
function placeFloating(node, rect) {
  const width = node.offsetWidth;
  const height = node.offsetHeight;
  const left = Math.min(Math.max(10, rect.left), window.innerWidth - width - 10);
  node.style.left = left + "px";
  const above = rect.top - height - 8;
  if (above >= 10) {
    node.style.top = above + "px";
    node.style.bottom = "auto";
  } else {
    node.style.top = Math.max(10, Math.min(rect.bottom + 8, window.innerHeight - height - 10)) + "px";
    node.style.bottom = "auto";
  }
}

function openPopover(id, trigger) {
  closePopover();
  const menu = $(id);
  if (!menu) return;
  menu.hidden = false;
  syncScrim();
  if (trigger) {
    placeFloating(menu, trigger.getBoundingClientRect());
    trigger.setAttribute("aria-expanded", "true");
  }
  state.openPopover = id;
  const first = menu.querySelector("[data-level]");
  if (first) first.focus();
}

function closePopover(id) {
  const target = id || state.openPopover;
  document.querySelectorAll(".popover").forEach((menu) => {
    if (!target || menu.id === target) menu.hidden = true;
  });
  document.querySelectorAll('[aria-expanded="true"]').forEach((node) => node.setAttribute("aria-expanded", "false"));
  if (target === state.openPopover) state.openPopover = null;
  syncScrim();
}

function showTip(id, anchor) {
  const tip = $(id);
  if (!tip || !anchor) return;
  tip.hidden = false;
  state.openTip = id;
  placeFloating(tip, anchor.getBoundingClientRect());
}

function hideTip(id) {
  const tip = $(id);
  if (tip) tip.hidden = true;
  if (state.openTip === id) state.openTip = null;
}

async function togglePlan() {
  if (!state.data) return;
  try {
    const data = await api("/api/settings", { plan_mode: !state.data.config.plan_mode });
    state.data.config = data.config;
    renderHeader();
  } catch (error) {
    report(error);
  }
}

/* ---------------------------------------------------------------- layout */
function setCollapsed(which, collapsed) {
  $("app").classList.toggle(which === "sidebar" ? "sidebar-collapsed" : "panel-collapsed", collapsed);
  syncScrim();
}

/* Em telas largas a preferência do usuário manda; em telas estreitas os painéis
   abrem como gaveta e fecham sozinhos ao navegar. */
function applyLayout() {
  const narrow = window.matchMedia("(max-width: 960px)").matches;
  const overlay = window.matchMedia("(max-width: 1240px)").matches;
  layoutNarrow = narrow;
  if (narrow) setCollapsed("sidebar", true);
  else if (state.prefs) setCollapsed("sidebar", !!state.prefs.sidebar);
  if (overlay) setCollapsed("panel", true);
  else if (state.prefs) setCollapsed("panel", !!state.prefs.panel);
}

function rememberLayout() {
  state.prefs = {
    sidebar: $("app").classList.contains("sidebar-collapsed"),
    panel: $("app").classList.contains("panel-collapsed"),
  };
  try {
    localStorage.setItem("harness.prefs", JSON.stringify(state.prefs));
  } catch (error) {
    /* modo privado: segue só nesta aba */
  }
}

/* Em tela estreita a gaveta está aberta quando NÃO tem a classe de recolhida. */
function drawerOpen(which) {
  if (!isOverlayOpen()) return false;
  return !$("app").classList.contains(which === "sidebar" ? "sidebar-collapsed" : "panel-collapsed");
}

function closeDrawers() {
  let closed = false;
  if (drawerOpen("sidebar")) {
    setCollapsed("sidebar", true);
    closed = true;
  }
  if (drawerOpen("panel")) {
    setCollapsed("panel", true);
    closed = true;
  }
  if (closed) rememberLayout();
  return closed;
}

function syncScrim() {
  const modal = document.querySelector(".modal:not([hidden])");
  const drawer = !modal && !state.openPopover && isOverlayOpen();
  $("scrim").hidden = !modal && !drawer && !state.openPopover;
  /* Só sombreia quando a gaveta cobre o texto (abaixo de 1240px) e nunca desfoca. */
  $("scrim").classList.toggle("tint", !modal && window.innerWidth <= 1240);
}

/* Atalho para telas estreitas: fecha a gaveta aberta. */
function dismissOverlays() {
  if (state.openPopover) {
    closePopover();
    return;
  }
  const modal = document.querySelector(".modal:not([hidden])");
  if (modal) {
    closeModal(modal.id);
    return;
  }
  closeDrawers();
}

function isOverlayOpen() {
  const app = $("app");
  const narrow = window.matchMedia("(max-width: 960px)").matches;
  const overlay = window.matchMedia("(max-width: 1240px)").matches;
  return (narrow && !app.classList.contains("sidebar-collapsed")) || (overlay && !app.classList.contains("panel-collapsed"));
}

function showPanel(visible) {
  setCollapsed("panel", !visible);
  syncScrim();
}

function setPanelTab(tab) {
  const preview = tab === "preview";
  $("filesTab").classList.toggle("active", !preview);
  $("previewTab").classList.toggle("active", preview);
  $("filesTab").setAttribute("aria-selected", String(!preview));
  $("previewTab").setAttribute("aria-selected", String(preview));
  $("filesPane").hidden = preview;
  $("previewPane").hidden = !preview;
  if (!preview && !$("tree").dataset.loaded) loadTree();
}

function openModal(id) {
  closeDrawers();
  const node = $(id);
  node.hidden = false;
  /* fechar ao clicar em qualquer área livre do diálogo */
  if (!node.dataset.wired) {
    node.dataset.wired = "1";
    node.addEventListener("click", (event) => {
      if (event.target === node) closeModal(id);
    });
  }
  syncScrim();
}

function closeModal(id) {
  $(id).hidden = true;
  if (id === "confirmModal" && confirmResolve) {
    const resolve = confirmResolve;
    confirmResolve = null;
    resolve(false);
  }
  syncScrim();
}

function autosize() {
  const input = $("input");
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 190) + "px";
}

/* ---------------------------------------------------------------- settings */
function renderSettings() {
  const data = state.data;
  if (!data) return;
  renderThemeGrid();
  const config = data.config;
  $("settingApproval").value = config.approval || "ask";
  $("settingPlan").checked = !!config.plan_mode;
  $("settingReasoning").checked = !!config.show_reasoning;
  $("settingSteps").value = config.max_steps || 30;
  $("settingWorkspace").value = config.workspace || "";
  const providers = data.providers || [];
  const activeId = state.editingProvider || data.active_provider;
  // nuvem, local e personalizado: os rótulos existem para o usuário não
  // procurar um provedor no lugar errado da lista
  const GROUPS = [
    ["cloud", "Nuvem"],
    ["local", "Na máquina"],
    ["custom", "Personalizado"],
  ];
  const groupOf = (provider) => {
    const value = String(provider.group || "");
    if (GROUPS.some(([key]) => key === value)) return value;
    return /localhost|127\.0\.0\.1|0\.0\.0\.0/.test(String(provider.base_url || "")) ? "local" : "cloud";
  };
  const rows = [];
  for (const [key, label] of GROUPS) {
    const items = providers.filter((provider) => groupOf(provider) === key);
    if (!items.length) continue;
    rows.push(el("div", { class: "provider-group-label", text: label }));
    for (const provider of items) {
      rows.push(
        el("button", {
          class: "provider-row" + (provider.id === activeId ? " active" : ""),
          type: "button",
          onclick: () => {
            state.editingProvider = provider.id;
            renderSettings();
          },
        }, [
          el("span", { text: provider.name || provider.id }),
          el("small", {
            text: (provider.has_key ? "chave salva" : "sem chave") + (provider.id === data.active_provider ? " · ativo" : ""),
          }),
        ])
      );
    }
  }
  $("providerList").replaceChildren(...rows);
  const provider = providers.find((item) => item.id === activeId) || providers[0];
  if (provider) {
    $("providerId").value = provider.id;
    $("providerName").value = provider.name || "";
    $("providerBase").value = provider.base_url || "";
    $("providerKind").value = provider.kind || "openai";
    $("providerBudget").value = provider.context_budget || "";
    $("providerKey").value = "";
    $("providerKey").placeholder = provider.has_key ? "chave salva · deixe em branco" : "cole a API key";
    $("providerClearKey").checked = false;
    $("providerModels").value = (provider.models || []).join("\n");
  }
}

function renderThemeGrid() {
  const data = state.data;
  if (!data) return;
  const current = data.config.custom_theme;
  const night = document.documentElement.dataset.mode === "dark";
  const swatches = night
    ? ["#14172b", "#0e1122", "#e0604a", "#e8b54c"]
    : ["#ede6d6", "#1b1f3b", "#a63a2b", "#d99a2b"];
  const cards = [
    el("button", {
      class: "theme-swatch" + (!current ? " active" : ""),
      type: "button",
      onclick: () => resetTheme(),
    }, [
      el("div", { class: "swatch-strip" }, swatches.map((color) => el("span", { style: "background:" + color }))),
      el("div", { class: "swatch-name", text: night ? "Noite · tear noturno" : "Seda · tear claro" }),
      el("div", { class: "swatch-sub", text: "fio, trama e corante" }),
    ]),
  ];
  for (const theme of data.themes || []) {
    const colors = theme.colors || {};
    cards.push(
      el("button", {
        class: "theme-swatch" + (theme.id === current ? " active" : ""),
        type: "button",
        title: theme.description || theme.name,
        onclick: () => applyThemeId(theme.id),
      }, [
        el("div", { class: "swatch-strip" }, [colors.window, colors.content, colors.accent, colors.text].map((color) =>
          el("span", { style: "background:" + (color || "transparent") })
        )),
        el("div", { class: "swatch-name", text: theme.name || theme.id }),
        el("div", { class: "swatch-sub", text: theme.description || "tema do agente" }),
      ])
    );
  }
  $("themeGrid").replaceChildren(...cards);
}

function renderThemeOptions() {
  const options = (state.data && state.data.theme_options) || [];
  if (!options.length) {
    $("themeOptions").replaceChildren(el("p", { class: "muted", text: "Peça ao agente: “crie 4 temas e mostre as opções”." }));
    return;
  }
  $("themeOptions").replaceChildren(
    ...options.map((option) => {
      const colors = option.colors || {};
      return el("button", { class: "theme-card", type: "button", onclick: () => applyThemeId(option.id) }, [
        el("div", { class: "theme-preview", style: "background:" + (colors.content || "#141b23") }, [
          el("div", { class: "mini-bar", style: "background:" + (colors.accent || "#6ea8ff") }),
          el("div", { class: "mini-row", style: "background:" + (colors.text || "#e8eef5") }),
          el("div", { class: "mini-row", style: "background:" + (colors.text || "#e8eef5") + ";width:46%" }),
          el("div", { class: "mini-btn-ghost", style: "background:" + (colors.accent || "#6ea8ff") }),
        ]),
        el("div", { class: "theme-copy" }, [
          el("strong", { text: option.name || "Tema" }),
          el("span", { text: option.description || "paleta validada" }),
        ]),
      ]);
    })
  );
}

/* ---------------------------------------------------- tema a partir de foto */
const PHOTO_LIMIT = 8 * 1024 * 1024;

function clamp01(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.round(Math.min(1, Math.max(0, number)) * 100) / 100;
}

function isLightColor(color) {
  const hex = String(color || "").trim();
  const short = hex.match(/^#(.)(.)(.)$/);
  const full = hex.match(/^#(..)(..)(..)$/);
  const parts = short ? [short[1], short[2], short[3]] : full ? [full[1], full[2], full[3]] : null;
  if (!parts) return false;
  const [r, g, b] = parts.map((part) => parseInt(part.length === 1 ? part + part : part, 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55;
}

function photoStatus(text) {
  const node = $("photoStatus");
  if (node) node.textContent = text;
}

function showPhotoPreview(record) {
  const box = $("photoPreview");
  if (!box) return;
  const colors = (record && record.colors) || {};
  const palette = (record && record.palette) || {};
  box.hidden = false;
  box.replaceChildren(
    el("div", { class: "photo-thumb" }, [
      el("img", { alt: "Foto de fundo escolhida", src: backgroundSrc(record) }),
    ]),
    el("div", { class: "photo-meta" }, [
      el("strong", { text: record ? record.name : "" }),
      el("span", { text: "Cores retiradas da foto" }),
      el("div", { class: "photo-chips" }, [
        palette.dark, palette.average, palette.vivid, palette.light, colors.content, colors.accent,
      ].filter(Boolean).map((color) => el("span", { class: "photo-chip", title: color, style: "background:" + color }))),
    ])
  );
}

function backgroundSrc(record) {
  if (!record) return "";
  if (record.background_url) return record.background_url;
  if (record.id) return "/api/background?theme=" + encodeURIComponent(record.id);
  return "";
}

async function uploadPhoto(file) {
  if (!file) return;
  if (!/^image\//.test(file.type || "")) {
    report(new Error("escolha um arquivo de imagem"));
    return;
  }
  if (file.size > PHOTO_LIMIT) {
    report(new Error("a foto é grande demais (máximo 8 MB)"));
    return;
  }
  const form = new FormData();
  form.append("photo", file, file.name || "foto.png");
  form.append("count", "4");
  photoStatus("Lendo as cores da foto…");
  try {
    const response = await fetch("/api/theme/photo", {
      method: "POST",
      headers: { "X-Harness": "1", Accept: "application/json" },
      credentials: "same-origin",
      body: form,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "não foi possível gerar os temas");
    // a rota devolve a lista de temas gerados
    const themes = Array.isArray(payload) ? payload : payload.themes || [];
    if (!themes.length) throw new Error("a foto não gerou temas");
    if (state.data) {
      const known = new Set((state.data.themes || []).map((theme) => theme.id));
      state.data.themes = (state.data.themes || []).concat(themes.filter((theme) => !known.has(theme.id)));
      state.data.theme_options = themes;
    }
    renderThemeGrid();
    renderThemeOptions();
    showPhotoPreview(themes[0]);
    closeModal("settingsModal");
    openModal("themeModal");
    photoStatus(
      themes.length + (themes.length === 1 ? " tema pronto. Escolha para aplicar." : " temas prontos. Escolha um para aplicar.")
    );
  } catch (error) {
    photoStatus("Não foi possível usar essa foto.");
    report(error);
  }
}

async function photoFromUrl(url) {
  const value = String(url || "").trim();
  if (!/^https?:\/\//i.test(value)) {
    report(new Error("cole uma URL http(s) da foto"));
    return;
  }
  photoStatus("Pedindo ao agente para buscar a foto e gerar os temas…");
  try {
    await api("/api/run", {
      text:
        "Use a ferramenta theme com action=photo e photo=\"" + value + "\" e count=4 para gerar os temas " +
        "a partir dessa foto. Depois me diga em uma linha quantos temas você criou.",
    });
    $("photoUrl").value = "";
  } catch (error) {
    photoStatus("Não foi possível pedir a foto ao agente.");
    report(error);
  }
}

async function applyThemeId(id) {
  try {
    const theme = await api("/api/theme", { id });
    if (state.data) {
      state.data.config.custom_theme = theme.id;
      state.data.config.custom_theme_record = theme;
    }
    applyTheme(theme);
    renderThemeGrid();
    toast("Tema aplicado: " + (theme.name || theme.id));
  } catch (error) {
    report(error);
  }
}

async function resetTheme() {
  try {
    const data = await api("/api/settings", { custom_theme: "" });
    if (state.data) {
      state.data.config = data.config;
      state.data.config.custom_theme = "";
      state.data.config.custom_theme_record = null;
    }
    applyTheme(null);
    renderThemeGrid();
    toast("Tear padrão restaurado");
  } catch (error) {
    report(error);
  }
}

async function saveSettings() {
  try {
    const data = await api("/api/settings", {
      approval: $("settingApproval").value,
      plan_mode: $("settingPlan").checked,
      show_reasoning: $("settingReasoning").checked,
      max_steps: Number($("settingSteps").value) || 30,
    });
    if (state.data) state.data.config = data.config;
    renderHeader();
    toast("Ajustes salvos");
  } catch (error) {
    report(error);
  }
}

async function saveProvider(event) {
  event.preventDefault();
  const id = $("providerId").value;
  if (!id) return;
  const payload = {
    name: $("providerName").value.trim(),
    base_url: $("providerBase").value.trim(),
    kind: $("providerKind").value,
    models: $("providerModels").value.split("\n").map((model) => model.trim()).filter(Boolean),
    context_budget: $("providerBudget").value ? Number($("providerBudget").value) : "",
    clear_key: $("providerClearKey").checked,
  };
  const key = $("providerKey").value.trim();
  if (key) payload.api_key = key;
  try {
    await api("/api/provider/" + encodeURIComponent(id), payload);
    $("providerNote").textContent = "Provedor salvo.";
    await refresh();
  } catch (error) {
    report(error);
  }
}

async function fetchModels() {
  const id = $("providerId").value;
  if (!id) return;
  $("providerNote").textContent = "Buscando modelos…";
  try {
    const result = await api("/api/models", { provider: id });
    $("providerModels").value = (result.models || []).join("\n");
    $("providerNote").textContent = (result.models || []).length + " modelos encontrados. Salve para aplicar.";
  } catch (error) {
    $("providerNote").textContent = "";
    report(error);
  }
}

function renderModels() {
  const data = state.data;
  if (!data) return;
  const query = ($("modelSearch").value || "").toLowerCase();
  const groups = [];
  for (const provider of data.providers || []) {
    const models = (provider.models || []).filter((model) => !query || model.toLowerCase().includes(query));
    if (!models.length) continue;
    groups.push(el("div", { class: "model-group", text: provider.name || provider.id }));
    for (const model of models) {
      const active = provider.id === data.active_provider && model === data.active_model;
      groups.push(
        el("button", {
          class: "model-row" + (active ? " active" : ""),
          type: "button",
          onclick: () => chooseModel(provider.id, model),
        }, [
          el("span", { text: model }),
          el("small", { text: active ? "em uso" : provider.name || provider.id }),
        ])
      );
    }
  }
  if (!groups.length) groups.push(el("p", { class: "muted", text: "Nenhum modelo salvo. Configure um provedor nos ajustes." }));
  $("modelList").replaceChildren(...groups);
}

async function chooseModel(provider, model) {
  try {
    const data = await api("/api/settings", { provider, model });
    if (state.data) {
      state.data.config = data.config;
      state.data.active_provider = provider;
      state.data.active_model = model;
      state.data.providers = data.providers;
    }
    renderHeader();
    closeModal("modelModal");
  } catch (error) {
    report(error);
  }
}

async function browseFolders(path) {
  try {
    const result = await api("/api/dirs?path=" + encodeURIComponent(path || ""));
    state.folderPath = result.path;
    $("folderPath").textContent = result.path;
    const rows = [];
    if (result.parent) {
      rows.push(el("button", { class: "folder-row", type: "button", onclick: () => browseFolders(result.parent) }, [
        svg(["m14 6-6 6 6 6"]),
        "..",
      ]));
    }
    for (const entry of result.entries) {
      rows.push(el("button", { class: "folder-row", type: "button", onclick: () => browseFolders(entry.path) }, [
        svg(["M3 7h6l2 2h10v9H3z"]),
        entry.name,
      ]));
    }
    $("folderList").replaceChildren(...rows);
  } catch (error) {
    report(error);
  }
}

function finishSelection() {
  const text = state.data ? state.data.selection_text : "";
  const input = $("input");
  input.value = (input.value.trim() ? input.value.trim() + "\n\n" : "") + (text || "");
  autosize();
  input.focus();
  toast("Seleção numerada inserida na mensagem");
}

/* ------------------------------------------------------------------- boot */
function bind() {
  $("sendButton").addEventListener("click", send);
  $("stopButton").addEventListener("click", stop);
  $("input").addEventListener("input", autosize);
  $("input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send();
    }
  });
  $("newSession").addEventListener("click", newSession);
  $("sessionSearch").addEventListener("input", renderSessions);
  $("scrim").addEventListener("click", () => {
    if (document.querySelector(".modal:not([hidden])")) return;
    dismissOverlays();
  });

  $("filesTab").addEventListener("click", () => setPanelTab("files"));
  $("previewTab").addEventListener("click", () => setPanelTab("preview"));
  $("refreshPanel").addEventListener("click", () => {
    loadTree();
    if (state.data && state.data.preview) applyPreview(state.data.preview);
    toast("Workspace atualizado");
  });
  $("treeRoot").addEventListener("click", () => loadTree(""));
  $("loadPreview").addEventListener("click", () => openPreview($("previewUrl").value.trim()));
  $("previewUrl").addEventListener("keydown", (event) => {
    if (event.key === "Enter") openPreview($("previewUrl").value.trim());
  });
  $("selectMode").addEventListener("click", () => {
    try {
      $("previewFrame").contentWindow.postMessage({ source: "harness-host", type: "select-mode" }, "*");
    } catch {
      /* páginas remotas não respondem */
    }
  });
  $("clearSelection").addEventListener("click", async () => {
    try {
      await api("/api/selection/clear", {});
      state.selectionElements = [];
      if (state.data) state.data.selection_text = "";
      renderSelection();
      renderComposer();
    } catch (error) {
      report(error);
    }
  });
  $("finishSelection").addEventListener("click", finishSelection);
  $("openSettings").addEventListener("click", () => openSettings());
  if ($("themeToggle")) $("themeToggle").addEventListener("click", toggleThemeMode);
  $("modelButton").addEventListener("click", () => {
    openModal("modelModal");
    $("modelSearch").value = "";
    renderModels();
    $("modelSearch").focus();
  });
  $("modelSearch").addEventListener("input", renderModels);
  $("manageProviders").addEventListener("click", () => {
    closeModal("modelModal");
    openSettings("provider");
  });
  $("settingsNav").addEventListener("click", (event) => {
    const button = event.target.closest("[data-settings-tab]");
    if (button) switchSettingsTab(button.dataset.settingsTab);
  });
  document.querySelectorAll("[data-close]").forEach((button) =>
    button.addEventListener("click", () => closeModal(button.dataset.close))
  );
  document.querySelectorAll(".modal").forEach((modal) =>
    modal.addEventListener("mousedown", (event) => {
      if (event.target === modal) closeModal(modal.id);
    })
  );
  document.querySelectorAll(".modal-card").forEach((card) =>
    card.addEventListener("mousedown", (event) => event.stopPropagation())
  );
  $("saveSettings").addEventListener("click", saveSettings);
  $("photoInput").addEventListener("change", (event) => uploadPhoto(event.target.files && event.target.files[0]));
  $("photoUrlGo").addEventListener("click", () => photoFromUrl($("photoUrl").value));
  $("photoUrl").addEventListener("keydown", (event) => {
    if (event.key === "Enter") photoFromUrl($("photoUrl").value);
  });
  const drop = $("photoDrop");
  if (drop) {
    drop.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        $("photoInput").click();
      }
    });
    ["dragenter", "dragover"].forEach((name) =>
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.add("over");
      })
    );
    ["dragleave", "drop"].forEach((name) =>
      drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.remove("over");
      })
    );
    drop.addEventListener("drop", (event) => {
      const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
      if (file) uploadPhoto(file);
    });
  }
  $("settingApproval").addEventListener("change", () => setApproval($("settingApproval").value));
  $("providerForm").addEventListener("submit", saveProvider);
  $("fetchModels").addEventListener("click", fetchModels);
  $("addProvider").addEventListener("click", async () => {
    const name = window.prompt("Nome do novo provedor", "Meu provedor");
    if (!name) return;
    const baseUrl = window.prompt("Base URL (https://…)", "https://api.openai.com/v1");
    if (!baseUrl) return;
    try {
      const provider = await api("/api/providers", { name: name.trim(), base_url: baseUrl.trim() });
      state.editingProvider = provider.id;
      await refresh();
      toast("Provedor criado. Cole a API key e salve.");
    } catch (error) {
      report(error);
    }
  });
  $("chooseWorkspace").addEventListener("click", () => chooseFolder());
  $("workspaceChip").addEventListener("click", () => chooseFolder());
  $("pickFolder").addEventListener("click", async () => {
    if (!state.folderPath) return;
    try {
      await api("/api/settings", { workspace: state.folderPath });
      await refresh();
      await loadTree("");
      closeModal("folderModal");
      toast("Workspace: " + state.folderPath);
    } catch (error) {
      report(error);
    }
  });
  $("accessButton").addEventListener("click", (event) => {
    event.stopPropagation();
    if (state.openPopover === "accessMenu") closePopover();
    else openPopover("accessMenu", $("accessButton"));
  });
  $("accessMenu").addEventListener("click", (event) => {
    const item = event.target.closest("[data-level]");
    if (item) setApproval(item.dataset.level);
  });
  const meter = $("contextMeter");
  meter.addEventListener("mouseenter", () => showTip("contextTip", meter));
  meter.addEventListener("focus", () => showTip("contextTip", meter));
  meter.addEventListener("mouseleave", () => hideTip("contextTip"));
  meter.addEventListener("blur", () => hideTip("contextTip"));
  meter.addEventListener("click", () => {
    if (state.data) renderContext(state.data.config);
    showTip("contextTip", meter);
  });
  $("confirmAccept").addEventListener("click", () => settleConfirm(true));
  $("confirmCancel").addEventListener("click", () => settleConfirm(false));
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".popover") && !event.target.closest("#accessButton")) closePopover();
  });
  $("planButton").addEventListener("click", togglePlan);
  $("togglePlanPanel").addEventListener("click", () => $("planPanel").classList.toggle("collapsed"));
  $("generateThemes").addEventListener("click", async () => {
    try {
      await api("/api/run", { text: "Crie 4 temas para a interface e mostre as opções com a ferramenta theme." });
      closeModal("settingsModal");
    } catch (error) {
      report(error);
    }
  });
  $("resetTheme").addEventListener("click", resetTheme);
  $("moreThemes").addEventListener("click", async () => {
    try {
      await api("/api/run", { text: "Gere mais 4 opções de tema diferentes das anteriores." });
      closeModal("themeModal");
    } catch (error) {
      report(error);
    }
  });
  document.querySelectorAll("#suggestions button").forEach((button) =>
    button.addEventListener("click", () => {
      $("input").value = button.dataset.prompt || button.textContent;
      autosize();
      $("input").focus();
    })
  );
  $("thread").addEventListener("toggle", (event) => {
    const card = event.target.closest(".tool-card");
    if (!card) return;
    const id = card.dataset.call || card.dataset.result;
    if (!id) return;
    if (card.open) state.openTools.add(id);
    else state.openTools.delete(id);
  }, true);
  $("thread").addEventListener("click", (event) => {
    const copy = event.target.closest(".copy-code");
    if (!copy) return;
    const code = copy.parentElement.querySelector("code");
    navigator.clipboard.writeText(code ? code.textContent : "").then(
      () => { copy.textContent = "copiado"; },
      () => { copy.textContent = "erro"; }
    );
    setTimeout(() => { copy.textContent = "copiar"; }, 1400);
  });
  $("threadWrap").addEventListener("scroll", () => {
    const wrap = $("threadWrap");
    state.autoScroll = wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight < 140;
  });
  window.addEventListener("resize", () => {
    const narrow = window.matchMedia("(max-width: 960px)").matches;
    if (narrow !== layoutNarrow) applyLayout();
    syncScrim();
    closePopover();
    hideTip("contextTip");
  });
  $("toggleSidebar").addEventListener("click", () => {
    const next = !$("app").classList.contains("sidebar-collapsed");
    setCollapsed("sidebar", next);
    rememberLayout();
  });
  $("closeSidebar").addEventListener("click", () => {
    setCollapsed("sidebar", true);
    rememberLayout();
  });
  $("togglePanel").addEventListener("click", () => {
    const next = !$("app").classList.contains("panel-collapsed");
    setCollapsed("panel", next);
    rememberLayout();
    if (!next) loadTree();
  });
  $("closePanel").addEventListener("click", () => {
    setCollapsed("panel", true);
    rememberLayout();
  });
  document.addEventListener("keydown", (event) => {
    const meta = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (meta && key === "k") {
      event.preventDefault();
      $("sessionSearch").focus();
    } else if (meta && key === "n") {
      event.preventDefault();
      newSession();
    } else if (meta && key === "b") {
      event.preventDefault();
      $("toggleSidebar").click();
    } else if (meta && key === "j") {
      event.preventDefault();
      $("togglePanel").click();
    } else if (meta && event.key === ",") {
      event.preventDefault();
      openSettings();
    } else if (meta && key === "l") {
      event.preventDefault();
      $("input").focus();
    } else if (event.key === "Escape") {
      const overlay = state.openPopover || document.querySelector(".modal:not([hidden])") || isOverlayOpen();
      if (overlay) dismissOverlays();
      else if (state.data && state.data.running) stop();
    }
  });
}

async function chooseFolder() {
  openModal("folderModal");
  await browseFolders(state.data ? state.data.config.workspace : "");
}

function switchSettingsTab(tab) {
  document.querySelectorAll("[data-settings-tab]").forEach((button) =>
    button.classList.toggle("active", button.dataset.settingsTab === tab)
  );
  document.querySelectorAll("[data-settings-panel]").forEach((panel) =>
    panel.classList.toggle("active", panel.dataset.settingsPanel === tab)
  );
}

window.addEventListener("message", async (event) => {
  const frame = $("previewFrame");
  if (!frame || event.source !== frame.contentWindow) return;
  const payload = event.data || {};
  if (payload.source !== "harness-preview" || payload.type !== "selection") return;
  try {
    const result = await api("/api/selection", { elements: payload.elements || [] });
    state.selectionElements = result.elements || [];
    if (state.data) state.data.selection_text = result.text || "";
    renderSelection();
    renderComposer();
  } catch (error) {
    report(error);
  }
});

async function boot() {
  bind();
  try {
    const saved = JSON.parse(localStorage.getItem("harness.prefs") || "null");
    if (saved) state.prefs = saved;
  } catch (error) {
    state.prefs = null;
  }
  /* Antes do primeiro render: sem isto, um boot em tela estreita pinta as duas
     gavetas abertas e sem scrim até a árvore terminar de carregar. */
  applyLayout();
  await refresh();
  await loadTree();
  setPanelTab(state.data && state.data.preview ? "preview" : "files");
  autosize();
  connect();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot);
} else {
  boot();
}

