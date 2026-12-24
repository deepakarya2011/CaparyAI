export async function fetchSystemStatus() {
  const res = await fetch('/api/system/status');
  if (!res.ok) throw new Error(`Status check failed (${res.status})`);
  return res.json();
}

export async function validateGeminiKey() {
  const res = await fetch('/api/system/validate-gemini', { method: 'POST' });
  if (!res.ok) throw new Error(`Validation failed (${res.status})`);
  return res.json();
}

export async function saveGeminiKey({ apiKey, model, validate = true }) {
  const res = await fetch('/api/system/gemini-key', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ api_key: apiKey, model, validate_key: validate }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to save key (${res.status})`);
  }
  return res.json();
}

export function uploadVideoWithProgress(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/media/upload');
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && onProgress) {
        onProgress(ev.loaded / ev.total);
      }
    };
    xhr.onload = () => {
      try {
        const data = JSON.parse(xhr.responseText || '{}');
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          reject(new Error(data.detail || `Upload failed (${xhr.status})`));
        }
      } catch {
        reject(new Error(`Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error('Network error during upload'));
    const form = new FormData();
    form.append('file', file);
    xhr.send(form);
  });
}

export async function startAsrJob({ mediaId, language, model, vad }) {
  const res = await fetch('/api/asr/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      media_id: mediaId,
      language: language === 'auto' ? null : language,
      model: model || null,
      vad,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Could not start transcription (${res.status})`);
  }
  return res.json();
}

export async function startRepairAsrJob({ mediaId, language, model, vad }) {
  const res = await fetch('/api/asr/repair/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      media_id: mediaId,
      language: language === 'auto' ? null : language,
      model: model || null,
      vad,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Could not start transcript repair (${res.status})`);
  }
  return res.json();
}

