/**
 * Clean parser & CSS generator for CaparyAI v1's custom caption preset JSONs.
 * Preserves all original JSON properties without modification.
 */

export function parseEmphasisScript(text) {
  const tokens = [];
  const raw = String(text || '').trim();
  if (!raw) return tokens;

  // Match *emphasized phrase* or non-whitespace chunks
  const re = /\*([^*]+)\*|(\S+)/g;
  let m;
  while ((m = re.exec(raw))) {
    if (m[1] !== undefined) {
      const innerWords = m[1].trim().split(/\s+/).filter(Boolean);
      for (const w of innerWords) {
        tokens.push({ text: w, emphasis: true });
      }
    } else if (m[2] !== undefined) {
      const clean = m[2].replace(/\*/g, '');
      if (clean) tokens.push({ text: clean, emphasis: false });
    }
  }
  return tokens;
}

export function stripEmphasisMarkers(text) {
  return String(text || '').replace(/\*/g, '');
}

/**
 * Annotates an array of word objects `{ text, start, end }` with `emphasis: boolean`
 * if `*...*` markers are present across the words, stripping `*` from `text`.
 */
export function annotateWordsWithEmphasis(words) {
  let inEmphasis = false;
  return words.map((w) => {
    const raw = String(w.text || '');
    const startsWithStar = !inEmphasis && raw.startsWith('*');
    const endsWithStar = raw.endsWith('*') && raw.length > 1;
    const isSingleWrapped = raw.startsWith('*') && raw.endsWith('*') && raw.length >= 2;

    let emphasis = inEmphasis;
    if (isSingleWrapped) {
      emphasis = true;
      inEmphasis = false;
    } else if (startsWithStar) {
      emphasis = true;
      inEmphasis = !endsWithStar;
    } else if (inEmphasis && endsWithStar) {
      emphasis = true;
      inEmphasis = false;
    }

    return {
      ...w,
      text: raw.replace(/\*/g, ''),
      emphasis,
    };
  });
}

function getEaseCss(ease) {
  if (ease === 'out') return 'cubic-bezier(0.22, 1, 0.36, 1)';
  if (ease === 'in') return 'cubic-bezier(0.4, 0, 1, 1)';
  if (ease === 'in-out') return 'cubic-bezier(0.4, 0, 0.2, 1)';
  return 'ease-out';
}

function getKeyframesAndAnim(animIn, animDur, easeCss) {
  const dur = `${Number(animDur || 0.22)}s`;
  switch (animIn) {
    case 'blur':
      return {
        name: 'caparyai-cp-blur',
        css: `animation: caparyai-cp-blur ${dur} ${easeCss} both;`,
        keyframes: `@keyframes caparyai-cp-blur { 0% { opacity: 0; filter: blur(6px); } 100% { opacity: 1; filter: blur(0); } }`,
      };
    case 'scale':
      return {
        name: 'caparyai-cp-scale',
        css: `animation: caparyai-cp-scale ${dur} ${easeCss} both;`,
        keyframes: `@keyframes caparyai-cp-scale { 0% { opacity: 0; transform: scale(0.84); } 100% { opacity: 1; transform: scale(1); } }`,
      };
    case 'rise':
      return {
        name: 'caparyai-cp-rise',
        css: `animation: caparyai-cp-rise ${dur} ${easeCss} both;`,
        keyframes: `@keyframes caparyai-cp-rise { 0% { opacity: 0; transform: translateY(0.35em); } 100% { opacity: 1; transform: translateY(0); } }`,
      };
    case 'fade':
    default:
      return {
        name: 'caparyai-cp-fade',
        css: `animation: caparyai-cp-fade ${dur} ${easeCss} both;`,
        keyframes: `@keyframes caparyai-cp-fade { 0% { opacity: 0; } 100% { opacity: 1; } }`,
      };
  }
}

