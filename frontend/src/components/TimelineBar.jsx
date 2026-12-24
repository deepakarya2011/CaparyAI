import { memo, useCallback, useRef, useState } from 'react';
import { Eye, EyeOff, Lock, Unlock, ZoomIn, ZoomOut } from 'lucide-react';

const TimelineSegmentBlocks = memo(function TimelineSegmentBlocks({
  segments,
  total,
  activeSegmentId,
  locked,
  onStartDrag,
  onSeek,
}) {
  return segments.map((seg) => {
    const left = (seg.start / total) * 100;
    const width = Math.max(0.8, ((seg.end - seg.start) / total) * 100);
    return (
      <div
        key={seg.id}
        className={`timeline-seg ${seg.id === activeSegmentId ? 'active' : ''}`}
        style={{ left: `${left}%`, width: `${width}%`, cursor: locked ? 'not-allowed' : 'grab' }}
        title={`${seg.start.toFixed(2)}s - ${seg.end.toFixed(2)}s: ${seg.text}`}
        onMouseDown={(e) => onStartDrag(e, seg, 'move')}
        onClick={(e) => {
          e.stopPropagation();
          onSeek(seg.start);
        }}
      >
        {seg.text}
        <span
          style={{ position: 'absolute', right: 0, top: 0, bottom: 0, width: 6, cursor: 'ew-resize' }}
          onMouseDown={(e) => onStartDrag(e, seg, 'right')}
        />
      </div>
    );
  });
});

export function TimelineBar({
  segments,
  duration,
  currentTime,
  activeSegmentId,
  captionsVisible,
  onToggleCaptionsVisible,
  onSeek,
  onUpdateSegmentTiming,
}) {
  const total = Math.max(duration || 1, 0.1);
  const [zoom, setZoom] = useState(1);
  const [locked, setLocked] = useState(false);
  const [snap, setSnap] = useState(true);
  const railRef = useRef(null);

  const playheadPct = Math.min(100, Math.max(0, (currentTime / total) * 100));
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  const handleRailClick = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    onSeek(ratio * total);
  };

  const startDrag = useCallback((e, seg, mode) => {
    if (locked) return;
    e.stopPropagation();
    const rail = railRef.current;
    if (!rail) return;
    const rect = rail.getBoundingClientRect();
    const startX = e.clientX;
    const origStart = seg.start;
    const origEnd = seg.end;
    const segLen = Math.max(0.2, origEnd - origStart);

    const onMove = (ev) => {
      const dx = ev.clientX - startX;
      const dt = (dx / rect.width) * total;
      const snapVal = (v) => (snap ? Math.round(v * 10) / 10 : Number(v.toFixed(2)));
      if (mode === 'move') {
        const nextStart = Math.max(0, Math.min(total - segLen, snapVal(origStart + dt)));
        onUpdateSegmentTiming(seg.id, nextStart, Number((nextStart + segLen).toFixed(2)));
      } else if (mode === 'right') {
        const nextEnd = Math.max(origStart + 0.2, Math.min(total, snapVal(origEnd + dt)));
        onUpdateSegmentTiming(seg.id, origStart, nextEnd);
      }
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  }, [locked, total, snap, onUpdateSegmentTiming]);

  return (
    <div className="timeline-track" style={{ height: 126 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.72rem', color: '#94a3b8' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span>Multi-Track Timeline ({segments.length} captions)</span>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 6px' }} onClick={() => setZoom((z) => Math.max(1, z - 0.5))} title="Zoom Out">
            <ZoomOut size={12} />
          </button>
          <span>{Math.round(zoom * 100)}%</span>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 6px' }} onClick={() => setZoom((z) => Math.min(4, z + 0.5))} title="Zoom In">
            <ZoomIn size={12} />
          </button>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <input type="checkbox" checked={snap} onChange={(e) => setSnap(e.target.checked)} />
            Snap
          </label>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 6px' }} onClick={onToggleCaptionsVisible} title="Toggle Caption Track Visibility">
            {captionsVisible ? <Eye size={12} /> : <EyeOff size={12} />}
          </button>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 6px' }} onClick={() => setLocked((l) => !l)} title="Lock/Unlock Caption Track">
            {locked ? <Lock size={12} /> : <Unlock size={12} />}
          </button>
        </div>
        <div style={{ display: 'flex', gap: 18 }}>
          {ticks.map((t) => (
            <span key={t}>{(total * t).toFixed(1)}s</span>
          ))}
        </div>
      </div>

      <div style={{ overflowX: 'auto', flex: 1 }}>
        <div style={{ width: `${zoom * 100}%`, display: 'flex', flexDirection: 'column', gap: 4, position: 'relative' }}>
          {/* Video Track */}
          <div style={{ height: 16, borderRadius: 4, background: 'rgba(99, 102, 241, 0.22)', border: '1px solid rgba(99, 102, 241, 0.4)', fontSize: '0.64rem', padding: '1px 6px', color: '#c7d2fe' }}>
            Video Track
          </div>

          {/* Caption Track */}
          <div ref={railRef} className="timeline-rail" style={{ height: 32, opacity: captionsVisible ? 1 : 0.35 }} onClick={handleRailClick} role="slider" aria-valuenow={currentTime}>
            <TimelineSegmentBlocks
              segments={segments}
              total={total}
              activeSegmentId={activeSegmentId}
              locked={locked}
              onStartDrag={startDrag}
              onSeek={onSeek}
            />
            <div className="timeline-playhead" style={{ left: `${playheadPct}%` }} />
          </div>

          {/* Audio Track */}
          <div style={{ height: 14, borderRadius: 4, background: 'rgba(16, 185, 129, 0.16)', border: '1px solid rgba(16, 185, 129, 0.35)', fontSize: '0.62rem', padding: '0 6px', color: '#a7f3d0' }}>
            Audio Track (16 kHz / Original)
          </div>
        </div>
      </div>
    </div>
  );
}
