const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const ORB_TURN_MS = 1500;
let orbTheta = 0, orbLast = null;
function orbRedPath(cx, cy, r, thetaDeg) {
  const t = ((thetaDeg % 360) + 540) % 360 - 180;
  let lo, hi;
  if (t > -90) { lo = Math.max(t - 90, 0); hi = Math.min(t + 90, 180); }
  else { lo = Math.max(t + 270, 0); hi = Math.min(t + 450, 180); }
  if (hi - lo < 0.01) return "";
  const toRad = Math.PI / 180, a = Math.cos(hi * toRad), b = Math.cos(lo * toRad);
  const top = `${cx} ${cy - r}`, bottom = `${cx} ${cy + r}`;
  return `M ${top} A ${(Math.abs(b) * r).toFixed(2)} ${r} 0 0 ${b >= 0 ? 1 : 0} ${bottom} A ${(Math.abs(a) * r).toFixed(2)} ${r} 0 0 ${a <= 0 ? 1 : 0} ${top} Z`;
}
const orbPathAt = (el, theta) => { const [cx, cy, r] = el.dataset.orb.split(" ").map(Number); return orbRedPath(cx, cy, r, -theta); };
function orbSvg(cls) {
  return `<svg class="orb spin ${cls}" viewBox="-1 -1 122 122" aria-hidden="true"><circle class="orbFace" cx="60" cy="60" r="60"/><path class="orbRed" data-orb="60 60 60" d="${orbRedPath(60, 60, 60, -orbTheta)}"/><circle class="orbRim" cx="60" cy="60" r="59.5"/></svg>`;
}
function orbFrame(now) {
  if (orbLast !== null) orbTheta = (orbTheta + (now - orbLast) / ORB_TURN_MS * 360) % 360;
  orbLast = now;
  document.querySelectorAll(".spin .orbRed").forEach(el => el.setAttribute("d", orbPathAt(el, orbTheta)));
  requestAnimationFrame(orbFrame);
}
if (!reduceMotion) requestAnimationFrame(orbFrame);

const messages = [{ role: "welcome" }];
let config = { welcome: "" };
let active = null;
let panelOpen = false;
let busy = false;
let uploading = false;
let warming = true;

function morphKids(a, b) {
  const ac = [...a.childNodes], bc = [...b.childNodes];
  bc.forEach((y, k) => {
    const x = ac[k];
    if (!x) a.appendChild(y);
    else if (x.nodeType === y.nodeType && x.nodeName === y.nodeName && (x.nodeType !== 1 || x.getAttribute("data-key") === y.getAttribute("data-key"))) morph(x, y);
    else a.replaceChild(y, x);
  });
  for (let k = bc.length; k < ac.length; k++) ac[k].remove();
}
function morph(a, b) {
  if (a.nodeType !== 1) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  for (const at of [...a.attributes]) if (!b.hasAttribute(at.name)) a.removeAttribute(at.name);
  for (const at of [...b.attributes]) if (a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value);
  morphKids(a, b);
}
const msgNode = i => $("thread").querySelector(`:scope > .msg[data-key="${i}"]`);
function msgHtml(m, i, empty) {
  if (m.role === "welcome") return empty ? welcomeHtml() : "";
  if (m.role === "user") return `<div class="msg user"><div class="uBody">${userHtml(m.md || m.text)}</div></div>`;
  return botHtml(m, i);
}

function flashSwap(el) {
  if (!el || reduceMotion) return;
  el.classList.remove("swap"); void el.offsetWidth; el.classList.add("swap");
}

function morphMsg(i) {
  const node = msgNode(i);
  if (!node) return false;
  const before = [...node.querySelectorAll(".tyTx")].map(x => x.textContent);
  const tpl = document.createElement("div");
  tpl.innerHTML = msgHtml(messages[i], i, false);
  const next = tpl.firstElementChild;
  if (!next) { node.remove(); return true; }
  next.dataset.key = i;
  morph(node, next);
  node.querySelectorAll(".tyTx").forEach((x, k) => { if (before[k] !== undefined && before[k] !== x.textContent) flashSwap(x); });
  return true;
}

function citeHtml(html, msgIndex) {

  return html.replace(/(\s*)\[(S\d+)\]/g, (m, sp, sid) => {
    const on = panelOpen && active && active.msg === msgIndex && active.sid === sid;
    const known = (messages[msgIndex].data?.sources || []).some(s => s.sid === sid);
    return known ? `${sp}<button class="cite" data-msg="${msgIndex}" data-sid="${sid}" aria-pressed="${on}">${sid}</button>` : "";
  });
}
function checkSummary(checks) {
  const n = k => checks.filter(c => c[0] === k).length;
  const parts = [`${n("ok")} đạt`];
  if (n("warn")) parts.push(`${n("warn")} cảnh báo`);
  if (n("bad")) parts.push(`${n("bad")} không đạt`);
  return parts.join(" · ");
}
const SERIES_COLORS = ["#2E4A7A", "#C83538", "#B88A2E", "#8A8A8A", "#5E3A6E"];
const numVi = v => (Math.round(v * 100) / 100).toLocaleString("vi-VN", { maximumFractionDigits: 2 });
const withUnit = (v, u) => numVi(v) + (u ? (u === "%" ? "%" : ` ${u}`) : "");
function chartLegend(series) {
  if (series.length < 2) return "";
  return `<ul class="chLegend">${series.map((x, k) => `<li><i style="background:${SERIES_COLORS[k]}"></i>${esc(x.name)}</li>`).join("")}</ul>`;
}
function chartCats(series) {
  const cats = [];
  series.forEach(x => x.points.forEach(p => { if (!cats.includes(p.c)) cats.push(p.c); }));
  return cats;
}
function barChart(ch, stacked) {
  const series = ch.series.slice(0, SERIES_COLORS.length), cats = chartCats(series), one = series.length === 1;
  const val = (x, c) => x.points.find(p => p.c === c);
  const totals = cats.map(c => series.reduce((a, x) => a + Math.max(0, val(x, c)?.v || 0), 0));
  const max = Math.max(...(stacked ? totals : series.flatMap(x => x.points.map(p => p.v))), 0) || 1;
  const rows = cats.map((c, ci) => {
    let bars;
    if (stacked) {
      bars = `<span class="chTrack"><span class="chStack" style="width:${totals[ci] / max * 100}%">${series.map((x, k) => {
        const p = val(x, c); if (!p || p.v <= 0) return "";
        return `<span class="chSeg" style="flex:${p.v};background:${SERIES_COLORS[k]}" title="${esc(x.name)} · ${esc(c)}: ${esc((p.est ? "≈ " : "") + withUnit(p.v, ch.unit))}"></span>`;
      }).join("")}</span></span><span class="chVal">${esc(withUnit(totals[ci], ch.unit))}</span>`;
    } else {
      bars = series.map((x, k) => {
        const p = val(x, c);
        if (!p) return `<span class="chTrack"></span><span class="chVal"></span>`;
        const color = one ? (p.hit ? "var(--red)" : "var(--chInk)") : SERIES_COLORS[k];
        const w = Math.max(0, p.v) / max * 100;
        const gap = p.gap > 0 ? `<span class="chGap" style="width:${p.gap / max * 100}%" title="Chênh lệch: ${esc(withUnit(p.gap, ch.unit))}"><em>${esc("+" + withUnit(p.gap, ch.unit))}</em></span>` : "";
        return `<span class="chTrack${gap ? " withGap" : ""}"><span class="chBar${p.est ? " est" : ""}" style="width:${w}%;background:${color}" title="${esc(one ? c : `${x.name} · ${c}`)}: ${esc((p.est ? "≈ " : "") + withUnit(p.v, ch.unit))}"></span>${gap}</span><span class="chVal${p.hit ? " hit" : ""}">${esc((p.est ? "≈ " : "") + withUnit(p.v, ch.unit))}</span>`;
      }).join("");
    }
    return `<div class="chRow${stacked || one ? "" : " multi"}" style="--n:${stacked ? 1 : series.length}"><span class="chCat" title="${esc(c)}">${esc(c)}</span><span class="chBars">${bars}</span></div>`;
  }).join("");
  const labels = stacked ? totals.map(t => withUnit(t, ch.unit)) : series.flatMap(x => x.points.map(p => (p.est ? "≈ " : "") + withUnit(p.v, ch.unit)));
  const valW = Math.max(2, ...labels.map(t => t.length)) + 0.5;
  return `<div class="chBarsWrap" style="--valW:${valW}ch">${rows}</div>${chartLegend(series)}`;
}
function lineChart(ch) {
  const series = ch.series.slice(0, SERIES_COLORS.length), cats = chartCats(series);
  const all = series.flatMap(x => x.points.map(p => p.v));
  let lo = Math.min(...all, 0), hi = Math.max(...all);
  if (hi === lo) hi = lo + 1;
  const W = 520, H = 230, L = 44, R = 16, T = 14, B = 34;
  const x = i => L + (cats.length < 2 ? (W - L - R) / 2 : i * (W - L - R) / (cats.length - 1));
  const y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const ticks = [0, .5, 1].map(f => lo + f * (hi - lo));
  const grid = ticks.map(t => `<line class="chGrid" x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/><text class="chAx" x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${esc(numVi(t))}</text>`).join("");
  const step = Math.ceil(cats.length / 8);
  const xl = cats.map((c, i) => i % step ? "" : `<text class="chAx" x="${x(i)}" y="${H - 12}" text-anchor="middle">${esc(c.length > 12 ? c.slice(0, 11) + "…" : c)}</text>`).join("");
  const lines = series.map((s, k) => {
    const pts = cats.map((c, i) => { const p = s.points.find(q => q.c === c); return p ? [x(i), y(p.v), p, c] : null; }).filter(Boolean);
    const col = series.length === 1 ? "var(--chInk)" : SERIES_COLORS[k];
    return `<polyline class="chLine" points="${pts.map(q => `${q[0]},${q[1]}`).join(" ")}" style="stroke:${col}"/>` +
      pts.map(q => `<circle class="chPt${q[2].hit ? " hit" : ""}" cx="${q[0]}" cy="${q[1]}" r="${q[2].hit ? 6 : 4.5}" style="fill:${q[2].hit ? "var(--red)" : col}"><title>${esc((series.length > 1 ? s.name + " · " : "") + q[3])}: ${esc((q[2].est ? "≈ " : "") + withUnit(q[2].v, ch.unit))}</title></circle>` + (q[2].hit ? `<text class="chHitLbl" x="${q[0]}" y="${q[1] - 12}" text-anchor="middle">${esc((q[2].est ? "≈ " : "") + withUnit(q[2].v, ch.unit))}</text>` : "")).join("");
  }).join("");
  return `<svg class="chSvg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Biểu đồ đường">${grid}${xl}${lines}</svg>${chartLegend(series)}`;
}
function pieChart(ch) {
  const pts = ch.series[0].points.filter(p => p.v > 0);
  if (pts.length > SERIES_COLORS.length) return barChart({ ...ch, series: [ch.series[0]] }, false);
  const tot = pts.reduce((a, p) => a + p.v, 0) || 1, R = 70, r = 44, C = 80;
  if (!ch.unit && Math.abs(tot - 100) <= 1.5) ch = { ...ch, unit: "%" };
  let a0 = -Math.PI / 2;
  const arcs = pts.map((p, k) => {
    const a1 = a0 + p.v / tot * Math.PI * 2, big = a1 - a0 > Math.PI ? 1 : 0;
    const pt = (rad, a) => `${C + rad * Math.cos(a)},${C + rad * Math.sin(a)}`;
    const d = pts.length === 1 ? `M${C - R},${C}a${R},${R} 0 1,0 ${R * 2},0a${R},${R} 0 1,0 ${-R * 2},0M${C - r},${C}a${r},${r} 0 1,1 ${r * 2},0a${r},${r} 0 1,1 ${-r * 2},0`
      : `M${pt(R, a0)}A${R},${R} 0 ${big} 1 ${pt(R, a1)}L${pt(r, a1)}A${r},${r} 0 ${big} 0 ${pt(r, a0)}Z`;
    a0 = a1;
    return `<path class="chArc" d="${d}" style="fill:${SERIES_COLORS[k]}"><title>${esc(p.c)}: ${esc((p.est ? "≈ " : "") + withUnit(p.v, ch.unit))}</title></path>`;
  }).join("");
  const legend = `<ul class="chPieLegend">${pts.map((p, k) => `<li${p.hit ? ' class="hit"' : ""}><i style="background:${SERIES_COLORS[k]}"></i><span>${esc(p.c)}</span><b>${esc((p.est ? "≈ " : "") + withUnit(p.v, ch.unit))}</b></li>`).join("")}</ul>`;
  return `<div class="chPie"><svg viewBox="0 0 160 160" role="img" aria-label="Biểu đồ tròn">${arcs}</svg>${legend}</div>`;
}
function chartHtml(ch, label, note, cls) {
  if (!ch || !ch.series?.length) return "";
  let body;
  try {
    body = ch.type === "line" && chartCats(ch.series).length > 1 ? lineChart(ch)
      : ch.type === "pie" ? pieChart(ch)
      : barChart(ch, ch.type === "stackedBar" && ch.series.length > 1);
  } catch (e) { return ""; }
  const axis = [ch.yAxis, ch.unit && ch.unit !== "%" ? ch.unit : ""].filter(Boolean).join(" · ");
  const foot = [note, axis].filter(Boolean).join(" · ");
  return `<figure class="chFig${cls ? " " + cls : ""}">${label ? `<figcaption>${label}</figcaption>` : ""}${body}${foot ? `<p class="chNote">${esc(foot)}</p>` : ""}</figure>`;
}
function answerChart(d) {
  if (d.status === "refused" || d.status === "clarify") return "";
  const cc = d.calcChart;
  if (cc && cc.series?.length) {
    const shown = new Set(d.sources.map(x => x.sid));
    const from = (cc.from || []).map(f => `<b>${esc(f.label || f.file)}</b>${f.label && f.file ? ` <span class="chSub">${esc(f.file)}</span>` : ""}${shown.has(f.sid) ? ` (${esc(f.sid)})` : ""}`).join(", ")
      || (cc.sourceIds || []).map(x => `<b>${esc(x)}</b>`).join(", ");
    return chartHtml({ ...cc, yAxis: "" }, `<span>Biểu đồ so sánh vẽ từ phép tính pandas trên ${from}</span><span class="chSub">${esc(cc.title || "")}</span>`, cc.note, "calc");
  }
  const used = new Set([...(d.answerHtml || "").matchAll(/\[(S\d+)\]/g)].map(m => m[1]));
  const src = d.sources.find(x => x.extract?.chart && (!used.size || used.has(x.sid)));
  if (!src) return "";
  return chartHtml(src.extract.chart, `<span>Biểu đồ dựng lại từ <b>${esc(src.sid)}</b></span><span class="chSub">${esc(src.extract.label)}</span>`);
}
function srcCardHtml(x, i) {
  const on = panelOpen && active && active.msg === i && active.sid === x.sid;
  const loc = (x.location || "").replace(/\s*\(bản dựng từ DOCX\)/, "") || (x.headingPath || []).slice(-1)[0] || "";
  const m = (x.fileName || "").match(/^(.*?)(?:\.([A-Za-z0-9]{2,5}))?$/);
  const name = m[1] || x.fileName, ext = (m[2] || "").toUpperCase();
  const quote = (x.quotes || []).find(q => q && q.trim()) || "";
  const title = [x.fileName, x.location, x.typeLabel].filter(Boolean).join(" · ");
  return `<button class="srcCard" data-msg="${i}" data-sid="${x.sid}" aria-pressed="${on}" title="${esc(title)}">
    <span class="scHead"><b class="scSid">${esc(x.sid)}</b><span class="scType">${esc(x.typeLabel)}</span>${loc ? `<span class="scLoc">${esc(loc)}</span>` : ""}</span>
    <span class="scFile">${ext ? `<span class="scExt">${esc(ext)}</span>` : ""}<span class="scName">${esc(name)}</span></span>
    ${quote ? `<span class="scQuote">${esc(quote.replace(/\s+/g, " ").trim())}</span>` : ""}
  </button>`;
}
function welcomeHtml() {
  return `<div class="msg bot welcome"></div>`;
}
const icon = { ok: "✓", warn: "!", bad: "✕", info: "i" };