export function buildCustomCaptionCss(id, preset) {
  const font = preset.font || { family: 'Inter', weight: 700, italic: false };
  const emp = preset.emphasisFont || null;
  const sizeCqh = Number((Number(preset.size || 0.04) * 100).toFixed(2));
  const lineHeight = preset.lineHeight ?? 1.15;
  const trackingEm = preset.tracking ?? 0;
  const gapHalfEm = Number(((preset.gap ?? 0.2) / 2).toFixed(3));
  const align = preset.align || 'center';
  const textTransform =
    preset.case === 'upper' ? 'uppercase' : preset.case === 'lower' ? 'lowercase' : 'none';
  const color = preset.color || '#ffffff';
  const shadow = preset.shadow || 'none';
  const easeCss = getEaseCss(preset.ease);
  const anim = getKeyframesAndAnim(preset.animIn, preset.animDur, easeCss);
  const animOnWord = preset.animScope === 'word';

  const empRules = emp
    ? `
.word-emphasis {
  ${emp.family ? `font-family: "${emp.family}", sans-serif;` : ''}
  ${emp.weight != null ? `font-weight: ${emp.weight};` : ''}
  ${emp.italic != null ? `font-style: ${emp.italic ? 'italic' : 'normal'};` : ''}
  ${emp.scale != null ? `font-size: ${emp.scale}em;` : ''}
  ${emp.color ? `color: ${emp.color};` : ''}
  line-height: 1;
}`
    : '';

  const karaokeRule =
    preset.karaoke === 'color' && preset.activeColor
      ? `
.word-being-narrated {
  color: var(--caparyai-highlight-color, ${preset.activeColor});
}`
      : '';

  return `.tpl-scope-${id} {
.segment {
  rotate: var(--caparyai-rotation, 0deg);
  font-family: var(--caparyai-font-family, "${font.family}"), sans-serif;
  font-weight: var(--caparyai-font-weight, ${font.weight});
  font-style: var(--caparyai-font-style, ${font.italic ? 'italic' : 'normal'});
  text-align: var(--caparyai-text-align, ${align});
  font-size: calc(${sizeCqh}cqh * var(--caparyai-font-size-scale, 1));
  letter-spacing: ${trackingEm}em;
  line-height: ${lineHeight};
  text-transform: var(--caparyai-text-transform, ${textTransform});
  color: var(--caparyai-primary-color, ${color});
  text-shadow: ${shadow};
  ${!animOnWord ? anim.css : ''}
}

.line {
  display: block;
}

.word {
  display: inline-block;
  margin: 0 ${gapHalfEm}em;
  vertical-align: baseline;
  ${animOnWord ? anim.css : ''}
}
${empRules}
${karaokeRule}
${anim.keyframes}
}`;
}

const CATEGORY_MAP = {
  'mixed-size-sans-big-keyword': 'modern',
  'caps-small-white-red-big-hit': 'viral',
  'handwritten-lowercase-soft-white': 'creator',
  'tight-serif-italic-emphasis-low': 'luxury',
  'neon-pink-sign': 'karaoke',
};

export function customPresetToView(json) {
  const { id, name, preset, script } = json;
  const font = preset.font || { family: 'Inter', weight: 700, italic: false };
  const baseFontPx = Math.max(14, Math.round(Number(preset.size || 0.04) * 680));
  const wordsPerLine = preset.wordsPerLine ?? 3;
  const maxLines = preset.maxLines ?? 2;
  const sampleTokens = parseEmphasisScript(script).slice(0, 6);

  return {
    id,
    presetId: id,
    name,
    kind: json.kind || 'captions',
    category: CATEGORY_MAP[id] || 'modern',
    description: `${font.family} · ${preset.animIn || 'fade'} · ${preset.case || 'natural'}`,
    source: 'custom-caption-json',
    rawPreset: preset,
    rawScript: script,
    sampleTokens,
    baseFontPx,
    maxChars: wordsPerLine * 8,
    maxLines,
    wordsPerLine,
    variants: [],
    scopedCss: buildCustomCaptionCss(id, preset),
    svgFilter: '',
    style: {
      templateId: id,
      fontFamily: font.family,
      fontSize: baseFontPx,
      fontWeight: Number(font.weight || 700),
      bold: Number(font.weight || 700) >= 600,
      italic: Boolean(font.italic),
      uppercase: preset.case === 'upper',
      lowercase: preset.case === 'lower',
      textCase: preset.case || 'none',
      textColor: preset.color || '#ffffff',
      highlightColor: preset.activeColor || preset.emphasisFont?.color || preset.color || '#ffffff',
      outlineColor: '#000000',
      outlineWidth: 0,
      bgColor: 'transparent',
      borderRadius: 10,
      padding: '6px 14px',
      letterSpacing: preset.tracking != null ? Number((preset.tracking * 20).toFixed(2)) : 0,
      trackingEm: preset.tracking ?? 0,
      lineHeight: preset.lineHeight ?? 1.15,
      gapEm: preset.gap ?? 0.2,
      shadow: preset.shadow || '0 2px 10px rgba(0,0,0,0.8)',
      position: 'bottom',
      alignment: preset.align || 'center',
      posX: 50,
      posY: Number(((preset.y ?? 0.7) * 100).toFixed(1)),
      rotation: 0,
      animation: preset.animIn || 'fade',
      animDur: preset.animDur ?? 0.22,
      animScope: preset.animScope || 'segment',
      ease: preset.ease || 'out',
      karaoke: preset.karaoke || 'none',
      wordHighlight: preset.karaoke === 'color',
      hold: preset.hold ?? 0,
      wordsPerLine,
      maxLines,
      emphasisFont: preset.emphasisFont || null,
    },
  };
}

export function ensureFontsLoaded(fontFamilies = []) {
  if (typeof document === 'undefined' || !document.fonts?.load) return;
  for (const fam of fontFamilies) {
    if (!fam) continue;
    const family = String(fam).split(',')[0].trim().replace(/^['"]|['"]$/g, '');
    try {
      // Local @font-face files are registered by templates/fonts/localFonts.css.
      document.fonts.load(`400 24px "${family}"`);
      document.fonts.load(`700 24px "${family}"`);
      document.fonts.load(`800 24px "${family}"`);
    } catch {
      // Ignore font loading errors in headless/test environments
    }
  }
}
