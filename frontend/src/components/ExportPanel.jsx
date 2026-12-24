import { useEffect, useMemo, useRef, useState } from 'react';
import { Download, Film, FileText, X } from 'lucide-react';
import { cancelJob, downloadSubtitles, listProjectExports, startVideoExportJob, subscribeJobEvents } from '../api/client';
import { DEFAULT_EXPORT_CONFIG } from '../constants/presets';

const COMPAT_VIDEO = {
  mp4: ['h264', 'h265', 'av1'],
  mov: ['h264', 'h265'],
  mkv: ['h264', 'h265', 'vp9', 'av1'],
  webm: ['vp9', 'av1'],
};

const COMPAT_AUDIO = {
  mp4: ['aac', 'mp3', 'none'],
  mov: ['aac', 'mp3', 'none'],
  mkv: ['aac', 'opus', 'mp3', 'none'],
  webm: ['opus', 'none'],
};

const STAGE_LABELS = {
  queued: 'Queued',
  preparing: 'Preparing',
  decoding: 'Decoding',
  initializing_renderer: 'Initializing Renderer & Fonts',
  rendering: 'Caption Rendering',
  validating_frames: 'Frame Validation',
  encoding: 'Video Encoding',
  audio: 'Audio Processing',
  muxing: 'Muxing',
  validating: 'Final Validation',
};

