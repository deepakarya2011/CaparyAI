import { useEffect, useRef, useState } from 'react';

/**
 * Isolates the per-frame clock so playback does NOT re-render the editor.
 *
 * `VideoStage` used to receive `currentTime` from App state, which was updated on every `timeupdate`
 * (~4 Hz) and on seeks — and that re-rendered the transcript, timeline, drawer and stage. Worse, the
 * caption word state (`getWordVisualState`) needs a per-frame clock for karaoke/animations.
 *
 * This component subscribes to the video element's own frame callbacks (requestVideoFrameCallback, rAF
 * fallback) and re-renders ONLY itself (the caption layer) at the video's frame rate. Everything else in
 * the editor renders at the throttled committed rate.
 */
export function LiveCaptionLayer({
  videoRef,
  committedTime,
  isPlaying,
  activeSegment,
  render,
}) {
  const [liveTime, setLiveTime] = useState(committedTime || 0);
  const rafRef = useRef(null);
  const rvfcRef = useRef(null);

  // Keep the caption clock honest when paused / seeking (committed time is authoritative then).
  useEffect(() => {
    if (!isPlaying) setLiveTime(committedTime || 0);
  }, [committedTime, isPlaying]);

  useEffect(() => {
    const el = videoRef.current;
    if (!el || !isPlaying) return undefined;

    const onFrame = (now, metadata) => {
      const t = metadata && typeof metadata.mediaTime === 'number' ? metadata.mediaTime : el.currentTime;
      setLiveTime((prev) => (Math.abs(prev - t) > 0.001 ? t : prev));
      if (!el.paused) rvfcRef.current = el.requestVideoFrameCallback(onFrame);
    };
    const onRaf = () => {
      setLiveTime(el.currentTime);
      if (!el.paused) rafRef.current = requestAnimationFrame(onRaf);
    };
    if (typeof el.requestVideoFrameCallback === 'function') {
      rvfcRef.current = el.requestVideoFrameCallback(onFrame);
    } else {
      rafRef.current = requestAnimationFrame(onRaf);
    }
    return () => {
      if (rvfcRef.current != null && el.cancelVideoFrameCallback) el.cancelVideoFrameCallback(rvfcRef.current);
      if (rafRef.current != null) cancelAnimationFrame(rafRef.current);
      rvfcRef.current = null;
      rafRef.current = null;
    };
  }, [videoRef, isPlaying]);

  // Segment selection uses the committed clock while playing (cheap) but the live clock when paused
  // for scrubbing precision.
  const time = isPlaying ? liveTime : committedTime || 0;
  return render(time, activeSegment);
}
