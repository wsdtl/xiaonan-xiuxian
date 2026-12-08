// ============================================================
// 战报动画 · GSAP 演出编排层
// ------------------------------------------------------------
// 把「飘字 / 射线 / 震屏 / 技能横幅 / 命中爆点 / 慢镜头 / 击杀特写」
// 从手写 CSS keyframes 升级为 GSAP 时间轴动画，统一缓动与节奏。
//
// 只做「演出」，不碰数据：所有函数接收现成的 DOM 节点与数值，
// 由 app.js 在 !silent（实时播放）时调用；seek 静默快进不调用本层。
// ============================================================

import { gsap } from "../lib/gsap/index.js";

// 统一缓动曲线（电影感：快进慢收）
const EASE_OUT = "power3.out";
const EASE_IN_OUT = "power2.inOut";
const EASE_BACK = "back.out(1.7)";

// 单个飘字的时长（毫秒），用于 app.js 侧清理计时保持一致
export const FLOAT_DURATION = 1300;

// 把 node 相对舞台定位（沿用 app.js 的坐标约定）
function positionAt(node, stage, target, lane, offsetY = 18) {
  const stageRect = stage.getBoundingClientRect();
  const rect = target.getBoundingClientRect();
  node.style.left = (rect.left - stageRect.left + rect.width / 2 + (lane % 2 ? 14 : -14)) + "px";
  node.style.top = (rect.top - stageRect.top + offsetY - lane * 19) + "px";
}

// 飘字：上浮 + 淡出 + 轻微放大（普攻/暴击/治疗/护盾不同气质）
export function floatText(stage, target, text, kind) {
  const key = target.dataset.unit || target.dataset.formation || "environment";
  const avatar = target.querySelector(".avatar-wrap");
  const lane = (stage.__floatLanes?.get(key) ?? 0) % 3;
  stage.__floatLanes = stage.__floatLanes || new Map();
  stage.__floatLanes.set(key, lane + 1);

  const node = document.createElement("div");
  node.className = "float-text " + (kind || "");
  node.textContent = text;
  if (avatar) {
    node.style.left = "50%";
    node.style.top = `${-8 - lane * 12}px`;
    avatar.appendChild(node);
  } else {
    (stage.querySelector(".fx-layer") || stage).appendChild(node);
    positionAt(node, stage, target, lane);
  }

  const isCrit = kind === "crit";
  const isHeal = kind === "heal" || kind === "shield";
  const isDmg = kind === "dmg" || kind === "soul";
  // 伤害数值是玩家最想看的：普通伤害也比状态/闪避更醒目，暴击最大
  const dist = isCrit ? -96 : isHeal ? -72 : isDmg ? -70 : -56;

  gsap.fromTo(
    node,
    { opacity: 0, y: 14, scale: isCrit ? 0.5 : isDmg ? 0.72 : 0.8, rotation: isCrit ? -8 : 0 },
    {
      opacity: 1,
      y: -18,
      scale: isCrit ? 1.34 : isDmg ? 1.12 : 1,
      rotation: isCrit ? 2 : 0,
      duration: 0.18,
      ease: EASE_BACK,
      onComplete() {
        gsap.to(node, {
          opacity: 0,
          y: dist,
          scale: 1.02,
          duration: 0.9,
          ease: EASE_OUT,
          delay: 0.12,
          onComplete() { node.remove(); },
        });
      },
    }
  );
}

// 射线：从 source 到 target 的「出招飞行」轨迹，命中瞬间由 app.js 追加爆点
export function drawRay(stage, rayLayer, sourceNode, targetNode, kind) {
  if (!sourceNode || !targetNode || sourceNode === targetNode) return;
  const stageRect = stage.getBoundingClientRect();
  const a = sourceNode.getBoundingClientRect();
  const b = targetNode.getBoundingClientRect();
  rayLayer.setAttribute("viewBox", "0 0 " + stageRect.width + " " + stageRect.height);

  const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
  const x1 = a.left - stageRect.left + a.width / 2;
  const y1 = a.top - stageRect.top + a.height / 2;
  const x2 = b.left - stageRect.left + b.width / 2;
  const y2 = b.top - stageRect.top + b.height / 2;
  line.setAttribute("x1", String(x1));
  line.setAttribute("y1", String(y1));
  line.setAttribute("x2", String(x1));
  line.setAttribute("y2", String(y1));
  line.setAttribute("class", "ray " + (kind || "damage"));
  rayLayer.appendChild(line);

  // 射线的「生长」：从起点瞬间延伸到终点，然后淡出
  gsap.fromTo(
    line,
    { attr: { x2: x1, y2: y1 }, opacity: 1 },
    {
      attr: { x2: x2, y2: y2 },
      duration: 0.16,
      ease: "power1.in",
      onComplete() {
        gsap.to(line, { opacity: 0, duration: 0.3, delay: 0.1, onComplete() { line.remove(); } });
      },
    }
  );
}

