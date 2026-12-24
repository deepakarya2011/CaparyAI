"""Server-side Hindi (Devanagari) to Roman Hinglish conversion via Gemini API with batching and retries."""
from __future__ import annotations

import concurrent.futures
import json
import threading
import time
from typing import Any

from app.config import get_gemini_api_key, get_gemini_model

BATCH_SIZE = 25
REQUEST_TIMEOUT_SEC = 45.0
RETRY_DELAYS_SEC = (0.5, 1.5)
_HINGLISH_CACHE_LOCK = threading.Lock()
_HINGLISH_CACHE: dict[str, str] = {}


class HinglishError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retryable = retryable


def _classify_error(exc: Exception) -> HinglishError:
    if isinstance(exc, HinglishError):
        return exc
    if isinstance(exc, (TimeoutError, concurrent.futures.TimeoutError)):
        return HinglishError(504, "upstream_timeout", "Gemini API request timed out.", retryable=True)
    msg = str(exc).lower()
    if any(tok in msg for tok in ("401", "403", "api_key_invalid", "api key not valid", "unauthenticated")):
        return HinglishError(401, "auth_failed", "Invalid Gemini API key.", retryable=False)
    if any(tok in msg for tok in ("429", "quota", "rate limit", "resource_exhausted")):
        return HinglishError(429, "rate_limited", "Gemini API rate limit or quota exceeded.", retryable=True)
    if any(tok in msg for tok in ("500", "502", "503", "504", "timeout", "unavailable", "connection")):
        return HinglishError(502, "upstream_transient", "Gemini API temporarily unavailable.", retryable=True)
    return HinglishError(502, "upstream_error", f"Gemini conversion failed: {exc}", retryable=False)


def _sync_words_to_text(orig: dict[str, Any], new_text: str) -> list[dict[str, Any]]:
    """Map converted Hinglish text onto timed word entries so preview & karaoke stay in sync."""
    tokens = [t for t in new_text.split() if t]
    orig_words = orig.get("words") or []
    if not tokens:
        return []
    if len(tokens) == len(orig_words) and orig_words:
        return [
            {"text": tok, "start": orig_words[i]["start"], "end": orig_words[i]["end"]}
            for i, tok in enumerate(tokens)
        ]
    if orig_words:
        # Proportionally map converted tokens onto existing timed words (preserving pauses & real speech span)
        n_orig = len(orig_words)
        n_tok = len(tokens)
        mapped: list[dict[str, Any]] = []
        for i, tok in enumerate(tokens):
            lo = (i / n_tok) * n_orig
            hi = ((i + 1) / n_tok) * n_orig
            i0 = min(n_orig - 1, int(lo))
            i1 = min(n_orig - 1, max(i0, int(hi - 1e-6)))
            w0_s = float(orig_words[i0]["start"])
            w0_e = float(orig_words[i0]["end"])
            w1_s = float(orig_words[i1]["start"])
            w1_e = float(orig_words[i1]["end"])
            frac_lo = lo - i0
            frac_hi = hi - i1
            ws = w0_s + max(0.0, min(1.0, frac_lo)) * max(0.0, w0_e - w0_s)
            we = w1_s + max(0.0, min(1.0, frac_hi)) * max(0.0, w1_e - w1_s)
            if we <= ws:
                we = ws + 0.04
            mapped.append({"text": tok, "start": round(ws, 3), "end": round(we, 3)})
        return mapped
    seg_start = float(orig.get("start", 0.0))
    seg_end = max(seg_start + 0.05, float(orig.get("end", seg_start + 1.0)))
    step = (seg_end - seg_start) / len(tokens)
    return [
        {
            "text": tok,
            "start": round(seg_start + i * step, 3),
            "end": round(seg_start + (i + 1) * step, 3),
        }
        for i, tok in enumerate(tokens)
    ]


