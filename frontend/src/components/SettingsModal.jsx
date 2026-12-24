import { useEffect, useState } from 'react';
import { KeyRound, RefreshCw, Trash2, X } from 'lucide-react';
import { saveGeminiKey, validateGeminiKey } from '../api/client';

export function SettingsModal({ open, onClose, systemStatus, diagnostics, onStatusRefresh }) {
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [modelInput, setModelInput] = useState(systemStatus?.gemini?.model || 'gemini-2.5-flash');
  const [validation, setValidation] = useState(null);
  const [capabilities, setCapabilities] = useState(null);
  const [proxyStats, setProxyStats] = useState(null);
  const [proxyBusy, setProxyBusy] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    fetch('/api/export/performance/capabilities')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!cancelled) setCapabilities(d); })
      .catch(() => {});
    fetch('/api/media/proxies/status')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!cancelled) setProxyStats(d); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [open]);

  if (!open) return null;
  const hw = systemStatus?.hardware;
  const verified = capabilities?.encoders?.verified_nvenc || {};

  const handleValidate = async () => {
    setChecking(true);
    setValidation(null);
    try {
      setValidation(await validateGeminiKey());
    } catch (err) {
      setValidation({ valid: false, message: err.message });
    } finally {
      setChecking(false);
    }
  };

  const handleSaveKey = async (e) => {
    e.preventDefault();
    if (!apiKeyInput.trim()) return;
    setSaving(true);
    setValidation(null);
    try {
      const res = await saveGeminiKey({ apiKey: apiKeyInput.trim(), model: modelInput.trim(), validate: true });
      setApiKeyInput('');
      setValidation(res);
      onStatusRefresh?.();
    } catch (err) {
      setValidation({ valid: false, message: err.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>System &amp; API Settings</h2>
          <button type="button" className="btn btn-sm" onClick={onClose}><X size={14} /></button>
        </div>

        <div className="glass-card" style={{ fontSize: '0.84rem', lineHeight: 1.6 }}>
          <div><strong>CPU:</strong> {hw?.cpu_name || 'Unknown'} ({hw?.logical_cores || '?'} threads)</div>
          <div><strong>GPU:</strong> {hw?.gpu_name || 'None detected'}</div>
          <div><strong>ASR Device:</strong> {hw?.device || '?'} ({hw?.compute_type || '?'})</div>
          <div><strong>Default Model:</strong> {hw?.default_model || '?'}</div>
          <div><strong>FFmpeg:</strong> {systemStatus?.ffmpeg_available ? 'Available' : 'Missing'}</div>
          {capabilities && (
            <div data-testid="verified-capabilities">
              <strong>Verified encoders:</strong>{' '}
              {Object.keys(verified).length === 0
                ? 'none advertised'
                : Object.entries(verified).map(([name, v]) => `${name}: ${v.available ? 'OK' : 'failed'}`).join(' · ')}
              <br />
              <strong>GPU caption composite:</strong> {capabilities.hardware_composite?.available ? 'available' : 'unavailable (CPU composite)'}
            </div>
          )}
          <div><strong>Gemini API Key:</strong> {systemStatus?.gemini?.configured ? `Configured (${systemStatus.gemini.model})` : 'Not configured in .env'}</div>
          {hw?.fallback_reason && (
            <div style={{ color: '#fda4af', marginTop: 6 }}>
              <strong>GPU Fallback Reason:</strong> {hw.fallback_reason}
            </div>
          )}
        </div>

        <div className="glass-card" style={{ fontSize: '0.84rem', lineHeight: 1.6 }} data-testid="proxy-settings">
          <strong>Editing Proxies</strong>
          <div className="muted">
            {proxyStats
              ? `${proxyStats.count} cached proxies · ${proxyStats.total_mb} MB`
              : 'Loading...'}
          </div>
          <div className="muted" style={{ fontSize: '0.78rem' }}>
            High-resolution sources are previewed from a 720p/540p H.264 proxy; final export always uses the original.
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={proxyBusy}
              onClick={async () => {
                setProxyBusy(true);
                try {
                  const r = await fetch('/api/media/proxies/cleanup', { method: 'POST' });
                  if (r.ok) setProxyStats(await r.json());
                } finally { setProxyBusy(false); }
              }}
            >
              <Trash2 size={13} /> Clean stale proxies
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={proxyBusy}
              onClick={async () => {
                setProxyBusy(true);
                try {
                  const r = await fetch('/api/media/proxies/status');
                  if (r.ok) setProxyStats(await r.json());
                } finally { setProxyBusy(false); }
              }}
            >
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </div>

        <form onSubmit={handleSaveKey} className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ fontSize: '0.84rem', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
            <KeyRound size={14} />
            Configure Gemini API Key (Saved to backend .env)
          </div>
          <input
            type="password"
            className="text-input"
            placeholder="Paste GEMINI_API_KEY (never sent to frontend logs)"
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
          />
          <div style={{ display: 'flex', gap: 8 }}>
            <input
              type="text"
              className="text-input"
              style={{ flex: 1 }}
              value={modelInput}
              onChange={(e) => setModelInput(e.target.value)}
              placeholder="gemini-2.5-flash"
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving || !apiKeyInput.trim()}>
              {saving ? 'Saving...' : 'Save & Verify'}
            </button>
            <button type="button" className="btn btn-sm" onClick={handleValidate} disabled={checking}>
              {checking ? 'Testing...' : 'Verify Existing'}
            </button>
          </div>
          {validation && (
            <span className="muted" style={{ color: validation.valid ? '#6ee7b7' : '#fda4af' }}>
              {validation.message}
            </span>
          )}
        </form>

        {diagnostics && (
          <div className="glass-card" style={{ fontSize: '0.82rem', lineHeight: 1.55 }}>
            <strong>Last Transcription Run:</strong>
            <div>Model: {diagnostics.model} · Device: {diagnostics.device} ({diagnostics.compute_type})</div>
            <div>Audio: {diagnostics.audio_duration}s · Inference: {diagnostics.inference_seconds}s · Gain: {diagnostics.gain_applied}x</div>
          </div>
        )}
      </div>
    </div>
  );
}
