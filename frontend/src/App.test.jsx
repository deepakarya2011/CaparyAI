import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { App } from './App';
import {
  ORIGINAL_TEMPLATES,
  TEMPLATE_CATEGORIES,
  searchTemplates,
} from './templates/templateRegistry';
import { templateManager } from './templates/templateManagement';
import { CAPTION_TOOLS } from './components/CaptionToolSidebar';
import { FONT_OPTIONS } from './templates/fonts/fontCatalog';
import { EFFECTS_CATALOG } from './templates/effects/effectsCatalog';
import { TRANSITIONS_CATALOG } from './templates/transitions/transitionsCatalog';
import { ANIMATION_OPTIONS } from './templates/animations/animationCatalog';
import { detectAspectRatio, resolvePreviewAspectRatio } from './utils/aspectRatio';
import { DEFAULT_USER_OVERRIDES, extractOverridePatch, resolveEffectiveStyle } from './utils/userTransformOverrides';
import { groupSegmentsByWords } from './utils/wordGrouping';
import { TranscriptEditor } from './components/TranscriptEditor';

describe('CaparyAI App', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            status: 'ok',
            hardware: {
              profile: 'nvidia-cuda',
              device: 'cuda',
              compute_type: 'float16',
              default_model: 'large-v3-turbo',
              gpu_name: 'RTX 4050',
              cpu_name: 'Intel Core 5',
              logical_cores: 12,
            },
            ffmpeg_available: true,
            encoders: { h264_nvenc: true, libx264: true },
            gemini: { configured: false, model: 'gemini-2.5-flash' },
          }),
          { status: 200 },
        ),
      ),
    );
  });

  it('ships all 105 distinct templates, 100 font families, 26 effects, 20 transitions, and smart animations', () => {
    expect(ORIGINAL_TEMPLATES.length).toBe(105);
    expect(TEMPLATE_CATEGORIES.length).toBe(10);
    const ids = new Set(ORIGINAL_TEMPLATES.map((t) => t.id));
    expect(ids.size).toBe(105);
    expect(FONT_OPTIONS.length).toBe(100);
    expect(new Set(FONT_OPTIONS).size).toBe(100);
    expect(EFFECTS_CATALOG.length).toBe(26);
    expect(TRANSITIONS_CATALOG.length).toBe(20);
    expect(ANIMATION_OPTIONS.length).toBeGreaterThanOrEqual(18);
    for (const tpl of ORIGINAL_TEMPLATES) {
      expect(tpl.name).toBeTruthy();
      expect(tpl.style.fontFamily).toBeTruthy();
      expect(tpl.style.textColor).toBeTruthy();
      expect(tpl.style.highlightColor).toBeTruthy();
      expect((tpl.sampleTokens || tpl.sample).length).toBeGreaterThanOrEqual(2);
    }
  });

  it('renders the CaparyAI dashboard and language selector', async () => {
    render(<App />);
    expect(screen.getByRole('heading', { name: 'CaparyAI Studio' })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Select or Drop Video/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Select or Drop \.SRT/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /^Generate$/i })).toBeTruthy();
    expect(await screen.findByText(/CUDA · large-v3-turbo/i)).toBeTruthy();
  });

  it('synchronizes Hindi-to-Hinglish conversion across transcript, video preview, undo/redo, and revert', async () => {
    const hindiSegments = [
      {
        id: 'seg-1',
        start: 0,
        end: 2.0,
        text: 'नमस्ते दोस्तों',
        words: [
          { text: 'नमस्ते', start: 0, end: 1.0 },
          { text: 'दोस्तों', start: 1.0, end: 2.0 },
        ],
      },
      {
        id: 'seg-2',
        start: 2.1,
        end: 4.0,
        text: 'आज का वीडियो',
        words: [
          { text: 'आज', start: 2.1, end: 2.7 },
          { text: 'का', start: 2.7, end: 3.3 },
          { text: 'वीडियो', start: 3.3, end: 4.0 },
        ],
      },
    ];

    const hinglishSegments = [
      {
        id: 'seg-1',
        start: 0,
        end: 2.0,
        text: 'Namaste doston',
        original_text: 'नमस्ते दोस्तों',
        words: [
          { text: 'Namaste', start: 0, end: 1.0 },
          { text: 'doston', start: 1.0, end: 2.0 },
        ],
        original_words: hindiSegments[0].words,
      },
      {
        id: 'seg-2',
        start: 2.1,
        end: 4.0,
        text: 'Aaj ka video',
        original_text: 'आज का वीडियो',
        words: [
          { text: 'Aaj', start: 2.1, end: 2.7 },
          { text: 'ka', start: 2.7, end: 3.3 },
          { text: 'video', start: 3.3, end: 4.0 },
        ],
        original_words: hindiSegments[1].words,
      },
    ];

    vi.stubGlobal(
      'fetch',
      vi.fn((url) => {
        if (String(url).includes('/api/export/parse-subtitles')) {
          return Promise.resolve(new Response(JSON.stringify({ segments: hindiSegments }), { status: 200 }));
        }
        if (String(url).includes('/api/hinglish/convert')) {
          return Promise.resolve(new Response(JSON.stringify({ segments: hinglishSegments }), { status: 200 }));
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({
              status: 'ok',
              hardware: { profile: 'nvidia-cuda', device: 'cuda', default_model: 'large-v3-turbo' },
              ffmpeg_available: true,
              encoders: { h264_nvenc: true, libx264: true },
              gemini: { configured: true, model: 'gemini-2.5-flash' },
            }),
            { status: 200 },
          ),
        );
      }),
    );

    const { container } = render(<App />);
    const srtInput = container.querySelector('input[accept=".srt"]');
    const file = new File(['1\n00:00:00,000 --> 00:00:02,000\nनमस्ते दोस्तों'], 'hindi.srt', { type: 'text/plain' });
    fireEvent.change(srtInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByText('hindi.srt')).toBeTruthy();
    });
    const genBtn = screen.getByRole('button', { name: /^Generate$/i });
    fireEvent.click(genBtn);

    await waitFor(() => {
      expect(container.querySelector('.caption-overlay')?.textContent).toContain('नमस्ते');
    });

    const hinglishBtn = await screen.findByRole('button', { name: /Hinglish/i });
    fireEvent.click(hinglishBtn);

    await waitFor(() => {
      const overlayText = container.querySelector('.caption-overlay')?.textContent || '';
      expect(overlayText).toContain('Namaste');
      expect(overlayText).toContain('doston');
      expect(overlayText).not.toContain('नमस्ते');
    });

    // Undo restores Hindi in both transcript & preview
    fireEvent.click(screen.getByRole('button', { name: /Undo/i }));
    await waitFor(() => {
      expect(container.querySelector('.caption-overlay')?.textContent).toContain('नमस्ते');
    });

    // Redo restores Hinglish
    fireEvent.click(screen.getByRole('button', { name: /Redo/i }));
    await waitFor(() => {
      expect(container.querySelector('.caption-overlay')?.textContent).toContain('Namaste');
    });

    // Revert Hindi button restores original Devanagari
    fireEvent.click(screen.getByRole('button', { name: /Hindi/i }));
    await waitFor(() => {
      expect(container.querySelector('.caption-overlay')?.textContent).toContain('नमस्ते');
    });

    // Duplicate Transcript button is NOT in the right-side CaptionToolRail
    expect(CAPTION_TOOLS.some((t) => t.id === 'transcript')).toBe(false);

    // Direct caption selection, keyboard move/resize, Escape deselect, and Undo/Redo
    const overlay = container.querySelector('.caption-overlay');
    fireEvent.click(overlay);
    expect(overlay.className).toContain('is-selected');
    expect(container.querySelectorAll('.caption-handle').length).toBe(4);
    const beforeHud = container.querySelector('.caption-selection-hud')?.textContent;
    fireEvent.keyDown(window, { key: '+' });
    await waitFor(() => {
      expect(container.querySelector('.caption-selection-hud')?.textContent).not.toBe(beforeHud);
    });
    fireEvent.click(screen.getByRole('button', { name: /Undo/i }));
    await waitFor(() => {
      expect(container.querySelector('.caption-selection-hud')?.textContent).toBe(beforeHud);
    });
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(container.querySelector('.caption-overlay').className).not.toContain('is-selected');
  });

  it('detects aspect ratios automatically for portrait, landscape, square, 4:3, and unusual sizes', () => {
    expect(detectAspectRatio(1080, 1920)).toMatchObject({ ratioLabel: '9:16', orientation: 'portrait', cssAspectRatio: '1080 / 1920' });
    expect(detectAspectRatio(1920, 1080)).toMatchObject({ ratioLabel: '16:9', orientation: 'landscape', cssAspectRatio: '1920 / 1080' });
    expect(detectAspectRatio(1080, 1080)).toMatchObject({ ratioLabel: '1:1', orientation: 'square', cssAspectRatio: '1080 / 1080' });
    expect(detectAspectRatio(1440, 1080)).toMatchObject({ ratioLabel: '4:3', orientation: 'landscape', cssAspectRatio: '1440 / 1080' });
    expect(detectAspectRatio(2560, 1080)).toMatchObject({ ratioLabel: '64:27', orientation: 'landscape', cssAspectRatio: '2560 / 1080' });
    expect(resolvePreviewAspectRatio('original', 1080, 1920).label).toBe('Original (9:16)');
    expect(resolvePreviewAspectRatio('16:9', 1080, 1920).orientation).toBe('landscape');
  });

  it('intelligently groups long Hinglish, Hindi, and English transcripts into 2-5 word chunks deterministically', () => {
    const longSeg = [
      {
        id: 's1',
        start: 0,
        end: 6.0,
        text: 'Bhai mujhe hi nahi yakeen ho raha hai ki maine kya hi khatarnak AI Tool banaya hai',
      },
    ];
    const autoA = groupSegmentsByWords(longSeg, 'auto');
    const autoB = groupSegmentsByWords(longSeg, 'auto');
    expect(autoA).toEqual(autoB);
    expect(autoA.length).toBeGreaterThanOrEqual(4);
    for (const g of autoA) {
      const wc = g.text.split(/\s+/).length;
      expect(wc).toBeGreaterThanOrEqual(2);
      expect(wc).toBeLessThanOrEqual(5);
    }

    for (const n of ['2', '3', '4', '5']) {
      const fixed = groupSegmentsByWords(longSeg, n);
      expect(fixed.length).toBeGreaterThanOrEqual(3);
      for (const g of fixed) {
        expect(g.text.split(/\s+/).length).toBeLessThanOrEqual(Number(n));
      }
    }

    const hindiSeg = [{ id: 'h1', start: 0, end: 4.0, text: 'भाई मुझे ही नहीं यकीन हो रहा है कि यह कितना बढ़िया है' }];
    const hindiGrouped = groupSegmentsByWords(hindiSeg, 'auto');
    expect(hindiGrouped.length).toBeGreaterThanOrEqual(2);
    expect(hindiGrouped.map((g) => g.text).join(' ')).toBe(hindiSeg[0].text);
  });

  it('supports independent template search, favorites, recent, and custom CRUD', async () => {
    const hits = searchTemplates(ORIGINAL_TEMPLATES, 'HookPunch');
    expect(hits.some((t) => t.id === 'cap-hook-punch')).toBe(true);

    await templateManager.toggleFavorite('cap-hook-punch');
    await templateManager.recordRecent('cap-hook-punch');
    expect(templateManager.snapshot().favorites.has('cap-hook-punch')).toBe(true);
    expect(templateManager.snapshot().recent[0]).toBe('cap-hook-punch');

    const saved = await templateManager.saveCustomTemplate('My Original Look', 'cap-hook-punch', ORIGINAL_TEMPLATES[0].style);
    expect(saved.name).toBe('My Original Look');
    const renamed = await templateManager.renameCustomTemplate(saved.id, 'My Updated Look');
    expect(renamed.name).toBe('My Updated Look');
    const overwritten = await templateManager.overwriteCustomTemplate(saved.id, { ...ORIGINAL_TEMPLATES[0].style, fontSize: 42 });
    expect(overwritten.style.fontSize).toBe(42);
    await templateManager.deleteCustomTemplate(saved.id);
    expect(templateManager.snapshot().customTemplates.some((c) => c.id === saved.id)).toBe(false);
    await templateManager.toggleFavorite('cap-hook-punch');
  });

  it('defaults all 105 templates to center alignment, removes personal demo text, and separates Font Size from Text Scale', () => {
    for (const tpl of ORIGINAL_TEMPLATES) {
      expect(tpl.style.alignment || 'center').toBe('center');
      expect(tpl.style.posX ?? 50).toBe(50);
      const sampleJoined = (tpl.sampleTokens || tpl.sample || []).map((x) => (typeof x === 'string' ? x : x.text)).join(' ');
      expect(sampleJoined).not.toMatch(/Deepak|Mai\s+hu/i);
    }

    const tplA = ORIGINAL_TEMPLATES.find((t) => t.style.fontSize >= 36) || ORIGINAL_TEMPLATES[0];
    const tplB = ORIGINAL_TEMPLATES.find((t) => t.id !== tplA.id && t.style.fontSize !== tplA.style.fontSize) || ORIGINAL_TEMPLATES[1];

    // Changing fontSize does NOT change textScale
    let ov = extractOverridePatch({ fontSize: 22, posX: 45, posY: 70, alignment: 'left' }, DEFAULT_USER_OVERRIDES);
    const effA = resolveEffectiveStyle(tplA.style, ov);
    expect(effA.fontSize).toBe(22);
    expect(effA.textScale).toBe(1);

    // Changing textScale to 60% does NOT change fontSize
    ov = extractOverridePatch({ textScale: 0.6 }, ov);
    const effB = resolveEffectiveStyle(tplB.style, ov);
    expect(effB.fontSize).toBe(22);
    expect(effB.textScale).toBe(0.6);
    expect(effB.alignment).toBe('left');
    expect(effB.posX).toBe(45);
    expect(effB.posY).toBe(70);

    // Reset restores original defaults
    const resetB = resolveEffectiveStyle(tplB.style, DEFAULT_USER_OVERRIDES);
    expect(resetB.fontSize).toBe(tplB.style.fontSize);
    expect(resetB.textScale).toBe(1);
    expect(resetB.alignment).toBe('center');
    expect(resetB.posX).toBe(50);
  });

  it('renders Repair Transcript button beside Hindi/Hinglish and confirms before overwriting manual edits', () => {
    const onRepair = vi.fn();
    const onCancel = vi.fn();
    const segs = [{ id: 'seg-1', start: 9.5, end: 10.1, text: 'Aur bhai', words: [] }];

    const { rerender } = render(
      <TranscriptEditor
        segments={segs}
        activeSegmentId="seg-1"
        hasManualEdits={false}
        onRepairTranscript={onRepair}
        onCancelRepair={onCancel}
        onSelectTime={vi.fn()}
        onUpdateSegment={vi.fn()}
        onDeleteSegment={vi.fn()}
        onDuplicateSegment={vi.fn()}
        onSplitSegment={vi.fn()}
        onMergeSegment={vi.fn()}
        onSearchReplace={vi.fn()}
        onAddSegment={vi.fn()}
        onConvertToHinglish={vi.fn()}
        onRevertHindi={vi.fn()}
      />,
    );

    const repairBtn = screen.getByRole('button', { name: /Repair Transcript/i });
    expect(repairBtn).toBeTruthy();
    fireEvent.click(repairBtn);
    expect(onRepair).toHaveBeenCalledTimes(1);

    // With manual edits, Repair asks for confirmation first
    onRepair.mockClear();
    rerender(
      <TranscriptEditor
        segments={segs}
        activeSegmentId="seg-1"
        hasManualEdits={true}
        onRepairTranscript={onRepair}
        onCancelRepair={onCancel}
        onSelectTime={vi.fn()}
        onUpdateSegment={vi.fn()}
        onDeleteSegment={vi.fn()}
        onDuplicateSegment={vi.fn()}
        onSplitSegment={vi.fn()}
        onMergeSegment={vi.fn()}
        onSearchReplace={vi.fn()}
        onAddSegment={vi.fn()}
        onConvertToHinglish={vi.fn()}
        onRevertHindi={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /Repair Transcript/i }));
    expect(onRepair).not.toHaveBeenCalled();
    expect(screen.getByText(/replace your manually edited transcript/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Confirm Repair/i }));
    expect(onRepair).toHaveBeenCalledTimes(1);

    // While repairing, progress & cancel button appear
    rerender(
      <TranscriptEditor
        segments={segs}
        activeSegmentId="seg-1"
        repairBusy={true}
        repairProgress={0.5}
        repairMessage="Reprocessing audio..."
        validationWarnings={['seg-1: short phrase spans suspiciously long duration']}
        onRepairTranscript={onRepair}
        onCancelRepair={onCancel}
        onSelectTime={vi.fn()}
        onUpdateSegment={vi.fn()}
        onDeleteSegment={vi.fn()}
        onDuplicateSegment={vi.fn()}
        onSplitSegment={vi.fn()}
        onMergeSegment={vi.fn()}
        onSearchReplace={vi.fn()}
        onAddSegment={vi.fn()}
        onConvertToHinglish={vi.fn()}
        onRevertHindi={vi.fn()}
      />,
    );
    expect(screen.getByText('Reprocessing audio...')).toBeTruthy();
    expect(screen.getByText(/Timing quality warnings/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /^Cancel$/i }));
    expect(onCancel).toHaveBeenCalledTimes(1);

    // Pending repair summary shows Before/After and requires confirmation to apply
    const onApply = vi.fn();
    const onDiscard = vi.fn();
    rerender(
      <TranscriptEditor
        segments={segs}
        activeSegmentId="seg-1"
        pendingRepairSummary={{ beforeCount: 1, afterCount: 4, beforeMaxDur: 14.92, afterMaxDur: 2.1, warnings: [] }}
        onApplyPendingRepair={onApply}
        onDiscardPendingRepair={onDiscard}
        onRepairTranscript={onRepair}
        onCancelRepair={onCancel}
        onSelectTime={vi.fn()}
        onUpdateSegment={vi.fn()}
        onDeleteSegment={vi.fn()}
        onDuplicateSegment={vi.fn()}
        onSplitSegment={vi.fn()}
        onMergeSegment={vi.fn()}
        onSearchReplace={vi.fn()}
        onAddSegment={vi.fn()}
        onConvertToHinglish={vi.fn()}
        onRevertHindi={vi.fn()}
      />,
    );
    expect(screen.getByText(/Repair Ready/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Apply Repaired Transcript/i }));
    expect(onApply).toHaveBeenCalledTimes(1);
  });

  it('supports independent Video + SRT selection, replacement without loss, validation, and manual Generate', async () => {
    const fetchMock = vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            status: 'ok',
            hardware: { profile: 'nvidia-cuda', device: 'cuda', default_model: 'large-v3-turbo' },
            ffmpeg_available: true,
            encoders: { h264_nvenc: true, libx264: true },
            gemini: { configured: true, model: 'gemini-2.5-flash' },
          }),
          { status: 200 },
        ),
      ),
    );
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(<App />);
    const videoInput = container.querySelector('input[aria-label="Video Upload"]');
    const srtInput = container.querySelector('input[aria-label="SRT Upload"]');
    const genBtn = screen.getByRole('button', { name: /^Generate$/i });
    expect(genBtn.disabled).toBe(true);

    // 1. Select SRT first -> processing must NOT start
    const srt1 = new File(['1\n00:00:00,000 --> 00:00:01,500\nHello'], 'first.srt', { type: 'text/plain' });
    fireEvent.change(srtInput, { target: { files: [srt1] } });
    await waitFor(() => expect(screen.getByText('first.srt')).toBeTruthy());
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('parse-subtitles'))).toBe(false);

    // 2. Select Video -> processing must NOT start, SRT remains intact
    const vid1 = new File([new Uint8Array(1024)], 'clip1.mp4', { type: 'video/mp4' });
    fireEvent.change(videoInput, { target: { files: [vid1] } });
    await waitFor(() => expect(screen.getByText('clip1.mp4')).toBeTruthy());
    expect(screen.getByText('first.srt')).toBeTruthy();
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('/api/media/upload'))).toBe(false);

    // 3. Replace Video -> SRT selection remains
    const vid2 = new File([new Uint8Array(2048)], 'clip2.mov', { type: 'video/quicktime' });
    fireEvent.change(videoInput, { target: { files: [vid2] } });
    await waitFor(() => expect(screen.getByText('clip2.mov')).toBeTruthy());
    expect(screen.getByText('first.srt')).toBeTruthy();

    // 4. Replace SRT -> Video selection remains
    const srt2 = new File(['1\n00:00:00,000 --> 00:00:02,000\nUpdated'], 'second.srt', { type: 'text/plain' });
    fireEvent.change(srtInput, { target: { files: [srt2] } });
    await waitFor(() => expect(screen.getByText('second.srt')).toBeTruthy());
    expect(screen.getByText('clip2.mov')).toBeTruthy();

    // 5. Invalid SRT format rejected cleanly
    const badSrt = new File(['not an srt file'], 'bad.txt', { type: 'text/plain' });
    fireEvent.change(srtInput, { target: { files: [badSrt] } });
    await waitFor(() => expect(screen.getByText(/Only \.srt subtitle files/i)).toBeTruthy());
    expect(genBtn.disabled).toBe(true);
  });

  it('renders creator branding and verified social links in the navbar', async () => {
    render(<App />);
    expect(await screen.findByText('By Deepak Arya')).toBeTruthy();

    const expected = [
      ['GitHub', 'https://github.com/deepakarya2011'],
      ['LinkedIn', 'https://www.linkedin.com/in/deepak-arya-860881276/'],
      ['Portfolio', 'https://aboutarya.vercel.app/'],
    ];

    for (const [label, url] of expected) {
      const link = screen.getByRole('link', { name: label });
      expect(link.getAttribute('href')).toBe(url);
      expect(link.getAttribute('target')).toBe('_blank');
      expect(link.getAttribute('rel')).toBe('noopener noreferrer');
    }
  });

  it('renders dashboard sidebar and saved project management actions', async () => {
    const mockProjects = [
      {
        id: 'proj12345678',
        name: 'Alpha Reel',
        original_filename: 'alpha.mp4',
        duration: 42,
        width: 1080,
        height: 1920,
        fps: 60,
        language: 'hinglish',
        status: 'Saved',
        caption_count: 14,
        has_thumbnail: false,
        thumbnail_url: null,
        file_size_bytes: 5 * 1024 * 1024,
        created_at: 1700000000,
        updated_at: 1700000500,
      },
    ];
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (String(url).includes('/api/projects')) {
        return { ok: true, json: async () => ({ projects: mockProjects, storage: { total_projects: 1, total_project_bytes: 5 * 1024 * 1024 } }) };
      }
      return { ok: true, json: async () => ({ status: 'ok', hardware: { device: 'cpu', compute_type: 'int8', default_model: 'small' } }) };
    }));

    render(<App />);
    expect(screen.getByRole('button', { name: 'Home' })).toBeTruthy();
    expect(screen.getByRole('button', { name: /My Projects/i })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /My Projects/i }));
    await waitFor(() => expect(screen.getByText('Alpha Reel')).toBeTruthy());
    expect(screen.getByLabelText('Search projects')).toBeTruthy();
    expect(screen.getByLabelText('Sort projects')).toBeTruthy();
  });

  it('opens and edits a saved project and restores transcript in the studio editor', async () => {
    const savedSummary = {
      id: 'proj12345678',
      name: 'Alpha Reel',
      original_filename: 'alpha.mp4',
      media_id: 'media-alpha',
      duration: 12,
      width: 1080,
      height: 1920,
      fps: 30,
      language: 'hinglish',
      status: 'Saved',
      caption_count: 1,
      has_thumbnail: false,
      thumbnail_url: null,
      file_size_bytes: 5 * 1024 * 1024,
      created_at: 1700000000,
      updated_at: 1700000500,
    };
    const savedDetail = {
      ...savedSummary,
      stream_url: '/api/media/media-alpha',
      preview_url: '/api/media/media-alpha/preview?quality=auto',
      selected_template_id: 'non-existent-template-id',
      caption_style: null,
      user_overrides: null,
      aspect_ratio: '9:16',
      vad_enabled: true,
      word_group_mode: 'auto',
      captions_visible: true,
      segments: [{ id: 'seg-1', start: 0, end: 2.5, text: 'Namaste dosto welcome back' }],
      raw_segments: [{ id: 'seg-1', start: 0, end: 2.5, text: 'Namaste dosto welcome back' }],
      diagnostics: null,
      coverage: null,
      validation_warnings: [],
    };
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const s = String(url);
      if (s.includes('/api/projects/proj12345678')) {
        return { ok: true, json: async () => savedDetail };
      }
      if (s.includes('/api/projects')) {
        return { ok: true, json: async () => ({ projects: [savedSummary], storage: { total_projects: 1, total_project_bytes: 5 * 1024 * 1024 } }) };
      }
      if (s.includes('/proxy')) {
        return { ok: true, json: async () => ({ tier: 'original', ready: true }) };
      }
      return { ok: true, json: async () => ({ status: 'ok', hardware: { device: 'cpu', compute_type: 'int8', default_model: 'small' } }) };
    }));

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /My Projects/i }));
    await waitFor(() => expect(screen.getByText('Alpha Reel')).toBeTruthy());

    // Open button restores editor with transcript
    fireEvent.click(screen.getByRole('button', { name: 'Open' }));
    await waitFor(() => expect(screen.getByDisplayValue('Namaste dosto welcome back')).toBeTruthy());

    // Go back and click Edit button
    fireEvent.click(screen.getByRole('button', { name: /Back/i }));
    await waitFor(() => expect(screen.getByText('Alpha Reel')).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    await waitFor(() => expect(screen.getByDisplayValue('Namaste dosto welcome back')).toBeTruthy());
  });

  it('shows visible error on My Projects view if opening a saved project fails', async () => {
    const savedSummary = {
      id: 'projfail0001',
      name: 'Broken Reel',
      original_filename: 'broken.mp4',
      duration: 5,
      width: 1080,
      height: 1920,
      fps: 30,
      language: 'en',
      status: 'Saved',
      caption_count: 1,
      has_thumbnail: false,
      thumbnail_url: null,
      file_size_bytes: 1024,
      created_at: 1700000000,
      updated_at: 1700000500,
    };
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const s = String(url);
      if (s.includes('/api/projects/projfail0001')) {
        return { ok: false, status: 404, json: async () => ({ detail: 'Project not found' }) };
      }
      if (s.includes('/api/projects')) {
        return { ok: true, json: async () => ({ projects: [savedSummary], storage: { total_projects: 1, total_project_bytes: 1024 } }) };
      }
      return { ok: true, json: async () => ({ status: 'ok', hardware: { device: 'cpu', compute_type: 'int8', default_model: 'small' } }) };
    }));

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /My Projects/i }));
    await waitFor(() => expect(screen.getByText('Broken Reel')).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: 'Open' }));
    await waitFor(() => expect(screen.getByText('Project not found')).toBeTruthy());
    // Open button is re-enabled after error
    expect(screen.getByRole('button', { name: 'Open' }).disabled).toBe(false);
  });
});
