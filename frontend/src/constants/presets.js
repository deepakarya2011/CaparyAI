export { ORIGINAL_TEMPLATES as CAPTION_TEMPLATES, TEMPLATE_CATEGORIES } from '../templates/templateRegistry';

export const LANGUAGE_OPTIONS = [
  { code: 'auto', label: 'Auto-detect language' },
  { code: 'en', label: 'English' },
  { code: 'hi', label: 'Hindi (Devanagari)' },
  { code: 'hinglish', label: 'Hinglish (Hindi → Roman via Gemini)' },
  { code: 'es', label: 'Spanish' },
  { code: 'fr', label: 'French' },
  { code: 'de', label: 'German' },
  { code: 'ja', label: 'Japanese' },
  { code: 'ko', label: 'Korean' },
  { code: 'pt', label: 'Portuguese' },
  { code: 'ar', label: 'Arabic' },
];

export const COLOR_GRADES = [
  { id: 'none', label: 'Natural (None)', cssFilter: 'none' },
  { id: 'cinema', label: 'Cinema Contrast', cssFilter: 'contrast(1.12) saturate(0.92) brightness(0.98)' },
  { id: 'warm', label: 'Warm Sunset', cssFilter: 'sepia(0.16) saturate(1.12)' },
  { id: 'cool', label: 'Cool Teal', cssFilter: 'hue-rotate(10deg) saturate(0.95) contrast(1.06)' },
  { id: 'vivid', label: 'Vivid Pop', cssFilter: 'contrast(1.1) saturate(1.28)' },
  { id: 'noir', label: 'Noir B&W', cssFilter: 'grayscale(1) contrast(1.18)' },
];

export const DEFAULT_MEDIA_EDITS = {
  trimStart: 0,
  trimEnd: 0,
  speed: 1.0,
  rotation: 0,
  flipH: false,
  flipV: false,
  volume: 1.0,
  muted: false,
  colorGrade: 'none',
  clipEffects: [],
  clipTransitions: [],
};

export const DEFAULT_EXPORT_CONFIG = {
  container: 'mp4',
  videoCodec: 'h264',
  audioCodec: 'aac',
  resolution: '1080p',
  fps: '30',
  crf: 20,
  videoBitrate: '',
  audioBitrate: '192k',
  hwAccel: 'auto',
  performance: 'auto',
};