def _convert_batch(
    client: Any,
    model: str,
    batch: list[dict[str, Any]],
    context_before: list[str],
    context_after: list[str],
) -> list[dict[str, Any]]:
    from google.genai import types
    from pydantic import BaseModel

    class SegmentItem(BaseModel):
        id: str
        text: str

    payload = [{"id": str(s["id"]), "text": str(s["text"])} for s in batch]
    prompt = (
        "Convert Hindi (Devanagari) caption segments into natural conversational Roman Hinglish.\n"
        "Rules:\n"
        "1. Do NOT translate Hindi into English — transliterate Hindi into natural Roman Hinglish.\n"
        "2. Keep English words, brand names, technical terms, acronyms, and numbers in English.\n"
        "3. Return every segment with the exact same 'id' in the exact same order.\n"
        "4. Preserve punctuation and meaning without omitting or adding sentences.\n"
        f"Context before (read-only): {json.dumps(context_before, ensure_ascii=False)}\n"
        f"Context after (read-only): {json.dumps(context_after, ensure_ascii=False)}\n"
        f"Segments: {json.dumps(payload, ensure_ascii=False)}"
    )

    last_err: HinglishError | None = None
    for attempt in range(1 + len(RETRY_DELAYS_SEC)):
        try:
            def _call() -> Any:
                return client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0,
                        response_mime_type="application/json",
                        response_schema=list[SegmentItem],
                    ),
                )

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(_call)
                resp = fut.result(timeout=REQUEST_TIMEOUT_SEC)
            parsed = json.loads(resp.text or "null")
            if not isinstance(parsed, list) or len(parsed) != len(batch):
                raise HinglishError(502, "invalid_output", "Gemini returned mismatched segment count.", retryable=True)
            by_id = {str(item["id"]): str(item["text"]).strip() for item in parsed if isinstance(item, dict)}
            out: list[dict[str, Any]] = []
            for orig in batch:
                sid = str(orig["id"])
                converted_text = by_id.get(sid, str(orig["text"]))
                out.append({
                    **orig,
                    "original_text": orig.get("original_text") or orig["text"],
                    "original_words": orig.get("original_words") or orig.get("words") or [],
                    "text": converted_text,
                    "words": _sync_words_to_text(orig, converted_text),
                })
            return out
        except Exception as exc:
            err = _classify_error(exc)
            last_err = err
            if not err.retryable or attempt >= len(RETRY_DELAYS_SEC):
                raise err from exc
            time.sleep(RETRY_DELAYS_SEC[attempt])

    assert last_err is not None
    raise last_err


def convert_segments_to_hinglish(
    segments: list[dict[str, Any]],
    *,
    cancel_event: Any = None,
    progress_cb: Any = None,
) -> list[dict[str, Any]]:
    if not segments:
        return []

    # Cache hit check for deterministic Devanagari -> Roman Hinglish conversions
    global _HINGLISH_CACHE
    uncached_indices: list[int] = []
    cached_texts: dict[int, str] = {}
    with _HINGLISH_CACHE_LOCK:
        for i, seg in enumerate(segments):
            k = str(seg.get("text") or "").strip()
            if k in _HINGLISH_CACHE:
                cached_texts[i] = _HINGLISH_CACHE[k]
            else:
                uncached_indices.append(i)

    if not uncached_indices:
        return [
            {
                **orig,
                "original_text": orig.get("original_text") or orig["text"],
                "original_words": orig.get("original_words") or orig.get("words") or [],
                "text": cached_texts[i],
                "words": _sync_words_to_text(orig, cached_texts[i]),
            }
            for i, orig in enumerate(segments)
        ]

    api_key = get_gemini_api_key()
    if not api_key:
        raise HinglishError(
            503,
            "key_missing",
            "GEMINI_API_KEY is not configured in .env on the backend.",
            retryable=False,
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=45_000))
    model = get_gemini_model()

    to_convert = [segments[i] for i in uncached_indices]
    converted_uncached: list[dict[str, Any]] = []
    total_batches = max(1, (len(to_convert) + BATCH_SIZE - 1) // BATCH_SIZE)
    for b_idx, start in enumerate(range(0, len(to_convert), BATCH_SIZE), start=1):
        if cancel_event is not None and cancel_event.is_set():
            raise HinglishError(499, "cancelled", "Hinglish conversion cancelled.", retryable=False)
        if progress_cb is not None:
            progress_cb(b_idx - 1, total_batches)
        end = min(len(to_convert), start + BATCH_SIZE)
        batch = to_convert[start:end]
        ctx_before = [str(s["text"]) for s in to_convert[max(0, start - 2) : start]]
        ctx_after = [str(s["text"]) for s in to_convert[end : min(len(to_convert), end + 2)]]
        converted_uncached.extend(_convert_batch(client, model, batch, ctx_before, ctx_after))
        if progress_cb is not None:
            progress_cb(b_idx, total_batches)

    with _HINGLISH_CACHE_LOCK:
        if len(_HINGLISH_CACHE) > 512:
            _HINGLISH_CACHE.clear()
        for orig, conv in zip(to_convert, converted_uncached):
            k = str(orig.get("text") or "").strip()
            if k:
                _HINGLISH_CACHE[k] = conv["text"]

    by_idx = {idx: conv for idx, conv in zip(uncached_indices, converted_uncached)}
    results: list[dict[str, Any]] = []
    for i, orig in enumerate(segments):
        if i in by_idx:
            results.append(by_idx[i])
        else:
            ct = cached_texts[i]
            results.append({
                **orig,
                "original_text": orig.get("original_text") or orig["text"],
                "original_words": orig.get("original_words") or orig.get("words") or [],
                "text": ct,
                "words": _sync_words_to_text(orig, ct),
            })
    return results