const svgIc = d => `<svg viewBox="0 0 16 16">${d}</svg>`;
const stepIc = {
  analyze: svgIc('<path d="M8 1.8l1.5 4.7 4.7 1.5-4.7 1.5L8 14.2 6.5 9.5 1.8 8l4.7-1.5z"/>'),
  search: svgIc('<circle cx="7" cy="7" r="4.6"/><path d="M10.4 10.4l3.8 3.8"/>'),
  rerank: svgIc('<path d="M2.5 4h11M2.5 8h7.5M2.5 12h4.5"/>'),
  read: svgIc('<rect x="2.8" y="1.8" width="10.4" height="12.4" rx="1.8"/><path d="M5.5 5.6h5M5.5 8.2h5M5.5 10.8h3"/>'),
  generate: svgIc('<path d="M10.6 2.6l2.8 2.8-7.7 7.7H2.9v-2.8z"/><path d="M9 4.2L11.8 7"/>'),
  verify: svgIc('<path d="M3 8.4l3.2 3.1L13 4.6"/>'),
  refuse: svgIc('<path d="M4 4l8 8M12 4l-8 8"/>'),
  wait: svgIc('<circle cx="8" cy="8" r="6"/><path d="M8 4.8V8l2.2 1.4"/>'),
  load: svgIc('<path d="M8 2v8M4.8 7l3.2 3.2L11.2 7"/><path d="M2.8 12.2v1.5h10.4v-1.5"/>'),
  gate: svgIc('<path d="M8 1.8l5.2 2v4c0 3-2.2 5.2-5.2 6.4C5 13 2.8 10.8 2.8 7.8v-4z"/><path d="M5.6 8l1.7 1.7 3.1-3.3"/>'),
  think: svgIc('<path d="M5.6 12.2h4.8M6.2 14.2h3.6"/><path d="M8 1.8a4.4 4.4 0 0 0-2.6 8c.4.3.6.8.6 1.3v1.1h4v-1.1c0-.5.2-1 .6-1.3A4.4 4.4 0 0 0 8 1.8z"/>'),
  compose: svgIc('<rect x="2.8" y="1.8" width="10.4" height="12.4" rx="1.8"/><path d="M5.5 5.6h5M5.5 8.2h5M5.5 10.8h2.2"/><path d="M9.4 11.2l1.1 1.1 2-2.2"/>'),
  cite: svgIc('<path d="M6.6 9.4L9.4 6.6"/><path d="M7.4 4.6l1.4-1.4a2.6 2.6 0 0 1 3.7 3.7l-1.4 1.4M8.6 11.4l-1.4 1.4a2.6 2.6 0 0 1-3.7-3.7l1.4-1.4"/>'),
  retry: svgIc('<path d="M13 8a5 5 0 1 1-1.5-3.6"/><path d="M11.8 1.8v2.8H9"/>'),
  scope: svgIc('<rect x="2.2" y="3" width="11.6" height="10.6" rx="1.4"/><path d="M2.2 6.4h11.6M5.4 1.8v2.4M10.6 1.8v2.4"/>'),

  file: svgIc('<path d="M9.4 1.8H4.6a1.6 1.6 0 0 0-1.6 1.6v9.2a1.6 1.6 0 0 0 1.6 1.6h6.8a1.6 1.6 0 0 0 1.6-1.6V5.4z"/><path d="M9.4 1.8v3.6H13"/>'),
  check: svgIc('<path d="M2.5 4.2h11M2.5 8h7M2.5 11.8h5"/><path d="M10.6 11.4l1.4 1.4 2.4-2.6"/>'),
  upload: svgIc('<path d="M8 10.5V2.5M4.8 5.6L8 2.4l3.2 3.2"/><path d="M2.8 10.8v2.6h10.4v-2.6"/>'),
  format: svgIc('<path d="M9.4 1.8H4.6a1.6 1.6 0 0 0-1.6 1.6v9.2a1.6 1.6 0 0 0 1.6 1.6h6.8a1.6 1.6 0 0 0 1.6-1.6V5.4z"/><path d="M5.6 9.6h4.8M5.6 12h3"/>'),
  hash: svgIc('<path d="M6.2 2.2L4.8 13.8M11.2 2.2L9.8 13.8M2.6 5.8h11M2.2 10.2h11"/>'),
  layout: svgIc('<rect x="2.2" y="2.2" width="11.6" height="11.6" rx="1.4"/><path d="M2.2 6h11.6M7 6v7.8"/>'),
  pages: svgIc('<rect x="4.4" y="1.8" width="9" height="10.4" rx="1.2"/><path d="M2.6 4.6v8.4a1.2 1.2 0 0 0 1.2 1.2h7"/>'),
  table: svgIc('<rect x="2" y="2.6" width="12" height="10.8" rx="1.2"/><path d="M2 6.2h12M2 9.8h12M6.4 2.6v10.8"/>'),
  chart: svgIc('<path d="M2.4 13.6h11.2"/><path d="M4.4 11.6V8.2M8 11.6V4.4M11.6 11.6V6.6"/>'),
  found: svgIc('<path d="M2.6 3.6h10.8M2.6 8h10.8M2.6 12.4h6.4"/><circle cx="12.4" cy="12.4" r="1.4"/>'),
  classify: svgIc('<path d="M8.6 1.8h4.6a1 1 0 0 1 1 1v4.6l-6.6 6.6a1.2 1.2 0 0 1-1.7 0L2 10.1a1.2 1.2 0 0 1 0-1.7z"/><circle cx="11" cy="5" r="1"/>'),
  chunk: svgIc('<rect x="2.2" y="2" width="11.6" height="4.4" rx="1"/><rect x="2.2" y="9.6" width="11.6" height="4.4" rx="1"/><path d="M5 8h1.4M7.4 8h1.2M9.6 8h1.4"/>'),
  embed: svgIc('<circle cx="4" cy="4" r="1.3"/><circle cx="12" cy="4.6" r="1.3"/><circle cx="7.4" cy="8.6" r="1.3"/><circle cx="3.6" cy="12.2" r="1.3"/><circle cx="12.2" cy="12" r="1.3"/><path d="M5.1 4.9l1.4 2.6M8.6 7.9l2.4-2.4M6.6 9.6l-2 1.6M8.6 9.4l2.5 1.9"/>'),
  index: svgIc('<ellipse cx="8" cy="3.6" rx="5.2" ry="1.8"/><path d="M2.8 3.6v8.8c0 1 2.3 1.8 5.2 1.8s5.2-.8 5.2-1.8V3.6M2.8 8c0 1 2.3 1.8 5.2 1.8s5.2-.8 5.2-1.8"/>'),
  skip: svgIc('<circle cx="8" cy="8" r="6"/><path d="M4 12L12 4"/>'),
};

Object.assign(stepIc, { summary: stepIc.generate, entity: stepIc.analyze, prepare: stepIc.load, done: stepIc.verify, fail: stepIc.refuse,
  save: stepIc.index, replace: stepIc.retry, purge: stepIc.refuse, select: stepIc.chunk, decompose: stepIc.classify, merge: stepIc.found });

const thoughtParas = t => t.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);

function mdInline(s) {
  return esc(s)
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*(?=\S)([^*\n]*?\S)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*\w])\*(?=\S)([^*\n]*?\S)\*(?!\w)/g, "$1<i>$2</i>")
    .replace(/(^|[^_\w])_(?=\S)([^_\n]*?\S)_(?!\w)/g, "$1<i>$2</i>")
    .replace(/\*\*/g, "");
}
function mdLite(p) {
  let html = "", list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of p.split("\n")) {
    const line = raw.replace(/\s+$/, "");
    const ul = line.match(/^\s*[-*•+]\s+(.*)$/), ol = line.match(/^\s*(\d+)[.)]\s+(.*)$/), h = line.match(/^\s*#{1,6}\s+(.*)$/);
    if (ul || ol) {
      const kind = ul ? "ul" : "ol";
      if (list !== kind) { close(); html += kind === "ol" ? `<ol start="${ol[1]}">` : "<ul>"; list = kind; }
      html += `<li>${mdInline(ul ? ul[1] : ol[2])}</li>`;
    } else {
      close();
      if (!line.trim()) continue;
      html += h ? `<div class="mdH">${mdInline(h[1])}</div>` : `<div>${mdInline(line)}</div>`;
    }
  }
  close();
  return html;
}
function thoughtHtml(it, k) {
  return thoughtParas(it.text).map(p => `<li class="rThought" data-t="${k}"><span class="rIc" aria-hidden="true"></span><div class="rMd">${mdLite(p)}</div></li>`).join("");
}
function stepHtml(it) {
  const chips = (it.items || []).length ? `<span class="rChips">${it.items.map(f => `<span>${esc(f)}</span>`).join("")}</span>` : "";

  const checks = (it.checks || []).length ? `<ul class="rChecks">${it.checks.map(([k, t]) =>
    `<li class="rck-${esc(k)}"><span class="rCk" aria-hidden="true">${icon[k] || "·"}</span><span>${esc(t)}</span></li>`).join("")}</ul>` : "";
  return `<li class="rStep rs-${esc(it.kind)}"><span class="rIc" aria-hidden="true">${stepIc[it.kind] || stepIc.wait}</span><span class="rTx">${esc(it.text)}${it.detail ? `<span class="rDetail">${esc(it.detail)}</span>` : ""}${chips}${rowsHtml(it)}${checks}</span></li>`;
}

