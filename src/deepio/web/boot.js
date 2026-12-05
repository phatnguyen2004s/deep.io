(() => {
  const boot = document.getElementById("boot");
  const body = document.body;
  if (!boot) { body.classList.remove("booting"); return; }
  const app = document.querySelector(".app");
  app?.setAttribute("inert", "");
  const canvas = boot.querySelector(".bootSky");
  const status = boot.querySelector(".bootStatus");
  const stageEl = document.getElementById("bootStage");
  const pctEl = document.getElementById("bootPct");
  const llmEl = document.getElementById("bootLlm");
  const hostEl = document.getElementById("bootHost");
  const partEls = Object.fromEntries([...boot.querySelectorAll("[data-part]")].map(e => [e.dataset.part, e]));
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const MIN_SHOW = still ? 600 : 3600;
  const EXIT_MS = still ? 450 : 1700;
  const INTRO_MS = 1900;
  const CAM = 2.8;
  const WEIGHTS = { store: 0.2, search: 0.35, llm: 0.45 };
  const TAU = { store: 2500, search: 6000, llm: 9000 };

  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const smooth = v => { v = clamp(v); return v * v * (3 - 2 * v); };
  const easeOut = v => 1 - Math.pow(1 - clamp(v), 4);

  let st = null, fails = 0, errorAt = null;
  let t0 = null, lastNow = null, prog = 0, exitAt = null, done = false;
  const seen = {};
  let stageText = "", stageAt = 0;

  async function poll() {
    if (done || exitAt !== null) return;
    try {
      const r = await fetch("/api/warmup", { cache: "no-store" });
      if (r.status === 404) st = { status: "ready", parts: {} };
      else if (!r.ok) throw new Error(String(r.status));
      else { st = await r.json(); fails = 0; }
    } catch (e) {
      fails++;
    }
    setTimeout(poll, 300);
  }

  function isReady() {
    return !!st && st.status === "ready";
  }

  function target(now) {
    if (!st) return 0;
    if (st.status === "ready") return 1;
    if (!st.parts) return clamp(((st.step || 1) - 1) / (st.steps || 3));
    let p = 0;
    for (const [k, w] of Object.entries(WEIGHTS)) {
      const s = st.parts[k];
      if (s === "ready") p += w;
      else if (s === "loading" || s === "starting") {
        seen[k] ??= now;
        p += w * 0.9 * (1 - Math.exp(-(now - seen[k]) / TAU[k]));
      }
    }
    return p;
  }

  function currentStage() {
    if (fails > 2 && !st) return "Đang chờ máy chủ deep.io";
    if (!st) return "Đang khởi động deep.io";
    if (st.status === "error") return "Chưa nạp sẵn được mô hình, deep.io sẽ thử lại khi bạn hỏi";
    if (st.status === "ready") return "Sẵn sàng";
    return st.stage || "Đang khởi động deep.io";
  }

  function paintStatus(T, now) {
    const text = currentStage();
    if (text !== stageText) { stageText = text; stageAt = T; stageEl.textContent = text.endsWith("Sẵn sàng") || st?.status === "error" ? text : `${text}…`; }
    stageEl.style.opacity = String(0.35 + 0.65 * smooth((T - stageAt) / 320));
    pctEl.textContent = `${Math.round(prog * 100)}%`;
    if (st?.label) llmEl.textContent = st.label;
    if (st?.host && hostEl) hostEl.textContent = `(${st.host})`;
    const parts = st?.parts || {};
    for (const [k, el] of Object.entries(partEls)) {
      const s = st?.status === "ready" ? "ready" : (parts[k] || "idle");
      if (el.dataset.state !== s) el.dataset.state = s;
      const dot = el.firstElementChild;
      const pulse = s === "loading" || s === "starting" ? 0.4 + 0.6 * (0.5 + 0.5 * Math.sin(T / 230)) : 1;
      dot.style.opacity = String(pulse);
    }
  }

  function rng(seed) {
    return () => {
      seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  const VS = `
attribute vec4 aA;
attribute vec4 aB;
attribute vec4 aC;
attribute vec4 aD;
uniform float uT, uBurst, uRingPx, uDpr, uCam, uGain;
uniform vec2 uRes, uTilt, uCenter;
varying vec4 vCol;
varying float vKind;
vec3 tilt(vec3 p, vec2 t) {
  float cx = cos(t.x), sx = sin(t.x);
  p = vec3(p.x, p.y * cx - p.z * sx, p.y * sx + p.z * cx);
  float cy = cos(t.y), sy = sin(t.y);
  return vec3(p.x * cy + p.z * sy, p.y, -p.x * sy + p.z * cy);
}
void main() {
  float kind = aB.w;
  float t = uT * 0.001;
  bool ring = kind < 0.5 || kind > 2.5;
  bool star = kind > 0.5 && kind < 1.5;
  bool haze = kind > 1.5 && kind < 2.5;
  float c = clamp((uT - aC.w) / 1800.0, 0.0, 1.0);
  float ce = 1.0 - pow(1.0 - c, 4.0);
  vec3 p;
  if (star) {
    p = tilt(aA.xyz, uTilt * 0.35);
  } else {
    float spin = haze ? 0.02 : 0.055 / pow(max(aA.x, 0.4), 1.5);
    float th = aA.y + t * spin;
    float rr = aA.x * (1.0 + 0.018 * sin(t * 0.9 + aA.y * 3.0));
    float thc = mix(th + aC.y, th, ce);
    float rc = mix(rr * aC.x, rr, ce);
    float zc = mix(aC.z, aA.z, ce);
    p = tilt(vec3(cos(thc) * rc, sin(thc) * rc, zc), uTilt);
  }
  float b = uBurst * uBurst;
  p.xy *= 1.0 + b * (star ? 1.5 : 5.0);
  p.z += b * (star ? 1.9 : 2.2);
  float depth = max(uCam - p.z, 0.06);
  float persp = uCam / depth;
  vec2 px = p.xy * persp * uRingPx + uCenter;
  gl_Position = vec4(px / (uRes * 0.5), 0.0, 1.0);
  float tw = 0.5 + 0.5 * sin(t * aB.z + aB.y);
  float alpha = aD.a * (star ? mix(0.25, 1.0, tw * tw) : mix(0.55, 1.0, tw));
  vec3 col = aD.rgb;
  float intro = star ? smoothstep(0.0, 1.0, c) : smoothstep(0.0, 0.35, c);
  alpha *= intro * uGain;
  alpha *= 1.0 - smoothstep(0.62, 1.0, uBurst);
  float size = aB.x * persp * uDpr * (ring ? 1.0 + (1.0 - ce) * 1.6 : 1.0);
  alpha *= clamp(size / 1.6, 0.25, 1.0);
  gl_PointSize = clamp(size, 1.6, 420.0);
  vCol = vec4(col, alpha);
  vKind = kind;
}`;

  const FS = `
precision mediump float;
varying vec4 vCol;
varying float vKind;
void main() {
  vec2 d = gl_PointCoord * 2.0 - 1.0;
  float r2 = dot(d, d);
  if (r2 > 1.0) discard;
  float a;
  if (vKind > 1.5 && vKind < 2.5) {
    a = exp(-r2 * 3.2) * (1.0 - r2);
  } else if (vKind > 2.5) {
    float core = exp(-r2 * 16.0);
    float spikes = exp(-abs(d.x) * 26.0) * exp(-abs(d.y) * 2.6) + exp(-abs(d.y) * 26.0) * exp(-abs(d.x) * 2.6);
    a = (core + spikes * 0.75) * (1.0 - r2);
  } else {
    a = exp(-r2 * 4.2);
  }
  float A = clamp(vCol.a * a, 0.0, 1.0);
  gl_FragColor = vec4(vCol.rgb * A, A);
}`;

  function buildParticles(small) {
    const rand = rng(20261126);
    const gauss = () => {
      let u = 0, v = 0;
      while (u === 0) u = rand();
      while (v === 0) v = rand();
      return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
    };
    const out = [];
    const push = (a, b, c, d) => out.push(...a, ...b, ...c, ...d);
    const nRing = small ? 9000 : 24000, nSpark = small ? 16 : 36, nStar = small ? 500 : 900, nHaze = small ? 70 : 130;
    const palette = [[0.12, 0.11, 0.11], [0.12, 0.11, 0.11], [0.12, 0.11, 0.11], [0.2, 0.22, 0.3], [0.36, 0.36, 0.38], [0.78, 0.21, 0.22]];
    for (let i = 0; i < nRing; i++) {
      const wide = rand() < 0.26;
      const r = Math.max(0.42, 1 + gauss() * 0.075 + (wide ? gauss() * 0.22 : 0));
      const th = rand() * Math.PI * 2;
      const z = gauss() * (0.05 + Math.abs(r - 1) * 0.25);
      const size = 1.0 + Math.pow(rand(), 4) * 3.2;
      const near = Math.exp(-Math.pow((r - 1) / 0.16, 2));
      const alpha = (0.35 + rand() * 0.65) * (0.35 + 0.65 * near) * 0.8;
      const col = palette[Math.floor(rand() * palette.length)];
      push([r, th, z, rand()], [size, rand() * 6.283, 0.8 + rand() * 2.6, 0],
        [2.6 + rand() * 3.4, -2.2 - rand() * 1.8, -5 + rand() * 4, rand() * 650 + Math.abs(r - 1) * 600], [...col, alpha]);
    }
    for (let i = 0; i < nSpark; i++) {
      const r = 1 + gauss() * 0.11;
      push([r, rand() * Math.PI * 2, gauss() * 0.05, rand()], [9 + rand() * 13, rand() * 6.283, 0.5 + rand() * 1.4, 3],
        [3 + rand() * 3, -2.6 - rand() * 1.5, -5 + rand() * 4, 500 + rand() * 900], [0.78, 0.21, 0.22, 0.35 + rand() * 0.35]);
    }
    for (let i = 0; i < nStar; i++) {
      push([(rand() * 2 - 1) * 5.5, (rand() * 2 - 1) * 4, -3.2 + rand() * 2.6, rand()], [0.7 + Math.pow(rand(), 2) * 2.2, rand() * 6.283, 0.5 + rand() * 2.2, 1],
        [0, 0, 0, rand() * 1400], [0.45, 0.45, 0.48, 0.12 + rand() * 0.3]);
    }
    const hazeCols = [[0.2, 0.22, 0.3], [0.36, 0.36, 0.38]];
    for (let i = 0; i < nHaze; i++) {
      const r = Math.max(0.3, 1 + gauss() * 0.2);
      push([r, rand() * Math.PI * 2, gauss() * 0.1, rand()], [150 + rand() * 190, rand() * 6.283, 0.2 + rand() * 0.4, 2],
        [1.6 + rand(), -1.2 - rand(), -2 + rand(), 500 + rand() * 900], [...hazeCols[Math.floor(rand() * hazeCols.length)], 0.004 + rand() * 0.005]);
    }
    return { data: new Float32Array(out), count: nRing + nSpark + nStar + nHaze };
  }

  function initGl() {
    if (!canvas) return null;
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false, depth: false, stencil: false,
      premultipliedAlpha: false, preserveDrawingBuffer: false, powerPreference: "high-performance" });
    if (!gl) return null;
    const shader = (type, src) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VS));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    const small = Math.min(innerWidth, innerHeight) < 600;
    const { data, count } = buildParticles(small);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    ["aA", "aB", "aC", "aD"].forEach((name, i) => {
      const loc = gl.getAttribLocation(prog, name);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 4, gl.FLOAT, false, 64, i * 16);
    });
    const u = Object.fromEntries(["uT", "uBurst", "uRingPx", "uDpr", "uCam", "uGain", "uRes", "uTilt", "uCenter"]
      .map(n => [n, gl.getUniformLocation(prog, n)]));
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.clearColor(1, 1, 1, 1);
    let w = 0, h = 0, dpr = 1;
    const size = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      gl.viewport(0, 0, canvas.width, canvas.height);
    };
    size();
    window.addEventListener("resize", size);
    return {
      geometry: () => ({ w, h, ringPx: Math.min(w, h) * 0.34, cy: h * 0.03 }),
      draw(T, burst, tiltV, gain) {
        if (canvas.clientWidth !== w || canvas.clientHeight !== h) size();
        const g = this.geometry();
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform1f(u.uT, T); gl.uniform1f(u.uBurst, burst);
        gl.uniform1f(u.uRingPx, g.ringPx); gl.uniform1f(u.uDpr, dpr * clamp(g.ringPx / 240, 0.9, 1.9)); gl.uniform1f(u.uCam, CAM); gl.uniform1f(u.uGain, gain);
        gl.uniform2f(u.uRes, w, h); gl.uniform2f(u.uTilt, tiltV[0], tiltV[1]); gl.uniform2f(u.uCenter, 0, g.cy);
        gl.drawArrays(gl.POINTS, 0, count);
      },
    };
  }

  let sky = null;
  try { sky = initGl(); } catch (e) { sky = null; }
  if (!sky) boot.classList.add("noGl");

  function startExit(now) {
    if (exitAt !== null) return;
    exitAt = now;
    app?.removeAttribute("inert");
    body.classList.add("bootOut");
    body.classList.remove("booting");
  }

  function finish() {
    done = true;
    boot.remove();
    app?.removeAttribute("inert");
    const input = document.getElementById("composerInput");
    if (input && !input.disabled) input.focus({ preventScroll: true });
    document.dispatchEvent(new CustomEvent("deepio:booted"));
    setTimeout(() => body.classList.remove("bootOut"), 400);
  }

  const skip = () => { if (exitAt === null && lastNow !== null && isReady() && lastNow - t0 > 1200) startExit(lastNow); };
  boot.addEventListener("click", skip);
  window.addEventListener("keydown", e => { if (!done && (e.key === "Enter" || e.key === "Escape" || e.key === " ")) skip(); });

  function paintStatusFade(T, e) {
    const intro = still ? 1e9 : T;
    status.style.opacity = String(smooth((intro - 1300) / 600) * (1 - smooth(e / 0.25)));
  }

  function frame(now) {
    if (done) return;
    if (t0 === null) t0 = now;
    const T = now - t0;
    const dt = lastNow === null ? 16 : Math.min(250, now - lastNow);
    lastNow = now;
    const ready = isReady();
    if (st?.status === "error") errorAt ??= now;
    const goal = exitAt !== null || ready ? 1 : Math.max(prog, target(now));
    prog += (goal - prog) * (1 - Math.exp(-dt / (exitAt !== null ? 110 : 420)));
    if (exitAt === null && T >= MIN_SHOW && (ready || (errorAt !== null && now - errorAt > 2200))) startExit(now);
    const e = exitAt === null ? 0 : clamp((now - exitAt) / EXIT_MS);
    const u = clamp(e / 0.97);
    const reach = 1 + 6 * u * u;
    const burst = still ? 0 : Math.sqrt(CAM * (reach - 1) / (5 * CAM + 2.2 * reach));
    const flare = Math.sin(Math.PI * clamp(e / 0.3));
    const t = T * 0.001;
    const introTilt = still ? 0 : 1 - easeOut(T / 2600);
    const tiltV = [0.2 * Math.sin(t * 0.17) + 0.06 + 0.95 * introTilt, 0.15 * Math.sin(t * 0.11 + 1.3) - 0.4 * introTilt];
    paintStatusFade(T, e);
    paintStatus(T, now);
    if (sky) {
      const drawT = still ? INTRO_MS + 400 : T;
      sky.draw(drawT, burst, tiltV, 1 + 0.7 * flare);
      if (burst > 0) {
        const g = sky.geometry();
        const b = burst * burst;
        const hole = g.ringPx * 0.8 * (1 + 5 * b) * CAM / Math.max(CAM - 2.2 * b, 0.06);
        boot.classList.add("opening");
        boot.style.setProperty("--hole", `${hole.toFixed(1)}px`);
        boot.style.setProperty("--cy", `${(g.h / 2 - g.cy).toFixed(1)}px`);
      }
    }
    boot.style.opacity = String(1 - smooth((e - (sky && !still ? 0.55 : 0)) / (sky && !still ? 0.32 : 1)));
    if (e >= 1) { finish(); return; }
    requestAnimationFrame(frame);
  }

  poll();
  requestAnimationFrame(frame);
})();