// 震屏：全舞台抖动（暴击更猛），纯 transform 不触发布局
export function shakeStage(stage, intensity = 1) {
  const amp = intensity >= 1.6 ? 9 : intensity >= 1.3 ? 6 : 4;
  gsap.killTweensOf(stage, "x,y");
  gsap.fromTo(
    stage,
    { x: 0, y: 0 },
    {
      duration: 0.4,
      x: 0,
      y: 0,
      ease: "none",
      keyframes: [
        { x: -amp, y: amp * 0.5, duration: 0.05 },
        { x: amp * 0.8, y: -amp * 0.5, duration: 0.05 },
        { x: -amp * 0.5, y: amp * 0.3, duration: 0.05 },
        { x: amp * 0.4, y: -amp * 0.3, duration: 0.05 },
        { x: -amp * 0.25, y: amp * 0.2, duration: 0.05 },
        { x: 0, y: 0, duration: 0.08 },
      ],
    }
  );
}

// 技能横幅：大字入场 + 悬停 + 淡出（电影字幕感）
export function skillBanner(stage, text, kind = "skill") {
  const layer = stage.querySelector(".banner-layer");
  if (!layer) return;
  const node = document.createElement("div");
  node.className = "banner " + kind;
  node.textContent = text;
  layer.appendChild(node);

  const isEnd = kind === "end";
  const hold = isEnd ? 1.1 : 0.55;
  const size = isEnd ? 42 : 30;

  gsap.fromTo(
    node,
    { opacity: 0, scale: isEnd ? 0.6 : 0.82, y: isEnd ? 24 : 16, filter: "blur(10px)" },
    {
      opacity: 1,
      scale: 1,
      y: 0,
      filter: "blur(0px)",
      duration: 0.4,
      ease: EASE_BACK,
      onComplete() {
        gsap.to(node, {
          opacity: 0,
          scale: isEnd ? 1.05 : 0.96,
          y: -14,
          filter: "blur(6px)",
          duration: 0.5,
          delay: hold,
          ease: EASE_IN_OUT,
          onComplete() { node.remove(); },
        });
      },
    }
  );
}

// 命中爆点：环形冲击波 + 光晕扩散；暴击带金色 + 更大的冲击
export function hitBurst(card, crit = false) {
  const avatar = card.querySelector(".avatar-wrap") || card.querySelector(".avatar") || card;
  const burst = document.createElement("div");
  burst.className = "hit-burst" + (crit ? " crit" : "");
  avatar.appendChild(burst);
  gsap.fromTo(
    burst,
    { scale: 0.2, opacity: 1 },
    { scale: crit ? 5.4 : 4.2, opacity: 0, duration: crit ? 0.6 : 0.48, ease: "power2.out", onComplete() { burst.remove(); } }
  );
  // 受击反馈：整卡短暂缩放 + 位移
  gsap.killTweensOf(card, "scale,x");
  gsap.fromTo(
    card,
    { scale: 1, x: 0 },
    { scale: crit ? 0.94 : 0.97, x: crit ? -4 : -2, duration: 0.09, ease: "power1.out", yoyo: true, repeat: 1 }
  );
}

// 施放者高亮：短暂放大 + 光晕（出手瞬间的「蓄力」）
export function castPulse(card) {
  gsap.killTweensOf(card, "scale");
  gsap.fromTo(card, { scale: 1 }, { scale: 1.07, duration: 0.22, ease: EASE_OUT, yoyo: true, repeat: 1 });
}

