/**
 * Automatic video aspect ratio detection and preview sizing helpers.
 */

export const ASPECT_RATIO_PRESETS = {
  '9:16': { css: '9 / 16', orientation: 'portrait', label: '9:16 Reels' },
  '4:5': { css: '4 / 5', orientation: 'portrait', label: '4:5 Portrait' },
  '1:1': { css: '1 / 1', orientation: 'square', label: '1:1 Square' },
  '4:3': { css: '4 / 3', orientation: 'landscape', label: '4:3 Classic' },
  '16:9': { css: '16 / 9', orientation: 'landscape', label: '16:9 Wide' },
};

function gcd(a, b) {
  let x = Math.abs(Math.round(a));
  let y = Math.abs(Math.round(b));
  while (y) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x || 1;
}

export function detectAspectRatio(width, height) {
  const w = Number(width) || 0;
  const h = Number(height) || 0;
  if (w <= 0 || h <= 0) {
    return { ratioLabel: 'original', cssAspectRatio: '16 / 9', orientation: 'landscape' };
  }
  const orientation = w === h ? 'square' : h > w ? 'portrait' : 'landscape';
  const ratio = w / h;
  const candidates = [
    ['9:16', 9 / 16],
    ['4:5', 4 / 5],
    ['1:1', 1],
    ['4:3', 4 / 3],
    ['16:9', 16 / 9],
  ];
  for (const [label, target] of candidates) {
    if (Math.abs(ratio - target) / target <= 0.025) {
      return {
        ratioLabel: label,
        cssAspectRatio: `${w} / ${h}`,
        orientation,
      };
    }
  }
  const d = gcd(w, h);
  return {
    ratioLabel: `${Math.round(w / d)}:${Math.round(h / d)}`,
    cssAspectRatio: `${w} / ${h}`,
    orientation,
  };
}

export function resolvePreviewAspectRatio(aspectRatio, projectWidth, projectHeight) {
  if (aspectRatio && aspectRatio !== 'original' && ASPECT_RATIO_PRESETS[aspectRatio]) {
    const preset = ASPECT_RATIO_PRESETS[aspectRatio];
    return {
      cssAspectRatio: preset.css,
      orientation: preset.orientation,
      label: preset.label,
    };
  }
  const detected = detectAspectRatio(projectWidth, projectHeight);
  return {
    cssAspectRatio: detected.cssAspectRatio,
    orientation: detected.orientation,
    label: detected.ratioLabel === 'original' ? 'Original' : `Original (${detected.ratioLabel})`,
  };
}
