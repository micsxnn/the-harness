/* Injected into previewed pages. It numbers elements on request and reports the
   selection back to the interface. Everything here treats page text as data. */
(function () {
  "use strict";
  if (window.__harnessPreview) return;
  window.__harnessPreview = true;

  const STYLE_ID = "__harness_styles";
  let selecting = false;
  let marked = [];

  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent =
    ".__harness_hover{outline:2px solid #1d4ed8 !important;outline-offset:2px !important;cursor:crosshair !important;}" +
    ".__harness_pick{outline:2px dashed #1d4ed8 !important;outline-offset:2px !important;}" +
    ".__harness_badge{position:absolute;z-index:2147483000;background:#1d4ed8;color:#ffffff;font:600 11px/1.6 ui-monospace,SFMono-Regular,monospace;" +
    "padding:0 4px;border:1px solid #ffffff;border-radius:0;pointer-events:none;box-shadow:0 2px 6px rgba(16,20,24,.28);}";

  function ensureStyle() {
    if (!document.getElementById(STYLE_ID)) (document.head || document.documentElement).append(style);
  }

  function describe(node) {
    if (!(node instanceof Element)) return "";
    if (node.id) return "#" + CSS.escape(node.id);
    const parts = [];
    let current = node;
    let guard = 0;
    while (current && current.nodeType === 1 && guard < 6) {
      let part = current.tagName.toLowerCase();
      const parent = current.parentElement;
      if (parent) {
        const siblings = Array.prototype.filter.call(parent.children, (item) => item.tagName === current.tagName);
        if (siblings.length > 1) part += ":nth-of-type(" + (siblings.indexOf(current) + 1) + ")";
      }
      parts.unshift(part);
      current = current.parentElement;
      guard += 1;
    }
    return parts.join(" > ");
  }

  function snippet(node) {
    if (!node) return "";
    const text = (node.innerText || node.textContent || "").replace(/\s+/g, " ").trim();
    return text.slice(0, 120);
  }

  function badge(node, index) {
    const rect = node.getBoundingClientRect();
    const marker = document.createElement("span");
    marker.className = "__harness_badge";
    marker.textContent = "#" + index;
    marker.style.left = Math.max(0, rect.left + window.scrollX) + "px";
    marker.style.top = Math.max(0, rect.top + window.scrollY) + "px";
    document.documentElement.append(marker);
    marked.push({ node: node, marker: marker });
  }

  function clearMarks() {
    for (const entry of marked) {
      entry.node.classList.remove("__harness_pick");
      entry.marker.remove();
    }
    marked = [];
  }

  function report() {
    const elements = marked.map((entry, index) => ({
      index: index + 1,
      tag: entry.node.tagName.toLowerCase(),
      selector: describe(entry.node),
      text: snippet(entry.node),
    }));
    parent.postMessage({ source: "harness-preview", type: "selection", elements: elements }, "*");
  }

  function toggle(node) {
    const existing = marked.findIndex((entry) => entry.node === node);
    if (existing >= 0) {
      const entry = marked[existing];
      entry.node.classList.remove("__harness_pick");
      entry.marker.remove();
      marked.splice(existing, 1);
      marked.forEach((item, index) => (item.marker.textContent = "#" + (index + 1)));
    } else {
      if (marked.length >= 12) return;
      node.classList.add("__harness_pick");
      badge(node, marked.length + 1);
    }
    report();
  }

  function onMove(event) {
    if (!selecting) return;
    const target = event.target;
    document.querySelectorAll(".__harness_hover").forEach((node) => node.classList.remove("__harness_hover"));
    if (target instanceof Element) target.classList.add("__harness_hover");
  }

  function onClick(event) {
    if (!selecting) return;
    event.preventDefault();
    event.stopPropagation();
    const target = event.target;
    if (target instanceof Element) toggle(target);
  }

  function enable(on) {
    selecting = on;
    ensureStyle();
    document.documentElement.style.cursor = on ? "crosshair" : "";
    if (!on) document.querySelectorAll(".__harness_hover").forEach((node) => node.classList.remove("__harness_hover"));
  }

  document.addEventListener("mouseover", onMove, true);
  document.addEventListener("click", onClick, true);
  window.addEventListener("message", (event) => {
    const data = event.data || {};
    if (data.source !== "harness-host") return;
    if (data.type === "select-mode") enable(true);
    else if (data.type === "select-off") enable(false);
    else if (data.type === "select-clear") {
      clearMarks();
      report();
    }
  });
  window.addEventListener("resize", () => {
    marked.forEach((entry, index) => {
      const rect = entry.node.getBoundingClientRect();
      entry.marker.style.left = Math.max(0, rect.left + window.scrollX) + "px";
      entry.marker.style.top = Math.max(0, rect.top + window.scrollY) + "px";
      entry.marker.textContent = "#" + (index + 1);
    });
  });
  parent.postMessage({ source: "harness-preview", type: "ready" }, "*");
})();
