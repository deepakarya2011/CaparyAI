import { memo } from 'react';
import './animations/keyframes.css';
import './styles/templateStyles.css';
import { annotateWordsWithEmphasis } from '../utils/customCaptionPresetParser';
import { getEffectClassName, getWordVisualState } from './templateUtils';
import { animationDuration, exportAnimationState, stateToStyle } from './deterministicAnimation';
import { pxToComposition, scaleCssPxToComposition } from '../utils/compositionGeometry';

function resolveEaseCss(ease) {
  if (ease === 'out') return 'cubic-bezier(0.22, 1, 0.36, 1)';
  if (ease === 'in') return 'cubic-bezier(0.4, 0, 1, 1)';
  if (ease === 'in-out') return 'cubic-bezier(0.4, 0, 0.2, 1)';
  return 'ease-out';
}

const WORD_LEVEL_ANIMS = new Set([
  'word-reveal',
  'phrase-reveal',
  'word-scale',
  'letter-reveal',
  'typewriter',
  'stagger',
  'bounce',
  'elastic',
  'blur',
  'scale',
  'rise',
  'slide-left',
  'slide-right',
  'slide-up',
  'slide-down',
  'rotate',
  'mask-reveal',
]);

/**
 * Original CaparyAI Smart Motion Caption Renderer used by both live VideoStage preview
 * and Template Gallery cards. Memoized to avoid unnecessary re-renders during playback.
 */
