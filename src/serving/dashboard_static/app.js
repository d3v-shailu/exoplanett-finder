// Shared dashboard helpers: header nav, version badge, fetch + SVG plotting.

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = Array.isArray(body.detail)
        ? body.detail.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ")
        : body.detail || detail;
    } catch (e) { /* keep statusText */ }
    throw new Error(`${response.status}: ${detail}`);
  }
  return response.json();
}

function initHeader(active) {
  const header = document.createElement("header");
  header.innerHTML = `
    <h1>🪐 Exoplanet Finder</h1>
    <nav>
      <a href="index.html" class="${active === "predict" ? "active" : ""}">Predict</a>
      <a href="explore.html" class="${active === "explore" ? "active" : ""}">Explore</a>
      <a href="model.html" class="${active === "model" ? "active" : ""}">Model</a>
      <a href="about.html" class="${active === "about" ? "active" : ""}">About / Data</a>
    </nav>
    <span id="version"></span>`;
  document.body.prepend(header);
  api("/dashboard-info")
    .then((info) => { document.getElementById("version").textContent = `model ${info.model_version || "n/a"}`; })
    .catch(() => { document.getElementById("version").textContent = "api unreachable"; });
}

function verdictChip(label) {
  const span = document.createElement("span");
  span.className = "verdict-chip " + (label === 1 ? "verdict-pc" : "verdict-fp");
  span.textContent = label === 1 ? "Planet candidate" : "Not transit-like / FP";
  return span;
}

// Simple canvas line plot. points: array of numbers or null (gap).
function plotLine(canvas, points, color, fillTo) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  const finite = points.filter((v) => v !== null);
  if (!finite.length) return;
  const min = Math.min(...finite), max = Math.max(...finite);
  const pad = (max - min) * 0.08 || 0.1;
  const lo = min - pad, hi = max + pad;
  const x = (i) => (i / (points.length - 1)) * (w - 8) + 4;
  const y = (v) => h - 6 - ((v - lo) / (hi - lo)) * (h - 12);
  if (fillTo !== undefined) {
    ctx.beginPath();
    ctx.moveTo(x(0), y(fillTo));
    points.forEach((v, i) => { if (v !== null) ctx.lineTo(x(i), y(v)); });
    ctx.lineTo(x(points.length - 1), y(fillTo));
    ctx.closePath();
    ctx.fillStyle = "rgba(79,142,247,0.10)";
    ctx.fill();
  }
  ctx.strokeStyle = color || "#4f8ef7";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  let pen = false;
  points.forEach((v, i) => {
    if (v === null) { pen = false; return; }
    if (!pen) { ctx.moveTo(x(i), y(v)); pen = true; } else { ctx.lineTo(x(i), y(v)); }
  });
  ctx.stroke();
}
