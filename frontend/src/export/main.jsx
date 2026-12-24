import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import * as React from 'react';
import { StageComposition } from '../components/StageComposition';
import { computeActiveVideoFilter } from '../templates/effects/effectsCatalog';
import { collectFontRequirements, ensureExportFonts } from '../templates/fonts/fontLoader';
import { resolveCompositionSize } from '../utils/compositionGeometry';
import './export.css';

/**
 * OFFLINE, deterministic CAPTION OVERLAY renderer.
 *
 * Same React/CSS caption renderer as the live VideoStage (`StageComposition` +
 * `OriginalCaptionRenderer`). Headless Chromium renders a TRANSPARENT canvas at the exact output
 * resolution containing only the caption layer (plus stage overlays such as vignette / light-leak).
 * The backend screenshots that element as an RGBA PNG per frame and FFmpeg composites the PNG
 * sequence over the trimmed / colour-graded / resized source video.
 *
 * Because the source video is composited by FFmpeg (not decoded inside the browser), capture is fast
 * and deterministic: only the caption engine runs per frame, driven by the timeline clock. Animation
 * is evaluated from `currentTime` (deterministicAnimation.js), never from wall-clock CSS animation.
 */

function resolveAspect(aspect) {
  if (!aspect) return { cssAspectRatio: '16 / 9', orientation: 'landscape' };
  return {
    cssAspectRatio: aspect.cssAspectRatio || `${aspect.width || 16} / ${aspect.height || 9}`,
    orientation: aspect.orientation || 'landscape',
  };
}

/** Same convention as VideoStage: when word timings exist use them, else derive from text. */
function buildDisplayTokens(segment, currentTime) {
  const words = segment?.words || [];
  const wordsMatch =
    words.length > 0 && words.map((w) => w.text).join(' ').trim() === String(segment?.text || '').trim();
  if (wordsMatch) return { tokens: words, hasTiming: true };
  const text = String(segment?.text || '').trim();
  return {
    tokens: text
      .split(/\s+/)
      .filter(Boolean)
      .map((t, i) => ({ text: t, start: i === 0 ? currentTime : -1, end: i === 0 ? currentTime + 1 : -1 })),
    hasTiming: false,
  };
}

