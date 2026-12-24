import { useEffect, useMemo, useState } from 'react';
import {
  AlignCenter, AlignLeft, AlignRight, ArrowLeftRight, Check, ChevronLeft, Copy, LayoutGrid, Move, Orbit, Palette, Pencil, Plus, RotateCcw, Save, Search, SlidersHorizontal, Sparkles, Star, Trash2, Type,
} from 'lucide-react';
import { ANIMATION_OPTIONS, EXIT_ANIMATION_OPTIONS } from '../templates/animations/animationCatalog';
import { EFFECTS_CATALOG } from '../templates/effects/effectsCatalog';
import { TRANSITIONS_CATALOG, TRANSITION_DIRECTION_OPTIONS, TRANSITION_EASE_OPTIONS } from '../templates/transitions/transitionsCatalog';
import { FONT_OPTIONS } from '../templates/fonts/fontCatalog';
import { templateManager } from '../templates/templateManagement';
import { FILTER_PILLS, ORIGINAL_TEMPLATES, searchTemplates, TEMPLATE_BY_ID, TEMPLATE_CATEGORIES } from '../templates/templateRegistry';
import { ensureFontsLoaded } from '../utils/customCaptionPresetParser';
import { OriginalCaptionRenderer } from '../templates/templateRenderer';

const PORTRAIT_BACKDROPS = [
  'linear-gradient(155deg, #1e293b 0%, #0f172a 55%, #312e81 100%)',
  'linear-gradient(155deg, #27272a 0%, #18181b 55%, #422006 100%)',
  'linear-gradient(155deg, #1f2937 0%, #090d16 55%, #064e3b 100%)',
  'linear-gradient(155deg, #292524 0%, #0c0a09 55%, #4c1d95 100%)',
  'linear-gradient(155deg, #0f172a 0%, #020617 55%, #831843 100%)',
  'linear-gradient(155deg, #1e1b4b 0%, #090d16 55%, #164e63 100%)',
];

export const CAPTION_TOOLS = [
  { id: 'templates', label: 'Templates', Icon: LayoutGrid },
  { id: 'typography', label: 'Typography', Icon: Type },
  { id: 'style', label: 'Style', Icon: Palette },
  { id: 'position', label: 'Position', Icon: Move },
  { id: 'motion', label: 'Motion', Icon: Orbit },
  { id: 'effects', label: 'Effects', Icon: Sparkles },
  { id: 'transitions', label: 'Transitions', Icon: ArrowLeftRight },
  { id: 'layout', label: 'Layout', Icon: SlidersHorizontal },
];

export function CaptionToolRail({ activeTool, onSelectTool }) {
  return (
    <aside className="tool-rail" aria-label="Caption Tools">
      {CAPTION_TOOLS.map(({ id, label, Icon }) => (
        <button
          key={id}
          type="button"
          className={`rail-btn ${activeTool === id ? 'active' : ''}`}
          onClick={() => onSelectTool(activeTool === id ? null : id)}
          title={label}
        >
          <Icon size={17} />
          <span>{label}</span>
        </button>
      ))}
    </aside>
  );
}