function rowHtml(r) {
  if (r.q !== undefined) return `<li class="rRow quote"><b class="rrSid">${esc(r.t)}</b><span class="rrQ">${esc(r.q)}</span></li>`;
  const bar = r.s ? `<span class="rrS">${r.w != null ? `<span class="rrBar"><i style="width:${Math.round(Math.max(0, Math.min(1, r.w)) * 100)}%"></i></span>` : ""}<b>${esc(r.s)}</b></span>` : "";
  return `<li class="rRow${r.st ? " " + esc(r.st) : ""}"><span class="rrMain"><span class="rrT">${esc(r.t)}</span>${r.m ? `<span class="rrM">${esc(r.m)}</span>` : ""}</span>${bar}</li>`;
}
function rowsHtml(it) {
  if (!(it.rows || []).length) return "";
  return `${it.rowsNote ? `<span class="rRowsNote">${esc(it.rowsNote)}</span>` : ""}<ol class="rRows">${it.rows.map(rowHtml).join("")}</ol>`;
}
const draftPlain = t => t.replace(/\*\*|__/g, "").replace(/^\s*[-*+]\s+/gm, "• ");
const citeDraftInner = it => `${it.sid ? `<b>${esc(it.sid)}</b> ` : ""}“${esc(it.quote)}”`;
function draftHtml(it, k) {
  if (it.draft === "cite") return `<li class="rDraftCite" data-d="${k}"><span class="rIc" aria-hidden="true"></span><p>${citeDraftInner(it)}</p></li>`;
  if (it.draft === "num") return `<li class="rDraftCite"><span class="rIc" aria-hidden="true"></span><p>Phép tính: ${esc(it.formula)} = ${esc(String(it.value))}</p></li>`;
  return `<li class="rDraft" data-d="${k}"><span class="rIc" aria-hidden="true"></span><p>${esc(draftPlain(it.text))}</p></li>`;
}
function reasonItemsHtml(r) {
  return r.items.map((it, k) => it.draft ? draftHtml(it, k) : it.think ? thoughtHtml(it, k) : stepHtml(it)).join("");
}
const fmtSecs = ms => `${Math.max(1, Math.round(ms / 1000))} giây`;
function reasonHead(r, live) {
  return live ? `Đang suy luận · ${fmtSecs(Date.now() - r.t0)}` : `Đã suy luận trong ${fmtSecs(r.ms)}`;
}
const UPDOWN = '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M4 5.2L7 2.4l3 2.8M4 8.8l3 2.8 3-2.8"/></svg>';
function reasonHtml(m, i, live) {
  const r = m.reason;
  if (!r || !r.items.length) return "";
  if (live) return `<div class="reasonWrap"><div class="reason live${m.liveShut ? " shut" : ""}" data-msg="${i}">
    <button type="button" class="rToggle" aria-expanded="${!m.liveShut}"><span class="rHead">${reasonHead(r, true)}</span>${UPDOWN}</button>
    <ol class="rList">${reasonItemsHtml(r)}</ol></div></div>`;
  return `<div class="reasonWrap"><details class="reason" data-msg="${i}"${m.reasonOpen ? " open" : ""}>
    <summary><span class="rHead">${reasonHead(r, false)}</span><span class="rChev" aria-hidden="true"></span></summary>
    <ol class="rList">${reasonItemsHtml(r)}</ol></details></div>`;
}
function greetHtml(m) {
  return m.greeting ? `<div class="botBody greetBody"><p class="greetTx">${esc(m.greeting)}</p></div>` : "";
}
function botHtml(m, i) {
  const hg = m.greeting ? " hasGreet" : "";
  if (m.typing) return `<div class="msg bot thinking${hg}">${greetHtml(m)}${reasonHtml(m, i, true)}<div class="botBody"><p class="typing${m.loading ? " loadingModel" : ""}">${orbSvg("thinkDot")}<span class="tyTx">${esc(m.typingText || "Đang tìm trong tài liệu và kiểm chứng")}</span></p></div></div>`;
  if (m.error) return `<div class="msg bot">${reasonHtml(m, i, false)}<div class="botBody"><p class="status st-refused">Lỗi</p><p>${esc(m.error)}</p></div></div>`;
  if (m.cmd === "delete") return deleteHtml(m, i);
  if (m.cmd === "add") return addHtml(m, i);
  if (m.cmd === "show") return showHtml(m);
  if (m.cmd === "unknown") return `<div class="msg bot"><div class="botBody"><p class="status st-refused">Lệnh không hợp lệ</p><p>Không có lệnh <b>${esc(m.text)}</b>. Các lệnh hiện có: ${COMMANDS.map(c => `<b>${esc(c.name)}</b> (${esc(c.desc)})`).join(", ")}.</p></div></div>`;
  const d = m.data;
  const srcCards = d.sources.map(x => srcCardHtml(x, i)).join("");
  const warns = (d.warnings || []).length ? `<div class="warnList">${d.warnings.map(w => `<p>${esc(w)}</p>`).join("")}</div>` : "";
  return `<div class="msg bot${hg}${m.streaming ? " streaming" : ""}">
    ${greetHtml(m)}
    ${reasonHtml(m, i, false)}
    <div class="botBody">
      ${d.statusLabel ? `<p class="status st-${d.status}">${esc(d.statusLabel)}</p>` : ""}
      <div class="ansBody">${citeHtml(d.answerHtml, i)}</div>
      ${clarifyHtml(m, i)}
      ${answerChart(d)}
      ${srcCards ? `<div class="srcCards">${srcCards}</div>` : ""}
      ${warns}
      <p class="muted small ansMeta">${(d.elapsedMs / 1000).toFixed(1)} giây${d.model ? " · " + esc(d.model) : ""}${m.loadMs ? ` · chưa tính ${fmtSecs(m.loadMs)} nạp mô hình lần đầu` : ""}</p>
    </div>
  </div>`;
}
function clarifyHtml(m, i) {
  const c = m.data && m.data.status === "clarify" ? m.data.clarify : null;
  if (!c) return "";
  const done = m.clarifyChoice != null;
  const opts = c.options.map((o, k) => `<button type="button" class="clarOpt${m.clarifyChoice === o.label ? " on" : ""}" data-msg="${i}" data-k="${k}"${done ? " disabled" : ""}><span>${esc(o.label)}</span></button>`).join("");
  const all = `<button type="button" class="clarOpt clarAll${m.clarifyChoice === "Tất cả" ? " on" : ""}" data-msg="${i}" data-all="1"${done ? " disabled" : ""}><span>Tất cả</span></button>`;
  const form = done ? "" : `<form class="clarForm" data-msg="${i}"><input class="clarIn" type="text" placeholder="Hoặc nhập câu trả lời khác…" aria-label="Câu trả lời khác"><button type="submit" class="clarSend" aria-label="Gửi">${svgIc('<path d="M3 8h10M9 4l4 4-4 4"/>')}</button></form>`;
  return `<div class="clarBox${done ? " done" : ""}">${opts}${all}${form}</div>`;
}
function answerClarify(i, choice) {
  const m = messages[i];
  if (busy || !m || !m.data || m.clarifyChoice != null || !choice) return;
  m.clarifyChoice = choice;
  const c = m.data.clarify;
  send(choice, null, { question: c.question, options: c.options.map(o => o.label) });
}
function renderThread(scrollToEnd) {

  const empty = messages.length === 1 && messages[0].role === "welcome";
  const t = $("thread"), tpl = document.createElement("div");
  t.classList.toggle("empty", empty);
  messages.forEach((m, i) => {
    const h = msgHtml(m, i, empty);
    if (!h) return;
    tpl.insertAdjacentHTML("beforeend", h);
    tpl.lastElementChild.dataset.key = m.role === "welcome" ? "w" : i;
  });
  morphKids(t, tpl);
  if (scrollToEnd) t.scrollTop = t.scrollHeight;
}

$("thread").addEventListener("toggle", e => {
  const dt = e.target;
  if (dt.matches?.("details.reason") && messages[+dt.dataset.msg]) messages[+dt.dataset.msg].reasonOpen = dt.open;
}, true);
$("thread").addEventListener("click", e => {
  const opt = e.target.closest(".clarOpt");
  if (opt && !opt.disabled) {
    const i = Number(opt.dataset.msg), c = messages[i]?.data?.clarify;
    if (c) answerClarify(i, opt.dataset.all ? "Tất cả" : c.options[Number(opt.dataset.k)].label);
    return;
  }
  const b = e.target.closest(".cite, .srcCard");
  if (b) openSource(+b.dataset.msg, b.dataset.sid);
});

const pct = (v, total) => (v / total * 100).toFixed(3) + "%";
function boxStyle(b, W, H, pad = 2) {
  const [x0, y0, x1, y1] = [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad];
  return `left:${pct(x0, W)};top:${pct(y0, H)};width:${pct(x1 - x0, W)};height:${pct(y1 - y0, H)}`;
}
function fmtNum(v, d = 4) { return v == null ? "–" : Number(v).toFixed(d); }

