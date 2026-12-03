// Shared dashboard helpers: starfield, orbit logo, fetch, gauges, plots.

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

/* ---------------- starfield background ---------------- */

function initStarfield() {
  const canvas = document.createElement("canvas");
  canvas.id = "starfield";
  document.body.prepend(canvas);
  const ctx = canvas.getContext("2d");
  let stars = [];
  let w = 0, h = 0;

  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
    const count = Math.min(220, Math.floor((w * h) / 9000));
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      r: Math.random() * 1.3 + 0.3,
      base: Math.random() * 0.5 + 0.25,
      phase: Math.random() * Math.PI * 2,
      speed: Math.random() * 0.9 + 0.3,
      hue: Math.random() < 0.12 ? "#a06bff" : Math.random() < 0.25 ? "#9fd8ff" : "#ffffff",
    }));
  }

  let t = 0;
  function frame() {
    t += 0.016;
    ctx.clearRect(0, 0, w, h);
    for (const s of stars) {
      const tw = s.base + Math.sin(t * s.speed + s.phase) * 0.22;
      ctx.globalAlpha = Math.max(0.05, tw);
      ctx.fillStyle = s.hue;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    requestAnimationFrame(frame);
  }
  window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(frame);
}

/* ---------------- orbiting-planet logo ---------------- */

function orbitLogo(size = 30) {
  // A tiny CSS/SVG star with an orbiting planet; returns an element.
  const wrap = document.createElement("span");
  wrap.style.cssText = `position:relative;display:inline-block;width:${size}px;height:${size}px;flex:none`;
  wrap.innerHTML = `
    <svg width="${size}" height="${size}" viewBox="0 0 40 40" aria-hidden="true">
      <defs>
        <radialGradient id="starG" cx="50%" cy="45%">
          <stop offset="0%" stop-color="#fff3d6"/><stop offset="55%" stop-color="#ffc555"/><stop offset="100%" stop-color="#ff8c42"/>
        </radialGradient>
        <linearGradient id="planetG" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#56b9ff"/><stop offset="100%" stop-color="#a06bff"/>
        </linearGradient>
      </defs>
      <circle cx="20" cy="20" r="7.5" fill="url(#starG)"/>
      <circle cx="20" cy="20" r="7.5" fill="none" stroke="rgba(255,197,85,0.5)" stroke-width="4" opacity="0.35"/>
      <ellipse cx="20" cy="20" rx="16" ry="16" fill="none" stroke="rgba(122,148,214,0.35)" stroke-width="1" stroke-dasharray="2 3"/>
      <g class="orbit-planet">
        <circle cx="36" cy="20" r="3.4" fill="url(#planetG)"/>
      </g>
    </svg>
    <style>
      .orbit-planet { transform-origin: 20px 20px; animation: orbit-spin 6s linear infinite; }
      @keyframes orbit-spin { to { transform: rotate(360deg); } }
    </style>`;
  return wrap;
}

function initHeader(active) {
  const header = document.createElement("header");
  const brand = document.createElement("a");
  brand.className = "brand";
  brand.href = "index.html";
  brand.appendChild(orbitLogo());
  const title = document.createElement("h1");
  title.innerHTML = `Exoplanet <em>Finder</em>`;
  brand.appendChild(title);
  header.appendChild(brand);
  const nav = document.createElement("nav");
  nav.innerHTML = `
    <a href="index.html" class="${active === "predict" ? "active" : ""}">Predict</a>
    <a href="explore.html" class="${active === "explore" ? "active" : ""}">Explore</a>
    <a href="model.html" class="${active === "model" ? "active" : ""}">Model</a>
    <a href="about.html" class="${active === "about" ? "active" : ""}">About / Data</a>`;
  header.appendChild(nav);
  const version = document.createElement("span");
  version.id = "version";
  header.appendChild(version);
  document.body.prepend(header);
  api("/dashboard-info")
    .then((info) => { version.textContent = `model ${info.model_version || "n/a"}`; })
    .catch(() => { version.textContent = "api offline"; });
  initStarfield();
}

/* ---------------- verdict chip ---------------- */

function verdictChip(label) {
  const span = document.createElement("span");
  span.className = "verdict-chip " + (label === 1 ? "verdict-pc" : "verdict-fp");
  span.textContent = label === 1 ? "Planet candidate" : "Not transit-like / FP";
  return span;
}

/* ---------------- SVG gauge (probability dial) ---------------- */

function setGauge(svg, fraction, color) {
  // svg contains one circle.ring with pathLength=100
  const ring = svg.querySelector(".ring");
  ring.setAttribute("stroke", color);
  ring.style.transition = "stroke-dashoffset 0.7s cubic-bezier(0.2,0.8,0.2,1), stroke 0.4s ease";
  ring.setAttribute("stroke-dasharray", "100");
  ring.setAttribute("stroke-dashoffset", String(100 - fraction * 100));
}

function gaugeColor(p) {
  return p >= 0.75 ? "var(--good)" : p >= 0.5 ? "var(--warn)" : p >= 0.25 ? "#ffa36b" : "var(--bad)";
}

