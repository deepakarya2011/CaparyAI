import { useEffect, useMemo, useRef, useState } from 'react';
import {
  cancelJob,
  convertSegmentsToHinglish,
  createProject,
  deleteProject,
  duplicateProject,
  fetchSystemStatus,
  getProject,
  importSubtitleFile,
  listProjects,
  renameProject,
  saveProject,
  startAsrJob,
  startRepairAsrJob,
  subscribeJobEvents,
  uploadVideoWithProgress,
} from './api/client';
import { DEFAULT_MEDIA_EDITS } from './constants/presets';
import { ORIGINAL_TEMPLATES, TEMPLATE_BY_ID } from './templates/templateRegistry';
import { templateManager } from './templates/templateManagement';
import { DashboardView } from './components/DashboardView';
import { ExportPanel } from './components/ExportPanel';
import { SettingsModal } from './components/SettingsModal';
import { CaptionToolDrawer, CaptionToolRail } from './components/CaptionToolSidebar';
import { TimelineBar } from './components/TimelineBar';
import { TopBar } from './components/TopBar';
import { TranscriptEditor } from './components/TranscriptEditor';
import { VideoStage } from './components/VideoStage';
import { VideoLeftPane, VideoToolRail } from './components/VideoWorkspace';
import { groupSegmentsByWords } from './utils/wordGrouping';
import { DEFAULT_USER_OVERRIDES, extractOverridePatch, resolveEffectiveStyle } from './utils/userTransformOverrides';
import { usePlaybackClock } from './hooks/usePlaybackClock';

function syncWords(seg, nextText) {
  if (!Array.isArray(seg.words) || seg.words.length === 0) return seg.words;
  const tokens = String(nextText || '').trim().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return [];
  const start = Number(seg.start || 0);
  const end = Math.max(start + 0.05, Number(seg.end || start + 0.5));
  const step = (end - start) / tokens.length;
  return tokens.map((word, idx) => ({
    text: word,
    start: Number((start + idx * step).toFixed(2)),
    end: Number((start + (idx + 1) * step).toFixed(2)),
  }));
}

