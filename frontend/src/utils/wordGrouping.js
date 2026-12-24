/**
 * Deterministic, meaning-aware short word-group caption segmenter (2–5 words).
 */

export const GROUPING_MODES = [
  { id: 'auto', label: 'Auto (2–5 words)' },
  { id: '2', label: '2 words' },
  { id: '3', label: '3 words' },
  { id: '4', label: '4 words' },
  { id: '5', label: '5 words' },
  { id: 'original', label: 'Original sentences' },
];

const CLAUSE_END_RE = /[.,!?;:।]+$/;
const SENTENCE_END_RE = /[.!?।]+$/;
const ASCII_TECH_RE = /^[A-Za-z0-9_./+-]+$/;

function deterministicHash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function normalizeWordsForSegment(seg) {
  const tokens = String(seg.text || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length === 0) return [];

  const start = Number(seg.start || 0);
  const end = Math.max(start + 0.2, Number(seg.end || start + 0.8));

  if (
    Array.isArray(seg.words) &&
    seg.words.length === tokens.length &&
    seg.words.every((w) => w && typeof w.text === 'string')
  ) {
    return seg.words.map((w, idx) => ({
      text: tokens[idx],
      start: Number(w.start ?? start),
      end: Math.max(Number(w.start ?? start) + 0.05, Number(w.end ?? end)),
    }));
  }

  const totalWeight = tokens.reduce((acc, t) => acc + Math.max(2, t.length), 0);
  let cursor = start;
  const span = end - start;
  return tokens.map((tok, idx) => {
    const share = (Math.max(2, tok.length) / totalWeight) * span;
    const wStart = cursor;
    const wEnd = idx === tokens.length - 1 ? end : Math.min(end, cursor + share);
    cursor = wEnd;
    return {
      text: tok,
      start: Number(wStart.toFixed(2)),
      end: Number(Math.max(wStart + 0.05, wEnd).toFixed(2)),
    };
  });
}

function chooseAutoTarget(seedKey, remainingCount) {
  if (remainingCount <= 5) {
    if (remainingCount <= 3) return remainingCount;
    // 4 or 5 words remaining: prefer 2+2 or 3+2 rather than leaving 1 orphan
    return remainingCount === 4 ? 2 : 3;
  }
  // Vary naturally across 2, 3, 4, 5 words deterministically
  const choices = [3, 4, 2, 3, 5, 4, 3, 2];
  return choices[deterministicHash(seedKey) % choices.length];
}

function isTechTermPair(a, b) {
  if (!a || !b) return false;
  const cleanA = a.replace(CLAUSE_END_RE, '');
  const cleanB = b.replace(CLAUSE_END_RE, '');
  if (!ASCII_TECH_RE.test(cleanA) || !ASCII_TECH_RE.test(cleanB)) return false;
  // Keep capitalized/acronym technical phrases like "AI Tool", "React Hook", "VS Code" together
  return /^[A-Z]/.test(cleanA) && /^[A-Z0-9]/.test(cleanB);
}

export function groupSegmentsByWords(rawSegments, mode = 'auto', templateConfig = null) {
  if (!Array.isArray(rawSegments) || rawSegments.length === 0) return [];
  if (mode === 'original') {
    return rawSegments.map((s) => ({ ...s }));
  }

  const fixedSize = ['2', '3', '4', '5'].includes(String(mode)) ? Number(mode) : null;
  const maxCharsBudget = !fixedSize && templateConfig?.maxChars ? Number(templateConfig.maxChars) : null;
  const wordsPerLine = Number(templateConfig?.wordsPerLine || 0);
  const maxWordsCap = wordsPerLine > 0
    ? Math.max(2, Math.min(8, wordsPerLine * Math.max(1, Number(templateConfig?.maxLines || 1))))
    : !fixedSize && templateConfig?.maxLines >= 4 ? 8 : 5;
  const result = [];

  rawSegments.forEach((seg, segIdx) => {
    const words = normalizeWordsForSegment(seg);
    if (words.length === 0) return;

    const origWords =
      Array.isArray(seg.original_words) && seg.original_words.length === words.length
        ? seg.original_words
        : null;

    if (words.length <= (fixedSize || 2)) {
      result.push({
        ...seg,
        words,
      });
      return;
    }

    let cursor = 0;
    let groupIdx = 0;
    while (cursor < words.length) {
      const remaining = words.length - cursor;
      const maxForGroup = fixedSize || chooseAutoTarget(`${seg.id || segIdx}:${groupIdx}:${seg.text}`, remaining);
      let take = Math.min(maxForGroup, remaining);

      // Avoid leaving a 1-word orphan at the end when in auto mode
      if (!fixedSize && remaining - take === 1 && take > 2) {
        take -= 1;
      }

      // Check for punctuation or pause boundary inside [cursor .. cursor + take - 1]
      for (let k = 1; k < take; k += 1) {
        const curWord = words[cursor + k - 1];
        const nextWord = words[cursor + k];
        const pause = (nextWord.start || 0) - (curWord.end || 0);
        if (SENTENCE_END_RE.test(curWord.text) || (k >= 2 && (CLAUSE_END_RE.test(curWord.text) || pause >= 0.35))) {
          take = k;
          break;
        }
      }

      // Avoid splitting an English technical pair right at the boundary if we can include it within maxWordsCap
      if (!fixedSize && cursor + take < words.length && take < maxWordsCap) {
        const lastInGroup = words[cursor + take - 1]?.text;
        const firstInNext = words[cursor + take]?.text;
        if (isTechTermPair(lastInGroup, firstInNext) && (remaining - (take + 1) !== 1)) {
          take += 1;
        }
      }

      // Respect template character budget when provided (keeping at least 2 words unless 1st word exceeds budget)
      if (maxCharsBudget && take > 2) {
        while (take > 2 && words.slice(cursor, cursor + take).map((w) => w.text).join(' ').length > maxCharsBudget) {
          take -= 1;
        }
      }

      // Enforce minimum readable duration (~0.55s) by absorbing 1 more word if available & <= maxWordsCap
      while (
        !fixedSize &&
        take < Math.min(maxWordsCap, remaining) &&
        words[cursor + take - 1].end - words[cursor].start < 0.55
      ) {
        take += 1;
      }

      // Final orphan guard in auto mode: never leave a 1-word trailing fragment
      if (!fixedSize && remaining - take === 1) {
        if (take >= 3) {
          take -= 1;
        } else if (remaining <= maxWordsCap) {
          take = remaining;
        }
      }

      const slice = words.slice(cursor, cursor + take);
      const start = Number(slice[0].start.toFixed(2));
      const end = Number(Math.max(start + 0.25, slice[slice.length - 1].end).toFixed(2));
      const text = slice.map((w) => w.text).join(' ');

      const origSlice = origWords ? origWords.slice(cursor, cursor + take) : null;
      result.push({
        id: `${seg.id || `seg-${segIdx}`}-g${groupIdx}`,
        start,
        end,
        text,
        words: slice,
        ...(origSlice
          ? {
              original_text: origSlice.map((w) => w.text).join(' '),
              original_words: origSlice,
            }
          : {}),
      });

      cursor += take;
      groupIdx += 1;
    }
  });

  return result;
}
