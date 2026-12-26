import { useMemo, useRef, useState } from 'react';
import {
  Captions,
  Copy,
  Cpu,
  Edit3,
  Film,
  FolderOpen,
  HardDrive,
  Home,
  Play,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  Upload,
  FileText,
} from 'lucide-react';
import { LANGUAGE_OPTIONS } from '../constants/presets';

const VIDEO_EXTS = ['.mp4', '.mov', '.mkv', '.webm'];

const STAGE_LABELS = {
  uploading: 'Uploading video',
  queued: 'Queued',
  extracting_audio: 'Extracting audio',
  preparing: 'Preparing audio',
  loading_model: 'Loading ASR model',
  vad: 'Running VAD',
  transcribing: 'Transcribing audio',
  aligning: 'Generating word timestamps',
  converting: 'Converting Hindi/Hinglish',
  validating: 'Validating transcript',
  saving: 'Saving transcript',
  recovering: 'Recovering CUDA model',
  completed: 'Completed',
};

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatDuration(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, '0')}`;
}

function formatDate(ts) {
  if (!ts) return '—';
  try {
    return new Date(Number(ts) * 1000).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  } catch {
    return '—';
  }
}

function hasExt(name, exts) {
  const low = String(name || '').toLowerCase();
  return exts.some((ext) => low.endsWith(ext));
}

function ProjectCard({ project, openingProjectId, onOpen, onRename, onDuplicate, onDelete }) {
  const resLabel = project.width && project.height ? `${project.width}×${project.height}` : '—';
  const fpsLabel = project.fps ? `${Math.round(project.fps)} fps` : '';
  const isOpeningThis = openingProjectId === project.id;
  const isBusyOpening = Boolean(openingProjectId);
  const statusClass = project.status === 'Exported'
    ? 'status-exported'
    : project.status === 'Editing'
      ? 'status-editing'
      : 'status-saved';

  return (
    <article className="proj-card" data-project-id={project.id}>
      <div className="proj-thumb-wrap" onClick={() => { if (!isBusyOpening) onOpen(project.id); }}>
        {project.has_thumbnail && project.thumbnail_url ? (
          <img
            src={project.thumbnail_url}
            alt={project.name}
            className="proj-thumb"
            loading="lazy"
          />
        ) : (
          <div className="proj-thumb-fallback">
            <Film size={24} />
          </div>
        )}
        <span className="proj-duration">{formatDuration(project.duration)}</span>
        <span className={`proj-status-badge ${statusClass}`}>{project.status || 'Saved'}</span>
      </div>

      <div className="proj-body">
        <div className="proj-title" title={project.name}>{project.name}</div>
        <div className="proj-file" title={project.original_filename}>
          {project.original_filename || 'Untitled video'}
          {project.source_missing && <span className="proj-missing"> · Source missing</span>}
        </div>
        <div className="proj-meta">
          <span>{resLabel}{fpsLabel ? ` · ${fpsLabel}` : ''}</span>
          <span>{project.caption_count || 0} captions</span>
          <span>{String(project.language || 'auto').toUpperCase()}</span>
          <span>{formatDate(project.updated_at)}</span>
        </div>
        <div className="proj-actions">
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={isBusyOpening}
            onClick={(e) => { e.stopPropagation(); onOpen(project.id); }}
          >
            <Play size={12} />
            {isOpeningThis ? 'Opening...' : 'Open'}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={isBusyOpening}
            onClick={(e) => { e.stopPropagation(); onOpen(project.id); }}
            title="Edit Project"
          >
            <Edit3 size={12} />
            {isOpeningThis ? 'Opening...' : 'Edit'}
          </button>
          <button type="button" className="btn btn-sm" disabled={isBusyOpening} onClick={(e) => { e.stopPropagation(); onRename(project); }} title="Rename Project">
            Rename
          </button>
          <button type="button" className="btn btn-sm" disabled={isBusyOpening} onClick={(e) => { e.stopPropagation(); onDuplicate(project.id); }} title="Duplicate Project" aria-label={`Duplicate ${project.name}`}>
            <Copy size={12} />
          </button>
          <button type="button" className="btn btn-sm btn-danger-ghost" disabled={isBusyOpening} onClick={(e) => { e.stopPropagation(); onDelete(project); }} title="Delete Project" aria-label={`Delete ${project.name}`}>
            <Trash2 size={12} />
          </button>
        </div>
      </div>
    </article>
  );
}

export function DashboardView({
  language,
  onLanguageChange,
  vadEnabled,
  onVadChange,
  busyMessage,
  busyProgress,
  asrJobState,
  canCancelJob,
  onCancelJob,
  errorMessage,
  systemStatus,
  onGenerate,
  projects = [],
  projectsLoading = false,
  openingProjectId = null,
  storageInfo = null,
  onOpenProject,
  onRenameProject,
  onDuplicateProject,
  onDeleteProject,
  onOpenSettings,
}) {
  const videoInputRef = useRef(null);
  const subInputRef = useRef(null);
  const [section, setSection] = useState('new'); // home | new | projects | captions | motion
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('recent');
  const [renameTarget, setRenameTarget] = useState(null);
  const [renameValue, setRenameValue] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);

  const [selectedVideo, setSelectedVideo] = useState(null);
  const [selectedSrt, setSelectedSrt] = useState(null);
  const [validationErrors, setValidationErrors] = useState({ video: '', srt: '', form: '' });
  const [dragVideo, setDragVideo] = useState(false);
  const [dragSrt, setDragSrt] = useState(false);

  const isSubmitting = Boolean(busyMessage);

  const filteredProjects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const base = q
      ? projects.filter((p) =>
          String(p.name || '').toLowerCase().includes(q)
          || String(p.original_filename || '').toLowerCase().includes(q)
          || String(p.language || '').toLowerCase().includes(q),
        )
      : [...projects];
    if (sortBy === 'name') {
      base.sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')));
    } else if (sortBy === 'created') {
      base.sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0));
    } else {
      base.sort((a, b) => Number(b.updated_at || 0) - Number(a.updated_at || 0));
    }
    return base;
  }, [projects, searchQuery, sortBy]);

  const recentProjects = useMemo(() => projects.slice(0, 4), [projects]);

  const handleSelectVideo = (file) => {
    if (!file || isSubmitting) return;
    if (!hasExt(file.name, VIDEO_EXTS)) {
      setValidationErrors((p) => ({ ...p, video: `Unsupported video format. Use ${VIDEO_EXTS.join(', ')}.`, form: '' }));
      return;
    }
    if (file.size <= 0) {
      setValidationErrors((p) => ({ ...p, video: 'Selected video file is empty.', form: '' }));
      return;
    }
    setSelectedVideo(file);
    setValidationErrors((p) => ({ ...p, video: '', form: '' }));
  };

  const handleSelectSrt = async (file) => {
    if (!file || isSubmitting) return;
    if (!hasExt(file.name, ['.srt'])) {
      setValidationErrors((p) => ({ ...p, srt: 'Only .srt subtitle files are supported.', form: '' }));
      return;
    }
    if (file.size <= 0) {
      setValidationErrors((p) => ({ ...p, srt: 'Selected SRT file is empty.', form: '' }));
      return;
    }
    let text = '';
    if (typeof file.text === 'function') {
      text = await file.text().catch(() => '');
    } else if (typeof FileReader !== 'undefined') {
      text = await new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => resolve('');
        reader.readAsText(file);
      });
    }
    if (!text.includes('-->')) {
      setValidationErrors((p) => ({ ...p, srt: 'Invalid SRT format: missing timestamp markers (-->).', form: '' }));
      return;
    }
    setSelectedSrt(file);
    setValidationErrors((p) => ({ ...p, srt: '', form: '' }));
  };

  const handleGenerateClick = async () => {
    if (isSubmitting) return;
    if (!selectedVideo && !selectedSrt) {
      setValidationErrors((p) => ({ ...p, form: 'Please select a video file (and/or an .srt file) before generating.' }));
      return;
    }
    if (validationErrors.video || validationErrors.srt) return;
    setValidationErrors({ video: '', srt: '', form: '' });
    await onGenerate({ videoFile: selectedVideo, srtFile: selectedSrt });
  };

  const handleOpenRename = (proj) => {
    setRenameTarget(proj);
    setRenameValue(proj.name || '');
  };

  const handleConfirmRename = async (e) => {
    e.preventDefault();
    if (!renameTarget || !renameValue.trim()) return;
    await onRenameProject?.(renameTarget.id, renameValue.trim());
    setRenameTarget(null);
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    await onDeleteProject?.(deleteTarget.id);
    setDeleteTarget(null);
  };

  const hw = systemStatus?.hardware;
  const geminiReady = systemStatus?.gemini?.configured;
  const canGenerate = Boolean((selectedVideo || selectedSrt) && !validationErrors.video && !validationErrors.srt && !isSubmitting);
  const showUploadView = section === 'new' || section === 'captions' || section === 'motion';
  const totalBytes = storageInfo?.total_project_bytes || 0;
  const totalProjects = storageInfo?.total_projects ?? projects.length;

  return (
    <div className="dash-shell">
      <aside className="dash-sidebar" aria-label="Dashboard Navigation">
        <nav className="dash-nav">
          <button type="button" className={`dash-nav-item ${section === 'home' ? 'active' : ''}`} onClick={() => setSection('home')}>
            <Home size={16} />
            <span>Home</span>
          </button>
          <button type="button" className={`dash-nav-item ${section === 'new' ? 'active' : ''}`} onClick={() => setSection('new')}>
            <Plus size={16} />
            <span>New Project</span>
          </button>
          <button type="button" className={`dash-nav-item ${section === 'projects' ? 'active' : ''}`} onClick={() => setSection('projects')}>
            <FolderOpen size={16} />
            <span>My Projects</span>
            {totalProjects > 0 && <span className="dash-nav-count">{totalProjects}</span>}
          </button>
          <button type="button" className={`dash-nav-item ${section === 'captions' ? 'active' : ''}`} onClick={() => setSection('captions')}>
            <Captions size={16} />
            <span>Auto Captions</span>
          </button>
          <button type="button" className="dash-nav-item" onClick={() => onOpenSettings?.()}>
            <Settings size={16} />
            <span>Settings</span>
          </button>
        </nav>

        <div className="dash-storage-box">
          <div className="dash-storage-title">
            <HardDrive size={13} />
            <span>Local Storage</span>
          </div>
          <div className="dash-storage-meta">
            <span>{totalProjects} project{totalProjects === 1 ? '' : 's'}</span>
            <span>{formatBytes(totalBytes)}</span>
          </div>
        </div>
      </aside>

      <main className="dashboard">
        {errorMessage && !showUploadView && (
          <div className="alert-banner" style={{ marginBottom: 14 }}>{errorMessage}</div>
        )}
        {section === 'home' && (
          <>
            <section className="dash-welcome">
              <div>
                <h1 className="hero-title">
                  CaparyAI <span className="hero-title-accent">Studio</span>
                </h1>
                <p className="hero-sub" style={{ textAlign: 'left', marginTop: 6 }}>
                  Resume saved edits or create a new caption project.
                </p>
              </div>
              <button type="button" className="btn btn-primary btn-cta" onClick={() => setSection('new')}>
                <Plus size={17} />
                Create New Project
              </button>
            </section>

            <section className="dash-section">
              <div className="dash-section-head">
                <h2>Recent Projects</h2>
                {projects.length > 0 && (
                  <button type="button" className="btn btn-sm" onClick={() => setSection('projects')}>
                    View All ({projects.length})
                  </button>
                )}
              </div>
              {projectsLoading ? (
                <div className="empty-card muted">Loading saved projects...</div>
              ) : recentProjects.length === 0 ? (
                <div className="empty-card">
                  <p className="muted" style={{ margin: 0 }}>No saved projects yet. Upload a video to create your first project.</p>
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => setSection('new')}>
                    <Plus size={14} />
                    New Project
                  </button>
                </div>
              ) : (
                <div className="proj-grid">
                  {recentProjects.map((p) => (
                    <ProjectCard
                      key={p.id}
                      project={p}
                      openingProjectId={openingProjectId}
                      onOpen={(id) => onOpenProject?.(id)}
                      onRename={handleOpenRename}
                      onDuplicate={(id) => onDuplicateProject?.(id)}
                      onDelete={(proj) => setDeleteTarget(proj)}
                    />
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {section === 'projects' && (
          <section className="dash-section">
            <div className="dash-section-head">
              <div>
                <h1 className="hero-title" style={{ fontSize: '1.45rem' }}>My Projects</h1>
                <div className="muted">{filteredProjects.length} of {totalProjects} projects · {formatBytes(totalBytes)} used</div>
              </div>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setSection('new')}>
                <Plus size={14} />
                New Project
              </button>
            </div>

            <div className="dash-toolbar">
              <div className="search-wrap">
                <Search size={14} />
                <input
                  type="text"
                  className="text-input search-input"
                  placeholder="Search projects by name, filename, or language..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  aria-label="Search projects"
                />
              </div>
              <select
                className="select-input"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                aria-label="Sort projects"
              >
                <option value="recent">Recently Edited</option>
                <option value="created">Date Created</option>
                <option value="name">Name</option>
              </select>
            </div>

            {projectsLoading ? (
              <div className="empty-card muted">Loading projects...</div>
            ) : filteredProjects.length === 0 ? (
              <div className="empty-card">
                <p className="muted" style={{ margin: 0 }}>
                  {searchQuery ? 'No projects match your search.' : 'No saved projects yet.'}
                </p>
              </div>
            ) : (
              <div className="proj-grid">
                {filteredProjects.map((p) => (
                  <ProjectCard
                    key={p.id}
                    project={p}
                    onOpen={(id) => onOpenProject?.(id)}
                    onRename={handleOpenRename}
                    onDuplicate={(id) => onDuplicateProject?.(id)}
                    onDelete={(proj) => setDeleteTarget(proj)}
                  />
                ))}
              </div>
            )}
          </section>
        )}

        {showUploadView && (
          <>
            <section className="hero-card">
              <img src="/logo.webp" alt="CaparyAI logo" className="hero-logo" />
              <h1 className="hero-title">
                CaparyAI <span className="hero-title-accent">Studio</span>
              </h1>
              <p className="hero-sub">
                AI-powered captions, Hindi/Hinglish transliteration &amp; 4K export.
              </p>

              <div className="upload-shell">
                <div className="controls-row">
                  <label className="muted" htmlFor="dash-lang">Language:</label>
                  <select
                    id="dash-lang"
                    className="select-input"
                    value={language}
                    onChange={(e) => onLanguageChange(e.target.value)}
                    disabled={isSubmitting}
                  >
                    {LANGUAGE_OPTIONS.map((opt) => (
                      <option key={opt.code} value={opt.code}>{opt.label}</option>
                    ))}
                  </select>

                  <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 7, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={vadEnabled}
                      onChange={(e) => onVadChange(e.target.checked)}
                      disabled={isSubmitting}
                    />
                    Silero VAD + Tail Recovery
                  </label>
                </div>

                <div className="upload-grid">
                  <div
                    className={`dropzone-card ${dragVideo ? 'drag-active' : ''}`}
                    onDragOver={(e) => { e.preventDefault(); setDragVideo(true); }}
                    onDragLeave={() => setDragVideo(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragVideo(false);
                      const f = e.dataTransfer.files?.[0];
                      if (f) handleSelectVideo(f);
                    }}
                  >
                    <div className="dropzone-title">1. Video Upload</div>
                    <input
                      ref={videoInputRef}
                      type="file"
                      aria-label="Video Upload"
                      accept="video/mp4,video/webm,video/quicktime,video/x-matroska,.mp4,.webm,.mov,.mkv"
                      hidden
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleSelectVideo(f);
                        e.target.value = '';
                      }}
                    />
                    {selectedVideo ? (
                      <div style={{ fontSize: '0.8rem', display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'center' }}>
                        <div style={{ fontWeight: 500, wordBreak: 'break-all' }}>{selectedVideo.name}</div>
                        <div className="muted">{formatBytes(selectedVideo.size)} · Ready</div>
                        <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
                          <button type="button" className="btn btn-sm" disabled={isSubmitting} onClick={() => videoInputRef.current?.click()}>
                            Replace Video
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={isSubmitting}
                            onClick={() => { setSelectedVideo(null); setValidationErrors((p) => ({ ...p, video: '' })); }}
                            title="Remove Video"
                          >
                            <Trash2 size={13} />
                            Remove
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <button type="button" className="btn" disabled={isSubmitting} onClick={() => videoInputRef.current?.click()}>
                          <Upload size={15} color="#f97316" />
                          Select or Drop Video
                        </button>
                        <div className="dropzone-hint">MP4, MOV, MKV, WebM</div>
                      </>
                    )}
                    {validationErrors.video && <div className="alert-banner" style={{ padding: 6, fontSize: '0.74rem' }}>{validationErrors.video}</div>}
                  </div>

                  <div
                    className={`dropzone-card ${dragSrt ? 'drag-active' : ''}`}
                    onDragOver={(e) => { e.preventDefault(); setDragSrt(true); }}
                    onDragLeave={() => setDragSrt(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragSrt(false);
                      const f = e.dataTransfer.files?.[0];
                      if (f) handleSelectSrt(f);
                    }}
                  >
                    <div className="dropzone-title">2. SRT Upload (Optional)</div>
                    <input
                      ref={subInputRef}
                      type="file"
                      aria-label="SRT Upload"
                      accept=".srt"
                      hidden
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleSelectSrt(f);
                        e.target.value = '';
                      }}
                    />
                    {selectedSrt ? (
                      <div style={{ fontSize: '0.8rem', display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'center' }}>
                        <div style={{ fontWeight: 500, wordBreak: 'break-all' }}>{selectedSrt.name}</div>
                        <div className="muted">{formatBytes(selectedSrt.size)} · Valid SRT</div>
                        <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
                          <button type="button" className="btn btn-sm" disabled={isSubmitting} onClick={() => subInputRef.current?.click()}>
                            Replace SRT
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={isSubmitting}
                            onClick={() => { setSelectedSrt(null); setValidationErrors((p) => ({ ...p, srt: '' })); }}
                            title="Remove SRT"
                          >
                            <Trash2 size={13} />
                            Remove
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <button type="button" className="btn" disabled={isSubmitting} onClick={() => subInputRef.current?.click()}>
                          <FileText size={15} color="#f97316" />
                          Select or Drop .SRT
                        </button>
                        <div className="dropzone-hint">External subtitles (.srt)</div>
                      </>
                    )}
                    {validationErrors.srt && <div className="alert-banner" style={{ padding: 6, fontSize: '0.74rem' }}>{validationErrors.srt}</div>}
                  </div>
                </div>

                <button type="button" className="btn btn-primary btn-cta" disabled={!canGenerate} onClick={handleGenerateClick}>
                  <Sparkles size={16} />
                  {isSubmitting ? (busyMessage || 'Generating...') : 'Generate'}
                </button>

                {validationErrors.form && <div className="alert-banner">{validationErrors.form}</div>}

                {isSubmitting && (
                  <div style={{ width: '100%', maxWidth: 480, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.78rem' }}>
                      <span style={{ fontWeight: 600 }}>
                        Stage: {STAGE_LABELS[asrJobState?.stage] || asrJobState?.stage || 'Processing'}
                        {asrJobState?.stageElapsedS > 0 ? ` (${asrJobState.stageElapsedS.toFixed(1)}s)` : ''}
                      </span>
                      <span className="muted">
                        {asrJobState?.audioDurationS > 0 && asrJobState?.audioProcessedS > 0
                          ? `${asrJobState.audioProcessedS.toFixed(1)}s / ${asrJobState.audioDurationS.toFixed(1)}s`
                          : `${Math.round((busyProgress || 0) * 100)}%`}
                        {asrJobState?.segmentsCompleted > 0 ? ` · ${asrJobState.segmentsCompleted} segs` : ''}
                        {asrJobState?.processingSpeed > 0 ? ` · ${asrJobState.processingSpeed.toFixed(1)}x` : ''}
                      </span>
                    </div>
                    <div style={{ height: 7, borderRadius: 999, background: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
                      <div
                        style={{
                          height: '100%',
                          width: `${Math.round((busyProgress || 0) * 100)}%`,
                          background: 'var(--accent-gradient)',
                          transition: 'width 0.2s ease',
                        }}
                      />
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem' }}>
                      <span className="muted">{busyMessage}</span>
                      {canCancelJob && (
                        <button type="button" className="btn btn-sm" onClick={onCancelJob}>Cancel</button>
                      )}
                    </div>
                  </div>
                )}

                {errorMessage && <div className="alert-banner">{errorMessage}</div>}
              </div>
            </section>

            {recentProjects.length > 0 && (
              <section className="dash-section">
                <div className="dash-section-head">
                  <h2>Recent Projects</h2>
                  <button type="button" className="btn btn-sm" onClick={() => setSection('projects')}>
                    All Projects ({projects.length})
                  </button>
                </div>
                <div className="proj-grid">
                  {recentProjects.map((p) => (
                    <ProjectCard
                      key={p.id}
                      project={p}
                      openingProjectId={openingProjectId}
                      onOpen={(id) => onOpenProject?.(id)}
                      onRename={handleOpenRename}
                      onDuplicate={(id) => onDuplicateProject?.(id)}
                      onDelete={(proj) => setDeleteTarget(proj)}
                    />
                  ))}
                </div>
              </section>
            )}

            <section className="info-grid">
              <div className="glass-card">
                <div className="info-card-head">
                  <span className="info-icon-badge"><Cpu size={15} /></span>
                  <h3>Hardware Acceleration</h3>
                </div>
                <p className="muted">
                  {hw ? `${hw.device.toUpperCase()} (${hw.compute_type}) · ${hw.default_model}` : 'Connecting to backend...'}
                </p>
              </div>
              <div className="glass-card">
                <div className="info-card-head">
                  <span className="info-icon-badge"><Sparkles size={15} /></span>
                  <h3>Hindi &amp; Hinglish AI</h3>
                </div>
                <p className="muted">
                  {geminiReady ? `Gemini ready (${systemStatus?.gemini?.model}) for Hindi → Roman Hinglish.` : 'Add GEMINI_API_KEY in .env for Hinglish conversion.'}
                </p>
              </div>
              <div className="glass-card">
                <div className="info-card-head">
                  <span className="info-icon-badge"><Film size={15} /></span>
                  <h3>FFmpeg Pipeline</h3>
                </div>
                <p className="muted">
                  {systemStatus?.ffmpeg_available ? 'FFmpeg & FFprobe ready for 4K export.' : 'Install FFmpeg on PATH for export.'}
                </p>
              </div>
            </section>
          </>
        )}
      </main>

      {renameTarget && (
        <div className="modal-backdrop" onClick={() => setRenameTarget(null)}>
          <form className="modal-panel" style={{ maxWidth: 420 }} onSubmit={handleConfirmRename} onClick={(e) => e.stopPropagation()}>
            <h3 style={{ margin: 0 }}>Rename Project</h3>
            <input
              type="text"
              className="text-input"
              value={renameValue}
              onChange={(e) => setRenameValue(e.target.value)}
              autoFocus
              maxLength={120}
              aria-label="Project Name"
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn btn-sm" onClick={() => setRenameTarget(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary btn-sm" disabled={!renameValue.trim()}>Save Name</button>
            </div>
          </form>
        </div>
      )}

      {deleteTarget && (
        <div className="modal-backdrop" onClick={() => setDeleteTarget(null)}>
          <div className="modal-panel" style={{ maxWidth: 440 }} onClick={(e) => e.stopPropagation()}>
            <h3 style={{ margin: 0 }}>Delete Project?</h3>
            <p className="muted" style={{ margin: 0 }}>
              Permanently delete <strong>{deleteTarget.name}</strong>? Its saved transcript, thumbnail, and project metadata will be removed.
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn btn-sm" onClick={() => setDeleteTarget(null)}>Cancel</button>
              <button type="button" className="btn btn-sm btn-danger-solid" onClick={handleConfirmDelete}>Delete Permanently</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