export const OriginalCaptionRenderer = memo(function OriginalCaptionRenderer({
  tokens,
  captionStyle,
  currentTime = 0,
  hasTiming = false,
  isThumbnail = false,
  selectedWordIndex = null,
  onSelectWord = null,
  // Export-only: deterministic animation (see templates/deterministicAnimation.js).
  exportMode = false,
  segmentStartTime = 0,
  compositionHeight = 1080,
}) {
  const segDur = exportMode ? animationDuration(captionStyle) : 0;
  const segAnimationStyle = exportMode
    ? stateToStyle(exportAnimationState(captionStyle.animation || 'fade', (currentTime - segmentStartTime) / segDur))
    : undefined;

  const showWordHighlight =
    captionStyle.wordHighlight !== false &&
    (captionStyle.karaoke === 'color' ||
      captionStyle.animation === 'karaoke' ||
      Boolean(captionStyle.highlightColor) ||
      Boolean(captionStyle.upcomingColor));

  const effectCls = getEffectClassName(captionStyle.effect);
  const activeScale = captionStyle.activeScale || 1;
  const annotatedTokens = annotateWordsWithEmphasis(tokens || []);
  const emp = captionStyle.emphasisFont || null;
  const textTransform = captionStyle.lowercase
    ? 'lowercase'
    : captionStyle.uppercase
      ? 'uppercase'
      : 'none';
  const letterSpacing =
    captionStyle.trackingEm != null
      ? `${captionStyle.trackingEm}em`
      : captionStyle.letterSpacing
        ? pxToComposition(captionStyle.letterSpacing, compositionHeight)
        : undefined;

  const animName = captionStyle.animation || 'fade';
  const animOnWord = captionStyle.animScope === 'word' || WORD_LEVEL_ANIMS.has(animName);
  const wordAnimOn = animOnWord && !exportMode;
  const wordAnimCls = wordAnimOn && animName !== 'none' && animName !== 'karaoke' ? `cap-anim-${animName}` : '';
  const staggerSec = Number(captionStyle.staggerMs ?? 65) / 1000;
  const baseDelaySec = exportMode ? Math.max(0, Number(captionStyle.animDelay ?? 0)) : Number(captionStyle.animDelay ?? 0);

  const textScale = Number(captionStyle.textScale ?? 1);
  const comp = captionStyle.composition || 'inline';
  // Text Scale < 0.85 allows compact single-line reflow on stacked layouts when not multi-layer locked
  const useCompactReflow = comp === 'stacked' && textScale < 0.85 && !isThumbnail;
  const compCls = [
    comp === 'stacked' && !useCompactReflow ? 'cap-comp-stacked' : '',
    useCompactReflow ? 'cap-comp-compact' : '',
    comp === 'stacked' && !useCompactReflow && captionStyle.alignment === 'left' ? 'cap-align-left' : '',
    comp === 'stacked' && !useCompactReflow && captionStyle.alignment === 'right' ? 'cap-align-right' : '',
    comp === 'creator-rec' ? 'cap-layer-rec' : '',
    comp === 'creator-bubble' ? 'cap-layer-bubble' : '',
    comp === 'creator-focus' ? 'cap-layer-focus' : '',
    comp === 'editorial-collage' ? 'cap-layer-collage' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const sequentialTimed =
    !isThumbnail &&
    hasTiming &&
    ['word-reveal', 'typewriter', 'word-scale'].includes(animName);

  const wordRoles = Array.isArray(captionStyle.wordRoles) ? captionStyle.wordRoles : null;
  const layers = Array.isArray(captionStyle.layers) && captionStyle.layers.length > 0 ? captionStyle.layers : null;

  return (
    <span
      className={`cap-tpl-root ${effectCls} ${compCls}`}
      style={{
        ...segAnimationStyle,
        '--cap-active-scale': activeScale,
        '--cap-glow-color': captionStyle.highlightColor || 'rgba(34,211,238,0.7)',
        '--cap-anim-dur': captionStyle.animDur ? `${captionStyle.animDur}s` : undefined,
        '--cap-anim-ease': captionStyle.ease ? resolveEaseCss(captionStyle.ease) : undefined,
        fontFamily: captionStyle.fontFamily,
        fontSize: isThumbnail ? undefined : pxToComposition(captionStyle.fontSize, compositionHeight),
        fontWeight: captionStyle.fontWeight ?? (captionStyle.bold ? 700 : 400),
        fontStyle: captionStyle.italic ? 'italic' : 'normal',
        textTransform,
        textAlign: captionStyle.alignment || 'center',
        letterSpacing,
        lineHeight: captionStyle.lineHeight || 1.18,
        color: captionStyle.effect === 'gradient' ? 'transparent' : captionStyle.textColor,
        textShadow:
          captionStyle.shadow === false
            ? 'none'
            : typeof captionStyle.shadow === 'string' && captionStyle.shadow.trim()
              ? scaleCssPxToComposition(captionStyle.shadow, compositionHeight)
              : `0 ${pxToComposition(2, compositionHeight)} ${pxToComposition(captionStyle.outlineWidth ?? 3, compositionHeight)} ${captionStyle.outlineColor}`,
      }}
    >
      {comp === 'creator-rec' && !isThumbnail && (
        <span className="cap-rec-badge" aria-hidden="true">
          <span className="cap-rec-dot" />
          REC
        </span>
      )}

      {layers && !isThumbnail ? (
        layers.map((layer, lIdx) => (
          <div
            key={layer.id || `layer-${lIdx}`}
            className={`cap-text-layer ${layer.animation ? `cap-anim-${layer.animation}` : ''}`}
            style={{
              fontFamily: layer.fontFamily || captionStyle.fontFamily,
              fontSize: pxToComposition(layer.fontSize || captionStyle.fontSize, compositionHeight),
              fontWeight: layer.fontWeight ?? (captionStyle.fontWeight || 700),
              fontStyle: layer.italic ? 'italic' : 'normal',
              color: layer.color || captionStyle.textColor,
              textAlign: layer.alignment || captionStyle.alignment || 'center',
              transform: layer.offsetY ? `translateY(${pxToComposition(layer.offsetY, compositionHeight)})` : undefined,
            }}
          >
            {layer.text}
          </div>
        ))
      ) : (
        annotatedTokens.map((w, idx) => {
          const state = getWordVisualState(w, idx, currentTime, hasTiming);
          const isActive = state === 'active';
          const isUpcoming = state === 'upcoming';
          const isEmp = Boolean(w.emphasis);
          const role = wordRoles ? wordRoles[idx % wordRoles.length] : null;
          const wordOverride = captionStyle.wordStyles?.[idx] || w.style || null;

          let color =
            captionStyle.effect === 'gradient'
              ? undefined
              : showWordHighlight && isActive && captionStyle.highlightColor
                ? captionStyle.highlightColor
                : isUpcoming && captionStyle.upcomingColor
                  ? captionStyle.upcomingColor
                  : captionStyle.textColor;

          if (role?.color && !(showWordHighlight && isActive)) {
            color = role.color;
          }
          if (isEmp && emp?.color && !(showWordHighlight && isActive)) {
            color = emp.color;
          }
          if (wordOverride?.color) {
            color = wordOverride.color;
          }

          const empStyle =
            isEmp && emp
              ? {
                  fontFamily: emp.family || undefined,
                  fontWeight: emp.weight ?? undefined,
                  fontStyle: emp.italic != null ? (emp.italic ? 'italic' : 'normal') : undefined,
                  fontSize: emp.scale != null ? `${emp.scale}em` : undefined,
                  lineHeight: 1,
                }
              : {};

          const roleStyle = role
            ? {
                fontFamily: role.fontFamily || undefined,
                fontWeight: role.weight ?? undefined,
                fontStyle: role.italic ? 'italic' : undefined,
                fontSize: role.scale != null ? `${role.scale}em` : undefined,
              }
            : {};

          const overrideStyle = wordOverride
            ? {
                fontFamily: wordOverride.fontFamily || undefined,
                fontSize: wordOverride.scale != null ? `${wordOverride.scale}em` : undefined,
                transform: wordOverride.offsetY ? `translateY(${pxToComposition(wordOverride.offsetY, compositionHeight)})` : undefined,
              }
            : {};

          const isHiddenYet = !exportMode && sequentialTimed && isUpcoming;
          const wordDelay = `${(baseDelaySec + idx * staggerSec).toFixed(3)}s`;
          const isWordSelected = selectedWordIndex === idx && !isThumbnail;
          const wordExportStyle = exportMode
            ? stateToStyle(
                exportAnimationState(
                  animName,
                  (currentTime - segmentStartTime - baseDelaySec - idx * staggerSec) / segDur,
                ),
              )
            : undefined;

          return (
            <span
              key={`${w.text}-${idx}`}
              onClick={
                onSelectWord && !isThumbnail
                  ? (e) => {
                      e.stopPropagation();
                      onSelectWord(idx);
                    }
                  : undefined
              }
              className={`cap-word cap-word-${state} ${isEmp ? 'cap-word-emphasis' : ''} ${isHiddenYet ? 'cap-word-hidden' : ''} ${wordAnimCls}`}
              style={{
                color,
                margin: captionStyle.gapEm != null ? `0 ${Number((captionStyle.gapEm / 2).toFixed(3))}em` : undefined,
                '--cap-anim-delay': wordDelay,
                outline: isWordSelected ? '1.5px solid #22d3ee' : undefined,
                borderRadius: isWordSelected ? 4 : undefined,
                ...wordExportStyle,
                ...roleStyle,
                ...empStyle,
                ...overrideStyle,
              }}
            >
              {animName === 'letter-reveal' && !isThumbnail && !exportMode
                ? Array.from(w.text).map((ch, cIdx) => (
                    <span
                      key={`${ch}-${cIdx}`}
                      className="cap-char cap-anim-letter-reveal"
                      style={{ '--cap-anim-delay': `${(baseDelaySec + idx * staggerSec + cIdx * 0.025).toFixed(3)}s` }}
                    >
                      {ch}
                    </span>
                  ))
                : w.text}
            </span>
          );
        })
      )}
    </span>
  );
});
