import { useEffect, useMemo, useRef, useState } from 'react';
import { AudioLines, Clapperboard, Film, FlipHorizontal, FlipVertical, Palette, Proportions, RotateCw, Upload, Volume2, VolumeX } from 'lucide-react';
import { COLOR_GRADES } from '../constants/presets';

export const VIDEO_TOOLS = [
  { id: 'shots', label: 'Shots', Icon: Film },
  { id: 'media', label: 'Media', Icon: Clapperboard },
  { id: 'audio', label: 'Audio', Icon: AudioLines },
  { id: 'ratio', label: 'Ratio', Icon: Proportions },
  { id: 'color', label: 'Color', Icon: Palette },
];

export function VideoToolRail({ activeTool, onSelectTool }) {
  return (
    <aside className="tool-rail" aria-label="Video Tools">
      {VIDEO_TOOLS.map(({ id, label, Icon }) => (
        <button
          key={id}
          type="button"
          className={`rail-btn ${activeTool === id ? 'active' : ''}`}
          onClick={() => onSelectTool(id)}
          title={label}
        >
          <Icon size={17} />
          <span>{label}</span>
        </button>
      ))}
    </aside>
  );
}

export function VideoLeftPane({
  activeTool,
  project,
  segments,
  currentTime,
  aspectRatio,
  mediaEdits,
  onSelectTime,
  onAspectRatioChange,
  onUpdateEdits,
  onResetEdits,
  onReplaceVideo,
}) {
  const [maxShotSec, setMaxShotSec] = useState(4.0);
  const [thumbs, setThumbs] = useState({});
  const replaceRef = useRef(null);

  const shots = useMemo(() => {
    if (segments.length === 0) {
      return [{ id: 'shot-1', index: 1, start: 0, end: project.duration || 4, text: project.filename }];
    }
    const grouped = [];
    let cur = null;
    for (const seg of segments) {
      if (!cur) {
        cur = { id: `shot-${grouped.length + 1}`, index: grouped.length + 1, start: seg.start, end: seg.end, text: seg.text };
      } else if (seg.end - cur.start <= maxShotSec) {
        cur.end = seg.end;
        cur.text = `${cur.text} ${seg.text}`.trim();
      } else {
        grouped.push(cur);
        cur = { id: `shot-${grouped.length + 1}`, index: grouped.length + 1, start: seg.start, end: seg.end, text: seg.text };
      }
    }
    if (cur) grouped.push(cur);
    return grouped;
  }, [segments, maxShotSec, project.duration, project.filename]);

  // Capture real video thumbnails via hidden <video> + <canvas>.
  // Thumbnails use the lightweight editing proxy when one exists: seeking a 4K original 20 times is
  // exactly what made shot cards stall on import. The proxy is 720p/540p and keyframe-aligned.
  useEffect(() => {
    const src =
      project.previewUrl && project.proxy?.tier && project.proxy.tier !== 'original' && project.proxy.ready
        ? project.previewUrl
        : project.streamUrl;
    if (!src || shots.length === 0) return;
    let cancelled = false;
    const video = document.createElement('video');
    video.src = src;
    video.muted = true;
    video.preload = 'auto';

    const captureAll = async () => {
      await new Promise((res) => { video.onloadeddata = res; video.onerror = res; });
      const canvas = document.createElement('canvas');
      canvas.width = 112;
      canvas.height = 152;
      const ctx = canvas.getContext('2d');
      const nextThumbs = {};
      for (const sh of shots.slice(0, 20)) {
        if (cancelled) return;
        video.currentTime = Math.min(sh.start + 0.05, video.duration || sh.start);
        await new Promise((res) => { video.onseeked = res; setTimeout(res, 300); });
        if (ctx && video.videoWidth > 0) {
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          try {
            nextThumbs[sh.id] = canvas.toDataURL('image/jpeg', 0.7);
          } catch {
            // ignore tainted canvas
          }
        }
      }
      if (!cancelled) setThumbs(nextThumbs);
    };
    void captureAll();
    return () => { cancelled = true; };
  }, [project.streamUrl, project.previewUrl, project.proxy?.ready, project.proxy?.tier, shots]);

  const title = VIDEO_TOOLS.find((t) => t.id === activeTool)?.label || 'Shots';

  return (
    <section className="left-pane" aria-label="Video Workspace">
      <div className="pane-header">{title.toUpperCase()}</div>
      <div className="pane-body">
        {activeTool === 'shots' && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <span className="muted">Max length</span>
              <input
                type="range"
                min={2}
                max={10}
                step={0.5}
                value={maxShotSec}
                onChange={(e) => setMaxShotSec(Number(e.target.value))}
                style={{ flex: 1, accentColor: '#6366f1' }}
              />
              <span className="muted">{maxShotSec.toFixed(1)}s</span>
            </div>

            {shots.map((sh) => {
              const isActive = currentTime >= sh.start && currentTime <= sh.end;
              return (
                <div
                  key={sh.id}
                  className={`shot-card ${isActive ? 'active' : ''}`}
                  onClick={() => onSelectTime(sh.start)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === 'Enter') onSelectTime(sh.start); }}
                >
                  {thumbs[sh.id] ? (
                    <img src={thumbs[sh.id]} alt={`Shot ${sh.index}`} className="shot-thumb" />
                  ) : (
                    <div className="shot-thumb" />
                  )}
                  <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.73rem', color: '#94a3b8' }}>
                      <span>{String(sh.index).padStart(2, '0')}</span>
                      <span>{Math.max(0.1, sh.end - sh.start).toFixed(1)}s</span>
                    </div>
                    <div style={{ fontSize: '0.8rem', color: '#e2e8f0', overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
                      {sh.text}
                    </div>
                  </div>
                </div>
              );
            })}
          </>
        )}

        {activeTool === 'media' && (
          <>
            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <strong>{project.filename}</strong>
              <div className="muted">Duration: {Number(project.duration || 0).toFixed(2)}s</div>
              {project.width > 0 && <div className="muted">Resolution: {project.width} × {project.height}</div>}
              {project.fps > 0 && <div className="muted">Frame Rate: {project.fps} FPS</div>}
              {project.videoCodec && <div className="muted">Codecs: {project.videoCodec} / {project.audioCodec || 'none'}</div>}
            </div>

            <div style={{ display: 'flex', gap: 8 }}>
              <label className="muted" style={{ flex: 1 }}>
                Trim Start (s)
                <input type="number" step="0.1" min="0" className="text-input" style={{ width: '100%', marginTop: 3 }} value={mediaEdits.trimStart} onChange={(e) => onUpdateEdits({ trimStart: Math.max(0, Number(e.target.value)) })} />
              </label>
              <label className="muted" style={{ flex: 1 }}>
                Trim End (s)
                <input type="number" step="0.1" min="0" className="text-input" style={{ width: '100%', marginTop: 3 }} value={mediaEdits.trimEnd || Number((project.duration || 0).toFixed(2))} onChange={(e) => onUpdateEdits({ trimEnd: Math.max(0, Number(e.target.value)) })} />
              </label>
            </div>

            <input ref={replaceRef} type="file" accept=".mp4,.webm,.mov,.m4v,.mkv" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) onReplaceVideo(f); e.target.value = ''; }} />
            <button type="button" className="btn btn-primary btn-sm" onClick={() => replaceRef.current?.click()}>
              <Upload size={14} />
              Upload / Replace Video
            </button>
          </>
        )}

        {activeTool === 'audio' && (
          <>
            <div className="glass-card">
              <strong>Primary Audio Track</strong>
              <div className="muted">16 kHz / Source Track · Volume {Math.round(mediaEdits.volume * 100)}%</div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <button type="button" className="btn btn-sm" onClick={() => onUpdateEdits({ muted: !mediaEdits.muted })}>
                {mediaEdits.muted ? <VolumeX size={14} /> : <Volume2 size={14} />}
              </button>
              <input type="range" min={0} max={2} step={0.05} disabled={mediaEdits.muted} value={mediaEdits.volume} onChange={(e) => onUpdateEdits({ volume: Number(e.target.value) })} style={{ flex: 1, accentColor: '#22d3ee' }} />
            </div>
            <label className="muted">
              Playback Speed ({mediaEdits.speed}x)
              <select className="select-input" style={{ width: '100%', marginTop: 4 }} value={mediaEdits.speed} onChange={(e) => onUpdateEdits({ speed: Number(e.target.value) })}>
                <option value={0.5}>0.5x</option>
                <option value={0.75}>0.75x</option>
                <option value={1}>1.0x</option>
                <option value={1.25}>1.25x</option>
                <option value={1.5}>1.5x</option>
                <option value={2}>2.0x</option>
              </select>
            </label>
          </>
        )}

        {activeTool === 'ratio' && (
          <>
            <label className="muted">
              Aspect Ratio
              <select className="select-input" style={{ width: '100%', marginTop: 4 }} value={aspectRatio} onChange={(e) => onAspectRatioChange(e.target.value)}>
                <option value="original">Original</option>
                <option value="9:16">9:16 (Reels / Shorts)</option>
                <option value="4:5">4:5 (Portrait)</option>
                <option value="1:1">1:1 (Square)</option>
                <option value="4:3">4:3 (Classic)</option>
                <option value="16:9">16:9 (Widescreen)</option>
              </select>
            </label>
            <div style={{ display: 'flex', gap: 6 }}>
              <button type="button" className="btn btn-sm" style={{ flex: 1, justifyContent: 'center' }} onClick={() => onUpdateEdits({ rotation: (mediaEdits.rotation + 90) % 360 })}><RotateCw size={13} /> {mediaEdits.rotation}°</button>
              <button type="button" className={`btn btn-sm ${mediaEdits.flipH ? 'btn-primary' : ''}`} onClick={() => onUpdateEdits({ flipH: !mediaEdits.flipH })}><FlipHorizontal size={13} /></button>
              <button type="button" className={`btn btn-sm ${mediaEdits.flipV ? 'btn-primary' : ''}`} onClick={() => onUpdateEdits({ flipV: !mediaEdits.flipV })}><FlipVertical size={13} /></button>
            </div>
          </>
        )}

        {activeTool === 'color' && (
          <>
            <label className="muted">
              Color Grade Look
              <select className="select-input" style={{ width: '100%', marginTop: 4 }} value={mediaEdits.colorGrade} onChange={(e) => onUpdateEdits({ colorGrade: e.target.value })}>
                {COLOR_GRADES.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
              </select>
            </label>
            <button type="button" className="btn btn-sm" onClick={onResetEdits}>Reset Video Adjustments</button>
          </>
        )}
      </div>
    </section>
  );
}
