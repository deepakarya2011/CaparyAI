import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play } from 'lucide-react';
import { COLOR_GRADES } from '../constants/presets';
import { computeActiveVideoFilter } from '../templates/effects/effectsCatalog';
import { resolvePreviewAspectRatio } from '../utils/aspectRatio';
import { resolveCompositionSize } from '../utils/compositionGeometry';
import { ensureFontsLoaded } from '../utils/customCaptionPresetParser';
import { LiveCaptionLayer } from './LiveCaptionLayer';
import { StageComposition, getDefaultCoords, resolveCaptionPosition } from './StageComposition';

function fmtTime(sec) {
  const s = Math.max(0, sec || 0);
  const mins = Math.floor(s / 60);
  const rem = (s % 60).toFixed(1).padStart(4, '0');
  return `${mins}:${rem}`;
}

function clamp(val, min, max) {
  return Math.min(max, Math.max(min, val));
}



export function VideoStage({
  videoRef,
  streamUrl,
  duration,
  currentTime,
  isPlaying,
  projectWidth,
  projectHeight,
  aspectRatio,
  onAspectRatioChange,
  activeSegment,
  captionStyle,
  onPreviewStyle,
  onCommitStyle,
  captionSelected,
  onSelectCaption,
  captionsVisible,
  mediaEdits,
  onTogglePlay,
  onTimeUpdate,
  onSeek,
  selectedWordIndex,
  onSelectWord,
  previewQuality = 'auto',
  onPreviewQualityChange,
  liveTimeRef,
  proxyInfo = null,
}) {
  const frameRef = useRef(null);
  const justDraggedRef = useRef(false);
  const [previewScale, setPreviewScale] = useState(0);
  const [snapGuides, setSnapGuides] = useState({ v: null, h: null });

  useEffect(() => {
    const el = videoRef.current;
    if (!el || !mediaEdits) return;
    el.playbackRate = mediaEdits.speed || 1;
    el.volume = Math.min(1, Math.max(0, mediaEdits.volume ?? 1));
    el.muted = Boolean(mediaEdits.muted);
  }, [videoRef, mediaEdits]);

  useEffect(() => {
    ensureFontsLoaded([captionStyle.fontFamily, captionStyle.emphasisFont?.family]);
  }, [captionStyle.fontFamily, captionStyle.emphasisFont?.family]);

  useEffect(() => {
    if (isPlaying && captionSelected) {
      onSelectCaption?.(false);
    }
  }, [isPlaying, captionSelected, onSelectCaption]);

  useEffect(() => {
    if (!captionSelected || isPlaying) return;
    const onKeyDown = (e) => {
      const tag = document.activeElement?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (e.key === 'Escape') {
        onSelectCaption?.(false);
        return;
      }
      const step = e.shiftKey ? 3 : 1;
      const { x, y } = getDefaultCoords(captionStyle);
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        onCommitStyle?.({ ...captionStyle, posX: clamp(x - step, 8, 92), posY: y });
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        onCommitStyle?.({ ...captionStyle, posX: clamp(x + step, 8, 92), posY: y });
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        onCommitStyle?.({ ...captionStyle, posX: x, posY: clamp(y - step, 6, 94) });
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        onCommitStyle?.({ ...captionStyle, posX: x, posY: clamp(y + step, 6, 94) });
      } else if (e.key === '+' || e.key === '=') {
        e.preventDefault();
        const delta = e.shiftKey ? 1 : 2;
        onCommitStyle?.({ ...captionStyle, fontSize: clamp((captionStyle.fontSize || 30) + delta, 14, 96) });
      } else if (e.key === '-' || e.key === '_') {
        e.preventDefault();
        const delta = e.shiftKey ? 1 : 2;
        onCommitStyle?.({ ...captionStyle, fontSize: clamp((captionStyle.fontSize || 30) - delta, 14, 96) });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [captionSelected, isPlaying, captionStyle, onCommitStyle, onSelectCaption]);

  const resolvedRatio = resolvePreviewAspectRatio(aspectRatio, projectWidth, projectHeight);
  const compositionSize = resolveCompositionSize(
    Number(String(resolvedRatio.cssAspectRatio).split('/')[0]),
    Number(String(resolvedRatio.cssAspectRatio).split('/')[1]),
  );
  useLayoutEffect(() => {
    const frame = frameRef.current;
    if (!frame) return undefined;
    const updateScale = () => {
      const rect = frame.getBoundingClientRect();
      const scale = Math.min(rect.width / compositionSize.width, rect.height / compositionSize.height);
      if (Number.isFinite(scale) && scale > 0) setPreviewScale(scale);
    };
    updateScale();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(updateScale);
    observer.observe(frame);
    return () => observer.disconnect();
  }, [compositionSize.width, compositionSize.height]);
  const { useFreePos } = resolveCaptionPosition(captionStyle);
  const baseGradeCss = COLOR_GRADES.find((g) => g.id === mediaEdits?.colorGrade)?.cssFilter || 'none';
  const activeClipEffects = (mediaEdits?.clipEffects || []).filter(
    (fx) => currentTime >= Number(fx.startTime ?? 0) && currentTime <= Number(fx.endTime ?? 9999),
  );
  const gradeCss = computeActiveVideoFilter(baseGradeCss, activeClipEffects);
  const hasVignette = activeClipEffects.some((fx) => fx.id === 'vignette' || fx.id === 'spotlight');
  const hasLightLeak = activeClipEffects.some((fx) => fx.id === 'light-leak' || fx.id === 'film-burn');
  const transformCss = [
    mediaEdits?.rotation ? `rotate(${mediaEdits.rotation}deg)` : '',
    mediaEdits?.flipH ? 'scaleX(-1)' : '',
    mediaEdits?.flipV ? 'scaleY(-1)' : '',
  ]
    .filter(Boolean)
    .join(' ') || 'none';

  const words = activeSegment?.words || [];
  const wordsMatchText =
    words.length > 0 &&
    words.map((w) => w.text).join(' ').trim() === (activeSegment?.text || '').trim();
  const showWordHighlight =
    wordsMatchText &&
    captionStyle.wordHighlight !== false &&
    (captionStyle.animation === 'karaoke' || Boolean(captionStyle.highlightColor));

  const startDragMove = (e) => {
    if (isPlaying) return;
    e.stopPropagation();
    onSelectCaption?.(true);
    const frame = frameRef.current;
    if (!frame) return;
    const rect = frame.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    const startClientX = e.clientX;
    const startClientY = e.clientY;
    const base = getDefaultCoords(captionStyle);
    let latestStyle = captionStyle;
    let moved = false;

    const onMove = (ev) => {
      const dxPct = ((ev.clientX - startClientX) / rect.width) * 100;
      const dyPct = ((ev.clientY - startClientY) / rect.height) * 100;
      if (Math.abs(ev.clientX - startClientX) > 2 || Math.abs(ev.clientY - startClientY) > 2) {
        moved = true;
      }
      let nextX = clamp(base.x + dxPct, 8, 92);
      let nextY = clamp(base.y + dyPct, 6, 94);

      let guideV = null;
      let guideH = null;
      if (!ev.altKey) {
        if (Math.abs(nextX - 50) <= 2.2) {
          nextX = 50;
          guideV = 50;
        }
        for (const targetY of [14, 50, 84]) {
          if (Math.abs(nextY - targetY) <= 2.2) {
            nextY = targetY;
            guideH = targetY;
            break;
          }
        }
      }
      setSnapGuides({ v: guideV, h: guideH });
      latestStyle = {
        ...captionStyle,
        posX: Number(nextX.toFixed(1)),
        posY: Number(nextY.toFixed(1)),
        offsetY: 0,
      };
      onPreviewStyle?.(latestStyle);
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      setSnapGuides({ v: null, h: null });
      if (moved) {
        justDraggedRef.current = true;
        setTimeout(() => { justDraggedRef.current = false; }, 100);
        onCommitStyle?.(latestStyle);
      }
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  const startResize = (corner) => (e) => {
    if (isPlaying) return;
    e.stopPropagation();
    const startX = e.clientX;
    const startY = e.clientY;
    const startSize = Number(captionStyle.fontSize || 30);
    const signX = corner.includes('e') ? 1 : -1;
    const signY = corner.includes('s') ? 1 : -1;
    let latestStyle = captionStyle;

    const onMove = (ev) => {
      const dx = (ev.clientX - startX) * signX;
      const dy = (ev.clientY - startY) * signY;
      // Pointer motion is in screen px; fontSize is authored in composition px.
      const delta = (dx + dy) * 0.25 / Math.max(previewScale || 1, 0.0001);
      const nextSize = Math.round(clamp(startSize + delta, 14, 96));
      latestStyle = { ...captionStyle, fontSize: nextSize };
      onPreviewStyle?.(latestStyle);
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (latestStyle.fontSize !== startSize) {
        justDraggedRef.current = true;
        setTimeout(() => { justDraggedRef.current = false; }, 100);
        onCommitStyle?.(latestStyle);
      }
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  const coords = getDefaultCoords(captionStyle);
  // With real word timings the tokens are stable during playback; only the untimed fallback needs the
  // clock, which now comes from the throttled committed time instead of every frame.
  const displayTokens = useMemo(
    () =>
      wordsMatchText
        ? words
        : String(activeSegment?.text || '')
            .trim()
            .split(/\s+/)
            .filter(Boolean)
            .map((t, i) => ({ text: t, start: i === 0 ? currentTime : -1, end: i === 0 ? currentTime + 1 : -1 })),
    [wordsMatchText, words, activeSegment?.text, currentTime],
  );
  const textScale = Number(captionStyle.textScale ?? 1);
  
  useEffect(() => {
    const el = videoRef.current;
    if (!el || !streamUrl) return;
    // A single <video> element for the whole project: only the source changes. Avoids tearing down and
    // re-creating the element (and its decoder) on every render, which used to cause black frames and
    // duplicate decoding of the original + proxy.
    if (el.getAttribute('src') !== streamUrl) {
      el.pause();
      el.src = streamUrl;
      el.load();
    }
  }, [videoRef, streamUrl]);

  return (
    <div className="center-stage">
      <div className="stage-viewport">
        <div
          ref={frameRef}
          className={`video-frame orient-${resolvedRatio.orientation}`}
          style={{ aspectRatio: resolvedRatio.cssAspectRatio }}
          data-aspect-ratio={resolvedRatio.cssAspectRatio}
          onClick={() => {
            if (!justDraggedRef.current) onSelectCaption?.(false);
          }}
        >
          {streamUrl ? (
            <video
              ref={videoRef}
              style={{ filter: gradeCss, transform: transformCss }}
              onPlay={() => onTogglePlay(true)}
              onPause={() => onTogglePlay(false)}
              onEnded={() => onTogglePlay(false)}
              playsInline
              preload="auto"
              muted={Boolean(mediaEdits?.muted)}
              data-preview-source={proxyInfo?.tier === 'original' ? 'original' : 'proxy'}
            />
          ) : (
            <div className="muted" style={{ padding: 32 }}>Subtitle-only workspace (no video loaded)</div>
          )}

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

          {snapGuides.v != null && (
            <div className="snap-guide-v" style={{ left: `${snapGuides.v}%` }} />
          )}
          {snapGuides.h != null && (
            <div className="snap-guide-h" style={{ top: `${snapGuides.h}%` }} />
          )}

          {captionsVisible && activeSegment && (
            <LiveCaptionLayer
              videoRef={videoRef}
              committedTime={currentTime}
              isPlaying={isPlaying}
              activeSegment={activeSegment}
              render={(liveTime, liveSegment) => (
                <StageComposition
                  key={(liveSegment || activeSegment).id}
                  captionStyle={captionStyle}
                  compositionWidth={compositionSize.width}
                  compositionHeight={compositionSize.height}
                  compositionScale={previewScale}
                  captionSelected={captionSelected}
                  isPlaying={isPlaying}
                  tokens={displayTokens}
                  currentTime={liveTime}
                  hasTiming={wordsMatchText}
                  selectedWordIndex={selectedWordIndex}
                  onSelectWord={onSelectWord}
                  overlayProps={{
                    role: 'button',
                    tabIndex: 0,
                    'aria-label': 'Interactive Caption Overlay',
                    onPointerDown: startDragMove,
                    onClick: (e) => {
                      e.stopPropagation();
                      if (!isPlaying) onSelectCaption?.(true);
                    },
                  }}
                  hud={
                    captionSelected && !isPlaying ? (
                      <div className="caption-selection-hud">
                        {Math.round(coords.x)}%, {Math.round(coords.y)}% · {captionStyle.fontSize}px · Esc to exit
                      </div>
                    ) : null
                  }
                  handles={
                    captionSelected && !isPlaying ? (
                      <>
                        <span className="caption-handle nw" data-handle="nw" onClick={(e) => e.stopPropagation()} onPointerDown={startResize('nw')} />
                        <span className="caption-handle ne" data-handle="ne" onClick={(e) => e.stopPropagation()} onPointerDown={startResize('ne')} />
                        <span className="caption-handle sw" data-handle="sw" onClick={(e) => e.stopPropagation()} onPointerDown={startResize('sw')} />
                        <span className="caption-handle se" data-handle="se" onClick={(e) => e.stopPropagation()} onPointerDown={startResize('se')} />
                      </>
                    ) : null
                  }
                />
              )}
            />
          )}
        </div>
      </div>

      <div className="transport-bar">
        <button type="button" className="btn btn-sm" onClick={() => onTogglePlay()} aria-label="Play or Pause">
          {isPlaying ? <Pause size={14} /> : <Play size={14} />}
        </button>

        <input
          type="range"
          min={0}
          max={Math.max(duration || 1, 0.1)}
          step={0.05}
          value={currentTime}
          onChange={(e) => onSeek(Number(e.target.value))}
          style={{ flex: 1, accentColor: '#22d3ee' }}
        />

        <span className="muted" style={{ minWidth: 96, textAlign: 'right' }}>
          {fmtTime(currentTime)} / {fmtTime(duration)}
        </span>

        {onPreviewQualityChange && (
          <select
            className="select-input"
            value={previewQuality}
            onChange={(e) => onPreviewQualityChange(e.target.value)}
            aria-label="Preview Quality"
            title="Preview proxy quality (final export always uses original source)"
          >
            <option value="auto">Preview: Auto</option>
            <option value="720p">Preview: 720p</option>
            <option value="540p">Preview: 540p</option>
            <option value="original">Preview: Original</option>
          </select>
        )}

        {proxyInfo && proxyInfo.status && (
          <span
            className="pill-status"
            data-proxy-status={proxyInfo.status}
            title={proxyInfo.plan?.reason || ''}
          >
            {proxyInfo.status === 'ready'
              ? `Proxy ${proxyInfo.tier}${proxyInfo.tier === 'original' ? ' (original)' : ''}`
              : proxyInfo.status === 'generating'
                ? `Proxy ${proxyInfo.tier} ${Math.round((proxyInfo.progress || 0) * 100)}%`
                : proxyInfo.status === 'failed'
                  ? `Proxy failed — using original`
                  : ''}
          </span>
        )}

        <select
          className="select-input"
          value={aspectRatio}
          onChange={(e) => onAspectRatioChange(e.target.value)}
          aria-label="Aspect Ratio"
        >
          <option value="original">{resolvedRatio.label}</option>
          <option value="9:16">9:16 Reels</option>
          <option value="4:5">4:5 Portrait</option>
          <option value="1:1">1:1 Square</option>
          <option value="4:3">4:3 Classic</option>
          <option value="16:9">16:9 Wide</option>
        </select>
      </div>
    </div>
  );
}