export function App() {
  const videoRef = useRef(null);

  const [systemStatus, setSystemStatus] = useState(null);
  const [language, setLanguage] = useState('auto');
  const [vadEnabled, setVadEnabled] = useState(true);
  const [busyMessage, setBusyMessage] = useState('');
  const [busyProgress, setBusyProgress] = useState(0);
  const [asrJobState, setAsrJobState] = useState(null);
  const [activeAsrJobId, setActiveAsrJobId] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');

  const [project, setProject] = useState(null);
  const [rawSegments, setRawSegments] = useState([]);
  const [wordGroupMode, setWordGroupMode] = useState('auto');
  const [segments, setSegments] = useState([]);
  const [past, setPast] = useState([]);
  const [future, setFuture] = useState([]);

  const [diagnostics, setDiagnostics] = useState(null);
  const [coverageInfo, setCoverageInfo] = useState(null);
  const [hinglishWarning, setHinglishWarning] = useState('');
  const [hinglishBusy, setHinglishBusy] = useState(false);
  const [repairBusy, setRepairBusy] = useState(false);
  const [repairStage, setRepairStage] = useState('idle');
  const [repairProgress, setRepairProgress] = useState(0);
  const [repairMessage, setRepairMessage] = useState('');
  const [repairStatus, setRepairStatus] = useState(null);
  const [pendingRepair, setPendingRepair] = useState(null);
  const [activeRepairJobId, setActiveRepairJobId] = useState(null);
  const [validationWarnings, setValidationWarnings] = useState([]);

  const [selectedTemplateId, setSelectedTemplateId] = useState(ORIGINAL_TEMPLATES[0].id);
  const [userOverrides, setUserOverrides] = useState(DEFAULT_USER_OVERRIDES);
  const [captionStyle, setCaptionStyle] = useState(() => resolveEffectiveStyle(ORIGINAL_TEMPLATES[0].style, DEFAULT_USER_OVERRIDES));
  const [aspectRatio, setAspectRatio] = useState('original');
  const [mediaEdits, setMediaEdits] = useState(DEFAULT_MEDIA_EDITS);
  const [activeMode, setActiveMode] = useState('captions');
  const [captionTool, setCaptionTool] = useState(null);
  const [videoTool, setVideoTool] = useState('shots');
  const [captionSelected, setCaptionSelected] = useState(false);
  const [captionsVisible, setCaptionsVisible] = useState(true);
  const [applyScope, setApplyScope] = useState('project');
  const [selectedWordIndex, setSelectedWordIndex] = useState(null);
  const [previewQuality, setPreviewQuality] = useState('auto');

  const [currentTime, setCurrentTime] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [proxyState, setProxyState] = useState(null);

  const [savedProjects, setSavedProjects] = useState([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [openingProjectId, setOpeningProjectId] = useState(null);
  const [storageInfo, setStorageInfo] = useState(null);
  const [saveState, setSaveState] = useState('idle');
  const saveTimerRef = useRef(null);
  const dirtyRef = useRef(false);
  const savingRef = useRef(false);

  const clock = usePlaybackClock(videoRef, { throttleMs: 250 });

  const refreshStatus = () => {
    fetchSystemStatus().then(setSystemStatus).catch(() => {});
  };

  const refreshProjects = async () => {
    setProjectsLoading(true);
    try {
      const data = await listProjects({ sort: 'recent' });
      if (Array.isArray(data?.projects)) setSavedProjects(data.projects);
      if (data?.storage) setStorageInfo(data.storage);
    } catch {
      // Backend may be offline during initial load or unit tests
    } finally {
      setProjectsLoading(false);
    }
  };

  useEffect(() => {
    refreshStatus();
    refreshProjects();
  }, []);

  const buildSavePayload = () => ({
    language,
    vad_enabled: vadEnabled,
    word_group_mode: wordGroupMode,
    selected_template_id: selectedTemplateId,
    caption_style: captionStyle,
    user_overrides: userOverrides,
    media_edits: mediaEdits,
    aspect_ratio: aspectRatio,
    captions_visible: captionsVisible,
    segments,
    raw_segments: rawSegments,
    diagnostics,
    coverage: coverageInfo,
    validation_warnings: validationWarnings,
    status: 'Editing',
  });

  const flushSave = async () => {
    if (!project?.id) return;
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    if (savingRef.current) return;
    savingRef.current = true;
    setSaveState('saving');
    try {
      await saveProject(project.id, buildSavePayload());
      dirtyRef.current = false;
      setSaveState('saved');
    } catch {
      setSaveState('error');
    } finally {
      savingRef.current = false;
    }
  };

  useEffect(() => {
    if (!project?.id) return;
    if (!dirtyRef.current) {
      dirtyRef.current = true;
      return;
    }
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    setSaveState('saving');
    saveTimerRef.current = setTimeout(() => {
      flushSave();
    }, 1200);
    return () => {
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    };
  }, [
    project?.id,
    segments,
    rawSegments,
    captionStyle,
    userOverrides,
    selectedTemplateId,
    aspectRatio,
    mediaEdits,
    language,
    vadEnabled,
    wordGroupMode,
    captionsVisible,
  ]);

  const commitState = (nextSegments, nextStyle = captionStyle, nextOverrides = userOverrides) => {
    setPast((prev) => [...prev.slice(-29), { segments, captionStyle, userOverrides }]);
    setFuture([]);
    setSegments(nextSegments);
    setCaptionStyle(nextStyle);
    setUserOverrides(nextOverrides);
  };

  const commitSegments = (nextSegments) => {
    commitState(nextSegments, captionStyle, userOverrides);
  };

  const commitStyle = (nextStyle, nextOverrides = userOverrides) => {
    commitState(segments, nextStyle, nextOverrides);
  };

  const handleUndo = () => {
    if (past.length === 0) return;
    const previous = past[past.length - 1];
    setPast((prev) => prev.slice(0, -1));
    setFuture((prev) => [{ segments, captionStyle, userOverrides }, ...prev]);
    setSegments(previous.segments);
    setCaptionStyle(previous.captionStyle);
    if (previous.userOverrides) setUserOverrides(previous.userOverrides);
  };

  const handleRedo = () => {
    if (future.length === 0) return;
    const next = future[0];
    setFuture((prev) => prev.slice(1));
    setPast((prev) => [...prev, { segments, captionStyle, userOverrides }]);
    setSegments(next.segments);
    setCaptionStyle(next.captionStyle);
    if (next.userOverrides) setUserOverrides(next.userOverrides);
  };

  const handleGenerateProject = async ({ videoFile, srtFile }) => {
    if (busyMessage) return;
    if (!videoFile && srtFile) {
      await handleImportSubtitles(srtFile);
      return;
    }
    if (!videoFile) {
      setErrorMessage('Please select a video file.');
      return;
    }
    setErrorMessage('');
    setHinglishWarning('');
    setBusyProgress(0.02);
    setBusyMessage('Uploading video...');
    setAsrJobState({ stage: 'uploading', stageElapsedS: 0, audioDurationS: 0, audioProcessedS: 0, segmentsCompleted: 0, processingSpeed: 0 });
    try {
      const uploaded = await uploadVideoWithProgress(videoFile, (frac) => {
        setBusyProgress(frac * (srtFile ? 0.65 : 0.25));
        setBusyMessage(`Uploading video (${Math.round(frac * 100)}%)...`);
      });
      if (srtFile) {
        setBusyProgress(0.75);
        setBusyMessage('Parsing SRT captions...');
        const subData = await importSubtitleFile(srtFile);
        const imported = subData.segments || [];
        const groupedImported = groupSegmentsByWords(imported, wordGroupMode);
        let savedId = null;
        try {
          const created = await createProject({
            media_id: uploaded.media_id,
            original_filename: uploaded.filename,
            duration: uploaded.duration || 1,
            width: uploaded.width || 0,
            height: uploaded.height || 0,
            fps: uploaded.fps || 0,
            video_codec: uploaded.video_codec,
            audio_codec: uploaded.audio_codec,
            aspect_ratio: 'original',
            detected_aspect_ratio: uploaded.aspect_ratio,
            orientation: uploaded.orientation,
            language,
            vad_enabled: vadEnabled,
            word_group_mode: wordGroupMode,
            selected_template_id: selectedTemplateId,
            caption_style: captionStyle,
            user_overrides: userOverrides,
            media_edits: mediaEdits,
            segments: groupedImported,
            raw_segments: imported,
            status: 'Saved',
          });
          savedId = created?.id || null;
          refreshProjects();
        } catch {
          // Non-fatal if persistence endpoint unavailable
        }
        dirtyRef.current = false;
        setSaveState(savedId ? 'saved' : 'idle');
        setProject({
          id: savedId,
          mediaId: uploaded.media_id,
          filename: uploaded.filename,
          streamUrl: uploaded.stream_url,
          duration: uploaded.duration || 1,
          width: uploaded.width,
          height: uploaded.height,
          fps: uploaded.fps,
          videoCodec: uploaded.video_codec,
          audioCodec: uploaded.audio_codec,
          detectedAspectRatio: uploaded.aspect_ratio,
          orientation: uploaded.orientation,
          previewUrl: uploaded.preview_url,
          proxy: uploaded.proxy || null,
        });
        setAspectRatio('original');
        setRawSegments(imported);
        setSegments(groupedImported);
        setPast([]);
        setFuture([]);
        setDiagnostics(null);
        setCoverageInfo(null);
        setValidationWarnings([]);
        setRepairStatus(null);
        setCurrentTime(0);
        return;
      }

      setBusyProgress(0.28);
      setBusyMessage('Queued for transcription...');
      setAsrJobState({ stage: 'queued', stageElapsedS: 0, audioDurationS: 0, audioProcessedS: 0, segmentsCompleted: 0, processingSpeed: 0 });
      const { job_id: jobId } = await startAsrJob({
        mediaId: uploaded.media_id,
        language,
        vad: vadEnabled,
      });
      setActiveAsrJobId(jobId);
      const asr = await subscribeJobEvents(jobId, (ev) => {
        if (typeof ev.progress === 'number') {
          setBusyProgress(0.28 + ev.progress * 0.72);
        }
        if (ev.message) setBusyMessage(ev.message);
        setAsrJobState((prev) => ({
          ...(prev || {}),
          stage: ev.stage || ev.status || prev?.stage || 'processing',
          stageElapsedS: ev.stage_elapsed_s ?? prev?.stageElapsedS ?? 0,
          elapsedS: ev.elapsed_s ?? prev?.elapsedS ?? 0,
          audioDurationS: ev.audio_duration_s ?? prev?.audioDurationS ?? 0,
          audioProcessedS: ev.audio_processed_s ?? prev?.audioProcessedS ?? 0,
          segmentsCompleted: ev.segments_completed ?? prev?.segmentsCompleted ?? 0,
          processingSpeed: ev.processing_speed ?? prev?.processingSpeed ?? 0,
          lastOperation: ev.last_operation || prev?.lastOperation || '',
          lastHeartbeat: ev.last_heartbeat ?? prev?.lastHeartbeat ?? null,
          connectionState: ev.connectionState || 'connected',
        }));
      });
      const raw = asr.segments || [];
      const groupedAsr = groupSegmentsByWords(raw, wordGroupMode);
      let savedId = null;
      try {
        const created = await createProject({
          media_id: uploaded.media_id,
          original_filename: uploaded.filename,
          duration: uploaded.duration || asr.coverage?.audio_duration || 1,
          width: uploaded.width || 0,
          height: uploaded.height || 0,
          fps: uploaded.fps || 0,
          video_codec: uploaded.video_codec,
          audio_codec: uploaded.audio_codec,
          aspect_ratio: 'original',
          detected_aspect_ratio: uploaded.aspect_ratio,
          orientation: uploaded.orientation,
          language,
          detected_language: asr.detected_language || null,
          vad_enabled: vadEnabled,
          word_group_mode: wordGroupMode,
          selected_template_id: selectedTemplateId,
          caption_style: captionStyle,
          user_overrides: userOverrides,
          media_edits: mediaEdits,
          segments: groupedAsr,
          raw_segments: raw,
          diagnostics: asr.diagnostics || null,
          coverage: asr.coverage || null,
          validation_warnings: asr.validation?.warnings || [],
          status: 'Saved',
        });
        savedId = created?.id || null;
        refreshProjects();
      } catch {
        // Non-fatal if persistence endpoint unavailable
      }
      dirtyRef.current = false;
      setSaveState(savedId ? 'saved' : 'idle');
      setProject({
        id: savedId,
        mediaId: uploaded.media_id,
        filename: uploaded.filename,
        streamUrl: uploaded.stream_url,
        duration: uploaded.duration || asr.coverage?.audio_duration || 1,
        width: uploaded.width,
        height: uploaded.height,
        fps: uploaded.fps,
        videoCodec: uploaded.video_codec,
        audioCodec: uploaded.audio_codec,
        detectedAspectRatio: uploaded.aspect_ratio,
        orientation: uploaded.orientation,
        previewUrl: uploaded.preview_url,
        proxy: uploaded.proxy || null,
      });
      setAspectRatio('original');
      setRawSegments(raw);
      setSegments(groupedAsr);
      setPast([]);
      setFuture([]);
      setDiagnostics(asr.diagnostics || null);
      setCoverageInfo(asr.coverage || null);
      setValidationWarnings(asr.validation?.warnings || []);
      setRepairStatus(null);
      setHinglishWarning(asr.hinglish_warning || '');
      setCurrentTime(0);
    } catch (err) {
      setErrorMessage(err.message || 'Processing failed.');
    } finally {
      setActiveAsrJobId(null);
      setBusyMessage('');
      setBusyProgress(0);
      setAsrJobState(null);
    }
  };

  const handleCancelAsr = async () => {
    if (activeAsrJobId) {
      await cancelJob(activeAsrJobId).catch(() => {});
    }
  };

  const handleImportSubtitles = async (file) => {
    setErrorMessage('');
    setBusyMessage('Parsing subtitles...');
    try {
      const data = await importSubtitleFile(file);
      const imported = data.segments || [];
      const maxEnd = imported.reduce((m, s) => Math.max(m, s.end), 1);
      setProject({
        mediaId: null,
        filename: file.name,
        streamUrl: '',
        duration: maxEnd,
      });
      setRawSegments(imported);
      setSegments(groupSegmentsByWords(imported, wordGroupMode));
      setPast([]);
      setFuture([]);
      setDiagnostics(null);
      setCoverageInfo(null);
    } catch (err) {
      setErrorMessage(err.message || 'Subtitle import failed.');
    } finally {
      setBusyMessage('');
    }
  };

  const activeSegment = useMemo(
    () => segments.find((s) => currentTime >= s.start && currentTime <= s.end) || null,
    [segments, currentTime],
  );

  // The playback clock drives `currentTime` from the video element (throttled to ~4 Hz for React),
  // while the caption layer reads the per-frame clock itself.
  useEffect(() => {
    setCurrentTime(clock.committedTime);
  }, [clock.committedTime]);
  useEffect(() => {
    setIsPlaying(clock.isPlaying);
  }, [clock.isPlaying]);

  // Poll the editing proxy job so the preview can switch to the proxy the moment it is ready.
  useEffect(() => {
    const mediaId = project?.mediaId;
    if (!mediaId) {
      setProxyState(null);
      return undefined;
    }
    let cancelled = false;
    let timer = null;
    const tick = async () => {
      try {
        const res = await fetch(`/api/media/${mediaId}/proxy?quality=${previewQuality}`);
        if (res.ok) {
          const data = await res.json();
          if (!cancelled) setProxyState(data);
          if (data?.job && (data.job.status === 'queued' || data.job.status === 'running')) {
            timer = setTimeout(tick, 600);
          }
        }
      } catch {
        // transient: preview keeps playing whatever it has
      }
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [project?.mediaId, previewQuality]);

  const proxyReady = Boolean(proxyState);
  void proxyReady;
  const previewSourceUrl = useMemo(() => {
    if (!project?.mediaId) return project?.streamUrl || '';
    if (previewQuality === 'original') return `/api/media/${project.mediaId}`;
    if (!proxyState) return '';
    if (proxyState.tier === 'original') return `/api/media/${project.mediaId}`;
    if (proxyState.ready) return `/api/media/${project.mediaId}/preview?quality=${previewQuality}`;
    return ''; // proxy is being generated: show a progress state, never decode the 4K original
  }, [project?.mediaId, project?.streamUrl, previewQuality, proxyState]);

  // What the stage should display right now. Preview is proxy-first:
  //   - a high-res source uses its proxy tier as soon as it is ready;
  //   - while the proxy is being generated the stage shows progress instead of decoding 4K;
  //   - <=1080p sources that need no proxy use the original directly.
  const stageSourceUrl = project?.mediaId ? previewSourceUrl : project?.streamUrl || '';
  const proxyInfo = project?.mediaId
    ? (proxyState
        ? {
            tier: proxyState.tier,
            status: proxyState.tier === 'original' ? 'original' : proxyState.ready ? 'ready' : (proxyState.job?.status === 'failed' ? 'failed' : 'generating'),
            progress: proxyState.job?.progress || 0,
            plan: proxyState.plan,
          }
        : { tier: previewQuality, status: 'generating', progress: 0, plan: null })
    : null;

  const handleTogglePlay = (forceState) => {
    clock.toggle(forceState);
  };

  const handleSeek = (sec) => {
    setCurrentTime(sec);
    clock.seek(sec);
  };

  const handleUpdateSegment = (id, patch) => {
    commitSegments(
      segments.map((s) => {
        if (s.id !== id) return s;
        const next = { ...s, ...patch };
        if ('text' in patch) {
          next.words = syncWords(next, patch.text);
        }
        return next;
      }),
    );
  };

  const handleDeleteSegment = (id) => {
    commitSegments(segments.filter((s) => s.id !== id));
  };

  const handleDuplicateSegment = (id) => {
    const idx = segments.findIndex((s) => s.id === id);
    if (idx === -1) return;
    const orig = segments[idx];
    const dur = Math.max(0.4, orig.end - orig.start);
    const copy = {
      ...orig,
      id: `seg-${Date.now()}`,
      start: orig.end,
      end: Number((orig.end + dur).toFixed(2)),
    };
    commitSegments([...segments.slice(0, idx + 1), copy, ...segments.slice(idx + 1)]);
  };

  const handleSearchReplace = (findText, replaceText) => {
    if (!findText) return;
    const escaped = findText.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(escaped, 'gi');
    commitSegments(
      segments.map((s) => {
        const nextText = s.text.replace(regex, replaceText);
        return { ...s, text: nextText, words: syncWords(s, nextText) };
      }),
    );
  };

  const handleUpdateSegmentTiming = (id, start, end) => {
    setSegments((prev) => prev.map((s) => (s.id === id ? { ...s, start, end } : s)));
  };

  const handleSplitSegment = (id) => {
    const idx = segments.findIndex((s) => s.id === id);
    if (idx === -1) return;
    const seg = segments[idx];
    const words = seg.text.trim().split(/\s+/);
    const midTime = Number(((seg.start + seg.end) / 2).toFixed(2));
    const midWord = Math.max(1, Math.floor(words.length / 2));
    const firstText = words.length > 1 ? words.slice(0, midWord).join(' ') : seg.text;
    const secondText = words.length > 1 ? words.slice(midWord).join(' ') : seg.text;
    const firstSeg = { ...seg, end: midTime, text: firstText };
    const secondSeg = { id: `seg-${Date.now()}`, start: midTime, end: seg.end, text: secondText };
    const next = [
      ...segments.slice(0, idx),
      { ...firstSeg, words: syncWords(firstSeg, firstText) },
      { ...secondSeg, words: seg.words ? syncWords(secondSeg, secondText) : undefined },
      ...segments.slice(idx + 1),
    ];
    commitSegments(next);
  };

  const handleMergeSegment = (id) => {
    const idx = segments.findIndex((s) => s.id === id);
    if (idx === -1 || idx >= segments.length - 1) return;
    const cur = segments[idx];
    const nxt = segments[idx + 1];
    const mergedText = `${cur.text.trim()} ${nxt.text.trim()}`.trim();
    const merged = {
      ...cur,
      end: Math.max(cur.end, nxt.end),
      text: mergedText,
    };
    merged.words = syncWords(merged, mergedText);
    commitSegments([...segments.slice(0, idx), merged, ...segments.slice(idx + 2)]);
  };

  const handleWordGroupModeChange = (nextMode) => {
    setWordGroupMode(nextMode);
    if (rawSegments.length > 0) {
      const tpl = TEMPLATE_BY_ID[selectedTemplateId];
      commitSegments(groupSegmentsByWords(rawSegments, nextMode, tpl));
    }
  };

  const handleAddSegment = () => {
    const start = Number(currentTime.toFixed(2));
    const end = Number((start + 2.0).toFixed(2));
    commitSegments([
      ...segments,
      { id: `seg-${Date.now()}`, start, end, text: 'New caption' },
    ].sort((a, b) => a.start - b.start));
  };

  const handleConvertToHinglish = async () => {
    setHinglishBusy(true);
    setHinglishWarning('');
    try {
      const res = await convertSegmentsToHinglish(segments);
      setRawSegments(res.segments);
      commitSegments(res.segments);
    } catch (err) {
      setHinglishWarning(err.message);
    } finally {
      setHinglishBusy(false);
    }
  };

  const handleRevertHindi = () => {
    const reverted = segments.map((s) =>
      s.original_text
        ? {
            ...s,
            text: s.original_text,
            words: s.original_words ?? syncWords(s, s.original_text),
            original_text: undefined,
            original_words: undefined,
          }
        : s,
    );
    setRawSegments(reverted);
    commitSegments(reverted);
  };

  const handleRepairTranscript = async () => {
    if (!project?.mediaId || repairBusy) return;
    setRepairBusy(true);
    setRepairStage('queued');
    setRepairProgress(0.05);
    setRepairMessage('Queueing transcript repair...');
    setRepairStatus(null);
    setPendingRepair(null);
    setHinglishWarning('');
    try {
      const { job_id: jobId } = await startRepairAsrJob({
        mediaId: project.mediaId,
        language,
        vad: vadEnabled,
      });
      setActiveRepairJobId(jobId);
      const asr = await subscribeJobEvents(jobId, (ev) => {
        if (ev.status) setRepairStage(ev.status);
        setRepairProgress(ev.progress || 0);
        if (ev.message) setRepairMessage(ev.message);
      });
      const repairedRaw = asr?.segments || [];
      if (!Array.isArray(repairedRaw)) {
        throw new Error('Invalid repaired transcript response.');
      }
      if (repairedRaw.length === 0 && segments.length > 0) {
        throw new Error('Repair returned no speech segments; kept existing transcript.');
      }
      const grouped = groupSegmentsByWords(repairedRaw, wordGroupMode);
      const maxDur = (list) => list.reduce((m, s) => Math.max(m, Math.max(0, (s.end || 0) - (s.start || 0))), 0);
      setRepairStage('completed');
      setPendingRepair({
        raw: repairedRaw,
        grouped,
        asr,
        summary: {
          beforeCount: segments.length,
          afterCount: grouped.length,
          beforeMaxDur: maxDur(segments),
          afterMaxDur: maxDur(grouped),
          warnings: asr.validation?.warnings || [],
        },
      });
    } catch (err) {
      const msg = err?.message || 'Transcript repair failed.';
      setRepairStage(msg.toLowerCase().includes('cancel') ? 'cancelled' : 'failed');
      setRepairStatus({
        type: 'error',
        message: msg,
      });
    } finally {
      setActiveRepairJobId(null);
      setRepairBusy(false);
      setRepairProgress(0);
      setRepairMessage('');
    }
  };

  const handleApplyPendingRepair = () => {
    if (!pendingRepair) return;
    const { raw, grouped, asr, summary } = pendingRepair;
    setRawSegments(raw);
    commitSegments(grouped);
    setDiagnostics(asr.diagnostics || null);
    setCoverageInfo(asr.coverage || null);
    setValidationWarnings(summary.warnings || []);
    setHinglishWarning(asr.hinglish_warning || '');
    setPendingRepair(null);
    setRepairStage('idle');
    const warnCount = summary.warnings.length;
    setRepairStatus({
      type: 'success',
      message: warnCount > 0
        ? `Applied repaired transcript (${grouped.length} segments, ${warnCount} timing warning${warnCount > 1 ? 's' : ''}). Ctrl+Z to undo.`
        : `Applied repaired transcript (${grouped.length} segments). Ctrl+Z to undo.`,
    });
  };

  const handleDiscardPendingRepair = () => {
    setPendingRepair(null);
    setRepairStage('idle');
  };

  const handleCancelRepair = async () => {
    if (activeRepairJobId) {
      await cancelJob(activeRepairJobId).catch(() => {});
    }
  };

  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = document.activeElement?.tagName?.toLowerCase();
      const editingText = tag === 'input' || tag === 'textarea' || tag === 'select';
      if (e.key === 'Escape') {
        setSettingsOpen(false);
        setExportOpen(false);
        return;
      }
      if (editingText || !project) return;
      if (e.code === 'Space') {
        e.preventDefault();
        handleTogglePlay();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  const handleOpenProject = async (projectId) => {
    if (!projectId || openingProjectId) return;
    setErrorMessage('');
    setOpeningProjectId(projectId);
    try {
      const data = await getProject(projectId);
      dirtyRef.current = false;
      setSaveState('saved');
      const hasTpl = Boolean(data.selected_template_id && Object.prototype.hasOwnProperty.call(TEMPLATE_BY_ID, data.selected_template_id));
      const tplId = hasTpl ? data.selected_template_id : ORIGINAL_TEMPLATES[0].id;
      const overrides = data.user_overrides || DEFAULT_USER_OVERRIDES;
      const baseStyle = data.caption_style || TEMPLATE_BY_ID[tplId]?.style || ORIGINAL_TEMPLATES[0].style;
      setSelectedTemplateId(tplId);
      setUserOverrides(overrides);
      setCaptionStyle(resolveEffectiveStyle(baseStyle, overrides));
      setLanguage(data.language || 'auto');
      setVadEnabled(data.vad_enabled !== false);
      setWordGroupMode(data.word_group_mode || 'auto');
      setAspectRatio(data.aspect_ratio || 'original');
      setMediaEdits(data.media_edits || DEFAULT_MEDIA_EDITS);
      setCaptionsVisible(data.captions_visible !== false);
      setRawSegments(data.raw_segments || data.segments || []);
      setSegments(data.segments || []);
      setDiagnostics(data.diagnostics || null);
      setCoverageInfo(data.coverage || null);
      setValidationWarnings(data.validation_warnings || []);
      setHinglishWarning('');
      setRepairStatus(null);
      setPendingRepair(null);
      setProxyState(null);
      setActiveMode('captions');
      setPast([]);
      setFuture([]);
      setCurrentTime(0);
      setIsPlaying(false);
      setProject({
        id: data.id,
        name: data.name,
        mediaId: data.media_id,
        filename: data.original_filename || data.name,
        streamUrl: data.stream_url,
        previewUrl: data.preview_url,
        duration: data.duration || 1,
        width: data.width,
        height: data.height,
        fps: data.fps,
        videoCodec: data.video_codec,
        audioCodec: data.audio_codec,
        detectedAspectRatio: data.detected_aspect_ratio,
        orientation: data.orientation,
        proxy: null,
      });
    } catch (err) {
      setErrorMessage(err?.message || 'Could not open saved project.');
    } finally {
      setOpeningProjectId(null);
    }
  };

  const handleRenameProject = async (projectId, newName) => {
    try {
      await renameProject(projectId, newName);
      refreshProjects();
    } catch (err) {
      setErrorMessage(err?.message || 'Could not rename project.');
    }
  };

  const handleDuplicateProject = async (projectId) => {
    try {
      await duplicateProject(projectId);
      refreshProjects();
    } catch (err) {
      setErrorMessage(err?.message || 'Could not duplicate project.');
    }
  };

  const handleDeleteProject = async (projectId) => {
    try {
      await deleteProject(projectId);
      refreshProjects();
    } catch (err) {
      setErrorMessage(err?.message || 'Could not delete project.');
    }
  };

  const handleBackToDashboard = async () => {
    setIsPlaying(false);
    if (project?.id) {
      await flushSave();
    }
    setProject(null);
    setSaveState('idle');
    refreshProjects();
  };

  return (
    <div className="app-shell">
      <TopBar
        hasProject={Boolean(project)}
        projectName={project?.filename}
        activeMode={activeMode}
        onModeChange={setActiveMode}
        systemStatus={systemStatus}
        canUndo={past.length > 0}
        canRedo={future.length > 0}
        onUndo={handleUndo}
        onRedo={handleRedo}
        saveState={saveState}
        onSaveProject={project?.id ? flushSave : undefined}
        onBackToDashboard={handleBackToDashboard}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenExport={() => setExportOpen(true)}
      />

      {!project ? (
        <DashboardView
          language={language}
          onLanguageChange={setLanguage}
          vadEnabled={vadEnabled}
          onVadChange={setVadEnabled}
          busyMessage={busyMessage}
          busyProgress={busyProgress}
          asrJobState={asrJobState}
          canCancelJob={Boolean(activeAsrJobId)}
          onCancelJob={handleCancelAsr}
          errorMessage={errorMessage}
          systemStatus={systemStatus}
          onGenerate={handleGenerateProject}
          projects={savedProjects}
          projectsLoading={projectsLoading}
          openingProjectId={openingProjectId}
          storageInfo={storageInfo}
          onOpenProject={handleOpenProject}
          onRenameProject={handleRenameProject}
          onDuplicateProject={handleDuplicateProject}
          onDeleteProject={handleDeleteProject}
          onOpenSettings={() => setSettingsOpen(true)}
        />
      ) : (
        <>
          <div className="studio-workspace">
            {activeMode === 'captions' && (
              <TranscriptEditor
                segments={segments}
                activeSegmentId={activeSegment?.id || null}
                coverageInfo={coverageInfo}
                hinglishBusy={hinglishBusy}
                hinglishWarning={hinglishWarning}
                repairBusy={repairBusy}
                repairStage={repairStage}
                repairProgress={repairProgress}
                repairMessage={repairMessage}
                repairStatus={repairStatus}
                pendingRepairSummary={pendingRepair?.summary || null}
                hasManualEdits={past.length > 0}
                validationWarnings={validationWarnings}
                wordGroupMode={wordGroupMode}
                onWordGroupModeChange={handleWordGroupModeChange}
                onSelectTime={handleSeek}
                onUpdateSegment={handleUpdateSegment}
                onDeleteSegment={handleDeleteSegment}
                onDuplicateSegment={handleDuplicateSegment}
                onSplitSegment={handleSplitSegment}
                onMergeSegment={handleMergeSegment}
                onSearchReplace={handleSearchReplace}
                onAddSegment={handleAddSegment}
                onConvertToHinglish={handleConvertToHinglish}
                onRevertHindi={handleRevertHindi}
                onRepairTranscript={handleRepairTranscript}
                onApplyPendingRepair={handleApplyPendingRepair}
                onDiscardPendingRepair={handleDiscardPendingRepair}
                onCancelRepair={handleCancelRepair}
              />
            )}

            {activeMode === 'video' && (
              <VideoLeftPane
                activeTool={videoTool}
                project={project}
                segments={segments}
                currentTime={currentTime}
                aspectRatio={aspectRatio}
                mediaEdits={mediaEdits}
                onSelectTime={handleSeek}
                onAspectRatioChange={setAspectRatio}
                onUpdateEdits={(patch) => setMediaEdits((prev) => ({ ...prev, ...patch }))}
                onResetEdits={() => setMediaEdits(DEFAULT_MEDIA_EDITS)}
                onReplaceVideo={handleUploadVideo}
              />
            )}

            <VideoStage
              videoRef={videoRef}
              streamUrl={stageSourceUrl}
              duration={project.duration}
              currentTime={currentTime}
              isPlaying={isPlaying}
              liveTimeRef={clock.liveTimeRef}
              proxyInfo={proxyInfo}
              projectWidth={project.width}
              projectHeight={project.height}
              aspectRatio={aspectRatio}
              onAspectRatioChange={setAspectRatio}
              activeSegment={activeSegment}
              captionStyle={activeSegment?.style ? { ...captionStyle, ...activeSegment.style } : captionStyle}
              onPreviewStyle={setCaptionStyle}
              onCommitStyle={(nextStyle) => {
                const nextOv = extractOverridePatch(nextStyle, userOverrides);
                commitStyle(resolveEffectiveStyle(nextStyle, nextOv), nextOv);
              }}
              captionSelected={captionSelected}
              onSelectCaption={(val) => {
                setCaptionSelected(val);
                if (!val) setSelectedWordIndex(null);
              }}
              captionsVisible={captionsVisible}
              mediaEdits={mediaEdits}
              onTogglePlay={handleTogglePlay}
              onTimeUpdate={() => {}}
              onSeek={handleSeek}
              selectedWordIndex={selectedWordIndex}
              onSelectWord={setSelectedWordIndex}
              previewQuality={previewQuality}
              onPreviewQualityChange={setPreviewQuality}
            />

            {activeMode === 'captions' && (
              <>
                <CaptionToolDrawer
                  activeTool={captionTool}
                  selectedTemplateId={activeSegment?.style?.templateId || selectedTemplateId}
                  captionStyle={activeSegment?.style ? { ...captionStyle, ...activeSegment.style } : captionStyle}
                  aspectRatio={aspectRatio}
                  applyScope={applyScope}
                  onApplyScopeChange={setApplyScope}
                  selectedWordIndex={selectedWordIndex}
                  onClearWordSelection={() => setSelectedWordIndex(null)}
                  mediaEdits={mediaEdits}
                  onUpdateMediaEdits={setMediaEdits}
                  segments={segments}
                  duration={project.duration}
                  activeSegmentText={activeSegment?.text || ''}
                  onResetFontSize={() => {
                    const tpl = TEMPLATE_BY_ID[selectedTemplateId];
                    const nextOv = { ...userOverrides, fontSize: null };
                    const baseSize = tpl?.style?.fontSize || captionStyle.baseFontSize || 30;
                    commitStyle(resolveEffectiveStyle({ ...captionStyle, fontSize: baseSize }, nextOv), nextOv);
                  }}
                  onResetTextScale={() => {
                    const nextOv = { ...userOverrides, textScale: 1 };
                    commitStyle(resolveEffectiveStyle({ ...captionStyle, textScale: 1 }, nextOv), nextOv);
                  }}
                  onSelectTemplate={(tpl) => {
                    setSelectedTemplateId(tpl.id);
                    void templateManager.recordRecent(tpl.id);
                    const nextStyle = resolveEffectiveStyle({ ...tpl.style }, userOverrides);
                    if (applyScope === 'segment' && activeSegment) {
                      const nextSegments = segments.map((s) =>
                        s.id === activeSegment.id ? { ...s, style: nextStyle } : s,
                      );
                      commitSegments(nextSegments);
                    } else if (wordGroupMode === 'auto' && rawSegments.length > 0) {
                      commitState(groupSegmentsByWords(rawSegments, 'auto', tpl), nextStyle, userOverrides);
                    } else {
                      commitStyle(nextStyle, userOverrides);
                    }
                  }}
                  onResetTemplate={(tpl) => {
                    const resetStyle = resolveEffectiveStyle({ ...tpl.style }, DEFAULT_USER_OVERRIDES);
                    if (applyScope === 'segment' && activeSegment) {
                      const nextSegments = segments.map((s) =>
                        s.id === activeSegment.id ? { ...s, style: undefined } : s,
                      );
                      commitState(nextSegments, captionStyle, DEFAULT_USER_OVERRIDES);
                    } else {
                      commitState(segments, resetStyle, DEFAULT_USER_OVERRIDES);
                    }
                  }}
                  onUpdateStyle={(patch) => {
                    const nextOv = extractOverridePatch(patch, userOverrides);
                    if (applyScope === 'segment' && activeSegment) {
                      const base = activeSegment.style || captionStyle;
                      const merged = resolveEffectiveStyle({ ...base, ...patch }, nextOv);
                      const nextSegments = segments.map((s) =>
                        s.id === activeSegment.id ? { ...s, style: merged } : s,
                      );
                      commitState(nextSegments, captionStyle, nextOv);
                    } else {
                      const merged = resolveEffectiveStyle({ ...captionStyle, ...patch }, nextOv);
                      commitStyle(merged, nextOv);
                    }
                  }}
                  onAspectRatioChange={setAspectRatio}
                />
                <CaptionToolRail activeTool={captionTool} onSelectTool={setCaptionTool} />
              </>
            )}

            {activeMode === 'video' && (
              <VideoToolRail activeTool={videoTool} onSelectTool={setVideoTool} />
            )}
          </div>

          <TimelineBar
            segments={segments}
            duration={project.duration}
            currentTime={currentTime}
            activeSegmentId={activeSegment?.id || null}
            captionsVisible={captionsVisible}
            onToggleCaptionsVisible={() => setCaptionsVisible((v) => !v)}
            onSeek={handleSeek}
            onUpdateSegmentTiming={handleUpdateSegmentTiming}
          />
        </>
      )}

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        systemStatus={systemStatus}
        diagnostics={diagnostics}
        onStatusRefresh={refreshStatus}
      />

      <ExportPanel
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        mediaId={project?.mediaId || null}
        projectId={project?.id || null}
        segments={segments}
        captionStyle={captionStyle}
        aspectRatio={aspectRatio}
        mediaEdits={mediaEdits}
        systemStatus={systemStatus}
      />
    </div>
  );
}
