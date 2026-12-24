/**
 * QA: the live editor preview must keep caption proportions constant when the viewport is resized.
 *
 * Servers:  npm --prefix frontend run dev   (Vite, port 5174)
 * Run:      node C:/Users/Deepak/.codegpt/skills/browser-automation/browser.mjs \
 *             http://localhost:5174/qa-preview.html --script ./scripts/qa_preview_viewport.mjs
 */
export default async function run(page, ui) {
  await page.waitForTimeout(2500);
  const measure = () =>
    page.evaluate(() => {
      const frame = document.querySelector('.video-frame');
      const root = document.querySelector('.cap-tpl-root');
      const canvas = document.querySelector('.logical-composition-canvas');
      if (!frame || !root) return { error: 'not mounted' };
      const fr = frame.getBoundingClientRect();
      const rr = root.getBoundingClientRect();
      const cs = getComputedStyle(root);
      const canvasCs = canvas ? getComputedStyle(canvas) : null;
      return {
        viewport: [window.innerWidth, window.innerHeight],
        frame: [Math.round(fr.width), Math.round(fr.height)],
        logicalCanvas: canvas ? [canvas.offsetWidth, canvas.offsetHeight] : null,
        canvasTransform: canvasCs ? canvasCs.transform : null,
        computedFontSize: cs.fontSize,
        inkWidthRatio: Math.round((rr.width / fr.width) * 10000) / 10000,
        inkHeightRatio: Math.round((rr.height / fr.height) * 10000) / 10000,
        topRatio: Math.round(((rr.top - fr.top) / fr.height) * 10000) / 10000,
      };
    });

  const results = {};
  for (const [label, width, height] of [
    ['small', 480, 854],
    ['medium', 760, 1000],
    ['large', 1440, 1200],
  ]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(400);
    results[label] = await measure();
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.screenshot({ path: 'qa_preview_viewport_large.png' });
  const widths = Object.values(results).map((r) => r.inkWidthRatio).filter((v) => typeof v === 'number');
  return { results, widthRatioSpread: widths.length ? Math.max(...widths) - Math.min(...widths) : null };
}