export async function startVideoExportJob({
  mediaId,
  projectId = null,
  segments,
  style,
  aspectRatio,
  container = 'mp4',
  videoCodec = 'h264',
  audioCodec = 'aac',
  resolution = 'original',
  fps = 'original',
  crf = 20,
  videoBitrate = '',
  audioBitrate = '192k',
  hwAccel = 'auto',
  performance = 'auto',
  mediaEdits = null,
  renderMode = 'auto',
  diagnose = false,
}) {
  const res = await fetch('/api/export/video/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      media_id: mediaId,
      project_id: projectId || null,
      segments,
      style,
      aspect_ratio: aspectRatio,
      container,
      video_codec: videoCodec,
      audio_codec: audioCodec,
      resolution,
      fps,
      crf,
      video_bitrate: videoBitrate || null,
      audio_bitrate: audioBitrate,
      hw_accel: hwAccel,
      performance,
      media_edits: mediaEdits,
      render_mode: renderMode,
      diagnose,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Could not start export (${res.status})`);
  }
  return res.json();
}

export async function cancelJob(jobId) {
  const res = await fetch(`/api/jobs/${jobId}/cancel`, { method: 'POST' });
  if (!res.ok) throw new Error(`Cancel failed (${res.status})`);
  return res.json();
}

export function subscribeJobEvents(jobId, onEvent, { maxSilentMs = 120000 } = {}) {
  return new Promise((resolve, reject) => {
    let settled = false;
    let es = null;
    let pollTimer = null;
    let lastContactAt = Date.now();
    let backoffMs = 1000;
    let lastHeartbeatSeen = 0;
    let lastProgressSeen = -1;

    const cleanup = () => {
      if (es) {
        es.close();
        es = null;
      }
      if (pollTimer) {
        clearTimeout(pollTimer);
        pollTimer = null;
      }
    };

    const handleData = (data) => {
      if (settled || !data) return;
      const isTerminal = data.status === 'completed' || data.status === 'failed' || data.status === 'cancelled' || data.status === 'timed_out';
      const hb = Number(data.last_heartbeat || 0);
      const prog = Number(data.progress || 0);
      if (!isTerminal && hb > 0 && lastHeartbeatSeen > 0 && hb < lastHeartbeatSeen && prog < lastProgressSeen) {
        return;
      }
      if (hb > lastHeartbeatSeen) lastHeartbeatSeen = hb;
      if (prog > lastProgressSeen) lastProgressSeen = prog;
      lastContactAt = Date.now();
      backoffMs = 1000;
      onEvent?.({ ...data, connectionState: 'connected' });
      if (data.status === 'completed') {
        settled = true;
        cleanup();
        resolve(data.result);
      } else if (data.status === 'failed' || data.status === 'cancelled' || data.status === 'timed_out') {
        settled = true;
        cleanup();
        reject(new Error(data.error || data.message || 'Job stopped'));
      }
    };

    const schedulePoll = (delay) => {
      if (settled) return;
      pollTimer = setTimeout(pollOnce, delay);
    };

    const pollOnce = async () => {
      if (settled) return;
      try {
        const signal = typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(8000) : undefined;
        const res = await fetch(`/api/jobs/${jobId}`, { signal });
        if (!res.ok) {
          if (res.status === 404 && !settled) {
            settled = true;
            cleanup();
            reject(new Error('Job not found on server (server may have restarted).'));
            return;
          }
          throw new Error(`HTTP ${res.status}`);
        }
        const data = await res.json();
        handleData(data);
        if (!settled) schedulePoll(1000);
      } catch {
        if (settled) return;
        const silentFor = Date.now() - lastContactAt;
        if (silentFor >= maxSilentMs) {
          settled = true;
          cleanup();
          reject(new Error('Lost connection to server while waiting for job status.'));
          return;
        }
        onEvent?.({ connectionState: 'reconnecting', message: 'Reconnecting to server...' });
        backoffMs = Math.min(5000, Math.round(backoffMs * 1.5));
        schedulePoll(backoffMs);
      }
    };

    // Start resilient polling alongside SSE; never abort a healthy long render due to wall-clock time
    schedulePoll(1000);

    try {
      es = new EventSource(`/api/jobs/${jobId}/events`);
      es.onmessage = (ev) => {
        try {
          handleData(JSON.parse(ev.data));
        } catch {
          // ignore parse glitch
        }
      };
      es.onerror = () => {
        if (es) {
          es.close();
          es = null;
        }
        // Poll immediately with backoff instead of failing on transient SSE drop
        if (!settled) {
          clearTimeout(pollTimer);
          pollOnce();
        }
      };
    } catch {
      // EventSource unsupported or failed; polling handles everything
    }
  });
}

export async function convertSegmentsToHinglish(segments) {
  const res = await fetch('/api/hinglish/convert', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ segments }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const msg = err?.detail?.message || err.detail || `Hinglish conversion failed (${res.status})`;
    throw new Error(msg);
  }
  return res.json();
}

export async function importSubtitleFile(file) {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/export/parse-subtitles', { method: 'POST', body: form });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Subtitle import failed (${res.status})`);
  }
  return res.json();
}

export async function downloadSubtitles(format, segments, style = null) {
  const res = await fetch('/api/export/subtitles', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ format, segments, style }),
  });
  if (!res.ok) throw new Error(`Subtitle export failed (${res.status})`);
  const blob = await res.blob();
  const filename = `caparyai-captions.${format}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
  return { filename, sizeBytes: blob.size };
}

export async function listProjects({ q = '', sort = 'recent' } = {}) {
  const params = new URLSearchParams();
  if (q) params.set('q', q);
  if (sort) params.set('sort', sort);
  const res = await fetch(`/api/projects?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load projects (${res.status})`);
  return res.json();
}

export async function createProject(payload) {
  const res = await fetch('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Could not create project (${res.status})`);
  }
  return res.json();
}

export async function getProject(projectId) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Could not open project (${res.status})`);
  }
  return res.json();
}

export async function saveProject(projectId, payload) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Save failed (${res.status})`);
  }
  return res.json();
}

export async function renameProject(projectId, name) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Rename failed (${res.status})`);
  }
  return res.json();
}

export async function duplicateProject(projectId) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/duplicate`, {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Duplicate failed (${res.status})`);
  }
  return res.json();
}

export async function deleteProject(projectId) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Delete failed (${res.status})`);
  }
  return res.json();
}

export async function importProjectSrt(projectId, file) {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/import-srt`, {
    method: 'POST',
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `SRT import failed (${res.status})`);
  }
  return res.json();
}

export async function listProjectExports(projectId) {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/exports`);
  if (!res.ok) throw new Error(`Failed to load export history (${res.status})`);
  return res.json();
}