// 复活：清掉阵亡退场动画残留的 inline 位移/透明度/滤镜，让单位正常「复活归来」
export function reviveCard(card) {
  if (!card) return;
  gsap.killTweensOf(card);
  gsap.set(card, { clearProps: "opacity,transform,filter" });
  gsap.fromTo(card, { opacity: 0, scale: .7 }, { opacity: 1, scale: 1, duration: 0.45, ease: EASE_BACK });
}

// 行动焦点镜头：当前行动者高亮放大 + 光晕，其余单位压暗虚化，
// 让玩家视线有明确落点（60 人混战下尤其关键）。
let _focusSeq = 0;
export function focusUnit(stage, card) {
  if (!card) return;
  const seq = ++_focusSeq;
  const others = Array.from(stage.querySelectorAll(".unit-card")).filter((c) => c !== card);
  // 压暗并虚化其余单位（不降 opacity，避免和阵亡态冲突）
  gsap.to(others, {
    filter: "brightness(.55) saturate(.8)",
    duration: 0.22,
    ease: "power1.out",
  });
  // 当前行动者：放大 + 金色光晕 + 提亮
  gsap.killTweensOf(card, "scale,filter");
  gsap.timeline()
    .to(card, { scale: 1.16, filter: "brightness(1.25) drop-shadow(0 0 14px var(--gold))", duration: 0.2, ease: EASE_OUT })
    .to(card, { scale: 1, filter: "brightness(1)", duration: 0.28, ease: EASE_IN_OUT });
  // 短暂聚焦后，把全场亮度还原
  gsap.to(others, {
    filter: "brightness(1) saturate(1)",
    duration: 0.4,
    delay: 0.3,
    ease: "power1.out",
  });
  return seq;
}

// 阵亡退场：灰化倒下 + 化作光点消散（两段式，让「谁死了」一目了然）
export function downUnit(card) {
  if (!card) return;
  gsap.killTweensOf(card, "y,opacity,filter,scale");
  const avatar = card.querySelector(".avatar-wrap") || card.querySelector(".avatar") || card;
  gsap.timeline()
    // 第一段：灰化 + 下沉（像失去力气倒下）
    .to(card, { filter: "grayscale(1) brightness(.55)", y: 8, scale: .94, duration: 0.4, ease: "power2.in" })
    // 第二段：化作金色光点向上消散，透明退场
    .to(card, { opacity: 0, y: -18, scale: .8, filter: "grayscale(1) brightness(1.2)", duration: 0.55, ease: "power2.out" })
    .add(function () {
      // 光点爆散：在头像位置喷出若干金色微粒
      if (!avatar) return;
      const rect = avatar.getBoundingClientRect();
      const stage = card.closest(".battle-stage");
      const srect = stage ? stage.getBoundingClientRect() : null;
      const layer = stage ? (stage.querySelector(".fx-layer") || stage) : document.body;
      const cx = srect ? rect.left - srect.left + rect.width / 2 : rect.left + rect.width / 2;
      const cy = srect ? rect.top - srect.top + rect.height / 2 : rect.top + rect.height / 2;
      for (let i = 0; i < 14; i += 1) {
        const p = document.createElement("div");
        p.className = "death-spark";
        p.style.left = cx + "px";
        p.style.top = cy + "px";
        layer.appendChild(p);
        const angle = Math.random() * Math.PI * 2;
        const dist = 18 + Math.random() * 46;
        gsap.fromTo(
          p,
          { x: 0, y: 0, opacity: 1, scale: 0.6 + Math.random() * 0.8 },
          {
            x: Math.cos(angle) * dist,
            y: Math.sin(angle) * dist - 22,
            opacity: 0,
            scale: 0,
            duration: 0.7 + Math.random() * 0.4,
            ease: "power2.out",
            onComplete() { p.remove(); },
          }
        );
      }
    }, "-=0.25");
}

// 慢镜头：大招瞬间拉慢全局时间感（通过短暂降低倍速呈现，由 app.js 配合 speed 实现）
// 这里只提供「时间缩放系数」，具体由 app.js 在 action 事件时按需调用
export const SLOWMO_FACTOR = 0.45;