function syncCites() {
  $("thread").querySelectorAll(".cite, .srcCard").forEach(b =>
    b.setAttribute("aria-pressed", String(!!(panelOpen && active && active.msg === +b.dataset.msg && active.sid === b.dataset.sid))));
}
function setPanel(open) {
  panelOpen = open;
  document.body.classList.toggle("panelOpen", open);
  $("panel").inert = !open;
}
function renderPanel() {
  if (!panelOpen || !active) return;
  const d = messages[active.msg].data, list = d.sources;
  const k = Math.max(0, list.findIndex(x => x.sid === active.sid)), src = list[k];
  $("srcTabs").innerHTML = list.map(x => `<button class="srcTab" role="tab" data-sid="${x.sid}" aria-selected="${x.sid === src.sid}" title="${esc([x.fileName, x.location].filter(Boolean).join(" · "))}">${x.sid}</button>`).join("");
  $("srcTabs").querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  $("srcCount").textContent = list.length > 1 ? `${k + 1}/${list.length}` : "";
  $("srcPrev").disabled = k === 0; $("srcNext").disabled = k === list.length - 1;
  $("srcPrev").hidden = $("srcNext").hidden = list.length < 2;
  const path = (src.headingPath || []).map(esc).join(" › ");
  $("srcMeta").innerHTML = `<p class="srcKind"><span class="srcSid">${esc(src.sid)}</span><span>${esc(src.typeLabel)}</span>${src.location ? `<span class="sep" aria-hidden="true">·</span><span>${esc(src.location)}</span>` : ""}</p>
    <p class="srcFile">${esc(src.fileName)}</p>${path ? `<p class="srcPath">${path}</p>` : ""}`;

  const ex = src.extract;
  const exLabel = ex.kind === "chart" ? "Dữ liệu trích từ biểu đồ" : ex.kind === "table" ? "Bảng được trích" : "Đoạn được trích";
  const rebuilt = ex.kind === "chart" ? chartHtml(ex.chart, "Dựng lại từ dữ liệu trích") : "";
  const pic = ex.image ? `<div class="chartImg"><img src="${ex.image}" alt="${esc(ex.label)}"></div>` : "";
  const flags = (ex.flags || []).length ? `<p class="muted small">Cờ kiểm tra: ${ex.flags.map(esc).join(", ")}</p>` : "";
  $("extract").innerHTML = `<p class="exLabel">${exLabel}</p>${ex.kind !== "text" ? `<p class="small"><b>${esc(ex.label)}</b></p>` : ""}${pic}${rebuilt}
    ${ex.kind === "text" ? `<blockquote>${ex.html}</blockquote>` : ex.html}
    ${ex.note ? `<p class="muted small">${esc(ex.note)}</p>` : ""}${flags}`;

  const hit = $("extract").querySelector("td.hit, mark"), scroller = hit?.closest(".tableWrap, blockquote");
  if (hit && scroller) scroller.scrollTop = Math.max(0, hit.offsetTop - scroller.offsetTop - scroller.clientHeight * 0.4);

  const viewer = $("viewer");
  $("pageSec").hidden = !src.pageImage && !src.textView;
  $("colorBtn").hidden = $("pageOpen").hidden = !src.pageImage;
  if (src.pageImage) {
    const W = src.pageW, H = src.pageH;
    const frame = src.elementBox ? `<div class="frame" style="${boxStyle(src.elementBox, W, H, 3)}"></div>` : "";
    const boxes = (src.boxes || []).map(b => `<div class="hl" style="${boxStyle(b, W, H)}"></div>`).join("");
    $("pageOpen").href = src.pageImage;
    viewer.innerHTML = `<div class="sheet page" style="aspect-ratio:${W} / ${H}"><img src="${src.pageImage}" alt="${esc(src.location)} của ${esc(src.fileName)}">${frame}${boxes}</div>`;
    const sheet = viewer.firstElementChild, img = sheet.querySelector("img");

    const first = (src.boxes && src.boxes[0]) || src.elementBox;
    viewer.scrollTop = first ? Math.max(0, first[1] / H * sheet.clientHeight - viewer.clientHeight * 0.3) : 0;
    const shown = () => sheet.classList.add("loaded");
    if (img.complete) shown(); else { img.addEventListener("load", shown, { once: true }); img.addEventListener("error", shown, { once: true }); }
  } else if (src.textView) {
    const tv = src.textView, [a, b] = tv.hl, marks = new Set(tv.marks || []);
    const rows = tv.lines.map(([n, t]) => {
      const cls = n >= a && n <= b ? (marks.has(n) ? "ln in hit" : "ln in") : "ln";
      return `<div class="${cls}" data-n="${n}"><span class="lnNo">${n}</span><span class="lnTx">${esc(t) || " "}</span></div>`;
    }).join("");
    viewer.innerHTML = `<div class="sheet txtSheet">${rows}</div>`;
    const target = viewer.querySelector(".ln.hit") || viewer.querySelector(".ln.in");
    viewer.scrollTop = target ? Math.max(0, target.offsetTop - viewer.clientHeight * 0.3) : 0;
  } else {
    viewer.innerHTML = "";
  }

  [list[k - 1], list[k + 1]].forEach(x => { if (x?.pageImage) new Image().src = x.pageImage; });
  const dbg = d.debug;
  const rows = dbg.retrieval.map((r, i) => `<tr class="${r.inContext ? "" : "dim"}"><td>${i + 1}</td><td>${esc(r.elementId)}</td><td>${esc(r.type)}</td><td class="num">${fmtNum(r.rrf)}</td><td class="num">${fmtNum(r.rerank, 2)}</td></tr>`).join("");
  const timings = Object.entries(dbg.timings).map(([k, v]) => `${k} ${(v / 1000).toFixed(1)}s`).join(" · ");
  $("techBody").innerHTML = `
    <dl class="kv"><dt>Kỳ báo cáo</dt><dd>${esc(dbg.period)}</dd><dt>Thực thể</dt><dd>${esc(dbg.entities)}</dd>
      <dt>Phần tử</dt><dd>${esc(src.elementId)}${src.elementBox ? ` · bbox [${src.elementBox.join(", ")}]` : ""}</dd>
      <dt>Thời gian</dt><dd>${esc(timings)}</dd><dt>Trace</dt><dd>${esc(dbg.traceId)}</dd></dl>
    <div class="tableWrap"><table><thead><tr><th>#</th><th>elementId</th><th>Loại</th><th>RRF</th><th>Rerank</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="muted small">Dòng mờ: không đưa vào ngữ cảnh.</p>
    <pre>${esc(JSON.stringify(dbg.llm, null, 2))}</pre>`;
  const body = $("panelBody");
  body.scrollTop = 0;
  if (!reduceMotion) { body.classList.remove("swap"); void body.offsetWidth; body.classList.add("swap"); }
}
function showSource(msgIndex, sid) {
  const opening = !panelOpen;
  active = { msg: msgIndex, sid };
  setPanel(true); renderPanel(); syncCites();

  if (opening) setTimeout(() => $("thread").querySelector('.cite[aria-pressed="true"], .srcCard[aria-pressed="true"]')
    ?.scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" }), 400);
}

function openSource(msgIndex, sid) {
  if (panelOpen && active && active.msg === msgIndex && active.sid === sid) return closePanel();
  showSource(msgIndex, sid);
}
function closePanel() { setPanel(false); syncCites(); }
function stepSource(dir) {
  if (!panelOpen || !active) return;
  const list = messages[active.msg].data.sources, k = list.findIndex(x => x.sid === active.sid) + dir;
  if (k >= 0 && k < list.length) showSource(active.msg, list[k].sid);
}
$("thread").addEventListener("submit", e => {
  const f = e.target.closest(".clarForm");
  if (!f) return;
  e.preventDefault();
  const v = f.querySelector(".clarIn").value.trim();
  if (v) answerClarify(Number(f.dataset.msg), v);
});
$("panelClose").addEventListener("click", closePanel);

$("colorBtn").addEventListener("click", e => {
  const mono = $("viewer").classList.toggle("mono");
  e.currentTarget.textContent = mono ? "Màu gốc" : "Đen trắng";
  e.currentTarget.setAttribute("aria-pressed", String(!mono));
});
$("srcPrev").addEventListener("click", () => stepSource(-1));
$("srcNext").addEventListener("click", () => stepSource(1));
$("srcTabs").addEventListener("click", e => { const b = e.target.closest(".srcTab"); if (b && active) showSource(active.msg, b.dataset.sid); });
document.addEventListener("keydown", e => {
  if (!panelOpen) return;
  if (e.key === "Escape") { closePanel(); return; }

  if (e.target.matches?.("select, textarea") || (e.target.matches?.("input") && e.target.value) || (e.target.isContentEditable && e.target.textContent) || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowRight") stepSource(1); else if (e.key === "ArrowLeft") stepSource(-1);
});

const FOLLOW_RATE_S = 1.0, FOLLOW_SLOW_S = 1.5, FOLLOW_FAST_S = 0.3, FOLLOW_LAG_S = 1.0, FOLLOW_SMOOTH_S = 0.12, FOLLOW_MAX = 4000;
function smoothFollow(getEl, near = 40, lagMax = 32) {
  let raf = 0, last = 0, pos = 0, vel = 0, rate = 0, lastTarget = null, follow = true, userAt = 0, bound = null;
  const onUser = () => { userAt = performance.now(); };
  const onScroll = () => {
    const el = bound;
    if (!el || performance.now() - userAt > 300) return;
    follow = el.scrollHeight - el.scrollTop - el.clientHeight < near;
    if (!follow) { cancelAnimationFrame(raf); raf = 0; }
  };
  const USER_EV = ["wheel", "touchstart", "touchmove", "pointerdown", "keydown"];
  function bind() {
    const el = getEl();
    if (el === bound) return el;
    if (bound) { USER_EV.forEach(t => bound.removeEventListener(t, onUser)); bound.removeEventListener("scroll", onScroll); }
    bound = el || null;
    if (bound) { USER_EV.forEach(t => bound.addEventListener(t, onUser, { passive: true })); bound.addEventListener("scroll", onScroll, { passive: true }); pos = bound.scrollTop; lastTarget = null; }
    return bound;
  }
  const rest = (el, target) => { pos = target; el.scrollTop = target; vel = 0; rate = 0; last = 0; lastTarget = null; };
  function tick(now) {
    raf = 0;
    const el = bind();
    if (!el || !follow) { vel = 0; rate = 0; last = 0; lastTarget = null; return; }
    const target = el.scrollHeight - el.clientHeight;
    if (Math.abs(el.scrollTop - pos) > 2) pos = el.scrollTop;
    const d = target - pos;
    if (reduceMotion || d < -1) { rest(el, target); return; }
    const dt = last ? Math.min(0.05, (now - last) / 1000) : 1 / 60; last = now;
    const grow = lastTarget == null ? 0 : Math.max(0, target - lastTarget); lastTarget = target;
    rate += (grow / dt - rate) * (1 - Math.exp(-dt / FOLLOW_RATE_S));
    const e = d - Math.min(lagMax, rate * FOLLOW_LAG_S);
    const want = Math.max(0, Math.min(FOLLOW_MAX, rate + e / (e > 0 ? FOLLOW_FAST_S : FOLLOW_SLOW_S)));
    vel += (want - vel) * (1 - Math.exp(-dt / FOLLOW_SMOOTH_S));
    if (d <= 0.5 && vel < 6 && rate < 6) { rest(el, target); return; }
    pos += Math.max(0, Math.min(d, vel * dt));
    el.scrollTop = pos;
    raf = requestAnimationFrame(tick);
  }
  return {
    kick() { bind(); if (follow && !raf) { last = 0; raf = requestAnimationFrame(tick); } },
    jump() { const el = bind(); follow = true; if (el) rest(el, el.scrollHeight - el.clientHeight); },
    get following() { return follow; },
  };
}
const threadFollow = smoothFollow(() => $("thread"), 120, 20);

const charsPerSecond = 95;
function streamMessage(idx, onDone) {
  const root = msgNode(idx);
  const body = root && root.querySelector(".ansBody");
  if (!body) { onDone(); return; }
  const units = [];
  (function collect(node) {
    for (const child of [...node.childNodes]) {
      if (child.nodeType === 3) {
        const full = Array.from(child.textContent);
        if (!full.length) continue;
        child.textContent = ""; units.push({ kind: "text", node: child, full });
      } else if (child.nodeType === 1 && child.matches("button.cite, math, .mathBlock, .tblWrap")) {

        child.classList.add("pending"); units.push({ kind: "atom", node: child, cost: child.matches(".tblWrap") ? 40 : 2 });
      } else if (child.nodeType === 1) {
        if (/^(P|UL|OL|LI|H[1-6]|BLOCKQUOTE|PRE)$/.test(child.tagName)) { child.hidden = true; units.push({ kind: "block", node: child }); }
        collect(child);
      }
    }
  })(body);
  const tpl = document.createElement("template");
  tpl.innerHTML = orbSvg("streamDot");
  const dot = tpl.content.firstChild;
  const fades = [];
  let unit = 0, shown = 0, last = performance.now(), budget = 0;
  const place = node => node.parentNode.insertBefore(dot, node.nextSibling);
  function settle() {
    fades.forEach(({ node, full, spans }) => { spans.forEach(sp => sp.remove()); node.textContent = full.join(""); });
    dot.remove(); onDone();
  }
  function step(now) {
    if (!root.isConnected) { onDone(); return; }
    budget += (now - last) / 1000 * charsPerSecond; last = now;
    while (budget >= 1 && unit < units.length) {
      const u = units[unit];
      if (u.kind === "block") { u.node.hidden = false; unit++; continue; }
      if (u.kind === "atom") { u.node.classList.remove("pending"); place(u.node); unit++; budget -= u.cost; continue; }
      if (!u.spans) { u.spans = []; u.tail = u.node; fades.push(u); }
      const take = Math.min(u.full.length - shown, Math.floor(budget));
      const sp = document.createElement("span");
      sp.className = "sFade"; sp.textContent = u.full.slice(shown, shown + take).join("");
      u.tail.parentNode.insertBefore(sp, u.tail.nextSibling);
      u.spans.push(sp); u.tail = sp;
      shown += take; budget -= take;
      place(sp);
      if (shown >= u.full.length) { unit++; shown = 0; }
    }
    threadFollow.kick();
    if (unit < units.length) requestAnimationFrame(step);
    else { dot.classList.add("out"); setTimeout(settle, 340); }
  }
  requestAnimationFrame(step);
}

let thinkOn = false;
const thinkWanted = () => thinkOn;
function syncThink() {
  const b = $("thinkBtn"), on = thinkWanted();
  b.setAttribute("aria-pressed", String(on));
  b.setAttribute("aria-disabled", "false");
  b.classList.remove("auto");
  b.title = on ? "Tính toán đang bật: với câu cần tính trên bảng, mô hình cân nhắc kỹ cách tính trước khi pandas chạy (chậm hơn); câu tra cứu vẫn trả lời nhanh. Bấm để tắt"
    : "Bật tính toán: với câu cần tính trên bảng (tổng, chênh lệch, lớn nhất…), mô hình cân nhắc kỹ cách tính trước khi pandas chạy; câu tra cứu không bị chậm";
}
$("thinkBtn").addEventListener("click", () => {
  thinkOn = !thinkOn;
  syncThink();
});
async function watchIngest() {
  while (config.ingesting) {
    await sleep(2000);
    try { config.ingesting = (await (await fetch("/api/config")).json()).ingesting; } catch {}
  }
  syncThink();
}
function syncComposer() {
  syncThink();
  const c = $("composer"), b = c.querySelector(".send"), dot = warming || busy;
  c.classList.toggle("warming", warming);
  b.classList.toggle("dot", dot); b.disabled = dot;
  b.title = warming ? "Đang nạp tài liệu và mô hình" : busy ? "deep.io đang xử lý" : "Gửi";
  $("composerInput").contentEditable = warming ? "false" : "true";
}
function setBusy(v) { busy = v; syncComposer(); }
function setWarmText(t) {
  const el = $("composerStatus").firstElementChild;
  if (el.textContent !== t) el.textContent = t;
}
function setWarming(v) {
  if (warming === v) return;
  const hadFocus = document.activeElement === document.body;
  warming = v; syncComposer();
  if (v || $("boot")) return;
  const c = $("composer");
  if (!reduceMotion) { c.classList.add("justReady"); setTimeout(() => c.classList.remove("justReady"), 950); }
  if (hadFocus) $("composerInput").focus({ preventScroll: true });
}

let warmSeq = 0;
const sleep = ms => new Promise(res => setTimeout(res, ms));
async function ensureWarm() {
  const seq = ++warmSeq;
  let asked = false, down = 0;
  $("warmNote").hidden = true;
  setWarmText("Đang nạp tài liệu…"); setWarming(true);
  for (;;) {
    let st;
    try {
      const r = await fetch("/api/warmup");
      if (r.status === 404) break;
      if (!r.ok) throw new Error(String(r.status));
      st = await r.json(); down = 0;
    } catch (e) {
      if (seq !== warmSeq) return;
      if (++down > 2) setWarmText("Đang chờ máy chủ deep.io…");
      await sleep(1000); continue;
    }
    if (seq !== warmSeq) return;
    if (st.status === "loading") {
      setWarmText(`${st.stage || "Đang nạp tài liệu"}… (${st.step}/${st.steps})`);
      await sleep(350); continue;
    }
    if (st.status === "ready") break;
    if (st.status === "error" && asked) {
      $("warmNote").textContent = `Chưa nạp sẵn được mô hình (${st.error}). deep.io sẽ thử nạp lại khi bạn hỏi.`;
      $("warmNote").title = st.error; $("warmNote").hidden = false;
      break;
    }
    asked = true;
    try { await fetch("/api/warmup", { method: "POST" }); }
    catch (e) {  }
    await sleep(250);
  }
  if (seq === warmSeq) setWarming(false);
}
$("thread").addEventListener("click", e => {
  const b = e.target.closest(".reason.live .rToggle");
  if (!b) return;
  const box = b.closest(".reason"), m = messages[+box.dataset.msg];
  m.liveShut = !m.liveShut;
  box.classList.toggle("shut", m.liveShut); b.setAttribute("aria-expanded", String(!m.liveShut));
  if (!m.liveShut) { const l = box.querySelector(".rList"); l.scrollTop = l.scrollHeight; }
});
const TYPING = { analyze: "Đang tìm dẫn chứng", decompose: "Đang tìm dẫn chứng cho từng ý", merge: "Đang dựng ngữ cảnh", search: "Đang xếp hạng lại dẫn chứng", rerank: "Đang chọn nguồn", gate: "Đang dựng ngữ cảnh",
  select: "Đang gửi ngữ cảnh cho mô hình", read: "Mô hình đang đọc dẫn chứng", calc: "Đang tính toán",
  think: "Đang suy nghĩ", generate: "Đang viết câu trả lời", compose: "Đang kiểm chứng",
  verify: "Đang kiểm chứng", retry: "Đang soạn lại câu trả lời", cite: "Đang gắn trích dẫn" };

const STEP_MS = 420, ROW_MS = 170, CHAR_MS = 1000 / 80, RUSH_MS = 1200;
const isMark = c => /[\p{M}\uDC00-\uDFFF‍️]/u.test(c);
function liveReason(idx) {
  const m = messages[idx];
  let loadT0 = 0, loadText = "";
  const q = [];
  let pump = 0, pLast = 0, pBudget = 0, speed = 1, drainWait = null;
  const box = () => msgNode(idx)?.querySelector(".rList");
  const boxFollow = smoothFollow(box, 30, 12);
  const scroll = () => { boxFollow.kick(); threadFollow.kick(); };

  const redraw = () => { morphMsg(idx); scroll(); };

  const append = (kind, piece, seg) => {
    const items = m.reason.items, last = items[items.length - 1];
    if (kind === "cite") {
      if (last?.draft === "cite" && last.ci === seg.ci) { last.quote += piece; if (seg.sid) last.sid = seg.sid; }
      else {
        const t = piece.replace(/^\s+/, "");
        if (!t) return;
        items.push({ draft: "cite", ci: seg.ci, sid: seg.sid || "", quote: t });
      }
      return items.length - 1;
    }
    const grow = kind === "think" ? last?.think : last?.draft === "text";
    if (grow) last.text += piece;
    else {
      const t = piece.replace(/^\s+/, "");
      if (!t) return;
      items.push(kind === "think" ? { think: true, text: t } : { draft: "text", text: t });
    }
    return items.length - 1;
  };
  const paint = (kind, k) => {
    const list = box();
    if (!list) return;
    const it = m.reason.items[k];
    if (kind === "cite") {
      const node = list.querySelector(`.rDraftCite[data-d="${k}"]`);
      if (node) node.querySelector("p").innerHTML = citeDraftInner(it);
      else list.insertAdjacentHTML("beforeend", draftHtml(it, k));
      return;
    }
    if (kind === "draft") {
      const node = list.querySelector(`.rDraft[data-d="${k}"]`);
      if (node) { const p = node.querySelector("p"), t = draftPlain(it.text); if (p.textContent !== t) p.textContent = t; }
      else list.insertAdjacentHTML("beforeend", draftHtml(it, k));
      return;
    }
    const paras = thoughtParas(it.text), nodes = list.querySelectorAll(`.rThought[data-t="${k}"]`);
    if (!paras.length) return;
    for (let j = 0; j < paras.length; j++) {
      if (j < nodes.length) {

        if (j === nodes.length - 1 || j === paras.length - 1) {
          const box = nodes[j].querySelector(".rMd"), html = mdLite(paras[j]);
          if (box.dataset.src !== paras[j]) { box.innerHTML = html; box.dataset.src = paras[j]; }
        }
      } else list.insertAdjacentHTML("beforeend", `<li class="rThought" data-t="${k}"><span class="rIc" aria-hidden="true"></span><div class="rMd" data-src="${esc(paras[j])}">${mdLite(paras[j])}</div></li>`);
    }
  };

  function handle(ev, full) {
    if (ev.type === "draftNum") { m.reason.items.push({ draft: "num", formula: ev.formula, value: ev.value }); redraw(); return; }
    const rows = ev.rows || [];
    m.reason.items.push({ kind: ev.kind, text: ev.text, detail: ev.detail, items: ev.items, checks: ev.checks,
      rowsNote: ev.rowsNote, rows: full ? rows.slice() : [] });
    if (!full && rows.length) q.unshift({ rows, j: 0, k: m.reason.items.length - 1 });
    m.typingText = TYPING[ev.kind] || null;
    redraw();
  }
  const segCost = sg => sg.ev ? STEP_MS + (sg.ev.rows?.length || 0) * ROW_MS
    : sg.rows ? (sg.rows.length - sg.j) * ROW_MS : (sg.text.length - sg.i) * CHAR_MS;

  const release = budget => {
    const touched = new Map();
    const flush = () => { touched.forEach((kind, k) => paint(kind, k)); if (touched.size) scroll(); touched.clear(); };
    let rowsMoved = false;
    while (q.length) {
      const seg = q[0];
      if (seg.ev) {
        if (budget < STEP_MS) break;
        budget -= STEP_MS; q.shift(); flush(); rowsMoved = false; handle(seg.ev, false);
        continue;
      }
      if (seg.rows) {
        if (budget < ROW_MS) break;
        budget -= ROW_MS;
        m.reason.items[seg.k].rows.push(seg.rows[seg.j++]); rowsMoved = true;
        if (seg.j >= seg.rows.length) q.shift();
        continue;
      }
      const n = Math.floor(budget / CHAR_MS);
      if (n < 1) break;
      let end = seg.i, c = 0;
      while (c < n && end < seg.text.length) {
        end++; c++;
        while (end < seg.text.length && isMark(seg.text[end])) end++;
      }
      const piece = seg.text.slice(seg.i, end);
      budget -= c * CHAR_MS; seg.i = end;
      const k = append(seg.kind, piece, seg);
      if (k != null) touched.set(k, seg.kind);
      if (seg.i >= seg.text.length) q.shift();
    }
    flush();
    if (rowsMoved) redraw();
    return budget;
  };
  const tickPump = now => {
    pump = 0;
    const dt = Math.min(1000, now - pLast); pLast = now;
    pBudget = release(pBudget + dt * speed);
    if (q.length) pump = requestAnimationFrame(tickPump);
    else { pBudget = 0; if (drainWait) { drainWait(); drainWait = null; } }
  };
  const start = () => {
    if (pump) return;
    pBudget = Math.max(pBudget, q[0]?.ev ? STEP_MS : q[0]?.rows ? ROW_MS : CHAR_MS);
    pLast = performance.now(); pump = requestAnimationFrame(tickPump);
  };

  const enqueue = (kind, text, meta = {}) => {
    if (!text) return;
    if (reduceMotion) { const k = append(kind, text, meta); if (k != null) { paint(kind, k); scroll(); } return; }
    const tail = q[q.length - 1];
    if (tail && tail.kind === kind && tail.ci === meta.ci) { tail.text += text; if (meta.sid) tail.sid = meta.sid; }
    else q.push({ kind, text, i: 0, ci: meta.ci, sid: meta.sid });
    start();
  };
  const drainNow = () => {
    cancelAnimationFrame(pump); pump = 0;
    while (q.length) release(Infinity);
    pBudget = 0;
  };

  const citePiece = ev => {
    if (ev.text) { enqueue("cite", ev.text, { ci: ev.i, sid: ev.sid }); return; }
    if (!ev.sid) return;
    const tail = q.findLast(sg => sg.kind === "cite" && sg.ci === ev.i);
    if (tail) { tail.sid = ev.sid; return; }
    const k = m.reason.items.findLastIndex(it => it.draft === "cite" && it.ci === ev.i);
    if (k >= 0 && !m.reason.items[k].sid) { m.reason.items[k].sid = ev.sid; paint("cite", k); }
  };

  const timer = setInterval(() => { const h = msgNode(idx)?.querySelector(".rHead"); if (h) h.textContent = reasonHead(m.reason, true); }, 1000);
  return {
    push(ev) {
      if (ev.type === "think" || ev.type === "draft") { enqueue(ev.type, ev.text); return; }
      if (ev.type === "draftCite") { citePiece(ev); return; }
      if (reduceMotion) { handle(ev, true); return; }
      q.push({ ev }); start();
    },

    load(ev) {
      drainNow();
      if (ev.phase === "start") { loadT0 = Date.now(); loadText = ev.text; m.typingText = ev.text; m.loading = true; redraw(); return; }
      const ms = Date.now() - (loadT0 || Date.now());
      m.reason.t0 += ms; m.loadMs = (m.loadMs || 0) + ms;

      m.reason.items.push({ kind: "load", text: loadText.replace(/^Đang nạp/, "Nạp"), detail: `${fmtSecs(ms)}, không tính vào thời gian suy luận` });
      m.loading = false; m.typingText = null; redraw();
    },

    rush() {
      const left = q.reduce((a, sg) => a + segCost(sg), 0) - pBudget;
      speed = Math.max(1, left / RUSH_MS);
    },

    settle() {
      if (!q.length) return Promise.resolve();
      return new Promise(res => {
        const t = setTimeout(() => { drainWait = null; drainNow(); res(); }, RUSH_MS + 1500);
        drainWait = () => { clearTimeout(t); res(); };
      });
    },

    stop() { drainNow(); clearInterval(timer); m.reason.items = m.reason.items.filter(it => !it.draft); },
  };
}

function mergeChecks(r, checks) {
  if (!checks || !checks.length) return;
  const text = `Kiểm chứng: ${checkSummary(checks)}`;
  const last = [...r.items].reverse().find(it => it.kind === "verify" && (it.checks || []).length);
  if (last) { last.checks = checks; last.text = text; }
  else r.items.push({ kind: "verify", text, checks });
}
function collapseLive(idx) {
  const node = msgNode(idx), list = node?.querySelector(".reason.live:not(.shut) .rList"), ty = node?.querySelector(".typing");
  if (reduceMotion || !node) return Promise.resolve();
  ty?.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 180, fill: "forwards" });
  if (!list) return sleep(180);
  const cs = getComputedStyle(list);
  return list.animate([
    { height: `${list.offsetHeight}px`, opacity: 1, marginTop: cs.marginTop, paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom },
    { height: "0px", opacity: 0, marginTop: "0px", paddingTop: "0px", paddingBottom: "0px" },
  ], { duration: 260, easing: "cubic-bezier(.4, 0, .2, 1)", fill: "forwards" }).finished.catch(() => {});
}
function flashSettle(idx) {
  const dt = msgNode(idx)?.querySelector("details.reason");
  if (dt && !reduceMotion) { dt.classList.add("settle"); setTimeout(() => dt.classList.remove("settle"), 400); }
}
function chatHistory(limit = 3) {
  const out = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const u = messages[i], b = messages[i + 1];
    if (u.role !== "user" || b.role !== "bot" || !b.data || b.cmd || b.data.status === "greeting" || b.data.status === "clarify") continue;
    const d = document.createElement("div");
    d.innerHTML = b.data.answerHtml || "";
    out.push({ question: b.data.asked || u.text, answer: d.textContent.trim().slice(0, 600) });
  }
  return out.slice(-limit);
}
async function send(text, md, clarify) {
  if (busy || !text) return;
  const history = chatHistory();
  messages.push({ role: "user", text, md });
  const bot = { role: "bot", typing: true };
  messages.push(bot);
  const idx = messages.length - 1;
  setBusy(true); closePanel(); active = null; renderThread(true); threadFollow.jump();
  bot.reason = { t0: Date.now(), items: [] };
  const live = liveReason(idx);
  try {
    const r = await fetch("/api/ask/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: text, history, think: thinkWanted(), ...(clarify ? { clarify } : {}) }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Lỗi máy chủ (${r.status})`);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.type === "done") { bot.data = ev.data; live.rush(); }
        else if (ev.type === "error") throw new Error(ev.message);
        else if (ev.type === "load") live.load(ev);
        else if (ev.type === "phase") { bot.typingText = ev.text; morphMsg(idx); }
        else if (ev.type === "greeting") { bot.greeting = ev.text; bot.typingText = null; morphMsg(idx); threadFollow.kick(); }
        else live.push(ev);
      }
    }
    if (!bot.data) throw new Error("Máy chủ ngắt kết nối trước khi trả lời xong");
    bot.reason.ms = Date.now() - bot.reason.t0;
    await live.settle();
  } catch (e) {
    bot.error = `Không lấy được câu trả lời: ${e.message}`;
  }
  live.stop();
  if (bot.data) mergeChecks(bot.reason, bot.data.checks);
  bot.reason.ms ??= Date.now() - bot.reason.t0;
  if (bot.error || reduceMotion) { bot.typing = false; setBusy(false); renderThread(true); return; }

  await collapseLive(idx);
  bot.typing = false; bot.streaming = true;
  if (!morphMsg(idx)) renderThread(false);
  flashSettle(idx); threadFollow.jump();
  streamMessage(idx, () => {
    setBusy(false); bot.streaming = false;
    const el = msgNode(idx);

    if (el) { el.classList.remove("streaming"); el.classList.add("justDone"); }
    threadFollow.kick();

  });
}

