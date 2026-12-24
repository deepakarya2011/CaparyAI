import { memo, useState } from 'react';
import { Copy, Merge, Plus, Replace, RotateCcw, Scissors, Sparkles, Trash2, Wrench } from 'lucide-react';
import { GROUPING_MODES } from '../utils/wordGrouping';

const TranscriptSegmentCard = memo(function TranscriptSegmentCard({
  seg,
  isActive,
  onSelectTime,
  onDuplicateSegment,
  onSplitSegment,
  onMergeSegment,
  onDeleteSegment,
  onUpdateSegment,
}) {
  return (
    <div className={`seg-card ${isActive ? 'active' : ''}`}>
      <div className="seg-meta">
        <button
          type="button"
          className="btn btn-sm"
          style={{ padding: '2px 6px', fontSize: '0.72rem' }}
          onClick={() => onSelectTime(seg.start)}
        >
          {seg.start.toFixed(2)}s → {seg.end.toFixed(2)}s
        </button>
        <div style={{ display: 'flex', gap: 4 }}>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 5px' }} onClick={() => onDuplicateSegment(seg.id)} title="Duplicate">
            <Copy size={12} />
          </button>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 5px' }} onClick={() => onSplitSegment(seg.id)} title="Split in half">
            <Scissors size={12} />
          </button>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 5px' }} onClick={() => onMergeSegment(seg.id)} title="Merge with next">
            <Merge size={12} />
          </button>
          <button type="button" className="btn btn-sm" style={{ padding: '2px 5px' }} onClick={() => onDeleteSegment(seg.id)} title="Delete">
            <Trash2 size={12} />
          </button>
        </div>
      </div>

      <textarea
        className="seg-textarea"
        value={seg.text}
        onChange={(e) => onUpdateSegment(seg.id, { text: e.target.value })}
      />

      <div style={{ display: 'flex', gap: 6 }}>
        <input
          type="number"
          step="0.1"
          min="0"
          className="text-input"
          style={{ width: '50%', padding: '4px 6px', fontSize: '0.75rem' }}
          value={seg.start}
          onChange={(e) => onUpdateSegment(seg.id, { start: Math.max(0, Number(e.target.value)) })}
        />
        <input
          type="number"
          step="0.1"
          min="0"
          className="text-input"
          style={{ width: '50%', padding: '4px 6px', fontSize: '0.75rem' }}
          value={seg.end}
          onChange={(e) => onUpdateSegment(seg.id, { end: Math.max(seg.start, Number(e.target.value)) })}
        />
      </div>
    </div>
  );
});