/* ---------------- canvas line plot ---------------- */

function plotLine(canvas, points, color, fillTo) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);
  // subtle grid
  ctx.strokeStyle = "rgba(122,148,214,0.10)";
  ctx.lineWidth = 1;
  for (let gy = 1; gy < 4; gy++) {
    ctx.beginPath(); ctx.moveTo(0, (h / 4) * gy); ctx.lineTo(w, (h / 4) * gy); ctx.stroke();
  }
  const finite = points.filter((v) => v !== null);
  if (!finite.length) return;
  const min = Math.min(...finite), max = Math.max(...finite);
  const pad = (max - min) * 0.1 || 0.1;
  const lo = min - pad, hi = max + pad;
  const x = (i) => (i / (points.length - 1)) * (w - 10) + 5;
  const y = (v) => h - 8 - ((v - lo) / (hi - lo)) * (h - 16);
  if (fillTo !== undefined) {
    ctx.beginPath();
    ctx.moveTo(x(0), y(fillTo));
    points.forEach((v, i) => { if (v !== null) ctx.lineTo(x(i), y(v)); });
    ctx.lineTo(x(points.length - 1), y(fillTo));
    ctx.closePath();
    ctx.fillStyle = "rgba(86,185,255,0.10)";
    ctx.fill();
  }
  ctx.strokeStyle = color || "#56b9ff";
  ctx.lineWidth = 1.5;
  ctx.shadowColor = color || "#56b9ff";
  ctx.shadowBlur = 6;
  ctx.beginPath();
  let pen = false;
  points.forEach((v, i) => {
    if (v === null) { pen = false; return; }
    if (!pen) { ctx.moveTo(x(i), y(v)); pen = true; } else { ctx.lineTo(x(i), y(v)); }
  });
  ctx.stroke();
  ctx.shadowBlur = 0;
}

/* ---------------- live transit animation (predict hero) ---------------- */
// A star with a planet crossing in front; below it, a live light curve dips
// exactly when the planet overlaps the star — the phenomenon the ML model
// actually classifies.

function initTransitDemo(canvas) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  let w = 0, h = 0;
  function resize() {
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  window.addEventListener("resize", resize);
  resize();

  const curve = [];
  const starX = () => w * 0.5, starY = () => h * 0.34;
  const starR = () => Math.min(w, h) * 0.13;
  const planetR = () => starR() * 0.32;
  const orbitY = () => starY() + starR() * 1.35;

  // Flux at sweep position t in [0,1): 1 minus the squared-overlap transit depth.
  function fluxAt(t) {
    const px = w * 0.08 + t * w * 0.84;
    const py = orbitY() - Math.sin(t * Math.PI) * starR() * 0.9;
    const dist = Math.hypot(px - starX(), py - starY());
    const overlap = Math.max(0, 1 - dist / (starR() + planetR()));
    return 1 - 0.14 * overlap * overlap;
  }

  // Pre-seed with the previous ~3.7 s of simulated signal so the trace is
  // complete from the very first frame (including a recent transit dip).
  const now0 = performance.now();
  for (let k = 219; k >= 0; k--) {
    const t = ((now0 - k * 16.7) % 6000 + 6000) % 6000 / 6000;
    curve.push(fluxAt(t));
  }

  function draw(now) {
    const t = (now / 6000) % 1;                 // one transit per 6 s
    const px = w * 0.08 + t * w * 0.84;         // planet x sweeps left -> right
    const py = orbitY() - Math.sin(t * Math.PI) * starR() * 0.9;
    curve.push(fluxAt(t));
    if (curve.length > 220) curve.shift();

    ctx.clearRect(0, 0, w, h);

    // star with glow
    const g = ctx.createRadialGradient(starX(), starY(), starR() * 0.2, starX(), starY(), starR() * 2.6);
    g.addColorStop(0, "rgba(255,214,140,0.55)");
    g.addColorStop(1, "rgba(255,214,140,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#ffd98a";
    ctx.beginPath();
    ctx.arc(starX(), starY(), starR(), 0, Math.PI * 2);
    ctx.fill();

    // planet (crossing in front)
    ctx.fillStyle = "#8f7bff";
    ctx.shadowColor = "#a06bff";
    ctx.shadowBlur = 12;
    ctx.beginPath();
    ctx.arc(px, py, planetR(), 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;

    // light curve trace (bottom strip)
    const cy = h * 0.78, ch = h * 0.16, cw = w - 16;
    ctx.strokeStyle = "rgba(122,148,214,0.25)";
    ctx.strokeRect(8, cy - ch, cw, ch * 2);
    ctx.strokeStyle = "#7fd0ff";
    ctx.lineWidth = 1.8;
    ctx.shadowColor = "#56b9ff";
    ctx.shadowBlur = 8;
    ctx.beginPath();
    curve.forEach((v, i) => {
      const x = 8 + (i / 219) * cw;
      const y = cy + ch - (v - 0.84) / 0.17 * ch * 2;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(151,161,189,0.95)";
    ctx.font = "10px monospace";
    ctx.fillText("relative flux", w - 92, cy + ch - 6);

    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
}
