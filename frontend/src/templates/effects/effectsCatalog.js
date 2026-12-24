/**
 * 26 Professional Video & Caption Effects for CaparyAI v1.
 * Independently applicable to selected clips or timeline time ranges.
 */

export const EFFECTS_CATALOG = [
  { id: 'neon-glow', label: 'Neon Glow', category: 'Glow', defaultIntensity: 0.7 },
  { id: 'rgb-split', label: 'RGB Split', category: 'Chromatic', defaultIntensity: 0.6 },
  { id: 'chromatic-aberration', label: 'Chromatic Aberration', category: 'Chromatic', defaultIntensity: 0.55 },
  { id: 'film-grain', label: 'Film Grain', category: 'Film', defaultIntensity: 0.5 },
  { id: 'vhs', label: 'VHS Tape', category: 'Retro', defaultIntensity: 0.65 },
  { id: 'glitch', label: 'Digital Glitch', category: 'Chromatic', defaultIntensity: 0.6 },
  { id: 'blur', label: 'Gaussian Blur', category: 'Blur', defaultIntensity: 0.45 },
  { id: 'motion-blur', label: 'Motion Blur', category: 'Blur', defaultIntensity: 0.5 },
  { id: 'sharpen', label: 'Crisp Sharpen', category: 'Detail', defaultIntensity: 0.6 },
  { id: 'vignette', label: 'Vignette', category: 'Optics', defaultIntensity: 0.65 },
  { id: 'light-leak', label: 'Light Leak', category: 'Film', defaultIntensity: 0.6 },
  { id: 'bloom', label: 'Soft Bloom', category: 'Glow', defaultIntensity: 0.55 },
  { id: 'glow', label: 'Dream Glow', category: 'Glow', defaultIntensity: 0.5 },
  { id: 'flash', label: 'Exposure Flash', category: 'Light', defaultIntensity: 0.7 },
  { id: 'color-grading', label: 'Cinema Color Grade', category: 'Color', defaultIntensity: 0.65 },
  { id: 'duotone', label: 'Duotone', category: 'Color', defaultIntensity: 0.75 },
  { id: 'bw', label: 'Black & White', category: 'Color', defaultIntensity: 1.0 },
  { id: 'vintage-film', label: 'Vintage Film', category: 'Film', defaultIntensity: 0.7 },
  { id: 'noise', label: 'Analog Noise', category: 'Film', defaultIntensity: 0.45 },
  { id: 'pixelation', label: 'Pixelation', category: 'Stylize', defaultIntensity: 0.5 },
  { id: 'shake', label: 'Camera Shake', category: 'Motion', defaultIntensity: 0.55 },
  { id: 'zoom-pulse', label: 'Zoom Pulse', category: 'Motion', defaultIntensity: 0.5 },
  { id: 'spotlight', label: 'Center Spotlight', category: 'Optics', defaultIntensity: 0.7 },
  { id: 'bg-blur', label: 'Background Blur', category: 'Blur', defaultIntensity: 0.6 },
  { id: 'gradient-overlay', label: 'Gradient Overlay', category: 'Color', defaultIntensity: 0.55 },
  { id: 'film-burn', label: 'Film Burn', category: 'Film', defaultIntensity: 0.65 },
];

export function computeActiveVideoFilter(baseGradeCss, activeEffects = []) {
  const filters = [];
  if (baseGradeCss && baseGradeCss !== 'none') filters.push(baseGradeCss);
  for (const fx of activeEffects) {
    const t = Math.max(0.1, Math.min(1, Number(fx.intensity ?? 0.6)));
    switch (fx.id) {
      case 'blur':
      case 'bg-blur':
        filters.push(`blur(${(t * 8).toFixed(1)}px)`);
        break;
      case 'motion-blur':
        filters.push(`blur(${(t * 4).toFixed(1)}px) contrast(${(1 + t * 0.1).toFixed(2)})`);
        break;
      case 'bw':
        filters.push(`grayscale(${t.toFixed(2)}) contrast(${(1 + t * 0.18).toFixed(2)})`);
        break;
      case 'vintage-film':
        filters.push(`sepia(${(t * 0.65).toFixed(2)}) contrast(${(1 + t * 0.12).toFixed(2)}) saturate(${(1 - t * 0.2).toFixed(2)})`);
        break;
      case 'duotone':
        filters.push(`hue-rotate(${Math.round(t * 140)}deg) saturate(${(1.2 + t * 0.5).toFixed(2)}) contrast(1.12)`);
        break;
      case 'color-grading':
        filters.push(`contrast(${(1 + t * 0.18).toFixed(2)}) saturate(${(1 + t * 0.22).toFixed(2)})`);
        break;
      case 'bloom':
      case 'glow':
      case 'neon-glow':
        filters.push(`brightness(${(1 + t * 0.18).toFixed(2)}) saturate(${(1 + t * 0.25).toFixed(2)})`);
        break;
      case 'flash':
        filters.push(`brightness(${(1 + t * 0.55).toFixed(2)})`);
        break;
      case 'sharpen':
        filters.push(`contrast(${(1 + t * 0.22).toFixed(2)})`);
        break;
      case 'vhs':
        filters.push(`saturate(1.25) contrast(1.12) sepia(${(t * 0.18).toFixed(2)})`);
        break;
      case 'rgb-split':
      case 'chromatic-aberration':
      case 'glitch':
        filters.push(`saturate(${(1.15 + t * 0.35).toFixed(2)}) hue-rotate(${Math.round(t * 18)}deg)`);
        break;
      default:
        break;
    }
  }
  return filters.length > 0 ? filters.join(' ') : 'none';
}