export function CaptionToolDrawer({
  activeTool,
  selectedTemplateId,
  captionStyle,
  aspectRatio,
  onSelectTemplate,
  onResetTemplate,
  onUpdateStyle,
  onAspectRatioChange,
  applyScope = 'project',
  onApplyScopeChange,
  selectedWordIndex = null,
  onClearWordSelection,
  mediaEdits,
  onUpdateMediaEdits,
  segments = [],
  duration = 0,
  onResetFontSize,
  onResetTextScale,
  activeSegmentText = '',
}) {
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [mgrSnap, setMgrSnap] = useState(() => templateManager.snapshot());
  const [presetName, setPresetName] = useState('');
  const [renamingId, setRenamingId] = useState(null);
  const [renameText, setRenameText] = useState('');
  const [templateError, setTemplateError] = useState('');
  const [fxId, setFxId] = useState(EFFECTS_CATALOG[0].id);
  const [fxIntensity, setFxIntensity] = useState(0.65);
  const [fxStart, setFxStart] = useState(0);
  const [fxEnd, setFxEnd] = useState(Math.max(2, Math.round(duration || 5)));
  const [trId, setTrId] = useState(TRANSITIONS_CATALOG[0].id);
  const [trClipIdx, setTrClipIdx] = useState(0);
  const [trDuration, setTrDuration] = useState(0.35);
  const [trDirection, setTrDirection] = useState('left');
  const [trIntensity, setTrIntensity] = useState(0.7);
  const [trEase, setTrEase] = useState('ease-out');

  const duplicateTemplate = async () => {
    if (!selectedTemplateObj) return;
    setTemplateError('');
    try {
      const saved = await templateManager.saveCustomTemplate(
        `${selectedTemplateObj.name} Copy`,
        selectedTemplateObj.parentTemplateId || selectedTemplateObj.id,
        captionStyle,
      );
      onSelectTemplate(saved);
    } catch (err) {
      setTemplateError(err?.message || 'Could not duplicate template');
    }
  };

  useEffect(() => {
    const unsub = templateManager.subscribe(setMgrSnap);
    void templateManager.hydrate();
    return unsub;
  }, []);

  const favorites = mgrSnap.favorites;
  const customPresets = mgrSnap.customTemplates;

  const selectedTemplateObj =
    TEMPLATE_BY_ID[selectedTemplateId] ||
    customPresets.find((t) => t.id === selectedTemplateId) ||
    null;

  const saveCustomPreset = async () => {
    setTemplateError('');
    try {
      const candidate = presetName.trim() || `Custom ${customPresets.length + 1}`;
      const saved = await templateManager.saveCustomTemplate(
        candidate,
        selectedTemplateObj?.parentTemplateId || selectedTemplateObj?.id || null,
        captionStyle,
      );
      setPresetName('');
      onSelectTemplate(saved);
    } catch (err) {
      setTemplateError(err?.message || 'Could not save custom template');
    }
  };

  const overwriteCustomPreset = async () => {
    if (!selectedTemplateObj?.isCustom) return;
    setTemplateError('');
    try {
      await templateManager.overwriteCustomTemplate(selectedTemplateObj.id, captionStyle);
    } catch (err) {
      setTemplateError(err?.message || 'Could not overwrite custom template');
    }
  };

  const commitRenamePreset = async (id) => {
    setTemplateError('');
    try {
      await templateManager.renameCustomTemplate(id, renameText);
      setRenamingId(null);
      setRenameText('');
    } catch (err) {
      setTemplateError(err?.message || 'Could not rename custom template');
    }
  };

  const deleteCustomPreset = async (e, id) => {
    e.stopPropagation();
    setTemplateError('');
    try {
      await templateManager.deleteCustomTemplate(id);
    } catch (err) {
      setTemplateError(err?.message || 'Could not delete custom template');
    }
  };

  const toggleFavorite = (e, id) => {
    e.stopPropagation();
    void templateManager.toggleFavorite(id);
  };

  const allPool = useMemo(() => [...customPresets, ...ORIGINAL_TEMPLATES], [customPresets]);

  const gallerySections = useMemo(() => {
    const baseSections = TEMPLATE_CATEGORIES.map((cat) => ({
      id: cat.id,
      label: cat.label,
      cardType: cat.cardType,
      previewCount: 3,
      templates: ORIGINAL_TEMPLATES.filter((t) => t.category === cat.id),
    }));
    if (customPresets.length > 0) {
      return [{ id: 'custom', label: 'Saved', cardType: 'compact', previewCount: 6, templates: customPresets }, ...baseSections];
    }
    return baseSections;
  }, [customPresets]);

  const filteredTemplates = useMemo(() => {
    if (search.trim()) {
      return searchTemplates(allPool, search);
    }
    if (category === 'custom') return customPresets;
    if (category === 'favorites') return allPool.filter((t) => favorites.has(t.id));
    if (category === 'recent') {
      return mgrSnap.recent.map((id) => TEMPLATE_BY_ID[id] || customPresets.find((c) => c.id === id)).filter(Boolean);
    }
    const sec = gallerySections.find((s) => s.id === category);
    return sec ? sec.templates : ORIGINAL_TEMPLATES;
  }, [search, category, allPool, customPresets, favorites, mgrSnap.recent, gallerySections]);

  const showGroupedSections = category === 'all' && !search.trim();

  const renderTemplateCard = (tpl, cardType = 'compact', idx = 0) => {
    const isFav = favorites.has(tpl.id);
    const isPortrait = cardType === 'portrait';
    const bgStyle = isPortrait
      ? { background: PORTRAIT_BACKDROPS[idx % PORTRAIT_BACKDROPS.length] }
      : undefined;
    const sampleWords = tpl.sampleTokens
      ? tpl.sampleTokens.map((tok) => ({ text: tok.emphasis ? `*${tok.text}*` : tok.text, start: 0, end: 1 }))
      : (tpl.sample || ['Style', 'you want.']).map((text) => ({ text, start: 0, end: 1 }));
    return (
      <div
        key={tpl.id}
        data-template-id={tpl.id}
        className={`tpl-card ${isPortrait ? 'tpl-card-portrait' : 'tpl-card-compact'} ${selectedTemplateId === tpl.id ? 'selected' : ''}`}
        onClick={() => {
          ensureFontsLoaded([tpl.style?.fontFamily, tpl.style?.emphasisFont?.family]);
          onSelectTemplate(tpl);
        }}
        role="button"
        tabIndex={0}
        title={tpl.description}
        onKeyDown={(e) => { if (e.key === 'Enter') onSelectTemplate(tpl); }}
      >
        <div
          className="tpl-preview-stage"
          style={{
            ...bgStyle,
            fontSize: isPortrait ? '14px' : '13px',
          }}
        >
          <div
            style={{
              backgroundColor: tpl.style.bgColor,
              borderRadius: `${Math.min(10, tpl.style.borderRadius ?? 8)}px`,
              padding: tpl.style.bgColor && tpl.style.bgColor !== 'transparent' ? '2px 7px' : '0 2px',
              rotate: tpl.style.rotation ? `${tpl.style.rotation}deg` : undefined,
              textShadow: tpl.style.outlineWidth ? `0 1px ${tpl.style.outlineWidth}px ${tpl.style.outlineColor}` : 'none',
            }}
          >
            <OriginalCaptionRenderer tokens={sampleWords} captionStyle={tpl.style} hasTiming={false} isThumbnail />
          </div>
        </div>
        <div className="tpl-card-footer">
          <span className="tpl-card-name">{tpl.name}</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            {tpl.isCustom && (
              <button
                type="button"
                aria-label={`Delete ${tpl.name}`}
                onClick={(e) => deleteCustomPreset(e, tpl.id)}
                style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: '#64748b', display: 'flex' }}
              >
                <Trash2 size={10} />
              </button>
            )}
            <button
              type="button"
              aria-label={`Favorite ${tpl.name}`}
              onClick={(e) => toggleFavorite(e, tpl.id)}
              style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: isFav ? '#facc15' : '#475569', display: 'flex' }}
            >
              <Star size={10} fill={isFav ? '#facc15' : 'none'} />
            </button>
          </div>
        </div>
      </div>
    );
  };

  if (!activeTool) return null;

  const toolTitle = CAPTION_TOOLS.find((t) => t.id === activeTool)?.label || 'Tool';

  return (
    <section className="tool-drawer" aria-label={`${toolTitle} Settings`}>
      <div className="pane-header">{toolTitle.toUpperCase()}</div>
      <div className="pane-body">
        {activeTool === 'templates' && (
          <>
            <div style={{ position: 'relative' }}>
              <Search size={13} style={{ position: 'absolute', left: 9, top: 10, color: '#64748b' }} />
              <input
                type="text"
                className="text-input"
                style={{ width: '100%', paddingLeft: 28, fontSize: '0.8rem' }}
                placeholder={`Search ${ORIGINAL_TEMPLATES.length} templates...`}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {FILTER_PILLS.map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  className={`btn btn-sm ${category === pill.id ? 'btn-primary' : ''}`}
                  style={{ padding: '3px 7px', fontSize: '0.7rem' }}
                  onClick={() => setCategory(pill.id)}
                >
                  {pill.label}
                </button>
              ))}
            </div>

            {selectedTemplateObj && (
              <div className="glass-card" style={{ padding: 7, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                  <span style={{ fontSize: '0.72rem', fontWeight: 600 }}>Active: {selectedTemplateObj.name}</span>
                  <div style={{ display: 'flex', gap: 4 }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                      onClick={duplicateTemplate}
                      title="Duplicate active template"
                    >
                      <Copy size={11} />
                    </button>
                    {selectedTemplateObj.isCustom && (
                      <>
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                          onClick={() => {
                            setRenamingId(selectedTemplateObj.id);
                            setRenameText(selectedTemplateObj.name);
                          }}
                          title="Rename custom template"
                        >
                          <Pencil size={11} />
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                          onClick={overwriteCustomPreset}
                          title="Overwrite custom template with current styling"
                        >
                          <Save size={11} />
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                      onClick={() => (onResetTemplate ? onResetTemplate(selectedTemplateObj) : onSelectTemplate(selectedTemplateObj))}
                      title="Reset to original template settings"
                    >
                      <RotateCcw size={11} /> Reset
                    </button>
                  </div>
                </div>
                {onApplyScopeChange && (
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4, fontSize: '0.68rem' }}>
                    <span className="muted">Apply to:</span>
                    <div style={{ display: 'flex', gap: 4 }}>
                      <button
                        type="button"
                        className={`btn btn-sm ${applyScope === 'segment' ? 'btn-primary' : ''}`}
                        style={{ padding: '2px 6px', fontSize: '0.66rem' }}
                        onClick={() => onApplyScopeChange('segment')}
                      >
                        Selected Segment
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${applyScope === 'project' ? 'btn-primary' : ''}`}
                        style={{ padding: '2px 6px', fontSize: '0.66rem' }}
                        onClick={() => onApplyScopeChange('project')}
                      >
                        Whole Project
                      </button>
                    </div>
                  </div>
                )}
                {renamingId === selectedTemplateObj.id && (
                  <div style={{ display: 'flex', gap: 4 }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '2px 6px', fontSize: '0.68rem' }}
                      onClick={duplicateTemplate}
                      title="Duplicate active template"
                    >
                      <Copy size={11} />
                    </button>
                    <input
                      type="text"
                      className="text-input"
                      style={{ flex: 1, fontSize: '0.72rem', padding: '3px 6px' }}
                      value={renameText}
                      onChange={(e) => setRenameText(e.target.value)}
                    />
                    <button type="button" className="btn btn-sm btn-primary" style={{ padding: '3px 7px' }} onClick={() => commitRenamePreset(selectedTemplateObj.id)} aria-label="Confirm Rename">
                      <Check size={12} />
                    </button>
                  </div>
                )}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.66rem' }}>
                    <input
                      type="color"
                      value={String(captionStyle.textColor || '#ffffff').slice(0, 7)}
                      onChange={(e) => onUpdateStyle({ textColor: e.target.value })}
                      style={{ width: 18, height: 18, border: 'none', background: 'transparent', padding: 0 }}
                    />
                    Text
                  </label>
                  <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.66rem' }}>
                    <input
                      type="color"
                      value={String(captionStyle.highlightColor || '#22d3ee').slice(0, 7)}
                      onChange={(e) => onUpdateStyle({ highlightColor: e.target.value })}
                      style={{ width: 18, height: 18, border: 'none', background: 'transparent', padding: 0 }}
                    />
                    Active
                  </label>
                  <label className="muted" style={{ flex: 1, fontSize: '0.66rem' }}>
                    Size ({captionStyle.fontSize}px)
                    <input
                      type="range"
                      min={16}
                      max={64}
                      value={captionStyle.fontSize || 30}
                      onChange={(e) => onUpdateStyle({ fontSize: Number(e.target.value) })}
                      style={{ width: '100%', accentColor: '#22d3ee' }}
                    />
                  </label>
                </div>
                {templateError && <div style={{ color: '#fda4af', fontSize: '0.68rem' }}>{templateError}</div>}
                <div style={{ display: 'flex', gap: 4 }}>
                  <input
                    type="text"
                    className="text-input"
                    style={{ flex: 1, fontSize: '0.72rem', padding: '3px 6px' }}
                    placeholder="Save as custom preset..."
                    value={presetName}
                    onChange={(e) => setPresetName(e.target.value)}
                  />
                  <button type="button" className="btn btn-sm btn-primary" style={{ padding: '3px 7px' }} onClick={saveCustomPreset} title="Save Custom Preset">
                    <Plus size={12} /> Save
                  </button>
                </div>
              </div>
            )}
            {showGroupedSections ? (
              <div>
                {gallerySections.map(({ id: catId, label, cardType, templates: list }) => (
                  <section key={catId} className="tpl-section">
                    <div className="tpl-section-header">
                      <h3 className="tpl-section-title">{label}</h3>
                      <span className="muted" style={{ fontSize: '0.68rem' }}>{list.length}</span>
                    </div>
                    <div className="tpl-grid">
                      {list.map((tpl, idx) => renderTemplateCard(tpl, cardType, idx))}
                    </div>
                  </section>
                ))}
              </div>
            ) : (
              <div className="tpl-section">
                {category !== 'all' && (
                  <div className="tpl-section-header">
                    <button type="button" className="tpl-view-all" onClick={() => setCategory('all')}>
                      <ChevronLeft size={12} /> All Categories
                    </button>
                    <span className="tpl-section-title">{filteredTemplates.length} templates</span>
                  </div>
                )}
                <div className="tpl-grid">
                  {filteredTemplates.map((tpl, idx) =>
                    renderTemplateCard(tpl, ['modern', 'magazine'].includes(tpl.category) ? 'portrait' : 'compact', idx),
                  )}
                </div>
              </div>
            )}
          </>
        )}

        {activeTool === 'typography' && (
          <>
            {selectedWordIndex != null && (
              <div className="glass-card" style={{ padding: 7, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontSize: '0.72rem', fontWeight: 600, color: '#22d3ee' }}>Word #{selectedWordIndex + 1} Override</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ padding: '2px 6px', fontSize: '0.66rem' }}
                    onClick={() => {
                      const nextWords = { ...(captionStyle.wordStyles || {}) };
                      delete nextWords[selectedWordIndex];
                      onUpdateStyle({ wordStyles: nextWords });
                      onClearWordSelection?.();
                    }}
                  >
                    Clear Word
                  </button>
                </div>
                <select
                  className="select-input"
                  style={{ width: '100%' }}
                  value={captionStyle.wordStyles?.[selectedWordIndex]?.fontFamily || captionStyle.fontFamily}
                  onChange={(e) =>
                    onUpdateStyle({
                      wordStyles: {
                        ...(captionStyle.wordStyles || {}),
                        [selectedWordIndex]: { ...(captionStyle.wordStyles?.[selectedWordIndex] || {}), fontFamily: e.target.value },
                      },
                    })
                  }
                >
                  {FONT_OPTIONS.map((f) => <option key={f} value={f}>{f}</option>)}
                </select>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <input
                    type="color"
                    value={captionStyle.wordStyles?.[selectedWordIndex]?.color || captionStyle.textColor || '#ffffff'}
                    onChange={(e) =>
                      onUpdateStyle({
                        wordStyles: {
                          ...(captionStyle.wordStyles || {}),
                          [selectedWordIndex]: { ...(captionStyle.wordStyles?.[selectedWordIndex] || {}), color: e.target.value },
                        },
                      })
                    }
                    style={{ width: 28, height: 24, border: 'none', background: 'transparent' }}
                  />
                  <label className="muted" style={{ flex: 1, fontSize: '0.68rem' }}>
                    Scale ({captionStyle.wordStyles?.[selectedWordIndex]?.scale ?? 1}x)
                    <input
                      type="range"
                      min={0.6}
                      max={2.4}
                      step={0.05}
                      value={captionStyle.wordStyles?.[selectedWordIndex]?.scale ?? 1}
                      onChange={(e) =>
                        onUpdateStyle({
                          wordStyles: {
                            ...(captionStyle.wordStyles || {}),
                            [selectedWordIndex]: { ...(captionStyle.wordStyles?.[selectedWordIndex] || {}), scale: Number(e.target.value) },
                          },
                        })
                      }
                      style={{ width: '100%', accentColor: '#22d3ee' }}
                    />
                  </label>
                </div>
              </div>
            )}
            <label className="muted">
              Font Family ({FONT_OPTIONS.length})
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.fontFamily} onChange={(e) => onUpdateStyle({ fontFamily: e.target.value })}>
                {FONT_OPTIONS.map((f) => <option key={f} value={f}>{f}</option>)}
              </select>
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="muted">Font Size ({captionStyle.fontSize}px)</span>
                {onResetFontSize && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ padding: '1px 6px', fontSize: '0.64rem' }}
                    onClick={onResetFontSize}
                    aria-label="Reset Font Size"
                  >
                    Reset Font Size
                  </button>
                )}
              </div>
              <input type="range" min={12} max={80} value={captionStyle.fontSize} onChange={(e) => onUpdateStyle({ fontSize: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="muted">Text Scale ({Math.round((captionStyle.textScale ?? 1) * 100)}%)</span>
                {onResetTextScale && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ padding: '1px 6px', fontSize: '0.64rem' }}
                    onClick={onResetTextScale}
                    aria-label="Reset Text Scale"
                  >
                    Reset Text Scale
                  </button>
                )}
              </div>
              <input
                type="range"
                min={40}
                max={200}
                step={5}
                value={Math.round((captionStyle.textScale ?? 1) * 100)}
                onChange={(e) => onUpdateStyle({ textScale: Number(e.target.value) / 100 })}
                style={{ width: '100%', accentColor: '#22d3ee' }}
              />
            </div>

            <div className="glass-card" style={{ padding: 7, display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.72rem', fontWeight: 600 }}>Text Layers</span>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ padding: '2px 6px', fontSize: '0.66rem' }}
                  onClick={() => {
                    const existing = Array.isArray(captionStyle.layers) ? captionStyle.layers : [];
                    if (existing.length === 0) {
                      const words = String(activeSegmentText || 'My name is DEEPAK').trim().split(/\s+/).filter(Boolean);
                      const mid = Math.max(1, Math.ceil(words.length / 2));
                      onUpdateStyle({
                        layers: [
                          { id: 'layer-1', text: words.slice(0, mid).join(' ') || 'Line 1', fontFamily: captionStyle.fontFamily, fontSize: Math.max(14, Math.round((captionStyle.fontSize || 30) * 0.8)), fontWeight: 500, color: captionStyle.textColor || '#FFFFFF', alignment: 'center' },
                          { id: 'layer-2', text: words.slice(mid).join(' ') || 'Line 2', fontFamily: 'Anton', fontSize: Math.round((captionStyle.fontSize || 30) * 1.25), fontWeight: 700, color: captionStyle.highlightColor || '#FACC15', alignment: 'center' },
                        ],
                      });
                    } else {
                      onUpdateStyle({
                        layers: [
                          ...existing,
                          { id: `layer-${existing.length + 1}`, text: `Layer ${existing.length + 1}`, fontFamily: captionStyle.fontFamily, fontSize: captionStyle.fontSize || 30, fontWeight: 700, color: '#FFFFFF', alignment: 'center' },
                        ],
                      });
                    }
                  }}
                >
                  <Plus size={11} /> Add Layer
                </button>
              </div>
              {(captionStyle.layers || []).map((layer, lIdx) => (
                <div key={layer.id || lIdx} style={{ display: 'flex', flexDirection: 'column', gap: 4, borderTop: '1px solid rgba(148,163,184,0.18)', paddingTop: 5 }}>
                  <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <input
                      type="text"
                      className="text-input"
                      style={{ flex: 1, fontSize: '0.72rem', padding: '2px 6px' }}
                      value={layer.text}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, text: e.target.value } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    />
                    <input
                      type="color"
                      value={layer.color || '#ffffff'}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, color: e.target.value } : l));
                        onUpdateStyle({ layers: next });
                      }}
                      style={{ width: 22, height: 22, border: 'none', background: 'transparent' }}
                    />
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '2px 5px' }}
                      onClick={() => {
                        const next = captionStyle.layers.filter((_, i) => i !== lIdx);
                        onUpdateStyle({ layers: next.length > 0 ? next : undefined });
                      }}
                    >
                      <Trash2 size={10} />
                    </button>
                  </div>
                  <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <select
                      className="select-input"
                      style={{ flex: 1, fontSize: '0.68rem' }}
                      value={layer.fontFamily || captionStyle.fontFamily}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, fontFamily: e.target.value } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    >
                      {FONT_OPTIONS.map((f) => <option key={f} value={f}>{f}</option>)}
                    </select>
                    <input
                      type="number"
                      min={10}
                      max={96}
                      className="text-input"
                      style={{ width: 54, fontSize: '0.7rem', padding: '2px 4px' }}
                      value={layer.fontSize || captionStyle.fontSize}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, fontSize: Number(e.target.value) } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    />
                  </div>
                  <div style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: '0.68rem' }}>
                    <select
                      className="select-input"
                      style={{ flex: 1, fontSize: '0.66rem' }}
                      value={layer.fontWeight ?? 700}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, fontWeight: Number(e.target.value) } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    >
                      <option value={400}>400</option>
                      <option value={600}>600</option>
                      <option value={700}>700</option>
                      <option value={800}>800</option>
                    </select>
                    <select
                      className="select-input"
                      style={{ flex: 1, fontSize: '0.66rem' }}
                      value={layer.alignment || 'center'}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, alignment: e.target.value } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    >
                      <option value="left">Left</option>
                      <option value="center">Center</option>
                      <option value="right">Right</option>
                    </select>
                    <select
                      className="select-input"
                      style={{ flex: 1, fontSize: '0.66rem' }}
                      value={layer.animation || 'none'}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, animation: e.target.value } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    >
                      {ANIMATION_OPTIONS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                    </select>
                    <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                      <input
                        type="checkbox"
                        checked={Boolean(layer.italic)}
                        onChange={(e) => {
                          const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, italic: e.target.checked } : l));
                          onUpdateStyle({ layers: next });
                        }}
                      />
                      I
                    </label>
                    <input
                      type="number"
                      min={-40}
                      max={40}
                      title="Layer Y Offset (px)"
                      className="text-input"
                      style={{ width: 44, fontSize: '0.66rem', padding: '2px 3px' }}
                      value={layer.offsetY ?? 0}
                      onChange={(e) => {
                        const next = captionStyle.layers.map((l, i) => (i === lIdx ? { ...l, offsetY: Number(e.target.value) } : l));
                        onUpdateStyle({ layers: next });
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <span className="muted">Text Alignment</span>
              <div style={{ display: 'flex', gap: 4 }} role="group" aria-label="Text Alignment">
                {[
                  { id: 'left', label: 'Left Align', Icon: AlignLeft },
                  { id: 'center', label: 'Center Align', Icon: AlignCenter },
                  { id: 'right', label: 'Right Align', Icon: AlignRight },
                ].map(({ id, label, Icon }) => {
                  const active = (captionStyle.alignment || 'center') === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      className={`btn btn-sm ${active ? 'btn-primary' : ''}`}
                      style={{ flex: 1, justifyContent: 'center', gap: 4 }}
                      aria-label={label}
                      aria-pressed={active}
                      onClick={() => onUpdateStyle({ alignment: id })}
                    >
                      <Icon size={13} />
                      <span style={{ fontSize: '0.68rem', textTransform: 'capitalize' }}>{id}</span>
                    </button>
                  );
                })}
              </div>
            </div>
            <label className="muted">
              Font Weight ({captionStyle.fontWeight || 700})
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.fontWeight || 700} onChange={(e) => onUpdateStyle({ fontWeight: Number(e.target.value), bold: Number(e.target.value) >= 600 })}>
                <option value={400}>400 Regular</option>
                <option value={600}>600 SemiBold</option>
                <option value={700}>700 Bold</option>
                <option value={800}>800 ExtraBold</option>
              </select>
            </label>
            <label className="muted">
              Letter Spacing ({captionStyle.letterSpacing ?? 0}px)
              <input type="range" min={-2} max={8} step={0.5} value={captionStyle.letterSpacing ?? 0} onChange={(e) => onUpdateStyle({ letterSpacing: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Line Height ({captionStyle.lineHeight ?? 1.25})
              <input type="range" min={1.0} max={1.8} step={0.05} value={captionStyle.lineHeight ?? 1.25} onChange={(e) => onUpdateStyle({ lineHeight: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
              <label className="muted"><input type="checkbox" checked={Boolean(captionStyle.bold)} onChange={(e) => onUpdateStyle({ bold: e.target.checked })} /> Bold</label>
              <label className="muted"><input type="checkbox" checked={Boolean(captionStyle.italic)} onChange={(e) => onUpdateStyle({ italic: e.target.checked })} /> Italic</label>
              <label className="muted"><input type="checkbox" checked={Boolean(captionStyle.uppercase)} onChange={(e) => onUpdateStyle({ uppercase: e.target.checked })} /> UPPERCASE</label>
            </div>
          </>
        )}

        {activeTool === 'style' && (
          <>
            <div style={{ display: 'flex', gap: 8 }}>
              <label className="muted" style={{ flex: 1 }}>Text<input type="color" value={captionStyle.textColor} onChange={(e) => onUpdateStyle({ textColor: e.target.value })} style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }} /></label>
              <label className="muted" style={{ flex: 1 }}>Highlight<input type="color" value={captionStyle.highlightColor || '#22D3EE'} onChange={(e) => onUpdateStyle({ highlightColor: e.target.value })} style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }} /></label>
              <label className="muted" style={{ flex: 1 }}>Outline<input type="color" value={captionStyle.outlineColor} onChange={(e) => onUpdateStyle({ outlineColor: e.target.value })} style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }} /></label>
            </div>
            <label className="muted">
              Outline Width ({captionStyle.outlineWidth ?? 3}px)
              <input type="range" min={0} max={8} step={0.5} value={captionStyle.outlineWidth ?? 3} onChange={(e) => onUpdateStyle({ outlineWidth: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Background Pill
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.bgColor} onChange={(e) => onUpdateStyle({ bgColor: e.target.value })}>
                <option value="#0A0F1C">Obsidian Pill</option>
                <option value="#000000">Solid Dark</option>
                <option value="#1e1b4b">Deep Indigo</option>
                <option value="#FFFFFF">Crisp White</option>
                <option value="#FACC15">Viral Yellow</option>
                <option value="transparent">Transparent</option>
              </select>
            </label>
            <label className="muted">
              Border Radius ({captionStyle.borderRadius ?? 10}px)
              <input type="range" min={0} max={32} value={captionStyle.borderRadius ?? 10} onChange={(e) => onUpdateStyle({ borderRadius: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
          </>
        )}

        {activeTool === 'position' && (
          <>
            <p className="muted" style={{ margin: 0, fontSize: '0.72rem' }}>
              Drag captions directly on the video preview to position or resize.
            </p>
            <label className="muted">
              Vertical Position
              <select
                className="select-input"
                style={{ width: '100%', marginTop: 3 }}
                value={captionStyle.position}
                onChange={(e) => onUpdateStyle({ position: e.target.value, posX: undefined, posY: undefined })}
              >
                <option value="top">Top</option>
                <option value="center">Center</option>
                <option value="bottom">Bottom</option>
              </select>
            </label>
            <label className="muted">
              Horizontal Alignment
              <select
                className="select-input"
                style={{ width: '100%', marginTop: 3 }}
                value={captionStyle.alignment || 'center'}
                onChange={(e) => onUpdateStyle({ alignment: e.target.value, posX: undefined, posY: undefined })}
              >
                <option value="left">Left</option>
                <option value="center">Center</option>
                <option value="right">Right</option>
              </select>
            </label>
            {captionStyle.posX != null && captionStyle.posY != null && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => onUpdateStyle({ posX: undefined, posY: undefined })}
              >
                Reset Free Position ({Math.round(captionStyle.posX)}%, {Math.round(captionStyle.posY)}%)
              </button>
            )}
          </>
        )}

        {activeTool === 'motion' && (
          <>
            <label className="muted">
              Entrance Animation
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.animation || 'fade'} onChange={(e) => onUpdateStyle({ animation: e.target.value })}>
                {ANIMATION_OPTIONS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
              </select>
            </label>
            <label className="muted">
              Exit Animation
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.animOut || 'none'} onChange={(e) => onUpdateStyle({ animOut: e.target.value })}>
                {EXIT_ANIMATION_OPTIONS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
              </select>
            </label>
            <label className="muted">
              Duration ({Number(captionStyle.animDur ?? 0.22).toFixed(2)}s)
              <input type="range" min={0.08} max={0.8} step={0.02} value={captionStyle.animDur ?? 0.22} onChange={(e) => onUpdateStyle({ animDur: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Start Delay ({Number(captionStyle.animDelay ?? 0).toFixed(2)}s)
              <input type="range" min={0} max={0.6} step={0.02} value={captionStyle.animDelay ?? 0} onChange={(e) => onUpdateStyle({ animDelay: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Stagger Interval ({captionStyle.staggerMs ?? 65}ms)
              <input type="range" min={0} max={200} step={5} value={captionStyle.staggerMs ?? 65} onChange={(e) => onUpdateStyle({ staggerMs: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Word Spacing ({Number(captionStyle.gapEm ?? 0.22).toFixed(2)}em)
              <input type="range" min={0.05} max={0.6} step={0.02} value={captionStyle.gapEm ?? 0.22} onChange={(e) => onUpdateStyle({ gapEm: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Hold Duration ({Number(captionStyle.hold ?? 0).toFixed(2)}s)
              <input type="range" min={0} max={1.5} step={0.05} value={captionStyle.hold ?? 0} onChange={(e) => onUpdateStyle({ hold: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
            <label className="muted">
              Easing
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.ease || 'out'} onChange={(e) => onUpdateStyle({ ease: e.target.value })}>
                <option value="out">Ease Out</option>
                <option value="in">Ease In</option>
                <option value="in-out">Ease In-Out</option>
              </select>
            </label>
          </>
        )}

        {activeTool === 'effects' && (
          <>
            <label className="muted">
              <input type="checkbox" checked={captionStyle.wordHighlight !== false} onChange={(e) => onUpdateStyle({ wordHighlight: e.target.checked })} /> Active Word Highlighting
            </label>
            <label className="muted">
              Caption Drop Shadow
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={captionStyle.shadow || 'none'} onChange={(e) => onUpdateStyle({ shadow: e.target.value })}>
                <option value="none">None</option>
                <option value="0 2px 8px rgba(0,0,0,0.75)">Soft Shadow</option>
                <option value="0 4px 16px rgba(0,0,0,0.95)">Deep Shadow</option>
              </select>
            </label>
            {onUpdateMediaEdits && (
              <div className="glass-card" style={{ padding: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <span style={{ fontSize: '0.72rem', fontWeight: 600 }}>Clip / Range Effects ({EFFECTS_CATALOG.length})</span>
                <select className="select-input" value={fxId} onChange={(e) => setFxId(e.target.value)}>
                  {EFFECTS_CATALOG.map((fx) => (
                    <option key={fx.id} value={fx.id}>{fx.label} ({fx.category})</option>
                  ))}
                </select>
                <label className="muted" style={{ fontSize: '0.68rem' }}>
                  Intensity ({Math.round(fxIntensity * 100)}%)
                  <input type="range" min={0.1} max={1} step={0.05} value={fxIntensity} onChange={(e) => setFxIntensity(Number(e.target.value))} style={{ width: '100%', accentColor: '#22d3ee' }} />
                </label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <label className="muted" style={{ flex: 1, fontSize: '0.68rem' }}>
                    Start (s)
                    <input type="number" min={0} step={0.1} className="text-input" style={{ width: '100%', padding: '3px 6px' }} value={fxStart} onChange={(e) => setFxStart(Number(e.target.value))} />
                  </label>
                  <label className="muted" style={{ flex: 1, fontSize: '0.68rem' }}>
                    End (s)
                    <input type="number" min={0.1} step={0.1} className="text-input" style={{ width: '100%', padding: '3px 6px' }} value={fxEnd} onChange={(e) => setFxEnd(Number(e.target.value))} />
                  </label>
                </div>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => {
                    const meta = EFFECTS_CATALOG.find((x) => x.id === fxId);
                    const next = [
                      ...(mediaEdits?.clipEffects || []),
                      {
                        uid: `fx-${Date.now()}`,
                        id: fxId,
                        label: meta?.label || fxId,
                        intensity: fxIntensity,
                        startTime: fxStart,
                        endTime: Math.max(fxStart + 0.1, fxEnd),
                      },
                    ];
                    onUpdateMediaEdits({ ...mediaEdits, clipEffects: next });
                  }}
                >
                  <Plus size={12} /> Apply Effect to Range
                </button>
                {(mediaEdits?.clipEffects || []).map((fx) => (
                  <div key={fx.uid} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.7rem' }}>
                    <span>{fx.label} ({fx.startTime}s–{fx.endTime}s)</span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ padding: '1px 5px' }}
                      onClick={() => onUpdateMediaEdits({ ...mediaEdits, clipEffects: (mediaEdits?.clipEffects || []).filter((x) => x.uid !== fx.uid) })}
                    >
                      <Trash2 size={10} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {activeTool === 'transitions' && onUpdateMediaEdits && (
          <div className="glass-card" style={{ padding: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span style={{ fontSize: '0.72rem', fontWeight: 600 }}>Clip Transitions ({TRANSITIONS_CATALOG.length})</span>
            <select className="select-input" value={trId} onChange={(e) => setTrId(e.target.value)}>
              {TRANSITIONS_CATALOG.map((tr) => (
                <option key={tr.id} value={tr.id}>{tr.label}</option>
              ))}
            </select>
            <label className="muted" style={{ fontSize: '0.68rem' }}>
              Between Clip Boundary
              <select className="select-input" style={{ width: '100%', marginTop: 2 }} value={trClipIdx} onChange={(e) => setTrClipIdx(Number(e.target.value))}>
                {Math.max(1, segments.length - 1) > 0 && Array.from({ length: Math.max(1, segments.length - 1) }).map((_, i) => (
                  <option key={i} value={i}>Clip {i + 1} → Clip {i + 2} ({Number(segments[i]?.end ?? (i + 1) * 2).toFixed(1)}s)</option>
                ))}
              </select>
            </label>
            <label className="muted" style={{ fontSize: '0.68rem' }}>
              Duration ({trDuration.toFixed(2)}s)
              <input type="range" min={0.15} max={1.2} step={0.05} value={trDuration} onChange={(e) => setTrDuration(Number(e.target.value))} style={{ width: '100%', accentColor: '#22d3ee' }} />
            </label>
            <div style={{ display: 'flex', gap: 6 }}>
              <label className="muted" style={{ flex: 1, fontSize: '0.68rem' }}>
                Direction
                <select className="select-input" style={{ width: '100%' }} value={trDirection} onChange={(e) => setTrDirection(e.target.value)}>
                  {TRANSITION_DIRECTION_OPTIONS.map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </label>
              <label className="muted" style={{ flex: 1, fontSize: '0.68rem' }}>
                Easing
                <select className="select-input" style={{ width: '100%' }} value={trEase} onChange={(e) => setTrEase(e.target.value)}>
                  {TRANSITION_EASE_OPTIONS.map((ez) => <option key={ez} value={ez}>{ez}</option>)}
                </select>
              </label>
            </div>
            <label className="muted" style={{ fontSize: '0.68rem' }}>
              Intensity ({Math.round(trIntensity * 100)}%)
              <input type="range" min={0.1} max={1} step={0.05} value={trIntensity} onChange={(e) => setTrIntensity(Number(e.target.value))} style={{ width: '100%', accentColor: '#22d3ee' }} />
            </label>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => {
                const meta = TRANSITIONS_CATALOG.find((x) => x.id === trId);
                const atTime = Number(segments[trClipIdx]?.end ?? (trClipIdx + 1) * 2);
                const next = [
                  ...(mediaEdits?.clipTransitions || []).filter((x) => x.clipIndex !== trClipIdx),
                  {
                    uid: `tr-${Date.now()}`,
                    id: trId,
                    label: meta?.label || trId,
                    clipIndex: trClipIdx,
                    atTime,
                    duration: trDuration,
                    direction: trDirection,
                    intensity: trIntensity,
                    ease: trEase,
                  },
                ];
                onUpdateMediaEdits({ ...mediaEdits, clipTransitions: next });
              }}
            >
              <Plus size={12} /> Apply Between Clips
            </button>
            {(mediaEdits?.clipTransitions || []).map((tr) => (
              <div key={tr.uid} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.7rem' }}>
                <span>{tr.label} @ {tr.atTime.toFixed(1)}s ({tr.duration}s)</span>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{ padding: '1px 5px' }}
                  onClick={() => onUpdateMediaEdits({ ...mediaEdits, clipTransitions: (mediaEdits?.clipTransitions || []).filter((x) => x.uid !== tr.uid) })}
                >
                  <Trash2 size={10} />
                </button>
              </div>
            ))}
          </div>
        )}

        {activeTool === 'layout' && (
          <>
            <label className="muted">
              Frame Aspect Ratio
              <select className="select-input" style={{ width: '100%', marginTop: 3 }} value={aspectRatio} onChange={(e) => onAspectRatioChange(e.target.value)}>
                <option value="original">Original</option>
                <option value="9:16">9:16 Reels / Shorts</option>
                <option value="4:5">4:5 Portrait</option>
                <option value="1:1">1:1 Square</option>
                <option value="16:9">16:9 Landscape</option>
              </select>
            </label>
            <label className="muted">
              Max Width ({captionStyle.maxWidthPct ?? 88}%)
              <input type="range" min={50} max={96} value={captionStyle.maxWidthPct ?? 88} onChange={(e) => onUpdateStyle({ maxWidthPct: Number(e.target.value) })} style={{ width: '100%', accentColor: '#6366f1' }} />
            </label>
          </>
        )}

        {activeTool === 'code' && (
          <>
            <p className="muted" style={{ margin: 0 }}>Edit raw caption style JSON and apply immediately:</p>
            <textarea
              className="seg-textarea"
              style={{ minHeight: 220, fontFamily: 'JetBrains Mono, monospace', fontSize: '0.74rem' }}
              value={codeText || JSON.stringify(captionStyle, null, 2)}
              onChange={(e) => { setCodeText(e.target.value); setCodeError(''); }}
            />
            {codeError && <div className="alert-banner">{codeError}</div>}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                try {
                  const parsed = JSON.parse(codeText || JSON.stringify(captionStyle));
                  onUpdateStyle(parsed);
                  setCodeText('');
                } catch (err) {
                  setCodeError(err.message);
                }
              }}
            >
              Apply Style JSON
            </button>
          </>
        )}
      </div>
    </section>
  );
}