const COMMANDS = [
  { name: "/addDocument", desc: "Thêm tài liệu PDF, DOCX, TXT vào kho" },
  { name: "/showDocument", desc: "Xem toàn bộ tài liệu trong kho" },
  { name: "/deleteDocument", desc: "Xoá tài liệu khỏi kho" },
];
const FMT = { pdf: "PDF", docx: "DOCX", txt: "TXT" };
const DOC_TYPE = { incidentReport: "Báo cáo sự cố", playbook: "Playbook", procedure: "Quy trình", threatIntel: "Tình báo mối đe doạ",
  alertStats: "Thống kê cảnh báo", periodicReport: "Báo cáo định kỳ" };

const ADD_EXT = ["pdf", "docx", "txt"], MAX_MB = 200;
function fmtSize(b) {
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${Math.round(b / 1024)} KB`;
  return `${(b / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}
function fmtDur(s) {
  if (s < 0.95) return "dưới 1 giây";
  s = Math.round(s);
  return s < 60 ? `${s} giây` : `${Math.floor(s / 60)} phút ${String(s % 60).padStart(2, "0")} giây`;
}
function fileEntry(f) {
  const ext = (f.name.split(".").pop() || "").toLowerCase();
  const issue = !ADD_EXT.includes(ext) ? "Không hỗ trợ: chỉ nhận PDF, DOCX, TXT"
    : f.size > MAX_MB * 1024 * 1024 ? `Lớn hơn ${MAX_MB} MB` : f.size === 0 ? "Tệp rỗng" : null;
  return { file: f, name: f.name, size: f.size, ext, issue };
}
const addValid = m => (m.files || []).filter(x => !x.issue);
const fmtTag = ext => `<span class="dFmt">${esc(FMT[ext] || ext || "?")}</span>`;
const DROP_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15V4M7.5 8.5L12 4l4.5 4.5"/><path d="M4 14v5.5h16V14"/></svg>';
function dropZone(i, big) {
  return `<button type="button" class="dropZone${big ? "" : " small"}" data-addact="choose" data-msg="${i}">${DROP_SVG}
    <span><b>${big ? "Kéo thả tệp vào đây" : "Thêm tệp khác"}</b> hoặc <u>chọn từ máy</u>${big ? `<small>PDF, DOCX, TXT · tối đa ${MAX_MB} MB mỗi tệp · chọn được nhiều tệp</small>` : ""}</span></button>`;
}
function doneMeta(d) {
  return [DOC_TYPE[d.docType], d.pages ? `${d.pages} trang` : null, d.tables ? `${d.tables} bảng` : null,
    d.charts ? `${d.charts} biểu đồ` : null, `${d.chunks} đoạn đã lập chỉ mục`, d.seconds != null ? fmtDur(d.seconds) : null]
    .filter(Boolean).join(" · ");
}
function addHtml(m, i) {
  const wrap = (cls, label, body) => `<div class="msg bot"><div class="botBody"><p class="status ${cls}">${label}</p>${body}</div></div>`;
  if (m.state === "pick") return wrap("st-estimate", "Thêm tài liệu", dropZone(i, true));
  if (m.state === "cancelled") return wrap("st-outofscope", "Đã huỷ thêm tài liệu", `<p class="muted">Không có tệp nào được nạp.</p>`);
  if (m.state === "review") {
    const ok = addValid(m), total = ok.reduce((s, x) => s + x.size, 0);
    const rows = m.files.map((x, k) => {
      const dup = !x.issue && m.existing?.has(x.name);
      const note = x.issue ? `<span class="fNote bad">${esc(x.issue)}</span>` : dup ? `<span class="fNote">Đã có trong kho: bản cũ sẽ được thay bằng tệp này</span>` : "";
      return `<li class="fRow${x.issue ? " bad" : ""}">${fmtTag(x.ext)}<span class="fName">${esc(x.name)}</span><span class="fSize">${fmtSize(x.size)}</span>
        <button type="button" class="fRm" data-addact="remove" data-msg="${i}" data-k="${k}" aria-label="Bỏ ${esc(x.name)}" title="Bỏ tệp này">✕</button>${note}</li>`;
    }).join("");
    const nBad = m.files.length - ok.length;
    const intro = `<p>Kiểm tra lại trước khi nạp: <b>${ok.length}</b> tệp hợp lệ${ok.length ? `, tổng ${fmtSize(total)}` : ""}${nBad ? `; ${nBad} tệp sẽ bị bỏ qua` : ""}.</p>`;
    const blocked = uploading ? `<p class="muted small">Đang nạp tài liệu khác, hãy chờ nạp xong rồi bấm nạp.</p>` : "";
    return wrap("st-estimate", "Thêm tài liệu", `${intro}<ul class="fList">${rows}</ul>${dropZone(i, false)}${blocked}
      <div class="row actRow"><button type="button" class="btnPrimary" data-addact="start" data-msg="${i}"${!ok.length || uploading ? " disabled" : ""}>Nạp ${ok.length} tài liệu</button>
      <button type="button" class="btnPlain" data-addact="cancel" data-msg="${i}">Huỷ</button></div>`);
  }

  const j = m.job || {}, names = addValid(m).map(x => x.name);
  const done = new Map((j.done || []).map(d => [d.fileName, d])), failed = new Map((j.failed || []).map(d => [d.fileName, d.error]));
  (j.rejected || []).forEach(r => failed.set(r.fileName, r.reason));
  const same = new Map((j.same || []).map(d => [d.fileName, d.existing]));
  const cur = j.current, now = j.serverNow || Date.now() / 1000;
  const skipped = (m.files || []).filter(x => x.issue), ok = addValid(m);
  const items = [
    { kind: "check", text: `Kiểm tra ${m.files.length} tệp trước khi nạp`, detail: "định dạng, dung lượng, trùng tên và trùng nội dung (SHA-256)" },
    ...skipped.map(x => ({ kind: "skip", text: `Bỏ qua ${x.name}`, detail: x.issue })),
    { kind: "upload", text: `Tải ${ok.length} tệp lên máy chủ`, detail: fmtSize(ok.reduce((s, x) => s + x.size, 0)) },
    ...(j.events || []),
  ];
  const finished = m.state === "done" || m.state === "error";

  const row = n => {
    const x = m.files.find(f => f.name === n), d = done.get(n);
    if (d) return `<li class="pRow ok"><span class="pIc pop">✓</span>${fmtTag(d.format || x?.ext)}<span class="fName">${esc(n)}</span>
      <span class="pMeta">${esc(doneMeta(d))}${d.replaced ? " · đã thay bản cũ" : ""}</span></li>`;
    if (same.has(n)) return `<li class="pRow wait"><span class="pIc">=</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span>
      <span class="pMeta">${same.get(n) === n ? "Đã có trong kho, nội dung không đổi: bỏ qua" : `Nội dung giống hệt “${esc(same.get(n))}” đã có trong kho: bỏ qua`}</span></li>`;
    if (failed.has(n)) return `<li class="pRow bad"><span class="pIc pop">✕</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span><span class="pMeta">${esc(failed.get(n))}</span></li>`;
    if (finished) return `<li class="pRow wait"><span class="pIc">✕</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span><span class="pMeta">Chưa nạp</span></li>`;
    if (m.state === "uploading") return `<li class="pRow wait"><span class="pIc">○</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span><span class="pMeta">Đang tải lên · ${fmtSize(x?.size || 0)}</span></li>`;
    if (cur && cur.fileName === n) return `<li class="pRow cur live"><span class="pIc">${orbSvg("miniDot")}</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span>
      <span class="pTime">${cur.startedAt ? fmtSecs(Math.max(0, now - cur.startedAt) * 1000) : ""}</span><span class="pMeta"><span class="tyTx">${esc(cur.stage || "Bắt đầu")}</span></span></li>`;
    return `<li class="pRow wait"><span class="pIc">○</span>${fmtTag(x?.ext)}<span class="fName">${esc(n)}</span><span class="pMeta">Chờ tới lượt</span></li>`;
  };
  const rows = names.map(row).join("");
  if (!finished) {
    const head = `Đang xử lý tài liệu · ${fmtSecs(j.startedAt ? (now - j.startedAt) * 1000 : 0)}`;
    const settled = names.filter(n => done.has(n) || failed.has(n) || same.has(n)).length;

    const running = cur && names.includes(cur.fileName) && !done.has(cur.fileName) && !failed.has(cur.fileName) && !same.has(cur.fileName);
    const part = running ? Math.min(0.92, (j.events || []).filter(e => e.file === cur.fileName).length / 13) : 0;
    const pctDone = names.length ? Math.round((settled + part) / names.length * 100) : 0;
    const label = m.state === "uploading" ? `Đang tải ${names.length} tệp lên` : `Đang nạp tài liệu ${Math.min(names.length, settled + 1)}/${names.length}`;
    return `<div class="msg bot">${procHtml(m, i, items, head, true)}
      <div class="botBody"><p class="status st-estimate">${label}</p>
      <div class="pBar${m.state === "uploading" ? " ind" : ""}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pctDone}"><span style="width:${pctDone}%"></span></div>
      <ul class="pList">${rows}</ul></div></div>`;
  }
  const nOk = done.size, total = names.length;
  const all = nOk === total && m.state === "done";
  const allSame = total > 0 && names.every(n => same.has(n));
  const label = allSame ? "Không có tài liệu mới" : nOk === 0 ? "Không thêm được tài liệu" : all ? `Đã thêm ${nOk} tài liệu` : `Đã thêm ${nOk}/${total} tài liệu`;
  const cls = allSame ? "st-outofscope" : nOk === 0 ? "st-refused" : all ? "st-verified" : "st-partial";
  const foot = m.state === "error" ? `<p class="chk-bad">${esc(j.error || "Lỗi khi nạp")}</p>`
    : nOk ? `<p>${j.storeCount ? `Kho hiện có <b>${j.storeCount}</b> tài liệu. ` : ""}Bạn có thể hỏi về tài liệu mới ngay bây giờ.</p>` : "";
  const ms = j.startedAt ? ((j.finishedAt || now) - j.startedAt) * 1000 : 0;
  const head = `Đã xử lý ${total} tài liệu trong ${fmtSecs(ms)}`;
  return `<div class="msg bot">${procHtml(m, i, items, head, false)}
    <div class="botBody"><p class="status ${cls}">${label}</p><ul class="pList">${rows}</ul>${foot}</div></div>`;
}

function procHtml(m, i, items, head, live) {
  const list = items.map(it => stepHtml(it)).join("");
  if (live) return `<div class="reasonWrap"><div class="reason live proc${m.liveShut ? " shut" : ""}" data-msg="${i}">
    <button type="button" class="rToggle" aria-expanded="${!m.liveShut}"><span class="rHead">${esc(head)}</span>${UPDOWN}</button>
    <ol class="rList">${list}</ol></div></div>`;
  return `<div class="reasonWrap"><details class="reason proc" data-msg="${i}"${m.reasonOpen ? " open" : ""}>
    <summary><span class="rHead">${esc(head)}</span><span class="rChev" aria-hidden="true"></span></summary>
    <ol class="rList">${list}</ol></details></div>`;
}
function addCommand(text) {
  messages.push({ role: "user", text }, { role: "bot", cmd: "add", state: "pick", files: [] });
  renderThread(true);
  $("fileInput").click();
}

function showHtml(m) {
  const status = `<p class="status ${m.state === "error" ? "st-conflict" : "st-verified"}">Tài liệu trong kho</p>`;
  if (m.state === "loading") return `<div class="msg bot"><div class="botBody">${status}<p class="typing">${orbSvg("thinkDot")}Đang lấy danh sách tài liệu trong kho</p></div></div>`;
  if (m.state === "error") return `<div class="msg bot"><div class="botBody">${status}<p class="chk-bad">${esc(m.error)}</p></div></div>`;
  if (!m.docs.length) return `<div class="msg bot"><div class="botBody">${status}<p>Kho chưa có tài liệu nào. Gõ <b>/addDocument</b> để thêm.</p></div></div>`;
  const pages = m.docs.reduce((s, d) => s + (d.nPages || 0), 0), chunks = m.docs.reduce((s, d) => s + (d.chunks || 0), 0);
  const items = m.docs.map(d => `<li><div class="docPick view">
      <span class="dName">${esc(d.fileName)}</span><span class="dFmt">${esc(FMT[d.sourceFormat] || d.sourceFormat)}</span>
      ${d.title ? `<span class="dTitle">${esc(d.title)}</span>` : ""}
      <span class="dMeta">${esc([DOC_TYPE[d.docType], docMeta(d)].filter(Boolean).join(" · "))}</span></div></li>`).join("");
  return `<div class="msg bot"><div class="botBody">${status}
    <p>Kho có <b>${m.docs.length}</b> tài liệu, tổng ${pages} trang và ${chunks} đoạn đã lập chỉ mục.</p>
    <ul class="docPicker">${items}</ul></div></div>`;
}

async function fetchDocs() {
  const r = await fetch("/api/documents");
  if (!r.ok) throw new Error(`Lỗi máy chủ (${r.status})`);
  return (await r.json()).documents.sort((a, b) => a.fileName.localeCompare(b.fileName, "vi"));
}
async function showCommand(text) {
  messages.push({ role: "user", text });
  const m = { role: "bot", cmd: "show", state: "loading", docs: [] };
  messages.push(m); renderThread(true);
  try {
    m.docs = await fetchDocs(); m.state = "list";
  } catch (e) { m.state = "error"; m.error = `Không lấy được danh sách tài liệu: ${e.message}`; }
  renderThread(true);
}
function fmtDate(s) {
  const d = new Date(s);
  return isNaN(d) ? "" : d.toLocaleString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
function docMeta(d) {
  return [d.nPages ? `${d.nPages} trang` : null, `${d.chunks} đoạn đã lập chỉ mục`, d.ingestedAt ? `nạp ${fmtDate(d.ingestedAt)}` : null].filter(Boolean).join(" · ");
}

function delRow(d, i, m, locked) {
  const on = m.sel.has(d.docId);
  return `<li data-name="${esc(d.fileName.toLowerCase())}"${m.q && !d.fileName.toLowerCase().includes(m.q) ? " hidden" : ""}>
    <button type="button" class="docPick sel" data-delact="toggle" data-msg="${i}" data-doc="${esc(d.docId)}" aria-pressed="${on}"${locked ? " disabled" : ""}>
    <span class="dChk" aria-hidden="true"></span><span class="dName">${esc(d.fileName)}</span>${fmtTag(d.sourceFormat)}
    <span class="dMeta">${esc([DOC_TYPE[d.docType], docMeta(d)].filter(Boolean).join(" · "))}</span></button></li>`;
}
function delResultRow(d, r) {
  if (r.error) return `<li class="pRow bad"><span class="pIc pop">✕</span>${fmtTag(d.sourceFormat)}<span class="fName">${esc(d.fileName)}</span><span class="pMeta">${esc(r.error)}</span></li>`;
  if (!r.result) return `<li class="pRow ${r.running ? "cur" : "wait"}"><span class="pIc">${r.running ? orbSvg("miniDot") : "○"}</span>${fmtTag(d.sourceFormat)}<span class="fName">${esc(d.fileName)}</span><span class="pMeta">${r.running ? "Đang xoá ở mọi nơi lưu" : "Chờ tới lượt"}</span></li>`;
  const x = r.result, sq = x.sqlite;
  const clean = !x.remaining.sqlite.documents && !x.remaining.sqlite.chunks && !x.remaining.qdrantPoints && !x.remaining.files;
  const parts = [`${sq.chunks} đoạn`, `${x.qdrantPoints} vector`, x.assetFiles ? `${x.assetFiles} ảnh` : null]
    .filter(Boolean).concat(["đã xoá ở mọi nơi lưu"]);
  return `<li class="pRow ${clean ? "ok" : "bad"}"><span class="pIc pop">${clean ? "✓" : "!"}</span>${fmtTag(d.sourceFormat)}<span class="fName">${esc(d.fileName)}</span>
    <span class="pMeta">${esc(parts.join(" · "))}${clean ? "" : " · vẫn còn dữ liệu sót lại, hãy thử xoá lại"}</span></li>`;
}

function purgeSteps(x) {
  const sq = x.sqlite, clean = !x.remaining.sqlite.documents && !x.remaining.sqlite.chunks && !x.remaining.qdrantPoints && !x.remaining.files;
  return [
    { kind: "save", text: "Xoá dữ liệu trong SQLite", detail: `${sq.elements} phần tử, ${sq.chunks} đoạn và thông tin tài liệu` },
    { kind: "index", text: "Xoá vector khỏi Qdrant", detail: `${x.qdrantPoints} điểm (ngữ nghĩa + từ khoá)` },
    x.assetFiles ? { kind: "pages", text: "Xoá ảnh trang và ảnh biểu đồ", detail: `${x.assetFiles} tệp` } : null,
    x.parsedJson ? { kind: "layout", text: "Xoá bản phân tích bố cục (JSON)" } : null,
    x.renderedPdf ? { kind: "pages", text: "Xoá bản PDF dựng từ DOCX" } : null,
    x.rawFile ? { kind: "format", text: "Xoá tệp gốc đã tải lên" } : null,
    x.cacheFiles ? { kind: "chart", text: "Xoá cache đọc biểu đồ và tóm tắt bảng", detail: `${x.cacheFiles} tệp` } : null,
    x.traceFiles ? { kind: "wait", text: "Xoá nhật ký các câu hỏi đã dùng tài liệu", detail: `${x.traceFiles} trace` } : null,
    clean ? { kind: "done", text: "Kiểm tra lại từng nơi lưu", detail: "không còn dữ liệu nào của tài liệu này" }
      : { kind: "fail", text: "Kiểm tra lại từng nơi lưu", detail: "vẫn còn dữ liệu sót lại, hãy thử xoá lại" },
  ].filter(Boolean);
}
function deleteHtml(m, i) {
  const wrap = (cls, label, body) => `<div class="msg bot"><div class="botBody"><p class="status ${cls}">${label}</p>${body}</div></div>`;
  if (m.state === "loading") return wrap("st-estimate", "Xoá tài liệu", `<p class="typing">${orbSvg("thinkDot")}Đang lấy danh sách tài liệu trong kho</p>`);
  const picked = m.docs.filter(d => m.sel.has(d.docId));
  if (m.state === "deleting") {
    const n = picked.length, settled = picked.filter(d => m.res[d.docId] && !m.res[d.docId].running).length;
    const pctDone = n ? Math.round(settled / n * 100) : 0;
    return `<div class="msg bot">${procHtml(m, i, m.events, `Đang xoá tài liệu · ${fmtSecs(Date.now() - m.t0)}`, true)}
      <div class="botBody"><p class="status st-conflict">Đang xoá tài liệu ${Math.min(n, settled + 1)}/${n}</p>
      <div class="pBar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pctDone}"><span style="width:${pctDone}%"></span></div>
      <ul class="pList">${picked.map(d => delResultRow(d, m.res[d.docId] || {})).join("")}</ul></div></div>`;
  }
  if (m.state === "done") {
    const rows = picked.map(d => delResultRow(d, m.res[d.docId] || {})).join("");
    const nOk = picked.filter(d => m.res[d.docId]?.result).length, all = nOk === picked.length;
    const label = !nOk ? "Không xoá được" : all ? `Đã xoá ${nOk} tài liệu` : `Đã xoá ${nOk}/${picked.length} tài liệu`;
    return `<div class="msg bot">${procHtml(m, i, m.events, `Đã xoá ${picked.length} tài liệu trong ${fmtSecs(m.ms)}`, false)}
      <div class="botBody"><p class="status ${!nOk ? "st-refused" : all ? "st-verified" : "st-partial"}">${label}</p><ul class="pList">${rows}</ul>
      <p>${nOk ? `Kho còn <b>${m.docs.length - nOk}</b> tài liệu. ` : ""}Các câu trả lời cũ trích những tài liệu này sẽ không mở được trang gốc nữa.</p></div></div>`;
  }
  if (!m.docs.length) return wrap("st-estimate", "Xoá tài liệu", `<p>Kho chưa có tài liệu nào.</p>`);
  const locked = m.state === "confirm";
  const err = m.state === "error" ? `<p class="chk-bad">${esc(m.error)}</p>` : "";
  const filter = m.docs.length > 5 ? `<label class="docFilter"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.6"/><path d="M10.4 10.4l3.8 3.8"/></svg>
    <input type="search" data-delfilter="${i}" placeholder="Lọc theo tên tệp" value="${esc(m.q || "")}" aria-label="Lọc tài liệu theo tên"${locked ? " disabled" : ""}></label>` : "";
  const shown = m.docs.filter(d => !m.q || d.fileName.toLowerCase().includes(m.q)).length;
  const intro = `<p>Chọn một hoặc nhiều tài liệu cần xoá. Kho có <b>${m.docs.length}</b> tài liệu<span class="delCount">${m.q ? `, đang hiện ${shown}` : ""}</span>.</p>`;
  const list = `<ul class="docPicker">${m.docs.map(d => delRow(d, i, m, locked)).join("")}</ul><p class="muted small noMatch"${shown ? " hidden" : ""}>Không có tài liệu nào khớp.</p>`;
  const chunks = picked.reduce((s, d) => s + (d.chunks || 0), 0);
  const names = picked.map(d => `<b>${esc(d.fileName)}</b>`).join(", ");
  const bar = !picked.length ? "" : m.state === "confirm"
    ? `<div class="selBar danger" role="alertdialog" aria-label="Xác nhận xoá">
        <p>Xoá vĩnh viễn ${picked.length > 1 ? `${picked.length} tài liệu: ` : ""}${names}? Toàn bộ dữ liệu (SQLite, chỉ mục vector Qdrant, ảnh trang, bản phân tích, tệp gốc đã tải lên) sẽ bị xoá và <b>không thể hoàn tác</b>.</p>
        <div class="row"><button type="button" class="btnDanger" data-delact="confirm" data-msg="${i}">Xoá vĩnh viễn</button><button type="button" class="btnPlain" data-delact="back" data-msg="${i}">Huỷ</button></div></div>`
    : `<div class="selBar"><p>Đã chọn <b>${picked.length}</b> tài liệu · ${chunks} đoạn đã lập chỉ mục</p>
        <div class="row"><button type="button" class="btnDanger" data-delact="ask" data-msg="${i}">Xoá ${picked.length} tài liệu</button><button type="button" class="btnPlain" data-delact="clear" data-msg="${i}">Bỏ chọn</button></div></div>`;
  return wrap("st-estimate", "Xoá tài liệu", `${err}${intro}${filter}${list}${bar}`);
}
async function deleteCommand(text) {
  messages.push({ role: "user", text });
  const m = { role: "bot", cmd: "delete", state: "loading", docs: [], sel: new Set(), res: {}, q: "" };
  messages.push(m); renderThread(true);
  try {
    m.docs = await fetchDocs(); m.state = "list";
  } catch (e) { m.state = "error"; m.error = `Không lấy được danh sách tài liệu: ${e.message}`; }
  renderThread(true);
}

function redrawMsg(i, keepFocus) {
  const node = msgNode(i);
  if (!node) return renderThread(false);
  const t = $("thread"), top = t.scrollTop, stick = t.scrollHeight - t.scrollTop - t.clientHeight < 80;
  const ol = node.querySelector(".reason.live .rList");
  const atEnd = !ol || ol.scrollHeight - ol.scrollTop - ol.clientHeight < 40;
  morphMsg(i);
  const nl = node.querySelector(".reason.live .rList");
  if (nl && atEnd) nl.scrollTo({ top: nl.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  const st = messages[i].state;
  if (stick && st !== "review" && st !== "list" && st !== "confirm") t.scrollTo({ top: t.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  else t.scrollTop = top;
  const f = keepFocus && $("thread").querySelector(keepFocus);
  if (f) { f.focus({ preventScroll: true }); if (f.closest(".docPicker")) f.closest("li").scrollIntoView({ block: "nearest" }); }
}
async function deleteAction(i, act, docId) {
  const m = messages[i];
  if (m.state === "deleting" || m.state === "done") return;
  if (act === "toggle") {
    if (m.sel.has(docId)) m.sel.delete(docId); else m.sel.add(docId);
    if (m.state === "error") m.state = "list";
    return redrawMsg(i, `.docPick[data-doc="${CSS.escape(docId)}"]`);
  }
  if (act === "clear") { m.sel.clear(); return redrawMsg(i); }
  if (act === "back") { m.state = "list"; return redrawMsg(i, ".selBar .btnDanger"); }
  if (act === "ask") {
    if (busy || uploading) { m.state = "error"; m.error = uploading ? "Đang nạp tài liệu, hãy xoá sau khi nạp xong." : "Đang trả lời một câu hỏi, hãy xoá sau khi trả lời xong."; return redrawMsg(i); }
    m.state = "confirm"; redrawMsg(i, ".selBar .btnPlain");
    $("thread").querySelector(".selBar.danger")?.scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
    return;
  }
  if (act !== "confirm" || busy || uploading) return;
  m.state = "deleting"; setBusy(true); m.t0 = Date.now();
  const picked = m.docs.filter(d => m.sel.has(d.docId));
  m.events = [{ kind: "check", text: `Xoá ${picked.length} tài liệu đã chọn`, detail: "lần lượt từng tài liệu, ở mọi nơi lưu" }];
  let k = 0;
  for (const d of picked) {
    k++;
    m.events.push({ kind: "file", text: `Tài liệu ${k}/${picked.length}: ${d.fileName}` });
    m.res[d.docId] = { running: true }; redrawMsg(i);
    try {
      const r = await fetch(`/api/documents/${encodeURIComponent(d.docId)}`, { method: "DELETE" });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || `Lỗi máy chủ (${r.status})`);
      m.res[d.docId] = { result: body };
      m.events.push(...purgeSteps(body));

      messages.forEach(x => { if (x.cmd === "delete" && x !== m && x.docs) { x.docs = x.docs.filter(y => y.docId !== d.docId); x.sel?.delete(d.docId); } });
    } catch (e) { m.res[d.docId] = { error: e.message }; m.events.push({ kind: "fail", text: "Không xoá được", detail: e.message }); }
    redrawMsg(i);
  }
  m.ms = Date.now() - m.t0;
  m.state = "done"; setBusy(false);
  redrawMsg(i);
}
function filterDocs(input) {
  const i = +input.dataset.delfilter, m = messages[i], q = input.value.trim().toLowerCase();
  m.q = q;
  const node = input.closest(".msg");
  let shown = 0;
  node.querySelectorAll(".docPicker > li").forEach(li => { const hit = !q || li.dataset.name.includes(q); li.hidden = !hit; shown += hit; });
  node.querySelector(".delCount").textContent = q ? `, đang hiện ${shown}` : "";
  node.querySelector(".noMatch").hidden = !!shown;

  const vis = [...node.querySelectorAll(".docPicker > li:not([hidden])")].pop();
  vis?.scrollIntoView({ block: "nearest", behavior: "auto" });
}
function runCommand(text) {
  const name = text.split(/\s+/)[0].toLowerCase();
  if (name === "/adddocument") return addCommand(text);
  if (name === "/showdocument") return showCommand(text);
  if (name === "/deletedocument") return deleteCommand(text);
  messages.push({ role: "user", text }, { role: "bot", cmd: "unknown", text: text.split(/\s+/)[0] });
  renderThread(true);
}

const cIn = () => $("composerInput");
const URL_RE = /\b(?:https?:\/\/|www\.)[^\s<>"'`]+[^\s<>"'`.,;:!?)\]}]/gi;
const LIST_RE = /^(\s*)(?:[-*+•]|\d{1,3}[.)])\s+/;
const hrefOf = u => /^www\./i.test(u) ? `https://${u}` : u;
const safeHref = u => /^https?:\/\//i.test(u) ? u : null;
function isBoldEl(el) {
  const w = el.style?.fontWeight;
  if (w) return w === "bold" || w === "bolder" || +w >= 600;
  return el.tagName === "B" || el.tagName === "STRONG";
}
function serialize(root, md) {
  let out = "";
  const nl = () => { if (out && !out.endsWith("\n")) out += "\n"; };
  const walk = (n, bold) => {
    if (n.nodeType === 3) { out += n.nodeValue.replace(/ /g, " ").replace(/​/g, ""); return; }
    if (n.nodeType !== 1 && n.nodeType !== 11) return;
    const tag = n.tagName || "";
    if (tag === "BR") { out += "\n"; return; }
    const block = /^(DIV|P|LI|H[1-6]|TR|UL|OL|BLOCKQUOTE)$/.test(tag);
    if (block) nl();
    if (tag === "A" && safeHref(n.getAttribute("href") || "")) {
      const href = n.getAttribute("href"), t = n.textContent.replace(/ /g, " ");
      out += md ? (t.trim() && t !== href ? `[${t}](${href})` : href) : (t.trim() && t !== href ? `${t} (${href})` : href);
      return;
    }
    const b = md && n.nodeType === 1 && !bold && isBoldEl(n);
    const mark = out.length;
    n.childNodes.forEach(c => walk(c, bold || b));
    if (b) {
      const inner = out.slice(mark), lead = inner.match(/^\s*/)[0], trail = inner.match(/\s*$/)[0], core = inner.trim();
      if (core) out = out.slice(0, mark) + lead + core.split("\n").map(x => x.trim() ? `**${x.trim()}**` : x).join("\n") + trail;
    }
    if (block) nl();
  };
  walk(root, false);
  return out.replace(/\n+$/, "");
}
const composerText = () => serialize(cIn(), false);
const composerMd = () => serialize(cIn(), true);
function textBeforeCaret() {
  const sel = getSelection();
  if (!sel.rangeCount || !cIn().contains(sel.anchorNode)) return null;
  const r = document.createRange();
  r.selectNodeContents(cIn()); r.setEnd(sel.anchorNode, sel.anchorOffset);
  const frag = r.cloneContents();
  return serialize(frag, false).replace(/^[\s\S]*\n/, "");
}
function caretToEnd() {
  const r = document.createRange(), sel = getSelection();
  r.selectNodeContents(cIn()); r.collapse(false);
  sel.removeAllRanges(); sel.addRange(r);
}
function setComposer(text) { cIn().textContent = text; syncComposerShape(); }
function syncComposerShape() {
  const el = cIn();
  if (!el.textContent.replace(/​/g, "").trim() && !el.querySelector("a")) {
    if (el.innerHTML && !/\n/.test(serialize(el, false))) el.innerHTML = "";
  }
  $("composer").classList.toggle("multi", el.offsetHeight > 48);
}
function inlineHtml(t) {
  const keep = [];
  const stash = h => `\u0000${keep.push(h) - 1}\u0000`;
  let h = esc(t).replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (m, label, url) => stash(`<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`));
  h = h.replace(URL_RE, u => stash(`<a href="${hrefOf(u)}" target="_blank" rel="noopener noreferrer">${u}</a>`));
  h = h.replace(/\*\*(?=\S)([^*\n]*?\S)\*\*/g, "<b>$1</b>");
  return h.replace(/\u0000(\d+)\u0000/g, (m, k) => keep[+k]);
}
function userHtml(md) {
  let html = "", inList = false, first = true;
  for (const raw of md.split("\n")) {
    const li = raw.match(LIST_RE);
    if (li) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inlineHtml(raw.slice(li[0].length))}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; first = true; }
      html += (first ? "" : "\n") + inlineHtml(raw);
      first = false;
    }
  }
  if (inList) html += "</ul>";
  return html;
}
function pastedTextHtml(text) {
  return text.replace(/\r\n?/g, "\n").split("\n").map(line => {
    const li = line.match(LIST_RE);
    const body = li ? "• " + line.slice(li[0].length) : line;
    const keep = [];
    const h = esc(body).replace(URL_RE, u => `\u0000${keep.push(`<a href="${hrefOf(u)}">${u}</a>`) - 1}\u0000`);
    return h.replace(/\u0000(\d+)\u0000/g, (m, k) => keep[+k]);
  }).join("<br>");
}
function pastedRichHtml(htmlData) {
  const doc = new DOMParser().parseFromString(htmlData, "text/html");
  let out = "";
  const nl = () => { if (out && !out.endsWith("<br>")) out += "<br>"; };
  const walk = (n, bold) => {
    if (n.nodeType === 3) {
      const t = n.nodeValue.replace(/\s+/g, " ");
      if (!t.trim() && (!out || out.endsWith("<br>"))) return;
      const keep = [];
      out += esc(t).replace(URL_RE, u => `\u0000${keep.push(`<a href="${hrefOf(u)}">${u}</a>`) - 1}\u0000`).replace(/\u0000(\d+)\u0000/g, (m, k) => keep[+k]);
      return;
    }
    if (n.nodeType !== 1) return;
    const tag = n.tagName;
    if (/^(SCRIPT|STYLE|META|LINK|TITLE|HEAD|svg|IMG)$/i.test(tag)) return;
    if (tag === "BR") { out += "<br>"; return; }
    const block = /^(DIV|P|LI|H[1-6]|TR|UL|OL|BLOCKQUOTE|PRE|SECTION|ARTICLE|TABLE)$/.test(tag);
    if (block) nl();
    if (tag === "LI") out += "• ";
    const href = tag === "A" ? safeHref(n.getAttribute("href") || "") : null;
    if (href) { out += `<a href="${esc(href)}">${esc(n.textContent.replace(/\s+/g, " ").trim() || href)}</a>`; return; }
    const b = !bold && isBoldEl(n);
    if (b) out += "<b>";
    n.childNodes.forEach(c => walk(c, bold || b));
    if (b) out += "</b>";
    if (block) nl();
  };
  walk(doc.body, false);
  return out.replace(/(<br>)+$/, "").replace(/<b>(\s*)<\/b>/g, "$1");
}
function convertListMarker() {
  const before = textBeforeCaret();
  if (before === null) return;
  const m = before.match(/^(\s*)([-*+]|\d{1,3}[.)])\s$/);
  if (!m) return;
  const sel = getSelection();
  for (let k = 0; k < m[2].length + 1; k++) sel.modify("extend", "backward", "character");
  document.execCommand("insertText", false, "• ");
}
function lineBreak() {
  const before = textBeforeCaret() || "";
  if (/^\s*•\s*$/.test(before)) {
    const sel = getSelection();
    for (let k = 0; k < before.length; k++) sel.modify("extend", "backward", "character");
    document.execCommand("delete");
    return;
  }
  document.execCommand("insertLineBreak");
  const li = before.match(/^(\s*)•\s/);
  if (li) document.execCommand("insertText", false, `${li[1]}• `);
}

let cmdSel = 0;
function cmdMatches() {
  const v = composerText();
  if (!v.startsWith("/") || /\s/.test(v)) return [];
  return COMMANDS.filter(c => c.name.toLowerCase().startsWith(v.toLowerCase()));
}
function renderCmdMenu() {
  const list = cmdMatches(), menu = $("cmdMenu");
  menu.hidden = !list.length;
  if (!list.length) return;
  cmdSel = Math.min(cmdSel, list.length - 1);
  menu.innerHTML = list.map((c, k) => `<li role="option" data-cmd="${esc(c.name)}" aria-selected="${k === cmdSel}"><b>${esc(c.name)}</b><span>${esc(c.desc)}</span></li>`).join("");
  menu.querySelectorAll("li").forEach(li => li.addEventListener("mousedown", e => { e.preventDefault(); pickCmd(li.dataset.cmd); }));
}
function pickCmd(name) { setComposer(name); $("cmdMenu").hidden = true; cIn().focus(); caretToEnd(); }
try { document.execCommand("styleWithCSS", false, false); } catch (e) {  }
cIn().addEventListener("input", e => {
  if (e.inputType === "insertText" && e.data === " ") convertListMarker();
  syncComposerShape(); cmdSel = 0; renderCmdMenu();
});
cIn().addEventListener("blur", () => { $("cmdMenu").hidden = true; });
cIn().addEventListener("keydown", e => {
  if (e.isComposing || e.keyCode === 229) return;
  const list = $("cmdMenu").hidden ? [] : cmdMatches();
  if (list.length) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); cmdSel = (cmdSel + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length; renderCmdMenu(); return; }
    if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey && composerText() !== list[cmdSel].name)) { e.preventDefault(); pickCmd(list[cmdSel].name); return; }
    if (e.key === "Escape") { $("cmdMenu").hidden = true; return; }
  }
  if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && (e.code === "KeyB" || e.key.toLowerCase() === "b")) { e.preventDefault(); document.execCommand("bold"); return; }
  if ((e.metaKey || e.ctrlKey) && (e.code === "KeyI" || e.code === "KeyU")) { e.preventDefault(); return; }
  if (e.key !== "Enter") return;
  e.preventDefault();
  if (e.shiftKey) { lineBreak(); syncComposerShape(); return; }
  $("composer").requestSubmit();
});
cIn().addEventListener("paste", e => {
  e.preventDefault();
  const dt = e.clipboardData, text = dt.getData("text/plain") || "", htmlData = dt.getData("text/html");
  const one = text.trim(), sel = getSelection();
  const single = !/\s/.test(one) && one.match(URL_RE)?.[0] === one;
  if (single && sel.rangeCount && !sel.isCollapsed && cIn().contains(sel.anchorNode)) {
    document.execCommand("createLink", false, hrefOf(one));
  } else if (single) {
    document.execCommand("insertHTML", false, `<a href="${esc(hrefOf(one))}">${esc(one)}</a> `);
  } else {
    const html = htmlData ? pastedRichHtml(htmlData) : pastedTextHtml(text);
    if (html) document.execCommand("insertHTML", false, html);
  }
  syncComposerShape(); cmdSel = 0; renderCmdMenu();
});
cIn().addEventListener("drop", e => { if (!e.dataTransfer?.files?.length) e.preventDefault(); });
cIn().addEventListener("click", e => { if (e.target.closest("a")) e.preventDefault(); });
$("composer").addEventListener("mousedown", e => {
  if ((e.target === $("composer") || e.target.matches(".cTools, .cGap")) && cIn().isContentEditable) { e.preventDefault(); cIn().focus(); caretToEnd(); }
});

