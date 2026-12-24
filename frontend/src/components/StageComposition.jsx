import { OriginalCaptionRenderer } from '../templates/templateRenderer';
import { compositionPixelVariables, pxToComposition, scaleCssPxToComposition } from '../utils/compositionGeometry';

/**
 * Shared caption composition used by BOTH:
 *   - the live `VideoStage` preview
 *   - the offline export renderer (`export/main.jsx`) captured by headless Chromium
 *
 * Captions are laid out ONCE in a canonical logical composition (1080x1920, 1920x1080, 1080x1080,
 * 1080x1350, 1440x1080 ...). `.logical-composition-canvas` has that fixed pixel size and every
 * typography/size value (fontSize, padding, border radius, stroke, offsets) is expressed in
 * composition pixels. The canvas is then scaled with a single transform:
 *
 *   preview: compositionScale = min(viewportW / logicalW, viewportH / logicalH)
 *   export:  compositionScale = outputW / logicalW  (output keeps the logical aspect ratio)
 *
 * The canvas is scaled, never re-laid out, so the editor viewport size, the preview proxy
 * resolution, and the export resolution cannot change caption proportions.
 */

export function getDefaultCoords(captionStyle) {
  const align = captionStyle.alignment || 'center';
  const defaultX = align === 'left' ? 28 : align === 'right' ? 72 : 50;
  const pos = captionStyle.position || 'bottom';
  const defaultY = pos === 'top' ? 14 : pos === 'center' ? 50 : 84;
  return {
    x: captionStyle.posX != null ? Number(captionStyle.posX) : defaultX,
    y: captionStyle.posY != null ? Number(captionStyle.posY) : defaultY,
  };
}

export function resolveCaptionPosition(captionStyle) {
  const useFreePos = captionStyle.posX != null && captionStyle.posY != null;
  const posClass = useFreePos
    ? 'pos-free'
    : captionStyle.position === 'top'
      ? 'pos-top'
      : captionStyle.position === 'center'
        ? 'pos-center'
        : 'pos-bottom';
  return { useFreePos, posClass };
}

/**
 * Box styling (background, padding, rotation, text-shadow stack) for the caption container.
 * `textShadow` is intentionally the complete authored stack (e.g. the 3-layer neon glow) — never
 * collapsed to a single shadow.
 */
export function buildCaptionBoxStyle(captionStyle, compositionHeight = 1080) {
  const { useFreePos } = resolveCaptionPosition(captionStyle);
  const textScale = Number(captionStyle.textScale ?? 1);
  const effectiveMaxWidthPct =
    textScale > 1
      ? Math.max(40, Math.round((captionStyle.maxWidthPct ?? 88) / textScale))
      : (captionStyle.maxWidthPct ?? 88);
  return {
    '--cap-anim-dur': captionStyle.animDur ? `${captionStyle.animDur}s` : undefined,
    backgroundColor: captionStyle.bgColor,
    maxWidth: `${effectiveMaxWidthPct}%`,
    marginTop: !useFreePos && captionStyle.offsetY ? pxToComposition(captionStyle.offsetY, compositionHeight) : undefined,
    left: useFreePos ? `${captionStyle.posX}%` : undefined,
    top: useFreePos ? `${captionStyle.posY}%` : undefined,
    textAlign: captionStyle.alignment || 'center',
    borderRadius: pxToComposition(captionStyle.borderRadius ?? 10, compositionHeight),
    padding: scaleCssPxToComposition(captionStyle.padding || '6px 14px', compositionHeight),
    rotate: captionStyle.rotation ? `${captionStyle.rotation}deg` : undefined,
  };
}

export function buildCaptionWrapStyle(captionStyle) {
  const textScale = Number(captionStyle.textScale ?? 1);
  return {
    transform: textScale !== 1 ? `scale(${textScale})` : undefined,
    transformOrigin:
      captionStyle.alignment === 'left'
        ? 'left center'
        : captionStyle.alignment === 'right'
          ? 'right center'
          : 'center center',
  };
}

export function StageComposition({
  captionStyle,
  captionSelected,
  isPlaying,
  tokens,
  currentTime,
  hasTiming,
  selectedWordIndex,
  onSelectWord,
  overlayProps = {},
  hud = null,
  handles = null,
  exportMode = false,
  segmentStartTime = 0,
  compositionWidth = 1080,
  compositionHeight = 1920,
  compositionScale = 1,
}) {
  const { posClass } = resolveCaptionPosition(captionStyle);
  return (
    <div
      className="logical-composition-canvas"
      data-logical-width={compositionWidth}
      data-logical-height={compositionHeight}
      style={{
        width: `${compositionWidth}px`,
        height: `${compositionHeight}px`,
        position: 'absolute',
        left: '50%',
        top: '50%',
        transform: `translate(-50%, -50%) scale(${compositionScale})`,
        transformOrigin: 'center center',
      }}
    >
      <div
        className="logical-composition-content"
        style={{
          ...compositionPixelVariables(compositionHeight),
          '--cap-ui-scale': 1 / Math.max(compositionScale, 0.0001),
          position: 'relative',
          width: '100%',
          height: '100%',
          containerType: 'size',
        }}
      >
        <div
          {...overlayProps}
          className={`caption-overlay ${posClass} ${captionSelected && !isPlaying ? 'is-selected' : ''} ${isPlaying ? 'is-playing' : ''} ${overlayProps.className || ''}`}
          style={{ ...buildCaptionBoxStyle(captionStyle, compositionHeight), ...(overlayProps.style || {}) }}
        >
          {hud}
          {handles}
          <div
            className={`caption-anim-wrap ${captionStyle.animScope !== 'word' ? `cap-anim-${captionStyle.animation || 'fade'}` : ''}`}
            style={buildCaptionWrapStyle(captionStyle)}
          >
            <OriginalCaptionRenderer
              tokens={tokens}
              captionStyle={captionStyle}
              currentTime={currentTime}
              hasTiming={hasTiming}
              selectedWordIndex={selectedWordIndex}
              onSelectWord={onSelectWord}
              exportMode={exportMode}
              segmentStartTime={segmentStartTime}
              compositionHeight={compositionHeight}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
