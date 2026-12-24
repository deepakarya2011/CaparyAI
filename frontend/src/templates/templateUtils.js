/**
 * Original CaparyAI Template Utilities.
 */

export function validateCustomTemplateName(raw) {
  const trimmed = String(raw || '').trim();
  if (!trimmed) return 'Template name is required.';
  if (trimmed.length > 32) return 'Template name must be 32 characters or fewer.';
  if (!/^[A-Za-z0-9][A-Za-z0-9 _-]*$/.test(trimmed)) {
    return 'Use letters, numbers, spaces, "-" or "_". Start with a letter or number.';
  }
  return null;
}

export function getWordVisualState(word, idx, currentTime, hasTiming) {
  if (!hasTiming) {
    return idx === 0 ? 'active' : 'upcoming';
  }
  if (currentTime >= word.start && currentTime <= word.end) return 'active';
  if (currentTime < word.start) return 'upcoming';
  return 'past';
}

export function getEffectClassName(effect) {
  switch (effect) {
    case 'glass':
      return 'cap-fx-glass';
    case 'neon':
      return 'cap-fx-neon';
    case 'rgb':
      return 'cap-fx-rgb';
    case 'cyber':
      return 'cap-fx-cyber';
    case 'glitch':
      return 'cap-fx-glitch';
    case 'brutal':
      return 'cap-fx-brutal';
    case 'gradient':
      return 'cap-fx-gradient';
    default:
      return '';
  }
}
