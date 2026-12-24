import { useEffect, useMemo, useRef, useState } from 'react';

/**
 * Playback clock for the live editor.
 *
 * The old implementation used `<video onTimeUpdate>` -> `setCurrentTime` in App. `timeupdate` fires
 * ~4x/second and every one of those updates re-rendered the WHOLE editor (transcript, timeline, caption
 * drawer, export panel...) — on a 4K project that is the "editor stutters while playing" problem.
 *
 * This hook splits the clock in two:
 *   - `committedTime`  React state, updated on a fixed throttle (~4 Hz) and on seek/pause/segment
 *                      changes. Everything that is expensive to re-render reads this.
 *   - `liveTime`       a ref, updated every display frame from `requestVideoFrameCallback` (or rAF
 *                      fallback). The caption overlay reads it in its own rAF-driven child component,
 *                      so word karaoke/animations stay in sync at the video's own frame rate without
 *                      React re-rendering the editor.
 *
 * Returns the accessor refs plus current committed state.
 */
export function usePlaybackClock(videoRef, { throttleMs = 250 } = {}) {
  const liveTimeRef = useRef(0);
  const committedRef = useRef(0);
  const [committedTime, setCommittedTime] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const lastCommitRef = useRef(0);
  const rvfcIdRef = useRef(null);
  const rafIdRef = useRef(null);

  const commit = (t, force = false) => {
    const now = typeof performance !== 'undefined' ? performance.now() : Date.now();
    if (!force && now - lastCommitRef.current < throttleMs) return;
    lastCommitRef.current = now;
    committedRef.current = t;
    setCommittedTime(t);
  };

  useEffect(() => {
    const el = videoRef.current;
    if (!el) return undefined;

    const readTime = (source) => {
      const t = typeof source === 'number' ? source : el.currentTime;
      if (Number.isFinite(t)) {
        liveTimeRef.current = t;
        commit(t);
      }
    };

    const onFrame = (now, metadata) => {
      readTime(el.currentTime);
      if (metadata && typeof metadata.mediaTime === 'number') liveTimeRef.current = metadata.mediaTime;
      if (!el.paused) rvfcIdRef.current = el.requestVideoFrameCallback(onFrame);
    };

    const onRaf = () => {
      readTime(el.currentTime);
      if (!el.paused) rafIdRef.current = requestAnimationFrame(onRaf);
    };

    const stopLoop = () => {
      if (rvfcIdRef.current != null && el.cancelVideoFrameCallback) {
        el.cancelVideoFrameCallback(rvfcIdRef.current);
        rvfcIdRef.current = null;
      }
      if (rafIdRef.current != null) {
        cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
    };

    const startLoop = () => {
      stopLoop();
      if (typeof el.requestVideoFrameCallback === 'function') {
        rvfcIdRef.current = el.requestVideoFrameCallback(onFrame);
      } else {
        rafIdRef.current = requestAnimationFrame(onRaf);
      }
    };

    const onPlay = () => {
      setIsPlaying(true);
      startLoop();
    };
    const onPause = () => {
      setIsPlaying(false);
      stopLoop();
      readTime(el.currentTime);
      commit(el.currentTime, true);
    };
    const onSeeking = () => {
      readTime(el.currentTime);
      commit(el.currentTime, true);
    };
    const onEnded = () => {
      setIsPlaying(false);
      stopLoop();
      commit(el.currentTime, true);
    };
    const onLoaded = () => readTime(el.currentTime);

    el.addEventListener('play', onPlay);
    el.addEventListener('pause', onPause);
    el.addEventListener('seeking', onSeeking);
    el.addEventListener('seeked', onSeeking);
    el.addEventListener('ended', onEnded);
    el.addEventListener('loadedmetadata', onLoaded);
    el.addEventListener('timeupdate', onLoaded); // fallback signal, throttled by commit()
    if (!el.paused) {
      setIsPlaying(true);
      startLoop();
    }
    return () => {
      stopLoop();
      el.removeEventListener('play', onPlay);
      el.removeEventListener('pause', onPause);
      el.removeEventListener('seeking', onSeeking);
      el.removeEventListener('seeked', onSeeking);
      el.removeEventListener('ended', onEnded);
      el.removeEventListener('loadedmetadata', onLoaded);
      el.removeEventListener('timeupdate', onLoaded);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoRef.current]);

  const seek = (t) => {
    const el = videoRef.current;
    liveTimeRef.current = t;
    committedRef.current = t;
    lastCommitRef.current = performance.now();
    setCommittedTime(t);
    if (el && Number.isFinite(t)) el.currentTime = t;
  };

  const toggle = (forceState) => {
    const el = videoRef.current;
    if (!el) return;
    const shouldPlay = typeof forceState === 'boolean' ? forceState : el.paused;
    if (shouldPlay) void el.play();
    else el.pause();
  };

  /**
   * Advance a SEGMENT's progress within the timeline (speed-adjusted). Frames keep arriving at the
   * video's own rate; the timeline position is derived from the element clock.
   */
  const timelineTime = useMemo(() => ({ liveRef: liveTimeRef, committed: committedTime }), [committedTime]);

  return { liveTimeRef, committedTime, isPlaying, seek, toggle, timelineTime };
}