export function ExportPanel({
  open,
  onClose,
  mediaId,
  projectId = null,
  segments,
  captionStyle,
  aspectRatio,
  mediaEdits,
  systemStatus,
}) {
  const [cfg, setCfg] = useState(DEFAULT_EXPORT_CONFIG);
  const [rendering, setRendering] = useState(false);
  const [progress, setProgress] = useState(0);
  const [exportHistory, setExportHistory] = useState([]);

  useEffect(() => {
    if (!open || !projectId) {
      setExportHistory([]);
      return;
    }
    let cancelled = false;
    listProjectExports(projectId)
      .then((d) => { if (!cancelled && Array.isArray(d?.exports)) setExportHistory(d.exports); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [open, projectId, rendering]);
  const [progressText, setProgressText] = useState('');
  const [stageInfo, setStageInfo] = useState({
    stage: 'preparing',
    stageProgress: 0,
    currentFrame: 0,
    totalFrames: 0,
    renderingFps: 0,
    encodingFps: 0,
    initDurationS: 0,
    stageElapsedS: 0,
    elapsedS: 0,
    timeSinceLastFrameS: null,
  });
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');
  const [capabilities, setCapabilities] = useState(null);
  const [connectionState, setConnectionState] = useState('connected');
  const activeJobRef = useRef(null);
  const storageKey = mediaId ? `capary_export_job_${mediaId}` : null;

  const applyJobTelemetry = (ev) => {
    if (ev.connectionState) setConnectionState(ev.connectionState);
    if (typeof ev.progress === 'number') setProgress(ev.progress);
    if (ev.message) setProgressText(ev.message);
    setStageInfo((prev) => ({
      stage: ev.stage || ev.status || prev.stage,
      stageProgress: typeof ev.stage_progress === 'number' ? ev.stage_progress : prev.stageProgress,
      currentFrame: typeof ev.current_frame === 'number' ? ev.current_frame : prev.currentFrame,
      totalFrames: typeof ev.total_frames === 'number' ? ev.total_frames : prev.totalFrames,
      renderingFps: typeof ev.rendering_fps === 'number' ? ev.rendering_fps : prev.renderingFps,
      encodingFps: typeof ev.encoding_fps === 'number' ? ev.encoding_fps : prev.encodingFps,
      initDurationS: typeof ev.init_duration_s === 'number' ? ev.init_duration_s : prev.initDurationS,
      stageElapsedS: typeof ev.stage_elapsed_s === 'number' ? ev.stage_elapsed_s : prev.stageElapsedS,
      elapsedS: typeof ev.elapsed_s === 'number' ? ev.elapsed_s : prev.elapsedS,
      timeSinceLastFrameS: ev.time_since_last_frame_s !== undefined ? ev.time_since_last_frame_s : prev.timeSinceLastFrameS,
    }));
  };

  // Reconnect to any in-flight export job if the panel/page was reopened
  useEffect(() => {
    if (!open || !storageKey || rendering || activeJobRef.current) return;
    let savedId = null;
    try {
      savedId = localStorage.getItem(storageKey);
    } catch {
      savedId = null;
    }
    if (!savedId) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`/api/jobs/${savedId}`);
        if (!res.ok) {
          localStorage.removeItem(storageKey);
          return;
        }
        const st = await res.json();
        if (cancelled) return;
        if (st.status === 'completed' && st.result) {
          localStorage.removeItem(storageKey);
          setStatusMsg(`Exported ${st.result.filename} (${Math.max(1, Math.round(st.result.size_bytes / 1024))} KB)`);
          return;
        }
        if (st.status === 'failed' || st.status === 'cancelled') {
          localStorage.removeItem(storageKey);
          setError(st.error || st.message || 'Previous export failed.');
          return;
        }
        activeJobRef.current = savedId;
        setRendering(true);
        setProgress(st.progress || 0.02);
        setProgressText(st.message || 'Reconnecting to active render...');
        const result = await subscribeJobEvents(savedId, applyJobTelemetry);
        if (!cancelled && result) {
          const a = document.createElement('a');
          a.href = result.download_url;
          a.download = result.filename;
          a.click();
          setStatusMsg(`Exported ${result.filename} (${Math.max(1, Math.round(result.size_bytes / 1024))} KB)`);
        }
      } catch (err) {
        if (!cancelled) setError(err?.message || 'Export failed.');
      } finally {
        try { localStorage.removeItem(storageKey); } catch {}
        activeJobRef.current = null;
        if (!cancelled) {
          setRendering(false);
          setConnectionState('connected');
        }
      }
    })();
    return () => { cancelled = true; };
  }, [open, storageKey]);

  // VERIFIED hardware capability (real test encode/decode on this machine), never inferred from the GPU.
  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    fetch('/api/export/performance/capabilities')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!cancelled) setCapabilities(d); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [open]);

  const compatError = useMemo(() => {
    const vAllowed = COMPAT_VIDEO[cfg.container] || [];
    const aAllowed = COMPAT_AUDIO[cfg.container] || [];
    if (!vAllowed.includes(cfg.videoCodec)) {
      return `${cfg.videoCodec.toUpperCase()} is incompatible with .${cfg.container.toUpperCase()} (use ${vAllowed.join(', ')}).`;
    }
    if (!aAllowed.includes(cfg.audioCodec)) {
      return `${cfg.audioCodec.toUpperCase()} audio is incompatible with .${cfg.container.toUpperCase()} (use ${aAllowed.join(', ')}).`;
    }
    return '';
  }, [cfg]);

  if (!open) return null;

  const encoders = systemStatus?.encoders || {};
  const nvencReady = Boolean(encoders.h264_nvenc || encoders.hevc_nvenc);
  const verifiedNvenc = capabilities?.encoders?.verified_nvenc || {};
  const encoderLabel = capabilities
    ? (verifiedNvenc[cfg.videoCodec === 'h265' ? 'hevc_nvenc' : cfg.videoCodec === 'av1' ? 'av1_nvenc' : 'h264_nvenc']?.available
        ? `NVENC verified (${capabilities?.gpu?.name || 'GPU'})`
        : 'Software (NVENC not verified)')
    : (nvencReady ? 'NVENC advertised' : 'Software');

  const handleContainerChange = (nextContainer) => {
    const vAllowed = COMPAT_VIDEO[nextContainer] || ['h264'];
    const aAllowed = COMPAT_AUDIO[nextContainer] || ['aac'];
    setCfg((prev) => ({
      ...prev,
      container: nextContainer,
      videoCodec: vAllowed.includes(prev.videoCodec) ? prev.videoCodec : vAllowed[0],
      audioCodec: aAllowed.includes(prev.audioCodec) ? prev.audioCodec : aAllowed[0],
    }));
  };

  const handleVideoExport = async () => {
    if (!mediaId || rendering || compatError) return;
    setRendering(true);
    setProgress(0.02);
    setProgressText(`Starting ${cfg.container.toUpperCase()} render...`);
    setError('');
    setStatusMsg('');
    try {
      const { job_id: jobId } = await startVideoExportJob({
        mediaId,
        projectId,
        segments,
        style: captionStyle,
        aspectRatio,
        container: cfg.container,
        videoCodec: cfg.videoCodec,
        audioCodec: cfg.audioCodec,
        resolution: cfg.resolution,
        fps: cfg.fps,
        crf: cfg.crf,
        videoBitrate: cfg.videoBitrate,
        audioBitrate: cfg.audioBitrate,
        hwAccel: cfg.hwAccel,
        mediaEdits,
        performance: cfg.performance,
      });
      activeJobRef.current = jobId;
      if (storageKey) {
        try { localStorage.setItem(storageKey, jobId); } catch {}
      }
      setConnectionState('connected');
      const result = await subscribeJobEvents(jobId, applyJobTelemetry);
      const a = document.createElement('a');
      a.href = result.download_url;
      a.download = result.filename;
      a.click();
      setStatusMsg(`Exported ${result.filename} (${Math.max(1, Math.round(result.size_bytes / 1024))} KB)`);
    } catch (err) {
      setError(err.message);
    } finally {
      if (storageKey) {
        try { localStorage.removeItem(storageKey); } catch {}
      }
      activeJobRef.current = null;
      setConnectionState('connected');
      setRendering(false);
    }
  };

  const handleCancelRender = async () => {
    if (activeJobRef.current) {
      await cancelJob(activeJobRef.current).catch(() => {});
    }
  };

  const handleSubExport = async (fmt) => {
    setError('');
    setStatusMsg('');
    try {
      const res = await downloadSubtitles(fmt, segments, captionStyle);
      setStatusMsg(`Downloaded ${res.filename} (${res.sizeBytes} bytes)`);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="modal-backdrop" onClick={rendering ? undefined : onClose}>
      <div className="modal-panel" style={{ maxWidth: 640 }} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Export Video &amp; Subtitles</h2>
          <button type="button" className="btn btn-sm" onClick={onClose} disabled={rendering}><X size={14} /></button>
        </div>

        <div className="glass-card" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          <label className="muted">
            Format (Container)
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.container}
              onChange={(e) => handleContainerChange(e.target.value)}
            >
              <option value="mp4">MP4 (.mp4)</option>
              <option value="mkv">MKV (.mkv)</option>
              <option value="mov">MOV (.mov)</option>
              <option value="webm">WebM (.webm)</option>
            </select>
          </label>

          <label className="muted">
            Resolution
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.resolution}
              onChange={(e) => setCfg((p) => ({ ...p, resolution: e.target.value }))}
            >
              <option value="original">Original Resolution</option>
              <option value="480p">480p SD</option>
              <option value="720p">720p HD</option>
              <option value="1080p">1080p Full HD</option>
              <option value="1440p">1440p QHD</option>
              <option value="2160p">2160p 4K UHD</option>
            </select>
          </label>

          <label className="muted">
            Frame Rate (FPS)
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.fps}
              onChange={(e) => setCfg((p) => ({ ...p, fps: e.target.value }))}
            >
              <option value="original">Original FPS</option>
              <option value="24">24 FPS (Cinema)</option>
              <option value="25">25 FPS (PAL)</option>
              <option value="30">30 FPS (Standard)</option>
              <option value="50">50 FPS</option>
              <option value="60">60 FPS (Smooth)</option>
            </select>
          </label>

          <label className="muted">
            Video Codec
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.videoCodec}
              onChange={(e) => setCfg((p) => ({ ...p, videoCodec: e.target.value }))}
            >
              <option value="h264">H.264 (AVC)</option>
              <option value="h265">H.265 (HEVC)</option>
              <option value="vp9">VP9</option>
              <option value="av1">AV1</option>
            </select>
          </label>

          <label className="muted">
            Quality Preset (CRF)
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.crf}
              onChange={(e) => setCfg((p) => ({ ...p, crf: Number(e.target.value) }))}
            >
              <option value={17}>Ultra Quality (CRF 17)</option>
              <option value={20}>High Quality (CRF 20)</option>
              <option value={24}>Balanced (CRF 24)</option>
              <option value={28}>Compact Size (CRF 28)</option>
            </select>
          </label>

          <label className="muted">
            Encoder Hardware
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.hwAccel}
              onChange={(e) => setCfg((p) => ({ ...p, hwAccel: e.target.value }))}
            >
              <option value="auto">{nvencReady ? 'Auto (NVIDIA NVENC)' : 'Auto (CPU Fallback)'}</option>
              <option value="cpu">CPU Software Encoding</option>
            </select>
          </label>

          <label className="muted">
            Export Performance
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.performance}
              onChange={(e) => setCfg((p) => ({ ...p, performance: e.target.value }))}
              aria-label="Export Performance"
            >
              <option value="auto">Auto (Balanced)</option>
              <option value="fast">Fast</option>
              <option value="balanced">Balanced</option>
              <option value="quality">High Quality</option>
            </select>
          </label>

          <label className="muted">
            Audio Codec
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              value={cfg.audioCodec}
              onChange={(e) => setCfg((p) => ({ ...p, audioCodec: e.target.value }))}
            >
              <option value="aac">AAC</option>
              <option value="opus">Opus</option>
              <option value="mp3">MP3</option>
              <option value="none">No Audio (Mute)</option>
            </select>
          </label>

          <label className="muted">
            Audio Bitrate
            <select
              className="select-input"
              style={{ width: '100%', marginTop: 3 }}
              disabled={cfg.audioCodec === 'none'}
              value={cfg.audioBitrate}
              onChange={(e) => setCfg((p) => ({ ...p, audioBitrate: e.target.value }))}
            >
              <option value="128k">128 kbps</option>
              <option value="192k">192 kbps</option>
              <option value="320k">320 kbps</option>
            </select>
          </label>
        </div>

        <div className="muted" style={{ fontSize: '0.78rem' }}>
          Output Summary: <strong>.{cfg.container.toUpperCase()}</strong> · {cfg.resolution} · {cfg.fps === 'original' ? 'Original FPS' : `${cfg.fps} FPS`} · {cfg.videoCodec.toUpperCase()} (CRF {cfg.crf}) · {cfg.audioCodec === 'none' ? 'Muted' : `${cfg.audioCodec.toUpperCase()} ${cfg.audioBitrate}`}
        </div>
        <div className="muted" style={{ fontSize: '0.76rem' }} data-encoder-verified={String(Boolean(verifiedNvenc && Object.values(verifiedNvenc).some((v) => v?.available)))}>
          Encoder: <strong>{encoderLabel}</strong>
          {capabilities?.hardware_composite && ` · GPU caption composite: ${capabilities.hardware_composite.available ? 'yes' : 'no (CPU composite)'}`}
        </div>

        {compatError && <div className="alert-banner">{compatError}</div>}

        {mediaId && (
          <button
            type="button"
            className="btn btn-primary"
            disabled={rendering || Boolean(compatError) || segments.length === 0}
            onClick={handleVideoExport}
          >
            <Film size={16} />
            {rendering ? `${progressText} (${Math.round(progress * 100)}%)` : `Render & Download ${cfg.container.toUpperCase()}`}
          </button>
        )}

        {rendering && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="muted" style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.75rem', flexWrap: 'wrap', gap: 4 }}>
              <span>
                Stage: <strong>{STAGE_LABELS[stageInfo.stage] || stageInfo.stage}</strong> ({Math.round((stageInfo.stageProgress || 0) * 100)}%)
                {stageInfo.stageElapsedS > 0 ? ` · ${stageInfo.stageElapsedS.toFixed(1)}s` : ''}
                {connectionState === 'reconnecting' && ' · Reconnecting...'}
              </span>
              <span>
                {stageInfo.totalFrames > 0 ? `${stageInfo.currentFrame}/${stageInfo.totalFrames} frames` : ''}
                {stageInfo.stage === 'rendering' && stageInfo.renderingFps > 0 ? ` · ${stageInfo.renderingFps.toFixed(1)} fps` : ''}
                {stageInfo.stage === 'encoding' && stageInfo.encodingFps > 0 ? ` · ${stageInfo.encodingFps.toFixed(1)} fps` : ''}
                {stageInfo.timeSinceLastFrameS !== null ? ` · last frame ${stageInfo.timeSinceLastFrameS.toFixed(1)}s ago` : ''}
                {stageInfo.elapsedS > 0 ? ` · total ${stageInfo.elapsedS.toFixed(1)}s` : ''}
              </span>
            </div>
            {stageInfo.initDurationS > 0 && (
              <div className="muted" style={{ fontSize: '0.7rem' }}>
                Renderer init: {stageInfo.initDurationS.toFixed(1)}s
              </div>
            )}
            <div style={{ height: 8, borderRadius: 999, background: 'rgba(148,163,184,0.2)', overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${Math.round(progress * 100)}%`, background: 'var(--accent-gradient)', transition: 'width 0.2s ease' }} />
            </div>
            <button type="button" className="btn btn-sm" onClick={handleCancelRender}>Cancel Render</button>
          </div>
        )}

        <div style={{ display: 'flex', gap: 8 }}>
          {['srt', 'vtt', 'ass', 'txt'].map((fmt) => (
            <button
              key={fmt}
              type="button"
              className="btn"
              style={{ flex: 1, justifyContent: 'center' }}
              disabled={rendering || segments.length === 0}
              onClick={() => handleSubExport(fmt)}
            >
              <FileText size={14} />
              .{fmt.toUpperCase()}
              <Download size={12} />
            </button>
          ))}
        </div>

        {statusMsg && <div className="pill-status" style={{ justifyContent: 'center' }}>{statusMsg}</div>}

        {projectId && exportHistory.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
            <div style={{ fontSize: '0.78rem', fontWeight: 600, color: '#5eead4' }}>Export History</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 130, overflowY: 'auto' }}>
              {exportHistory.map((ex) => (
                <div
                  key={ex.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    fontSize: '0.74rem',
                    padding: '6px 8px',
                    borderRadius: 6,
                    background: '#070e0d',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 260 }}>
                    {ex.filename}
                  </span>
                  <span className="muted">
                    {ex.resolution} · {ex.fps} fps · {String(ex.container || 'mp4').toUpperCase()}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
        {error && (
          <div className="alert-banner" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <span>{error}</span>
            <button type="button" className="btn btn-sm" onClick={handleVideoExport} disabled={rendering}>Retry</button>
          </div>
        )}
      </div>
    </div>
  );
}
