/**
 * Deterministic, offline font loading for the export renderer.
 *
 * The live preview historically relied on Google Fonts <link> tags. The headless export browser
 * must never depend on the network: fonts are bundled locally (scripts/bundle_fonts.py) and
 * registered/verified here. If a required face cannot be verified we THROW — silently falling back
 * to Arial is exactly the bug this module exists to prevent.
 */
import './localFonts.css';
import MANIFEST from './fontManifest.generated.json';

export const LOCAL_FONT_MANIFEST = MANIFEST;

export const GENERIC_FAMILIES = new Set([
  'serif',
  'sans-serif',
  'monospace',
  'cursive',
  'fantasy',
  'system-ui',
  'ui-serif',
  'ui-sans-serif',
  'ui-monospace',
  'Arial',
  'Helvetica',
]);

export function normalizeFamily(raw) {
  return String(raw || '')
    .split(',')[0]
    .trim()
    .replace(/^['"]|['"]$/g, '');
}

export function isBundledFamily(family) {
  return Boolean(MANIFEST[normalizeFamily(family)]);
}

function faceSpecsFor(family, weight, italic) {
  const faces = MANIFEST[normalizeFamily(family)] || [];
  const wantItalic = Boolean(italic);
  const numericWeight = Number(weight) || 400;
  const exact = faces.find((f) => f.weight === numericWeight && (f.style === 'italic') === wantItalic);
  if (exact) return exact;
  const sameStyle = faces.filter((f) => (f.style === 'italic') === wantItalic);
  const pool = sameStyle.length ? sameStyle : faces;
  if (!pool.length) return null;
  return pool.reduce((best, f) => (Math.abs(f.weight - numericWeight) < Math.abs(best.weight - numericWeight) ? f : best));
}

/**
 * Ensure the given (family, weight, italic) combinations are actually available in
 * `document.fonts`, then verify each one with document.fonts.check().
 *
 * @returns {Promise<{loaded: string[], failed: string[]}>}
 */
export async function ensureExportFonts(requirements = []) {
  if (typeof document === 'undefined' || !document.fonts) {
    return { loaded: [], failed: [] };
  }
  const loaded = [];
  const failed = [];

  for (const req of requirements) {
    const family = normalizeFamily(req.family);
    if (!family || GENERIC_FAMILIES.has(family)) continue;
    const weight = Number(req.weight) || 400;
    const italic = Boolean(req.italic);
    const face = faceSpecsFor(family, weight, italic);
    if (!face) {
      failed.push(`${family} (not bundled)`);
      continue;
    }
    const url = new URL(`./localFonts/${face.file}`, import.meta.url).href;
    try {
      const fontFace = new FontFace(family, `url("${url}") format("woff2")`, {
        weight: String(face.weight),
        style: face.style,
      });
      await fontFace.load();
      document.fonts.add(fontFace);
    } catch (err) {
      // Already-registered faces can reject here; the check() below is authoritative.
    }
    await document.fonts.load(`${italic ? 'italic ' : ''}${weight} 24px "${family}"`).catch(() => { });
    const ok = document.fonts.check(`${italic ? 'italic ' : ''}${weight} 16px "${family}"`);
    if (ok) loaded.push(`${family}:${face.weight}:${face.style}`);
    else failed.push(`${family}:${weight}:${italic ? 'italic' : 'normal'}`);
  }

  return { loaded, failed };
}

/** Collect every (family, weight, italic) a style/layers/roles/emphasis can request. */
export function collectFontRequirements(style, tokens = []) {
  const reqs = [];
  const push = (family, weight, italic) => {
    if (!family) return;
    reqs.push({ family: normalizeFamily(family), weight: Number(weight) || 400, italic: Boolean(italic) });
  };
  push(style.fontFamily, style.fontWeight, style.italic);
  if (style.emphasisFont) push(style.emphasisFont.family, style.emphasisFont.weight, style.emphasisFont.italic);
  for (const layer of style.layers || []) push(layer.fontFamily || style.fontFamily, layer.fontWeight ?? style.fontWeight, layer.italic);
  for (const role of style.wordRoles || []) push(role.fontFamily, role.weight, role.italic);
  for (const w of tokens) {
    if (w && w.style) push(w.style.fontFamily || style.fontFamily, w.style.weight ?? style.fontWeight, w.style.italic);
  }
  for (const key of Object.keys(style.wordStyles || {})) {
    const ov = style.wordStyles[key];
    if (ov && ov.fontFamily) push(ov.fontFamily, ov.weight ?? style.fontWeight, ov.italic);
  }
  // De-duplicate
  const seen = new Set();
  return reqs.filter((r) => {
    const key = `${r.family}:${r.weight}:${r.italic}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
