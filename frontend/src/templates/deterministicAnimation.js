/**
 * Deterministic animation evaluation for the export renderer.
 *
 * The live preview runs CSS `@keyframes` in wall-clock time. A frame-capture pipeline cannot do that
 * (every frame would restart the animation), so for export we evaluate the SAME keyframes at an
 * explicit progress value derived from the timeline. This keeps preview and export pixel-identical
 * at any timestamp while remaining reproducible.
 *
 * Progress semantics: 0 = first keyframe, 1 = final keyframe.
 */

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function easeOutCubic(t) {
  return 1 - Math.pow(1 - t, 3);
}

export function animationDuration(style) {
  return Math.max(0.02, Number(style.animDur ?? 0.22));
}

/**
 * @param {string} animation  e.g. 'blur', 'scale', 'rise', 'bounce'
 * @param {number} p          progress in [0,1]
 * @returns {{opacity?: number, transform?: string, filter?: string, clipPath?: string}}
 */
export function exportAnimationState(animation, p) {
  const t = Math.max(0, Math.min(1, Number(p) || 0));
  switch (animation) {
    case 'fade':
      return { opacity: t };
    case 'pop': {
      // 0% scale .84 -> 65% 1.06 -> 100% 1
      const scale = t < 0.65 ? lerp(0.84, 1.06, t / 0.65) : lerp(1.06, 1, (t - 0.65) / 0.35);
      return { opacity: Math.min(1, t / 0.2), scale };
    }
    case 'bounce': {
      // 0% y16 s.9 -> 55% y-6 s1.05 -> 80% y2 s.98 -> 100% y0 s1
      let y;
      let s;
      if (t < 0.55) {
        y = lerp(16, -6, t / 0.55);
        s = lerp(0.9, 1.05, t / 0.55);
      } else if (t < 0.8) {
        y = lerp(-6, 2, (t - 0.55) / 0.25);
        s = lerp(1.05, 0.98, (t - 0.55) / 0.25);
      } else {
        y = lerp(2, 0, (t - 0.8) / 0.2);
        s = lerp(0.98, 1, (t - 0.8) / 0.2);
      }
      return { opacity: Math.min(1, t / 0.55), transform: `translateY(${y.toFixed(2)}px) scale(${s.toFixed(3)})` };
    }
    case 'elastic': {
      let s;
      if (t < 0.45) s = lerp(0.6, 1.14, t / 0.45);
      else if (t < 0.7) s = lerp(1.14, 0.94, (t - 0.45) / 0.25);
      else if (t < 0.85) s = lerp(0.94, 1.03, (t - 0.7) / 0.15);
      else s = lerp(1.03, 1, (t - 0.85) / 0.15);
      return { opacity: Math.min(1, t / 0.45), transform: `scale(${s.toFixed(3)})` };
    }
    case 'slide':
      return { opacity: t, translate: `${lerp(-12, 0, t).toFixed(2)}px 0` };
    case 'slide-left':
      return { opacity: t, transform: `translateX(${lerp(24, 0, t).toFixed(2)}px)` };
    case 'slide-right':
      return { opacity: t, transform: `translateX(${lerp(-24, 0, t).toFixed(2)}px)` };
    case 'slide-up':
      return { opacity: t, transform: `translateY(${lerp(20, 0, t).toFixed(2)}px)` };
    case 'slide-down':
      return { opacity: t, transform: `translateY(${lerp(-20, 0, t).toFixed(2)}px)` };
    case 'rotate': {
      const e = easeOutCubic(t);
      return { opacity: Math.min(1, t / 0.4), transform: `rotate(${lerp(-7, 0, e).toFixed(2)}deg) scale(${lerp(0.92, 1, e).toFixed(3)})` };
    }
    case 'mask-reveal':
      return { opacity: lerp(0.2, 1, t), clipPath: `inset(0 ${((1 - t) * 100).toFixed(1)}% 0 0)` };
    case 'glow':
      return { opacity: t, filter: `blur(${lerp(3, 0, t).toFixed(2)}px)` };
    case 'glitch': {
      let skew;
      if (t < 0.5) skew = lerp(-6, 3, t / 0.5);
      else skew = lerp(3, 0, (t - 0.5) / 0.5);
      return { opacity: Math.min(1, t / 0.5), transform: `skewX(${skew.toFixed(2)}deg)` };
    }
    case 'blur':
      return { opacity: t, filter: `blur(${lerp(6, 0, t).toFixed(2)}px)` };
    case 'scale':
    case 'word-scale': {
      const e = easeOutCubic(t);
      return { opacity: Math.min(1, t / 0.6), transform: `scale(${lerp(0.84, 1, e).toFixed(3)})` };
    }
    case 'rise':
    case 'word-reveal':
    case 'phrase-reveal':
    case 'stagger': {
      const e = easeOutCubic(t);
      return { opacity: t, transform: `translateY(${lerp(0.35, 0, e).toFixed(3)}em)` };
    }
    case 'typewriter':
      return { opacity: t, transform: `scaleX(${lerp(0.7, 1, t).toFixed(3)})` };
    case 'letter-reveal':
      return { opacity: t };
    case 'none':
    case undefined:
    case null:
    default:
      return {};
  }
}

/** Convert a state object into an inline-style record for a span. */
export function stateToStyle(state) {
  if (!state) return {};
  const out = {};
  if (state.opacity != null) out.opacity = state.opacity;
  if (state.transform) out.transform = state.transform;
  if (state.filter) out.filter = state.filter;
  if (state.clipPath) out.clipPath = state.clipPath;
  if (state.scale != null) out.scale = String(state.scale);
  if (state.translate) out.translate = state.translate;
  return out;
}