export function TranscriptEditor({
  segments,
  activeSegmentId,
  coverageInfo,
  hinglishBusy,
  hinglishWarning,
  repairBusy = false,
  repairStage = 'idle',
  repairProgress = 0,
  repairMessage = '',
  repairStatus = null,
  pendingRepairSummary = null,
  hasManualEdits = false,
  validationWarnings = [],
  wordGroupMode = 'auto',
  onWordGroupModeChange,
  onSelectTime,
  onUpdateSegment,
  onDeleteSegment,
  onDuplicateSegment,
  onSplitSegment,
  onMergeSegment,
  onSearchReplace,
  onAddSegment,
  onConvertToHinglish,
  onRevertHindi,
  onRepairTranscript,
  onApplyPendingRepair,
  onDiscardPendingRepair,
  onCancelRepair,
}) {
  const [showFind, setShowFind] = useState(false);
  const [confirmRepair, setConfirmRepair] = useState(false);
  const [findText, setFindText] = useState('');
  const [replaceText, setReplaceText] = useState('');
  const hasOriginalHindi = segments.some((s) => Boolean(s.original_text));

  const handleRepairClick = () => {
    if (repairBusy) return;
    if (hasManualEdits) {
      setConfirmRepair(true);
      return;
    }
    onRepairTranscript?.();
  };

  return (
    <aside className="left-pane">
      <div className="pane-header">
        <span>
          TRANSCRIPT <span className="muted" style={{ fontSize: '0.7rem', marginLeft: 4 }}>({segments.length})</span>
        </span>
        <div style={{ display: 'flex', gap: 5 }}>
          <button type="button" className="btn btn-sm" onClick={() => setShowFind((v) => !v)} title="Search & Replace">
            <Replace size={13} />
          </button>
          {hasOriginalHindi ? (
            <button type="button" className="btn btn-sm" onClick={onRevertHindi} title="Revert to Devanagari Hindi">
              <RotateCcw size={13} />
              Hindi
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-sm"
              onClick={onConvertToHinglish}
              disabled={hinglishBusy || segments.length === 0}
              title="Convert Hindi captions to Roman Hinglish via Gemini"
            >
              <Sparkles size={13} />
              {hinglishBusy ? '...' : 'Hinglish'}
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={handleRepairClick}
            disabled={repairBusy || hinglishBusy}
            title="Repair Transcript: reprocess audio with improved alignment & VAD"
            aria-label="Repair Transcript"
          >
            <Wrench size={13} />
            {repairBusy ? 'Repairing...' : 'Repair'}
          </button>
          <button type="button" className="btn btn-sm" onClick={onAddSegment} title="Add Caption Segment">
            <Plus size={13} />
          </button>
        </div>
      </div>

      <div className="pane-body">
        {confirmRepair && (
          <div className="glass-card" style={{ padding: 9, fontSize: '0.76rem', display: 'flex', flexDirection: 'column', gap: 6, borderColor: 'rgba(255,190,80,0.45)' }}>
            <div>
              Repair will reprocess the original audio and replace your manually edited transcript (you can Undo afterwards). Continue?
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => {
                  setConfirmRepair(false);
                  onRepairTranscript?.();
                }}
              >
                Confirm Repair
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setConfirmRepair(false)}>
                Cancel
              </button>
            </div>
          </div>
        )}

        {repairBusy && (
          <div className="glass-card" style={{ padding: 9, fontSize: '0.76rem', display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
              <span>
                <strong style={{ textTransform: 'uppercase', marginRight: 6 }}>{repairStage}</strong>
                {repairMessage || 'Repairing transcript...'}
              </span>
              <button type="button" className="btn btn-sm" onClick={onCancelRepair}>
                Cancel
              </button>
            </div>
            <div style={{ height: 4, borderRadius: 2, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
              <div style={{ width: `${Math.round((repairProgress || 0.08) * 100)}%`, height: '100%', background: 'var(--accent)' }} />
            </div>
          </div>
        )}

        {pendingRepairSummary && !repairBusy && (
          <div className="glass-card" style={{ padding: 9, fontSize: '0.76rem', display: 'flex', flexDirection: 'column', gap: 6, borderColor: 'rgba(90,180,255,0.5)' }}>
            <div style={{ fontWeight: 600 }}>Repair Ready — Before / After Summary</div>
            <div className="muted">
              Segments: {pendingRepairSummary.beforeCount} → {pendingRepairSummary.afterCount} | Max duration: {pendingRepairSummary.beforeMaxDur.toFixed(2)}s → {pendingRepairSummary.afterMaxDur.toFixed(2)}s
            </div>
            {pendingRepairSummary.warnings?.length > 0 && (
              <div className="muted">Timing warnings: {pendingRepairSummary.warnings.length}</div>
            )}
            <div style={{ display: 'flex', gap: 6 }}>
              <button type="button" className="btn btn-sm btn-primary" onClick={onApplyPendingRepair}>
                Apply Repaired Transcript
              </button>
              <button type="button" className="btn btn-sm" onClick={onDiscardPendingRepair}>
                Discard
              </button>
            </div>
          </div>
        )}

        {repairStatus && !repairBusy && (
          <div
            className="glass-card"
            style={{
              padding: 8,
              fontSize: '0.75rem',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 6,
              borderColor: repairStatus.type === 'error' ? 'rgba(255,90,90,0.5)' : 'rgba(80,220,140,0.45)',
            }}
          >
            <span>{repairStatus.message}</span>
            {repairStatus.type === 'error' && (
              <button type="button" className="btn btn-sm" onClick={onRepairTranscript}>
                Retry
              </button>
            )}
          </div>
        )}

        {validationWarnings.length > 0 && (
          <div className="glass-card" style={{ padding: 8, fontSize: '0.73rem', borderColor: 'rgba(255,190,80,0.45)' }}>
            <div style={{ fontWeight: 600, marginBottom: 3 }}>Timing quality warnings ({validationWarnings.length}):</div>
            {validationWarnings.slice(0, 3).map((w, i) => (
              <div key={i} className="muted">• {w}</div>
            ))}
          </div>
        )}

        {showFind && (
          <div className="glass-card" style={{ padding: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
            <input
              type="text"
              className="text-input"
              style={{ fontSize: '0.78rem', padding: '4px 8px' }}
              placeholder="Find text..."
              value={findText}
              onChange={(e) => setFindText(e.target.value)}
            />
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                type="text"
                className="text-input"
                style={{ flex: 1, fontSize: '0.78rem', padding: '4px 8px' }}
                placeholder="Replace with..."
                value={replaceText}
                onChange={(e) => setReplaceText(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={!findText}
                onClick={() => onSearchReplace(findText, replaceText)}
              >
                Replace All
              </button>
            </div>
          </div>
        )}

        {coverageInfo && (
          <div className="glass-card" style={{ padding: 9, fontSize: '0.75rem' }}>
            Coverage: {coverageInfo.transcript_end}s / {coverageInfo.audio_duration}s
            {coverageInfo.tail_recovery ? ' · Tail recovered' : ''}
          </div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
          <span className="muted" style={{ fontSize: '0.72rem' }}>Caption Length</span>
          <select
            aria-label="Word Grouping"
            className="select-input"
            style={{ flex: 1, fontSize: '0.74rem', padding: '4px 8px' }}
            value={wordGroupMode}
            onChange={(e) => onWordGroupModeChange?.(e.target.value)}
          >
            {GROUPING_MODES.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        {hinglishWarning && <div className="alert-banner">{hinglishWarning}</div>}

        {segments.length === 0 && (
          <p className="muted">No caption segments yet. Click + to add one manually.</p>
        )}

        {segments.map((seg) => (
          <TranscriptSegmentCard
            key={seg.id}
            seg={seg}
            isActive={seg.id === activeSegmentId}
            onSelectTime={onSelectTime}
            onDuplicateSegment={onDuplicateSegment}
            onSplitSegment={onSplitSegment}
            onMergeSegment={onMergeSegment}
            onDeleteSegment={onDeleteSegment}
            onUpdateSegment={onUpdateSegment}
          />
        ))}
      </div>
    </aside>
  );
}
