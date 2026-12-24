import { Activity, ArrowLeft, Captions, Check, Cpu, Download, Film, Github, Globe, Linkedin, Redo2, Save, Settings, Undo2 } from 'lucide-react';

const CREATOR_LINKS = [
  {
    href: 'https://github.com/deepakarya2011',
    label: 'GitHub',
    title: 'Deepak Arya on GitHub',
    Icon: Github,
  },
  {
    href: 'https://www.linkedin.com/in/deepak-arya-860881276/',
    label: 'LinkedIn',
    title: 'Deepak Arya on LinkedIn',
    Icon: Linkedin,
  },
  {
    href: 'https://aboutarya.vercel.app/',
    label: 'Portfolio',
    title: 'Deepak Arya Personal Portfolio',
    Icon: Globe,
  },
];

export function TopBar({
  hasProject,
  projectName,
  activeMode,
  onModeChange,
  systemStatus,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  saveState = 'idle',
  onSaveProject,
  onBackToDashboard,
  onOpenSettings,
  onOpenExport,
}) {
  const hw = systemStatus?.hardware;
  const hwLabel = hw
    ? hw.device === 'cuda'
      ? `CUDA · ${hw.default_model}`
      : `CPU INT8 · ${hw.default_model}`
    : 'Checking hardware...';

  return (
    <header className="topbar">
      <div className="brand">
        {hasProject && (
          <button type="button" className="btn btn-sm" onClick={onBackToDashboard} title="Back to Dashboard">
            <ArrowLeft size={14} />
          </button>
        )}
        <img src="/logo.webp" alt="CaparyAI logo" className="brand-logo" />
        <span>CaparyAI</span>
        <span className="brand-byline">By Deepak Arya</span>
        {hasProject && <span className="filename-chip" title={projectName}>{projectName}</span>}
      </div>

      {hasProject && (
        <nav className="nav-tabs" aria-label="Workspace Sections">
          <button
            type="button"
            className={`nav-tab ${activeMode === 'captions' ? 'active' : ''}`}
            onClick={() => onModeChange('captions')}
          >
            <Captions size={14} />
            Captions
          </button>
          <button
            type="button"
            className={`nav-tab ${activeMode === 'video' ? 'active' : ''}`}
            onClick={() => onModeChange('video')}
          >
            <Film size={14} />
            Video
          </button>
          <button
            type="button"
            className={`nav-tab ${activeMode === 'timeline' ? 'active' : ''}`}
            onClick={() => onModeChange('timeline')}
          >
            <Activity size={14} />
            Timeline
          </button>
        </nav>
      )}

      <div className="topbar-actions">
        <span className="pill-status" title={hw?.gpu_name || hw?.cpu_name || ''}>
          <Cpu size={13} />
          {hwLabel}
        </span>

        {hasProject && (
          <>
            {onSaveProject && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={onSaveProject}
                disabled={saveState === 'saving'}
                title={saveState === 'error' ? 'Save failed — click to retry' : 'Save project'}
                aria-label="Save Project"
                style={saveState === 'error' ? { borderColor: 'rgba(244,63,94,0.6)', color: '#fda4af' } : undefined}
              >
                {saveState === 'saved' ? <Check size={13} color="#10b981" /> : <Save size={13} />}
                {saveState === 'saving' ? 'Saving...' : saveState === 'saved' ? 'Saved' : saveState === 'error' ? 'Retry Save' : 'Save'}
              </button>
            )}
            <button type="button" className="btn btn-sm" onClick={onUndo} disabled={!canUndo} title="Undo (Ctrl+Z)">
              <Undo2 size={14} />
            </button>
            <button type="button" className="btn btn-sm" onClick={onRedo} disabled={!canRedo} title="Redo (Ctrl+Shift+Z)">
              <Redo2 size={14} />
            </button>
          </>
        )}

        <div className="social-links" role="group" aria-label="Creator links">
          {CREATOR_LINKS.map(({ href, label, title, Icon }) => (
            <a
              key={label}
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-sm social-link-btn"
              aria-label={label}
              title={title}
            >
              <Icon size={14} />
            </a>
          ))}
        </div>

        <button type="button" className="btn btn-sm" onClick={onOpenSettings} title="System & API Settings">
          <Settings size={14} />
        </button>

        {hasProject && (
          <button type="button" className="btn btn-primary btn-sm" onClick={onOpenExport}>
            <Download size={14} />
            Export
          </button>
        )}
      </div>
    </header>
  );
}
