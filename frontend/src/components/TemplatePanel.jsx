import { useMemo, useState } from 'react';
import { Palette, Search } from 'lucide-react';
import { ORIGINAL_TEMPLATES as CAPTION_TEMPLATES, TEMPLATE_CATEGORIES } from '../templates/templateRegistry';

const FONT_OPTIONS = [
  'Inter', 'Poppins', 'Montserrat', 'Roboto', 'Oswald', 'Gabarito',
  'Anton', 'Bebas Neue', 'Bangers', 'Bungee', 'Righteous', 'Bricolage Grotesque',
  'Playfair Display', 'EB Garamond', 'Lora', 'Fraunces', 'IM Fell English',
  'Caveat', 'Kalam', 'Lobster', 'Comfortaa', 'Nunito', 'JetBrains Mono',
];

export function TemplatePanel({ selectedTemplateId, captionStyle, onSelectTemplate, onUpdateStyle }) {
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return CAPTION_TEMPLATES.filter((t) => {
      if (category !== 'all' && t.category !== category) return false;
      if (!q) return true;
      return t.name.toLowerCase().includes(q) || t.description.toLowerCase().includes(q);
    });
  }, [search, category]);

  return (
    <div className="pane-body">
      <div style={{ position: 'relative' }}>
        <Search size={13} style={{ position: 'absolute', left: 9, top: 10, color: '#64748b' }} />
        <input
          type="text"
          className="text-input"
          style={{ width: '100%', paddingLeft: 28, fontSize: '0.8rem' }}
          placeholder={`Search ${CAPTION_TEMPLATES.length} templates...`}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {TEMPLATE_CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            className={`btn btn-sm ${category === cat ? 'btn-primary' : ''}`}
            style={{ padding: '3px 8px', fontSize: '0.72rem', textTransform: 'capitalize' }}
            onClick={() => setCategory(cat)}
          >
            {cat}
          </button>
        ))}
      </div>

      <div style={{ maxHeight: 220, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 6, paddingRight: 2 }}>
        {filtered.map((tpl) => (
          <div
            key={tpl.id}
            className={`template-card ${selectedTemplateId === tpl.id ? 'selected' : ''}`}
            onClick={() => onSelectTemplate(tpl)}
            role="button"
            tabIndex={0}
            title={tpl.description}
            onKeyDown={(e) => { if (e.key === 'Enter') onSelectTemplate(tpl); }}
          >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <span style={{ fontSize: '0.83rem', fontWeight: 600 }}>{tpl.name}</span>
              <span style={{ fontSize: '0.68rem', color: '#94a3b8', textTransform: 'capitalize' }}>{tpl.category} · {tpl.style.fontFamily}</span>
            </div>
            <span
              style={{
                fontSize: '0.76rem',
                padding: '2px 8px',
                borderRadius: 6,
                fontFamily: tpl.style.fontFamily,
                fontWeight: tpl.style.fontWeight,
                color: tpl.style.textColor,
                background: tpl.style.bgColor === 'transparent' ? '#1e293b' : tpl.style.bgColor,
              }}
            >
              Aa
            </span>
          </div>
        ))}
      </div>

      <div className="muted" style={{ fontSize: '0.76rem', marginTop: 4, display: 'flex', alignItems: 'center', gap: 6 }}>
        <Palette size={13} />
        Customize Typography &amp; Animation
      </div>

      <label className="muted">
        Font Family
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 3 }}
          value={captionStyle.fontFamily}
          onChange={(e) => onUpdateStyle({ fontFamily: e.target.value })}
        >
          {FONT_OPTIONS.map((f) => <option key={f} value={f}>{f}</option>)}
        </select>
      </label>

      <label className="muted">
        Font Size ({captionStyle.fontSize}px)
        <input
          type="range"
          min={18}
          max={54}
          value={captionStyle.fontSize}
          onChange={(e) => onUpdateStyle({ fontSize: Number(e.target.value) })}
          style={{ width: '100%', accentColor: '#22d3ee' }}
        />
      </label>

      <div style={{ display: 'flex', gap: 8 }}>
        <label className="muted" style={{ flex: 1 }}>
          Position
          <select
            className="select-input"
            style={{ width: '100%', marginTop: 3 }}
            value={captionStyle.position}
            onChange={(e) => onUpdateStyle({ position: e.target.value })}
          >
            <option value="bottom">Bottom</option>
            <option value="center">Center</option>
            <option value="top">Top</option>
          </select>
        </label>
        <label className="muted" style={{ flex: 1 }}>
          Align
          <select
            className="select-input"
            style={{ width: '100%', marginTop: 3 }}
            value={captionStyle.alignment || 'center'}
            onChange={(e) => onUpdateStyle({ alignment: e.target.value })}
          >
            <option value="left">Left</option>
            <option value="center">Center</option>
            <option value="right">Right</option>
          </select>
        </label>
      </div>

      <label className="muted">
        Animation
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 3 }}
          value={captionStyle.animation || 'fade'}
          onChange={(e) => onUpdateStyle({ animation: e.target.value })}
        >
          <option value="none">None</option>
          <option value="fade">Fade</option>
          <option value="pop">Pop Bounce</option>
          <option value="slide">Slide</option>
          <option value="karaoke">Karaoke Word Highlight</option>
          <option value="glow">Neon Glow</option>
          <option value="glitch">Chromatic Glitch</option>
        </select>
      </label>

      <div style={{ display: 'flex', gap: 8 }}>
        <label className="muted" style={{ flex: 1 }}>
          Text
          <input
            type="color"
            value={captionStyle.textColor}
            onChange={(e) => onUpdateStyle({ textColor: e.target.value })}
            style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }}
          />
        </label>
        <label className="muted" style={{ flex: 1 }}>
          Highlight
          <input
            type="color"
            value={captionStyle.highlightColor || '#22D3EE'}
            onChange={(e) => onUpdateStyle({ highlightColor: e.target.value })}
            style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }}
          />
        </label>
        <label className="muted" style={{ flex: 1 }}>
          Outline
          <input
            type="color"
            value={captionStyle.outlineColor}
            onChange={(e) => onUpdateStyle({ outlineColor: e.target.value })}
            style={{ width: '100%', height: 30, border: 'none', background: 'transparent' }}
          />
        </label>
      </div>

      <label className="muted">
        Background Pill
        <select
          className="select-input"
          style={{ width: '100%', marginTop: 3 }}
          value={captionStyle.bgColor}
          onChange={(e) => onUpdateStyle({ bgColor: e.target.value })}
        >
          <option value="#0A0F1C">Obsidian Pill</option>
          <option value="#000000">Solid Dark</option>
          <option value="#1e1b4b">Deep Indigo</option>
          <option value="#FFFFFF">Crisp White</option>
          <option value="#FACC15">Viral Yellow</option>
          <option value="transparent">Transparent (Outline Only)</option>
        </select>
      </label>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
        <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <input type="checkbox" checked={Boolean(captionStyle.bold)} onChange={(e) => onUpdateStyle({ bold: e.target.checked })} />
          Bold
        </label>
        <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <input type="checkbox" checked={Boolean(captionStyle.italic)} onChange={(e) => onUpdateStyle({ italic: e.target.checked })} />
          Italic
        </label>
        <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <input type="checkbox" checked={Boolean(captionStyle.uppercase)} onChange={(e) => onUpdateStyle({ uppercase: e.target.checked })} />
          UPPERCASE
        </label>
      </div>
    </div>
  );
}
