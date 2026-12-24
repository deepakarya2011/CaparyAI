/**
 * 20 Professional Clip-to-Clip Transitions for CaparyAI v1.
 * Applied strictly between selected clips/splits, never forced globally.
 */

export const TRANSITIONS_CATALOG = [
  { id: 'zoom-in', label: 'Zoom In', defaultDuration: 0.35, defaultDirection: 'in' },
  { id: 'zoom-out', label: 'Zoom Out', defaultDuration: 0.35, defaultDirection: 'out' },
  { id: 'whip-pan', label: 'Whip Pan', defaultDuration: 0.28, defaultDirection: 'left' },
  { id: 'swipe-left', label: 'Swipe Left', defaultDuration: 0.32, defaultDirection: 'left' },
  { id: 'swipe-right', label: 'Swipe Right', defaultDuration: 0.32, defaultDirection: 'right' },
  { id: 'vertical-swipe', label: 'Vertical Swipe', defaultDuration: 0.32, defaultDirection: 'up' },
  { id: 'blur', label: 'Blur Transition', defaultDuration: 0.35, defaultDirection: 'in' },
  { id: 'flash', label: 'Flash Cut', defaultDuration: 0.22, defaultDirection: 'in' },
  { id: 'glitch', label: 'Glitch Cut', defaultDuration: 0.25, defaultDirection: 'in' },
  { id: 'rgb', label: 'RGB Shift', defaultDuration: 0.28, defaultDirection: 'left' },
  { id: 'spin', label: 'Spin', defaultDuration: 0.4, defaultDirection: 'right' },
  { id: 'push', label: 'Push', defaultDuration: 0.35, defaultDirection: 'left' },
  { id: 'pull', label: 'Pull', defaultDuration: 0.35, defaultDirection: 'right' },
  { id: 'cross-dissolve', label: 'Cross Dissolve', defaultDuration: 0.45, defaultDirection: 'in' },
  { id: 'film-burn', label: 'Film Burn', defaultDuration: 0.45, defaultDirection: 'in' },
  { id: 'light-leak', label: 'Light Leak', defaultDuration: 0.4, defaultDirection: 'in' },
  { id: 'mask-wipe', label: 'Mask Wipe', defaultDuration: 0.38, defaultDirection: 'left' },
  { id: 'split', label: 'Split Reveal', defaultDuration: 0.36, defaultDirection: 'out' },
  { id: 'shake', label: 'Impact Shake', defaultDuration: 0.26, defaultDirection: 'in' },
  { id: 'shape-wipe', label: 'Shape Wipe', defaultDuration: 0.4, defaultDirection: 'in' },
];

export const TRANSITION_EASE_OPTIONS = ['ease-out', 'ease-in-out', 'linear', 'cubic-snap'];
export const TRANSITION_DIRECTION_OPTIONS = ['left', 'right', 'up', 'down', 'in', 'out'];