// 开场定格：进入动画模式时，舞台从「虚焦压暗」渐入（一次性的电影开场）
export function stageIntro(stage) {
  gsap.fromTo(
    stage,
    { opacity: 0, filter: "brightness(.4) blur(6px)" },
    { opacity: 1, filter: "brightness(1) blur(0px)", duration: 0.7, ease: EASE_OUT }
  );
}

// 清理舞台残留动画（seek / reset 时调用）：复位位移、缩放、滤镜，并杀掉进行中的 tween
export function killStage(stage) {
  gsap.killTweensOf(stage);
  gsap.set(stage, { clearProps: "transform,filter,opacity" });
}

// ══════════════════════════════════════════════════════════
// 电影化演出（大招慢镜头 / 击杀特写 / 结算收尾）
// ══════════════════════════════════════════════════════════

// 全局时间缩放：拉慢整个舞台的演出节奏（用于大招/暴击的「慢镜头」）。
// 内部维护一个时序计数器，避免多个慢镜头互相覆盖。
let _slowmoSeq = 0;

export function slowmo(stage, factor = 0.4, duration = 0.7) {
  const seq = ++_slowmoSeq;
  // 把舞台内所有「演出元素」的动画播放速度压到 factor，再缓缓恢复。
  const timeline = gsap.timeline();
  timeline.to(stage, {
    // 通过 CSS 滤镜 + 亮度微降营造「时间凝固」的临场感
    filter: "brightness(.92) saturate(1.1)",
    duration: 0.12,
    ease: "power1.out",
  });
  timeline.to(stage, {
    filter: "brightness(1) saturate(1)",
    duration: duration,
    ease: "power2.inOut",
  });
  return { seq, timeline };
}

// 击杀特写：被击倒单位被「追光」打亮后坠落淡出，其余单位压暗（聚光镜效果）。
export function killShot(stage, card) {
  if (!card) return;
  const others = Array.from(stage.querySelectorAll(".unit-card")).filter((c) => c !== card);
  // 压暗全场其他单位，把视觉焦点让给被击杀者
  gsap.to(others, {
    filter: "brightness(.4) blur(1.5px)",
    opacity: 0.42,
    duration: 0.34,
    ease: "power1.out",
  });
  // 被击杀者短暂「点亮 + 放大」，然后坠落淡出
  gsap.timeline()
    .to(card, { filter: "brightness(1.6) drop-shadow(0 0 22px var(--gold))", scale: 1.12, duration: 0.22, ease: "power2.out" })
    .to(card, { y: 14, opacity: 0.3, scale: 0.9, filter: "grayscale(1) brightness(.5)", duration: 0.55, ease: "power2.in" });
  // 之后把全场亮度还原（但被击杀者保持阵亡态，由 app.js 的 dead 类接管）
  gsap.to(others, {
    filter: "brightness(1) blur(0px)",
    opacity: 1,
    duration: 0.5,
    delay: 0.42,
    ease: "power1.out",
  });
}

// 结算收尾：整场「定格 + 缓慢推近」，为大字横幅腾出氛围（电影结尾的呼吸感）。
export function settle(stage) {
  gsap.to(stage, {
    filter: "brightness(1.08) contrast(1.05)",
    scale: 1.02,
    duration: 1.1,
    ease: "power2.inOut",
  });
}

// 开场大字：进场时从模糊到清晰、从压暗到亮起（电影开场 title card）。
export function titleCard(stage, text) {
  const layer = stage.querySelector(".banner-layer");
  if (!layer) return;
  const node = document.createElement("div");
  node.className = "banner skill";
  node.textContent = text;
  layer.appendChild(node);
  gsap.fromTo(
    node,
    { opacity: 0, scale: 0.86, y: 20, filter: "blur(12px)" },
    {
      opacity: 1,
      scale: 1,
      y: 0,
      filter: "blur(0px)",
      duration: 0.6,
      ease: "power3.out",
      onComplete() {
        gsap.to(node, {
          opacity: 0,
          scale: 1.04,
          y: -12,
          filter: "blur(8px)",
          duration: 0.6,
          delay: 0.7,
          ease: "power2.inOut",
          onComplete() { node.remove(); },
        });
      },
    }
  );
}
