/**
 * Resolution-independent scaling for CaparyAI v1.
 *
 * Legacy compatibility helpers for thumbnail UI only. Caption composition rendering must use
 * compositionGeometry.js and explicit logical composition dimensions, never container query units.
 */
export const REFERENCE_FRAME_HEIGHT = 1080;

export function pxToCqh(px) {
  const num = Number(px);
  if (!Number.isFinite(num) || num === 0) return '0';
  return `${((num / REFERENCE_FRAME_HEIGHT) * 100).toFixed(4)}cqh`;
}

export function scaleCssPxToCqh(value) {
  if (typeof value !== 'string' || !value.includes('px')) return value;
  return value.replace(/(-?\d*\.?\d+)px/g, (_m, n) => pxToCqh(Number(n)));
}