function OverlayStage({ descriptor, time }) {
  const { width, height, aspect, mediaEdits, style, segments, captionsVisible, fontReport } = descriptor;
  const composition = descriptor.composition || resolveCompositionSize(width, height);
  const aspectInfo = resolveAspect(aspect);
  const currentTime = Number(time);
  const activeSegment = findSegment(segments, currentTime);
  const segStyles = (typeof window !== 'undefined' && window.__caparyExport && window.__caparyExport._segStyles) || {};
  const effectiveStyle = activeSegment
    ? segStyles[String(activeSegment.id)] || (descriptor.styleForSegment ? descriptor.styleForSegment(activeSegment) : null) || style
    : style;

  const { tokens, hasTiming } = buildDisplayTokens(activeSegment, currentTime);
  // Pre-computed once in boot(): the deep-equality check (<video> is never decoded here) is not worth
  // repeating per frame at 4K.
  const clipEffects = descriptor.clipEffects || [];
  const activeClipEffects = clipEffects.filter(
    (fx) => currentTime >= fx.startTime && currentTime <= fx.endTime,
  );
  // Stage overlays that belong to the composition (not the source video colour grade).
  const hasVignette = activeClipEffects.some((fx) => fx.id === 'vignette' || fx.id === 'spotlight');
  const hasLightLeak = activeClipEffects.some((fx) => fx.id === 'light-leak' || fx.id === 'film-burn');
  // Reference-only: grade string is applied by FFmpeg, but exposed for diagnostics parity.
  void mediaEdits;
  void computeActiveVideoFilter;

  return (
    <div
      className={`video-frame orient-${aspectInfo.orientation} export-overlay`}
      data-export-frame="1"
      style={{ width: `${width}px`, height: `${height}px`, aspectRatio: `${width} / ${height}` }}
      data-font-status={fontReport?.status || 'pending'}
    >
      {hasVignette && (
        <div
          aria-hidden="true"
          style={{
            position: 'absolute',
            inset: 0,
            pointerEvents: 'none',
            background: 'radial-gradient(circle, transparent 48%, rgba(0,0,0,0.68) 100%)',
          }}
        />
      )}
      {hasLightLeak && (
        <div
          aria-hidden="true"
          style={{
            position: 'absolute',
            inset: 0,
            pointerEvents: 'none',
            background: 'linear-gradient(125deg, rgba(251,146,60,0.28) 0%, transparent 45%, rgba(244,63,94,0.22) 100%)',
            mixBlendMode: 'screen',
          }}
        />
      )}

      {captionsVisible && activeSegment && (
        <StageComposition
          key={activeSegment.id}
          captionStyle={effectiveStyle}
          captionSelected={false}
          isPlaying
          tokens={tokens}
          currentTime={currentTime}
          hasTiming={hasTiming}
          selectedWordIndex={null}
          onSelectWord={null}
          exportMode
          segmentStartTime={activeSegment.start}
          compositionWidth={composition.width}
          compositionHeight={composition.height}
          compositionScale={Math.min(width / composition.width, height / composition.height)}
        />
      )}
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------- */
/* Boot + per-frame API consumed by backend/app/services/export_renderer.py (Playwright)           */
/* ---------------------------------------------------------------------------------------------- */

let currentDescriptor = null;
let root = null;
/* Live per-frame state. `renderAt(t)` used to re-render the WHOLE tree from a new descriptor object,
   which re-created every caption node, re-ran font/segment lookups and forced a React commit per
   frame. Streaming capture instead commits the static tree ONCE and then pushes only the time via
   `setFrameTime`, so layout of the static composition is reused (far cheaper at 4K). */
let frameTime = 0;
let setFrameTime = null;
let frameVersion = 0;

/**
 * Renders the overlay from module-level frame state instead of a new descriptor object per frame.
 * The static tree (frame div, vignette/light-leak layers, composition geometry) is committed once;
 * each frame only changes `time`.
 */
function OverlayStageWrapper({ descriptor }) {
  const [time, setTime] = React.useState(frameTime);
  React.useEffect(() => {
    setFrameTime = setTime;
    return () => {
      setFrameTime = null;
    };
  }, []);
  return <OverlayStage descriptor={descriptor} time={time} />;
}

/** Find the caption-active segment for a time (cheap; segments are sorted by start). */
function findSegment(segments, t) {
  for (const s of segments) {
    if (t >= s.start && t <= s.end) return s;
  }
  return null;
}

const EMPTY_TOKENS = [];

/**
 * Cheap per-frame caption signature: which segment/word state is visible. Two frames with the same
 * signature are pixel-identical caption overlays, so the capture pipeline may reuse the previous PNG
 * without changing a single pixel. (Replaces a per-frame `innerHTML` serialisation of the whole frame.)
 */
function frameSignature(version, t) {
  const descriptor = currentDescriptor;
  if (!descriptor) return `${version}|none`;
  if (!descriptor.captionsVisible) return `${version}|off`;
  const seg = findSegment(descriptor.segments, t);
  if (!seg) return `${version}|gap`;
  const words = seg.words || [];
  let active = -1;
  for (let i = 0; i < words.length; i++) {
    if (t >= words[i].start && t <= words[i].end) {
      active = i;
      break;
    }
  }
  const text = words.length ? words.map((w) => w.text).join(' ') : String(seg.text || '');
  return `${version}|${seg.id}|${active}|${text.length}|${t.toFixed(3)}`;
}

/** Pixel-affecting state sampled after React commits. Shared with the backend's dedupe contract. */
function pixelSignature() {
  const frame = document.querySelector('[data-export-frame]');
  if (!frame) return 'no-frame';
  const parts = [];
  const overlay = frame.querySelector('.caption-overlay');
  if (overlay) {
    const cs = getComputedStyle(overlay);
    parts.push(`o:${cs.opacity}:${cs.transform}`);
  }
  const wrap = frame.querySelector('.caption-anim-wrap');
  if (wrap) {
    const cs = getComputedStyle(wrap);
    parts.push(`w:${cs.opacity}:${cs.transform}:${cs.filter}`);
  }
  for (const word of frame.querySelectorAll('.cap-word')) {
    const cs = getComputedStyle(word);
    parts.push(`${word.textContent}|${word.className}|${cs.color}|${cs.opacity}|${cs.transform}`);
  }
  for (const layer of frame.querySelectorAll('.cap-text-layer')) {
    const cs = getComputedStyle(layer);
    parts.push(`L:${layer.textContent}|${cs.color}|${cs.opacity}|${cs.transform}`);
  }
  const rootStyle = frame.querySelector('.cap-tpl-root');
  if (rootStyle) {
    const cs = getComputedStyle(rootStyle);
    parts.push(`r:${cs.opacity}:${cs.transform}:${cs.filter}`);
  }
  parts.push(`n:${frame.querySelectorAll('[aria-hidden]').length}`);
  return parts.join('~');
}

async function applyFonts(descriptor) {
  const reqs = new Set();
  const styles = [descriptor.style];
  const segStyles = window.__caparyExport?._segStyles || {};
  for (const st of Object.values(segStyles)) styles.push(st);
  for (const st of styles) {
    for (const r of collectFontRequirements(st, [])) reqs.add(`${r.family}|${r.weight}|${r.italic}`);
  }
  const parsed = [...reqs].map((k) => {
    const [family, weight, italic] = k.split('|');
    return { family, weight: Number(weight), italic: italic === 'true' };
  });
  const res = await ensureExportFonts(parsed);
  await document.fonts.ready;
  return { ...res, status: res.failed.length ? 'failed' : 'ok' };
}

async function boot(descriptor) {
  const fontReport = await applyFonts(descriptor);
  const clipEffects = (descriptor.mediaEdits?.clipEffects || []).map((fx) => ({
    id: fx.id,
    startTime: Number(fx.startTime ?? 0),
    endTime: Number(fx.endTime ?? 9999),
  }));
  currentDescriptor = { ...descriptor, clipEffects, fontReport };
  frameTime = Number(descriptor.time || 0);
  frameVersion = 0;
  const container = document.getElementById('export-root');
  container.innerHTML = '';
  root = createRoot(container);
  root.render(<OverlayStageWrapper descriptor={currentDescriptor} />);
  await new Promise((resolve) => {
    const iv = setInterval(() => {
      if (document.querySelector('[data-export-frame]')) {
        clearInterval(iv);
        resolve();
      }
    }, 5);
    setTimeout(() => {
      clearInterval(iv);
      resolve();
    }, 5000);
  });
  return fontReport;
}

/** Legacy full re-render at a time (kept for diagnostics / one-off frames). */
async function renderAt(time) {
  if (!currentDescriptor || !root) return { status: 'not-booted' };
  frameTime = Number(time);
  frameVersion += 1;
  root.render(<OverlayStageWrapper descriptor={currentDescriptor} />);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  return { status: 'ok', version: frameVersion };
}

window.__caparyExport = {
  boot,
  renderAt,
  ensureExportFonts,
  collectFontRequirements,
  _segStyles: {},
  /**
   * Streaming capture entry point: set the frame time, let React commit, and compute a cheap
   * signature describing the caption state. Replaces the per-frame full-tree re-render.
   * Returns { version, signature } once the frame is committed and painted.
   */
  setFrameTime(time) {
    if (!setFrameTime) return { status: 'not-booted' };
    frameTime = Number(time);
    frameVersion += 1;
    // Commit React synchronously, then sample computed styles. The style read in pixelSignature()
    // flushes layout before Playwright captures the frame, avoiding two display-rate waits per frame.
    flushSync(() => setFrameTime(frameTime));
    return { status: 'ok', version: frameVersion, signature: pixelSignature() };
  },
  signature() {
    return frameSignature(frameVersion, frameTime);
  },
  get currentDescriptor() {
    return currentDescriptor;
  },
  get version() {
    return frameVersion;
  },
};

document.body.dataset.exportReady = '1';