$("composer").addEventListener("submit", e => {
  e.preventDefault();
  const v = composerText().trim(), md = composerMd().trim();
  if (!v || busy) return;
  setComposer(""); $("cmdMenu").hidden = true;
  if (v.startsWith("/")) runCommand(v); else send(v, md);
});

async function stageFiles(files) {
  files = [...files].filter(f => f && f.name);
  if (!files.length) return;
  let i = messages.length - 1, m = messages[i];
  if (!(m && m.cmd === "add" && (m.state === "pick" || m.state === "review"))) {
    m = { role: "bot", cmd: "add", state: "review", files: [] };
    messages.push(m); i = messages.length - 1;
  }
  for (const f of files) {
    m.files = m.files.filter(x => x.name !== f.name);
    m.files.push(fileEntry(f));
  }
  m.state = "review";
  renderThread(true);
  if (!m.store) {
    try { m.store = await fetchDocs(); } catch (e) { m.store = []; }
    m.existing = new Set(m.store.map(d => d.fileName));
  }

  for (const x of m.files) {
    if (x.issue || x.hash !== undefined || !x.file) continue;
    try { x.hash = await sha256Hex(x.file); } catch (e) { x.hash = null; }
    const same = x.hash && m.store.find(d => d.fileHash === x.hash);
    if (same) x.issue = same.fileName === x.name ? "Tệp này đã có trong kho, nội dung không đổi"
      : `Nội dung giống hệt “${same.fileName}” đã có trong kho`;
  }
  if (m.state === "review") redrawMsg(i);
}
async function sha256Hex(file) {
  const h = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, "0")).join("");
}
async function addAction(i, act, k) {
  const m = messages[i];
  if (act === "choose") { if (m.state === "pick" || m.state === "review") $("fileInput").click(); return; }
  if (act === "remove") { m.files.splice(+k, 1); if (!m.files.length) m.state = "pick"; return redrawMsg(i); }
  if (act === "cancel") { m.state = "cancelled"; return redrawMsg(i); }
  if (act !== "start" || uploading || !addValid(m).length) return;
  uploading = true; syncComposer();
  m.state = "uploading"; m.job = {}; redrawMsg(i);
  try {
    const fd = new FormData();
    addValid(m).forEach(x => fd.append("files", x.file));
    const r = await fetch("/api/documents", { method: "POST", body: fd });
    if (!r.ok) throw new Error(`Lỗi máy chủ (${r.status})`);
    m.job = await r.json(); m.state = "running"; redrawMsg(i);
    while (m.job.status === "queued" || m.job.status === "running") {
      await new Promise(res => setTimeout(res, 600));
      const jr = await fetch(`/api/jobs/${m.job.id}`);
      if (jr.ok) { m.job = await jr.json(); redrawMsg(i); }
    }
    m.state = m.job.status === "error" ? "error" : "done";
  } catch (e) {
    m.job = { ...m.job, status: "error", error: `Không nạp được: ${e.message}` }; m.state = "error";
  }
  uploading = false; syncComposer();
  m.files.forEach(x => { x.file = null; });
  redrawMsg(i);
}
$("thread").addEventListener("click", e => {
  const a = e.target.closest("[data-addact]");
  if (a) return addAction(+a.dataset.msg, a.dataset.addact, a.dataset.k);
  const d = e.target.closest("[data-delact]");
  if (d && !d.disabled) return deleteAction(+d.dataset.msg, d.dataset.delact, d.dataset.doc);
});
$("thread").addEventListener("input", e => { if (e.target.matches("[data-delfilter]")) filterDocs(e.target); });
$("fileInput").addEventListener("change", e => { stageFiles(e.target.files); e.target.value = ""; });
let dragDepth = 0;
window.addEventListener("dragenter", e => { if (e.dataTransfer?.types?.includes("Files")) { dragDepth++; document.body.classList.add("dragging"); } });
window.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) document.body.classList.remove("dragging"); });
window.addEventListener("dragover", e => e.preventDefault());
window.addEventListener("drop", e => { e.preventDefault(); dragDepth = 0; document.body.classList.remove("dragging"); stageFiles(e.dataTransfer.files); });

syncComposer(); renderThread(false);
fetch("/api/config").then(r => r.json()).then(c => { config = { ...config, ...c }; if (config.ingesting) { syncThink(); watchIngest(); } }).catch(() => {}).finally(ensureWarm);
