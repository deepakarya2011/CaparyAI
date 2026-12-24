/**
 * Persistent User-Level Transform Overrides for CaparyAI v1.
 * Completely separates `fontSize` (letter size, preserves line/layer structure)
 * from `textScale` (group composition scale, supports compact reflow when scaled down).
 */

export const DEFAULT_USER_OVERRIDES = {
  fontSize: null,
  textScale: 1,
  posX: null,
  posY: null,
  position: null,
  alignment: null,
  maxWidthPct: null,
  layers: null,
};

export function resolveEffectiveStyle(baseStyle, overrides = DEFAULT_USER_OVERRIDES) {
  if (!baseStyle) return baseStyle;
  const ov = overrides || DEFAULT_USER_OVERRIDES;
  const baseFontSize = Number(baseStyle.fontSize || 30);

  return {
    ...baseStyle,
    baseFontSize,
    fontSize: ov.fontSize != null ? Math.max(10, Number(ov.fontSize)) : baseFontSize,
    textScale: ov.textScale != null ? Number(ov.textScale) : 1,
    posX: ov.posX != null ? ov.posX : (baseStyle.posX ?? 50),
    posY: ov.posY != null ? ov.posY : (baseStyle.posY ?? 78),
    position: ov.position != null ? ov.position : (baseStyle.position || 'bottom'),
    alignment: ov.alignment != null ? ov.alignment : (baseStyle.alignment || 'center'),
    maxWidthPct: ov.maxWidthPct != null ? ov.maxWidthPct : (baseStyle.maxWidthPct ?? 88),
    ...(ov.layers != null ? { layers: ov.layers } : {}),
  };
}

export function extractOverridePatch(patch = {}, prevOverrides = DEFAULT_USER_OVERRIDES) {
  const next = { ...prevOverrides };

  if (patch.fontSize !== undefined) {
    next.fontSize = patch.fontSize === null ? null : Math.max(10, Number(patch.fontSize));
  }
  if (patch.textScale !== undefined) {
    next.textScale = patch.textScale === null ? 1 : Math.max(0.4, Math.min(2.0, Number(patch.textScale)));
  }
  if (patch.posX !== undefined) next.posX = patch.posX;
  if (patch.posY !== undefined) next.posY = patch.posY;
  if (patch.position !== undefined) next.position = patch.position;
  if (patch.alignment !== undefined) next.alignment = patch.alignment;
  if (patch.maxWidthPct !== undefined) next.maxWidthPct = patch.maxWidthPct;
  if (patch.layers !== undefined) next.layers = patch.layers;

  return next;
}
