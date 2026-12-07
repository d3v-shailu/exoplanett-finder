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
  let meteors = [];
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
    // occasional meteor streak
    if (Math.random() < 0.006 && meteors.length < 2) {
      meteors.push({
        x: Math.random() * w * 0.8 + w * 0.1,
        y: -10,
        vx: (Math.random() * 1.6 + 1.2) * (Math.random() < 0.5 ? -1 : 1),
        vy: Math.random() * 2.2 + 2.6,
        life: 1,
      });
    }
    meteors = meteors.filter((m) => m.life > 0);
    for (const m of meteors) {
      m.x += m.vx * 3; m.y += m.vy * 3; m.life -= 0.02;
      const grad = ctx.createLinearGradient(m.x, m.y, m.x - m.vx * 14, m.y - m.vy * 14);
      grad.addColorStop(0, `rgba(159,216,255,${0.85 * m.life})`);
      grad.addColorStop(1, "rgba(159,216,255,0)");
      ctx.globalAlpha = 1;
      ctx.strokeStyle = grad;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(m.x, m.y);
      ctx.lineTo(m.x - m.vx * 14, m.y - m.vy * 14);
      ctx.stroke();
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

/* ---------------- animated ML diagrams (SVG) ---------------- */
// The real pipeline architecture, drawn as an animated diagram — tabular
// gradient boosting fused with a two-branch light-curve CNN.

function architectureDiagram() {
  const box = (x, y, w2, h2, label, sub, accent) => `
    <rect x="${x}" y="${y}" width="${w2}" height="${h2}" rx="10"
          fill="rgba(5,7,15,0.6)" stroke="${accent}" stroke-width="1.2"/>
    <text x="${x + w2 / 2}" y="${y + h2 / 2 - 4}" text-anchor="middle" class="dg-label">${label}</text>
    <text x="${x + w2 / 2}" y="${y + h2 / 2 + 14}" text-anchor="middle" class="dg-sub">${sub}</text>`;
  const edge = (d, delay) => `
    <path d="${d}" fill="none" stroke="rgba(86,185,255,0.5)" stroke-width="1.4"
          class="flow-line" style="animation-delay:${delay}s" marker-end="url(#dg-arrow)"/>
    <path d="${d}" fill="none" stroke="rgba(160,107,255,0.18)" stroke-width="1.2"/>`;
  return `
  <svg viewBox="0 0 760 270" class="arch-svg" role="img" aria-label="Model architecture">
    <defs>
      <marker id="dg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="rgba(86,185,255,0.8)"/>
      </marker>
    </defs>
    ${box(14, 22, 168, 52, "tabular features", "23 physics columns", "rgba(86,185,255,0.55)")}
    ${box(14, 108, 168, 52, "global view", "full period · 2001 bins", "rgba(69,224,164,0.55)")}
    ${box(14, 194, 168, 52, "local view", "transit window · 201 bins", "rgba(255,197,85,0.55)")}
    ${box(258, 22, 170, 52, "HistGradientBoosting", "U2-tuned · grouped CV", "rgba(86,185,255,0.55)")}
    ${box(258, 118, 170, 118, "TceCNN · 2 branches", "SE attention + GAP", "rgba(69,224,164,0.55)")}
    <circle cx="530" cy="120" r="26" fill="rgba(5,7,15,0.7)" stroke="rgba(160,107,255,0.7)" stroke-width="1.4"/>
    <text x="530" y="127" text-anchor="middle" class="dg-label" style="font-size:1.05rem">⊕</text>
    ${box(612, 94, 134, 52, "fusion + calibrate", "isotonic · P(planet)", "rgba(160,107,255,0.7)")}
    ${edge("M 182 48 L 258 48", 0)}
    ${edge("M 182 134 C 220 134, 220 150, 258 152", 0.4)}
    ${edge("M 182 220 C 220 220, 220 205, 258 202", 0.8)}
    ${edge("M 428 48 C 480 48, 480 105, 508 113", 1.2)}
    ${edge("M 428 177 C 480 177, 480 135, 508 127", 1.6)}
    ${edge("M 556 120 L 612 120", 2.0)}
    <text x="380" y="14" text-anchor="middle" class="dg-sub">grouped OOF stacking · star-grouped folds throughout</text>
  </svg>`;
}

function pipelineDiagram() {
  const steps = [
    ["🛰️", "ingest", "DR24 catalog"],
    ["🚦", "gates", "fail-closed"],
    ["⭐", "split", "by kepid"],
    ["🧮", "features", "23 columns"],
    ["🎲", "tune", "Optuna · CV"],
    ["⚖️", "calibrate", "val only"],
    ["🚀", "serve", "FastAPI"],
  ];
  const cells = steps
    .map(
      ([ico, name, sub], i) => `
      <div class="pipe-step" style="animation-delay:${i * 0.35}s">
        <div class="pipe-ico">${ico}</div>
        <div class="pipe-name">${name}</div>
        <div class="pipe-sub">${sub}</div>
      </div>`
    )
    .join('<div class="pipe-arrow">→</div>');
  return `<div class="pipe-wrap">${cells}</div>`;
}

/* ---------------- confusion matrix renderer ---------------- */

function confusionMatrixTable(matrix, labels) {
  if (!matrix || matrix.length !== 2) return "<p class='muted'>not available</p>";
  const [tn, fp] = matrix[0];
  const [fn, tp] = matrix[1];
  const cell = (value, cls, cap) =>
    `<td class="cm-cell ${cls}"><b>${value.toLocaleString()}</b><span>${cap}</span></td>`;
  return `<table class="cm-table"><tbody>
    <tr><th></th><th>pred · non-planet</th><th>pred · planet</th></tr>
    <tr><th>true · non-planet</th>${cell(tn, "cm-ok", "true negatives")}${cell(fp, "cm-warn", "false positives")}</tr>
    <tr><th>true · planet</th>${cell(fn, "cm-bad", "missed planets")}${cell(tp, "cm-ok", "true positives")}</tr>
  </tbody></table>`;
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

/* ---------------- 3D planet renderer (pure canvas, no libraries) ---------------- */
// Renders a rotating planet by ray-marching a sphere per pixel: spherical
// UV mapping, banded gas-giant texture with turbulence, Lambert lighting from
// a fixed star direction, limb darkening, atmospheric rim scattering, plus a
// tilted ring system (front/back occlusion) and an orbiting moon.

function initPlanet3D(canvas, opts = {}) {
  const cfg = Object.assign(
    {
      spin: 0.35,              // radians of longitude per second
      tilt: -0.42,             // axial tilt (radians)
      light: [-0.55, -0.45],   // light direction (x, y), z set so the terminator is visible
      palette: [               // latitude bands, south pole -> north pole
        "#0e2a52", "#1b3f7a", "#2d5aa8", "#4a7fd4", "#7fb3e8",
        "#a8d4f5", "#7fb3e8", "#5a90d8", "#3a66b0", "#24447e", "#12294f",
      ],
      atmoColor: [110, 190, 255],   // atmospheric rim rgb
      atmoStrength: 0.55,
      ring: true,
      ringColor: [160, 107, 255],   // rgb
      moon: true,
      moonPeriod: 9,           // seconds per orbit
      noise: 0.06,             // band turbulence amount
    },
    opts
  );

  const ctx = canvas.getContext("2d");
  const off = document.createElement("canvas");
  const offCtx = off.getContext("2d");
  let w = 0, h = 0, dpr = 1;
  let image = null;          // reused ImageData
  let lut = null;            // band color lookup: (u in [-1,1]) -> [r,g,b]
  const LUT_SIZE = 512;

  function hexToRgb(hexColor) {
    const value = parseInt(hexColor.slice(1), 16);
    return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
  }

  function buildLut() {
    const stops = cfg.palette.map(hexToRgb);
    lut = new Array(LUT_SIZE);
    for (let i = 0; i < LUT_SIZE; i++) {
      const t = (i / (LUT_SIZE - 1)) * (stops.length - 1);
      const idx = Math.min(stops.length - 2, Math.floor(t));
      const f = t - idx;
      const a = stops[idx], b = stops[idx + 1];
      lut[i] = [
        a[0] + (b[0] - a[0]) * f,
        a[1] + (b[1] - a[1]) * f,
        a[2] + (b[2] - a[2]) * f,
      ];
    }
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = Math.max(2, w * dpr); canvas.height = Math.max(2, h * dpr);
    off.width = canvas.width; off.height = canvas.height;
    image = offCtx.createImageData(canvas.width, canvas.height);
  }
  window.addEventListener("resize", resize);
  resize();
  buildLut();

  const lightZ = 0.55;
  const lightLen = Math.hypot(cfg.light[0], cfg.light[1], lightZ);
  const Lx = cfg.light[0] / lightLen, Ly = cfg.light[1] / lightLen, Lz = lightZ / lightLen;
  const [ar, ag, ab] = cfg.atmoColor;

  function renderPlanet(now) {
    const W = canvas.width, H = canvas.height;
    const R = Math.min(W, H) * 0.36;
    const cx = W / 2, cy = H / 2;
    const rot = (now / 1000) * cfg.spin;
    const cosT = Math.cos(cfg.tilt), sinT = Math.sin(cfg.tilt);
    const data = image.data;

    for (let y = 0; y < H; y++) {
      const ny = (y - cy) / R;
      if (Math.abs(ny) > 1) continue;
      const lat = Math.asin(ny);          // constant per row
      const row = y * W;
      for (let x = 0; x < W; x++) {
        const nx = (x - cx) / R;
        const r2 = nx * nx + ny * ny;
        const p = (row + x) * 4;
        if (r2 > 1) { data[p + 3] = 0; continue; }
        const z = Math.sqrt(1 - r2);
        // rotate texture longitude so bands sweep around the tilted axis
        const lon = Math.atan2(nx, z) + rot;
        // turbulence: smooth pseudo-noise perturbs the band field
        const turb =
          cfg.noise * Math.sin(lon * 3.1 + lat * 5.0) +
          cfg.noise * 0.5 * Math.sin(lon * 7.3 - lat * 9.0 + rot * 0.7);
        let u = ny * cosT + 0;              // latitude after tilt
        u = u + turb * cosT;
        const li = ((u + 1) / 2) * (LUT_SIZE - 1);
        const band = lut[Math.max(0, Math.min(LUT_SIZE - 1, Math.round(li)))];
        // Lambert + limb darkening
        let diff = nx * Lx + ny * Ly + z * Lz;
        if (diff < 0) diff = 0;
        const shade = 0.16 + 0.9 * diff;
        const limb = 0.55 + 0.45 * z;
        const k = shade * limb;
        // atmospheric rim: strongest at the limb, on the lit side
        const rim = Math.pow(1 - z, 3) * cfg.atmoStrength * (0.35 + 0.65 * diff);
        data[p] = Math.min(255, band[0] * k + ar * rim);
        data[p + 1] = Math.min(255, band[1] * k + ag * rim);
        data[p + 2] = Math.min(255, band[2] * k + ab * rim);
        data[p + 3] = 255;
      }
    }
    offCtx.putImageData(image, 0, 0);
    return { W, H, R, cx, cy };
  }

  function drawRing(g, W, H, R, cx, cy, from, to) {
    const [rr, rg2, rb] = cfg.ringColor;
    const rx = R * 1.95, ry = R * 0.62;
    g.save();
    g.translate(cx, cy);
    g.rotate(cfg.tilt * 0.55);
    for (let i = 0; i < 3; i++) {
      const scale = 1 + i * 0.09;
      g.beginPath();
      g.ellipse(0, 0, rx * scale, ry * scale, 0, from, to);
      g.strokeStyle = `rgba(${rr},${rg2},${rb},${0.30 - i * 0.07})`;
      g.lineWidth = R * 0.07;
      g.stroke();
    }
    g.restore();
  }

  function drawMoon(g, angle, R, cx, cy, inFront) {
    const a = angle;
    const mx = cx + Math.cos(a) * R * 2.35;
    const my = cy + Math.sin(a) * R * 0.5 - R * 0.15;
    const behind = Math.sin(a) < 0;
    if (behind === inFront) return;
    const size = R * 0.09;
    g.beginPath();
    g.arc(mx, my, size, 0, Math.PI * 2);
    g.fillStyle = "#cfd8ea";
    g.shadowColor = "rgba(200,215,255,0.8)";
    g.shadowBlur = 6;
    g.fill();
    g.shadowBlur = 0;
  }

  let lastRender = 0;
  const FRAME_MS = 33;                     // ~30 fps is plenty for this size
  function frame(now) {
    requestAnimationFrame(frame);
    if (now - lastRender < FRAME_MS) return;
    lastRender = now;
    const { W, H, R, cx, cy } = renderPlanet(now);
    const g = ctx;
    g.clearRect(0, 0, W, H);
    // star glow behind the planet's lit side
    const glow = g.createRadialGradient(
      cx + cfg.light[0] * R * 1.6, cy + cfg.light[1] * R * 1.6, R * 0.2,
      cx, cy, R * 2.6
    );
    glow.addColorStop(0, "rgba(255,225,170,0.20)");
    glow.addColorStop(1, "rgba(255,225,170,0)");
    g.fillStyle = glow;
    g.fillRect(0, 0, W, H);
    if (cfg.ring) drawRing(g, W, H, R, cx, cy, Math.PI, Math.PI * 2);   // back half
    if (cfg.moon) drawMoon(g, (now / 1000) * (Math.PI * 2) / cfg.moonPeriod, R, cx, cy, false);
    g.drawImage(off, 0, 0);
    if (cfg.ring) drawRing(g, W, H, R, cx, cy, 0, Math.PI);             // front half
    if (cfg.moon) drawMoon(g, (now / 1000) * (Math.PI * 2) / cfg.moonPeriod, R, cx, cy, true);
  }
  requestAnimationFrame(frame);
}

/* ---------------- orbiting system widget (kepler-style) ---------------- */
// A compact multi-planet system: orbits at different radii and speeds, with
// fading trails — a nod to the multi-planet Kepler stars the pipeline groups by.

function initOrbitSystem(canvas, opts = {}) {
  const cfg = Object.assign({ planets: null, speed: 1 }, opts);
  const ctx = canvas.getContext("2d");
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let w = 0, h = 0;
  function resize() {
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  window.addEventListener("resize", resize);
  resize();

  const planets = cfg.planets || [
    { r: 0.28, size: 2.2, color: "#7fd0ff", period: 3.2 },
    { r: 0.52, size: 3.1, color: "#56b9ff", period: 6.1 },
    { r: 0.78, size: 4.0, color: "#a06bff", period: 11.4 },
    { r: 0.95, size: 2.6, color: "#ffc555", period: 18.0 },
  ];
  const trails = planets.map(() => []);

  function frame(now) {
    requestAnimationFrame(frame);
    const cx = w / 2, cy = h / 2;
    const maxR = Math.min(w, h) / 2 - 8;
    ctx.clearRect(0, 0, w, h);
    // orbit paths
    for (const p of planets) {
      ctx.beginPath();
      ctx.ellipse(cx, cy, p.r * maxR, p.r * maxR * 0.92, 0, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(122,148,214,0.16)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    // star
    const star = ctx.createRadialGradient(cx, cy, 1, cx, cy, maxR * 0.22);
    star.addColorStop(0, "#fff3d6");
    star.addColorStop(0.4, "#ffc555");
    star.addColorStop(1, "rgba(255,197,85,0)");
    ctx.fillStyle = star;
    ctx.beginPath();
    ctx.arc(cx, cy, maxR * 0.22, 0, Math.PI * 2);
    ctx.fill();
    // planets + trails
    planets.forEach((p, i) => {
      const a = (now / 1000) * (Math.PI * 2) / p.period * cfg.speed + i * 1.7;
      const px = cx + Math.cos(a) * p.r * maxR;
      const py = cy + Math.sin(a) * p.r * maxR * 0.92;
      trails[i].push([px, py]);
      if (trails[i].length > 26) trails[i].shift();
      ctx.beginPath();
      for (let k = 0; k < trails[i].length; k++) {
        const [tx, ty] = trails[i][k];
        k === 0 ? ctx.moveTo(tx, ty) : ctx.lineTo(tx, ty);
      }
      ctx.strokeStyle = p.color + "55";
      ctx.lineWidth = p.size * 0.6;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(px, py, p.size, 0, Math.PI * 2);
      ctx.fillStyle = p.color;
      ctx.shadowColor = p.color;
      ctx.shadowBlur = 8;
      ctx.fill();
      ctx.shadowBlur = 0;
    });
  }
  requestAnimationFrame(frame);
}

/* ---------------- number count-up ---------------- */

function animateValue(el, target, decimals = 0, duration = 900) {
  const start = performance.now();
  function tick(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = (target * eased).toFixed(decimals);
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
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
