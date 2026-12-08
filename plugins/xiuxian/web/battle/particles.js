// ============================================================
// 战报动画 · 斗法场能量粒子引擎（canvas）
// ------------------------------------------------------------
// 一个自包含的轻量粒子场：金色灵光粒子从战场各处升起、向中央法阵
// 汇聚，营造「灵气流转、斗法将起」的舞台氛围。
//
// 纯演出层：不碰 DOM 钩子、不读战斗数据，只接收一个挂载点。
// 由 app.js 在进入动画模式时挂载，!silent 时启动；seek 静默时停帧。
// ============================================================

export function createParticleField(stage) {
  // 挂载 canvas 到舞台底层（不遮挡交互，z-index 由样式给）
  const canvas = document.createElement("canvas");
  canvas.className = "arena-particles";
  canvas.setAttribute("aria-hidden", "true");
  stage.appendChild(canvas);

  const ctx = canvas.getContext("2d");
  let width = 0;
  let height = 0;
  let particles = [];
  let raf = 0;
  let running = false;
  let lastTime = 0;
  const DPR = Math.min(2, window.devicePixelRatio || 1);

  // 金色主题色（跟随平台主题变量，深色/浅色自动切换）
  function readColor() {
    const cs = getComputedStyle(document.documentElement);
    return {
      gold: (cs.getPropertyValue("--gold") || "").trim() || "#e9c46a",
    };
  }
  let color = readColor();

  function resize() {
    const rect = stage.getBoundingClientRect();
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    canvas.width = Math.floor(width * DPR);
    canvas.height = Math.floor(height * DPR);
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }

  // 中央法阵锚点（相对舞台）
  function center() {
    return { x: width * 0.5, y: height * 0.58 };
  }

  function spawn() {
    const count = Math.max(70, Math.min(190, Math.round(width * height / 3600)));
    const c = center();
    particles = [];
    for (let i = 0; i < count; i += 1) {
      // 初始散布在舞台各处（下多上少），像灵气在整场流转
      const x = Math.random() * width;
      const y = height * 0.3 + Math.random() * height * 0.7;
      particles.push({
        x: x,
        y: y,
        vx: (Math.random() - 0.5) * 0.24,
        vy: -0.12 - Math.random() * 0.34,
        r: 0.8 + Math.random() * 2.6,
        life: Math.random() * 200,
        maxLife: 160 + Math.random() * 240,
        twinkle: Math.random() * Math.PI * 2,
        drift: (Math.random() - 0.5) * 0.0012,
      });
    }
  }

  function step(now) {
    const dt = lastTime ? Math.min(2.5, (now - lastTime) / 16.67) : 1;
    lastTime = now;
    ctx.clearRect(0, 0, width, height);
    const c = center();
    const gold = color.gold;

    for (let i = 0; i < particles.length; i += 1) {
      const p = particles[i];
      p.life += dt;
      p.twinkle += 0.04 * dt;
      // 缓慢向中央法阵漂移，营造「汇聚」感
      p.x += (c.x - p.x) * 0.0016 * dt + p.vx * dt;
      p.y += p.vy * dt + p.drift * dt;
      if (p.life >= p.maxLife) {
        // 粒子消亡后从舞台下部重生，持续循环
        p.life = 0;
        p.x = Math.random() * width;
        p.y = height * 0.55 + Math.random() * height * 0.45;
        p.vy = -0.12 - Math.random() * 0.34;
      }
      const fade = Math.sin((p.life / p.maxLife) * Math.PI);
      const alpha = fade * (0.42 + 0.58 * Math.abs(Math.sin(p.twinkle)));
      const radius = p.r * (0.8 + 0.4 * Math.sin(p.twinkle * 1.3));
      ctx.beginPath();
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(" + hexToRgb(gold) + "," + alpha.toFixed(3) + ")";
      ctx.shadowColor = gold;
      ctx.shadowBlur = 8;
      ctx.fill();
      ctx.shadowBlur = 0;
    }
    if (running) raf = requestAnimationFrame(step);
  }

  function hexToRgb(hex) {
    const h = String(hex || "").trim().replace("#", "");
    const full = h.length === 3 ? h.split("").map(function (ch) { return ch + ch; }).join("") : h;
    const n = parseInt(full, 16);
    if (!Number.isFinite(n)) return "233,196,106"; // 兜底：主题金色
    return ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255);
  }

  function start() {
    if (running) return;
    running = true;
    color = readColor();
    lastTime = 0;
    // 舞台此刻可能尚未挂入文档（renderAnimation 先构建后 appendChild），
    // 延迟一帧再量尺寸，否则 getBoundingClientRect 返回 0×0、粒子永不绘制。
    requestAnimationFrame(function () {
      if (!running) return;
      resize();
      spawn();
      raf = requestAnimationFrame(step);
    });
  }

  function stop() {
    running = false;
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    if (ctx) ctx.clearRect(0, 0, width, height);
  }

  function dispose() {
    stop();
    if (canvas.parentNode) canvas.parentNode.removeChild(canvas);
  }

  return { canvas, start, stop, dispose, resize };
}
