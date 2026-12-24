/** Canonical caption-design coordinate space for a given frame aspect ratio. */
export function resolveCompositionSize(width, height) {
  const w = Number(width) || 0;
  const h = Number(height) || 0;
  const ratio = w > 0 && h > 0 ? w / h : 9 / 16;
  const presets = [
    [9 / 16, { width: 1080, height: 1920 }],
    [16 / 9, { width: 1920, height: 1080 }],
    [1, { width: 1080, height: 1080 }],
    [4 / 5, { width: 1080, height: 1350 }],
    [4 / 3, { width: 1440, height: 1080 }],
  ];
  const match = presets.find(([target]) => Math.abs(ratio - target) / target < 0.025);
  if (match) return { ...match[1], aspectRatio: ratio };
  if (ratio >= 1) return { width: 1080 * ratio, height: 1080, aspectRatio: ratio };
  return { width: 1080, height: 1080 / ratio, aspectRatio: ratio };
}

/** Pixel values in presets use a 1080-design-height reference; convert to composition px. */
export function pxToComposition(px, compositionHeight = 1080) {
  const value = Number(px);
  if (!Number.isFinite(value) || value === 0) return '0';
  return `${(value * compositionHeight / 1080).toFixed(4)}px`;
}

export function scaleCssPxToComposition(value, compositionHeight = 1080) {
  if (typeof value !== 'string' || !value.includes('px')) return value;
  return value.replace(/(-?\d*\.?\d+)px/g, (_match, n) => pxToComposition(Number(n), compositionHeight));
}

const DESIGN_PIXEL_VALUES = [1, 1.5, 2, 4, 5, 6, 7, 8, 9, 12, 14, 16, 18, 20];

export function compositionPixelVariables(compositionHeight = 1080) {
  return Object.fromEntries(
    DESIGN_PIXEL_VALUES.map((value) => [
      `--cap-design-px-${String(value).replace('.', '_')}`,
      pxToComposition(value, compositionHeight),
    ]),
  );
}
