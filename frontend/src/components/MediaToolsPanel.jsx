import { FlipHorizontal, FlipVertical, RotateCw, Volume2, VolumeX } from 'lucide-react';
import { COLOR_GRADES } from '../constants/presets';

export function MediaToolsPanel({
  duration,
  aspectRatio,
  onAspectRatioChange,
  mediaEdits,
  onUpdateEdits,
  onResetEdits,
}) {
  return (
    <div className="pane-body">
      <label className="muted">
        Aspect Ratio
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 4 }}
          value={aspectRatio}
          onChange={(e) => onAspectRatioChange(e.target.value)}
        >
          <option value="original">Original</option>
          <option value="9:16">9:16 (Reels / Shorts / TikTok)</option>
          <option value="4:5">4:5 (Instagram Portrait)</option>
          <option value="1:1">1:1 (Square)</option>
          <option value="16:9">16:9 (YouTube Landscape)</option>
        </select>
      </label>

      <div style={{ display: 'flex', gap: 8 }}>
        <label className="muted" style={{ flex: 1 }}>
          Trim Start (s)
          <input
            type="number"
            step="0.1"
            min="0"
            max={Math.max(0, (mediaEdits.trimEnd || duration) - 0.2)}
            className="text-input"
            style={{ width: '100%', marginTop: 3 }}
            value={mediaEdits.trimStart}
            onChange={(e) => onUpdateEdits({ trimStart: Math.max(0, Number(e.target.value)) })}
          />
        </label>
        <label className="muted" style={{ flex: 1 }}>
          Trim End (s)
          <input
            type="number"
            step="0.1"
            min="0"
            max={duration || 9999}
            className="text-input"
            style={{ width: '100%', marginTop: 3 }}
            value={mediaEdits.trimEnd || Number(duration.toFixed(2))}
            onChange={(e) => onUpdateEdits({ trimEnd: Math.max(0, Number(e.target.value)) })}
          />
        </label>
      </div>

      <label className="muted">
        Playback Speed ({mediaEdits.speed}x)
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 4 }}
          value={mediaEdits.speed}
          onChange={(e) => onUpdateEdits({ speed: Number(e.target.value) })}
        >
          <option value={0.5}>0.5x (Slow)</option>
          <option value={0.75}>0.75x</option>
          <option value={1}>1.0x (Normal)</option>
          <option value={1.25}>1.25x</option>
          <option value={1.5}>1.5x</option>
          <option value={2}>2.0x (Fast)</option>
        </select>
      </label>

      <div style={{ display: 'flex', gap: 6 }}>
        <button
          type="button"
          className="btn btn-sm"
          style={{ flex: 1, justifyContent: 'center' }}
          onClick={() => onUpdateEdits({ rotation: (mediaEdits.rotation + 90) % 360 })}
        >
          <RotateCw size={13} />
          {mediaEdits.rotation}°
        </button>
        <button
          type="button"
          className={`btn btn-sm ${mediaEdits.flipH ? 'btn-primary' : ''}`}
          onClick={() => onUpdateEdits({ flipH: !mediaEdits.flipH })}
          title="Flip Horizontal"
        >
          <FlipHorizontal size={13} />
        </button>
        <button
          type="button"
          className={`btn btn-sm ${mediaEdits.flipV ? 'btn-primary' : ''}`}
          onClick={() => onUpdateEdits({ flipV: !mediaEdits.flipV })}
          title="Flip Vertical"
        >
          <FlipVertical size={13} />
        </button>
      </div>

      <label className="muted">
        Color Grade Look
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 4 }}
          value={mediaEdits.colorGrade}
          onChange={(e) => onUpdateEdits({ colorGrade: e.target.value })}
        >
          {COLOR_GRADES.map((g) => (
            <option key={g.id} value={g.id}>{g.label}</option>
          ))}
        </select>
      </label>

      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onUpdateEdits({ muted: !mediaEdits.muted })}
          title={mediaEdits.muted ? 'Unmute Audio' : 'Mute Audio'}
        >
          {mediaEdits.muted ? <VolumeX size={14} /> : <Volume2 size={14} />}
        </button>
        <input
          type="range"
          min={0}
          max={2}
          step={0.05}
          disabled={mediaEdits.muted}
          value={mediaEdits.volume}
          onChange={(e) => onUpdateEdits({ volume: Number(e.target.value) })}
          style={{ flex: 1, accentColor: '#22d3ee' }}
        />
        <span className="muted" style={{ minWidth: 36 }}>{Math.round(mediaEdits.volume * 100)}%</span>
      </div>

      <button type="button" className="btn btn-sm" onClick={onResetEdits}>
        Reset Media Adjustments
      </button>
    </div>
  );
}
