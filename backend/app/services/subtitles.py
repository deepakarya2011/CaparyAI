"""Clean-room SRT, VTT, TXT, and ASS subtitle parsers and serializers."""
from __future__ import annotations

import re
from typing import Any


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_vtt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}.{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return f"&H{alpha_hex}FFFFFF"
    rr, gg, bb = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H{alpha_hex}{bb}{gg}{rr}".upper()


def to_srt(segments: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, seg in enumerate(segments, start=1):
        start = _fmt_srt_time(float(seg["start"]))
        end = _fmt_srt_time(float(seg["end"]))
        text = str(seg["text"]).strip()
        blocks.append(f"{idx}\n{start} --> {end}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def to_vtt(segments: list[dict[str, Any]]) -> str:
    blocks = ["WEBVTT"]
    for seg in segments:
        start = _fmt_vtt_time(float(seg["start"]))
        end = _fmt_vtt_time(float(seg["end"]))
        text = str(seg["text"]).strip()
        blocks.append(f"{start} --> {end}\n{text}")
    return "\n\n".join(blocks) + "\n"


def to_txt(segments: list[dict[str, Any]]) -> str:
    return "\n".join(str(seg["text"]).strip() for seg in segments if str(seg["text"]).strip()) + "\n"


def to_ass(
    segments: list[dict[str, Any]],
    style: dict[str, Any] | None = None,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
) -> str:
    st = style or {}
    font_name = str(st.get("fontFamily", "Inter")).split(",")[0].strip().strip("'\"")
    raw_size = int(st.get("fontSize", 30))
    text_scale = float(st.get("textScale", 1.0) or 1.0)
    scaled_size = max(14, int(round(raw_size * text_scale * (play_res_y / 680.0))))
    primary = _hex_to_ass_bgr(str(st.get("textColor", "#FFFFFF")))
    highlight = _hex_to_ass_bgr(str(st.get("highlightColor", st.get("textColor", "#22D3EE"))))
    outline_col = _hex_to_ass_bgr(str(st.get("outlineColor", "#0B0F19")))
    outline_w = float(st.get("outlineWidth", 3))
    bg_raw = str(st.get("bgColor", "transparent")).strip().lower()
    use_box = bg_raw != "transparent" and bg_raw != ""
    border_style = 3 if use_box else 1
    back_col = _hex_to_ass_bgr(bg_raw, "40") if bg_raw.startswith("#") else "&H400A0F1C"
    pos = str(st.get("position", "bottom")).lower()
    align_h = str(st.get("alignment", "center")).lower()
    if pos == "bottom":
        alignment = 1 if align_h == "left" else (3 if align_h == "right" else 2)
    elif pos == "center":
        alignment = 4 if align_h == "left" else (6 if align_h == "right" else 5)
    else:
        alignment = 7 if align_h == "left" else (9 if align_h == "right" else 8)
    offset_y_px = float(st.get("offsetY", 0) or 0) * (play_res_y / 680.0)
    margin_v = max(0, int(round((play_res_y * 0.08 if pos in ("bottom", "top") else 0) - offset_y_px)))
    bold = -1 if (st.get("bold", True) or int(st.get("fontWeight", 700)) >= 600) else 0
    italic = -1 if st.get("italic", False) else 0
    uppercase = bool(st.get("uppercase", False) or st.get("textCase") == "upper")
    lowercase = bool(st.get("lowercase", False) or st.get("textCase") == "lower")
    tracking_em = st.get("trackingEm")
    letter_spacing = (
        round(float(tracking_em) * scaled_size, 2)
        if tracking_em is not None
        else float(st.get("letterSpacing", 0) or 0)
    )
    shadow_val = 0 if st.get("shadow") is False else 1

    emp = st.get("emphasisFont") or None
    emp_tag_open = ""
    emp_tag_close = "{\\r}"
    if isinstance(emp, dict):
        emp_parts = []
        if emp.get("family"):
            emp_parts.append(f"\\fn{emp['family']}")
        if emp.get("weight") is not None:
            emp_parts.append(f"\\b{1 if int(emp['weight']) >= 600 else 0}")
        if emp.get("italic") is not None:
            emp_parts.append(f"\\i{1 if emp['italic'] else 0}")
        if emp.get("color"):
            emp_parts.append(f"\\1c{_hex_to_ass_bgr(str(emp['color']))}")
        if emp.get("scale") is not None and float(emp["scale"]) != 1.0:
            pct = max(50, min(300, int(round(float(emp["scale"]) * 100))))
            emp_parts.append(f"\\fscx{pct}\\fscy{pct}")
        if emp_parts:
            emp_tag_open = "{" + "".join(emp_parts) + "}"

    pos_x = st.get("posX")
    pos_y = st.get("posY")
    pos_tag = ""
    if pos_x is not None and pos_y is not None:
        ass_x = round((max(0.0, min(100.0, float(pos_x))) / 100.0) * play_res_x, 1)
        ass_y = round((max(0.0, min(100.0, float(pos_y))) / 100.0) * play_res_y, 1)
        an_code = 4 if align_h == "left" else (6 if align_h == "right" else 5)
        pos_tag = f"{{\\an{an_code}\\pos({ass_x},{ass_y})}}"
    rot = float(st.get("rotation", 0) or 0)
    rot_tag = f"{{\\frz{-rot:.1f}}}" if rot != 0 else ""

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font_name},{scaled_size},{primary},{highlight},{outline_col},{back_col},"
        f"{bold},{italic},0,0,100,100,{letter_spacing:.1f},0,{border_style},{outline_w:.1f},{shadow_val},{alignment},60,60,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    anim = str(st.get("animation", "fade")).lower()
    word_hl = st.get("wordHighlight", True) is not False
    hl_hex = str(st.get("highlightColor", "") or "").strip().upper()
    up_raw = str(st.get("upcomingColor", "") or "").strip()
    up_bgr = _hex_to_ass_bgr(up_raw) if up_raw.startswith("#") else None
    txt_hex = str(st.get("textColor", "#FFFFFF") or "#FFFFFF").strip().upper()
    use_word_hl = word_hl and bool(hl_hex) and (anim == "karaoke" or hl_hex != txt_hex or up_bgr is not None)

    anim_dur_ms = max(80, int(round(float(st.get("animDur", 0.18) or 0.18) * 1000)))
    anim_tag = ""
    if anim in ("fade", "word-reveal", "phrase-reveal", "letter-reveal", "typewriter", "stagger"):
        anim_tag = f"{{\\fad({anim_dur_ms},40)}}"
    elif anim == "blur":
        anim_tag = f"{{\\fad({anim_dur_ms},40)\\blur6\\t(0,{anim_dur_ms},\\blur0)}}"
    elif anim in ("scale", "word-scale"):
        anim_tag = f"{{\\fscx84\\fscy84\\t(0,{anim_dur_ms},\\fscx100\\fscy100)}}"
    elif anim in ("rise", "slide-up", "slide-down"):
        anim_tag = f"{{\\fad({anim_dur_ms},0)\\fscy92\\t(0,{anim_dur_ms},\\fscy100)}}"
    elif anim == "pop":
        anim_tag = "{\\fscx88\\fscy88\\t(0,180,\\fscx100\\fscy100)}"
    elif anim in ("bounce", "elastic"):
        anim_tag = f"{{\\fscx82\\fscy82\\t(0,{anim_dur_ms},\\fscx104\\fscy104)\\t({anim_dur_ms},{anim_dur_ms + 70},\\fscx100\\fscy100)}}"
    elif anim in ("slide", "slide-left", "slide-right", "mask-reveal"):
        anim_tag = f"{{\\fad({anim_dur_ms},0)\\fscy92\\t(0,{anim_dur_ms},\\fscy100)}}"
    elif anim == "rotate":
        anim_tag = f"{{\\frz7\\t(0,{anim_dur_ms},\\frz0)}}"
    elif anim == "glow":
        anim_tag = "{\\fad(150,50)\\blur2\\t(0,220,\\blur0)}"
    elif anim == "glitch":
        anim_tag = "{\\fad(80,40)\\frz1.5\\t(0,90,\\frz0)}"

    is_stacked = str(st.get("composition", "inline")).lower() == "stacked"
    word_styles = st.get("wordStyles") or {}

    def _fmt_case(s: str) -> str:
        if uppercase:
            return s.upper()
        if lowercase:
            return s.lower()
        return s

    def _apply_emphasis_markers(raw_text: str) -> str:
        cleaned = _fmt_case(raw_text).replace("\n", "\\N")
        if "*" not in cleaned:
            return cleaned
        if emp_tag_open:
            return re.sub(r"\*([^*]+)\*", lambda m: f"{emp_tag_open}{m.group(1)}{emp_tag_close}", cleaned)
        return cleaned.replace("*", "")

    lines = []
    for seg in segments:
        seg_start = float(seg["start"])
        seg_end = float(seg["end"])
        start = _fmt_ass_time(seg_start)
        end = _fmt_ass_time(seg_end)
        seg_st = seg.get("style") or {}
        seg_prefix = ""
        if isinstance(seg_st, dict) and seg_st:
            sp = []
            if seg_st.get("fontFamily"):
                sp.append(f"\\fn{seg_st['fontFamily']}")
            if seg_st.get("textColor"):
                sp.append(f"\\1c{_hex_to_ass_bgr(str(seg_st['textColor']))}")
            if sp:
                seg_prefix = "{" + "".join(sp) + "}"

        seg_layers = seg.get("layers") or st.get("layers")
        if isinstance(seg_layers, list) and len(seg_layers) > 0:
            base_y = float(pos_y if pos_y is not None else 78.0)
            for l_idx, layer in enumerate(seg_layers):
                l_txt = _apply_emphasis_markers(str(layer.get("text", "")).strip())
                if not l_txt:
                    continue
                lp = []
                if layer.get("fontFamily"):
                    lp.append(f"\\fn{layer['fontFamily']}")
                if layer.get("fontSize"):
                    l_sz = max(14, int(round(float(layer['fontSize']) * text_scale * (play_res_y / 680.0))))
                    lp.append(f"\\fs{l_sz}")
                if layer.get("color"):
                    lp.append(f"\\1c{_hex_to_ass_bgr(str(layer['color']))}")
                if layer.get("italic") is not None:
                    lp.append(f"\\i{1 if layer['italic'] else 0}")
                l_y_pct = max(6.0, min(94.0, base_y + (l_idx - (len(seg_layers) - 1) / 2.0) * 6.5))
                l_ass_x = round((max(0.0, min(100.0, float(pos_x if pos_x is not None else 50.0))) / 100.0) * play_res_x, 1)
                l_ass_y = round((l_y_pct / 100.0) * play_res_y, 1)
                l_an = 4 if layer.get("alignment") == "left" else (6 if layer.get("alignment") == "right" else 5)
                l_tag = f"{{\\an{l_an}\\pos({l_ass_x},{l_ass_y})" + "".join(lp) + "}"
                lines.append(f"Dialogue: {l_idx},{start},{end},Default,,0,0,0,,{l_tag}{anim_tag}{l_txt}")
            continue

        words = seg.get("words") or []
        if (use_word_hl or word_styles or is_stacked) and isinstance(words, list) and len(words) > 0:
            parts = []
            base_col = up_bgr or primary
            in_emp = False
            for idx, w in enumerate(words):
                raw_w = str(w.get("text", "")).strip()
                if not raw_w:
                    continue
                is_emp = in_emp
                if raw_w.startswith("*") and raw_w.endswith("*") and len(raw_w) >= 2:
                    is_emp = True
                    in_emp = False
                elif not in_emp and raw_w.startswith("*"):
                    is_emp = True
                    in_emp = not (raw_w.endswith("*") and len(raw_w) > 1)
                elif in_emp and raw_w.endswith("*"):
                    is_emp = True
                    in_emp = False
                w_txt = _fmt_case(raw_w.replace("*", ""))
                w_ovr = word_styles.get(str(idx)) or word_styles.get(idx) or {}
                ovr_open = ""
                if isinstance(w_ovr, dict) and w_ovr:
                    op = []
                    if w_ovr.get("fontFamily"):
                        op.append(f"\\fn{w_ovr['fontFamily']}")
                    if w_ovr.get("color"):
                        op.append(f"\\1c{_hex_to_ass_bgr(str(w_ovr['color']))}")
                    if w_ovr.get("scale") is not None:
                        pct = max(50, min(300, int(round(float(w_ovr["scale"]) * 100))))
                        op.append(f"\\fscx{pct}\\fscy{pct}")
                    if op:
                        ovr_open = "{" + "".join(op) + "}"
                t1 = max(0, int(round((float(w.get("start", seg_start)) - seg_start) * 1000)))
                t2 = max(t1 + 40, int(round((float(w.get("end", seg_end)) - seg_start) * 1000)))
                prefix = (emp_tag_open if is_emp and emp_tag_open else "") + ovr_open
                suffix = "{\\r}" if prefix else ""
                if use_word_hl:
                    parts.append(f"{prefix}{{\\1c{base_col}\\t({t1},{t1 + 20},\\1c{highlight})\\t({t2},{t2 + 20},\\1c{primary})}}{w_txt}{suffix}")
                else:
                    parts.append(f"{prefix}{w_txt}{suffix}")
            joiner = "\\N" if is_stacked else " "
            text = joiner.join(parts) if parts else _apply_emphasis_markers(str(seg["text"]).strip())
        else:
            text = _apply_emphasis_markers(str(seg["text"]).strip())
        lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{pos_tag}{rot_tag}{anim_tag}{seg_prefix}{text}")
    return header + "\n".join(lines) + "\n"


def _parse_ts(ts: str) -> float:
    cleaned = ts.strip().replace(",", ".")
    parts = cleaned.split(":")
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    return float(cleaned)


def parse_srt_or_vtt(content: str) -> list[dict[str, Any]]:
    """Parse SRT or WebVTT text into normalized caption segments."""
    segments: list[dict[str, Any]] = []
    normalized = content.replace("\r\n", "\n").strip()
    blocks = re.split(r"\n\s*\n", normalized)
    idx = 1
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT"):
            continue
        ts_line_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if ts_line_idx == -1:
            continue
        start_raw, end_raw = lines[ts_line_idx].split("-->", 1)
        end_raw = end_raw.strip().split()[0]
        start = _parse_ts(start_raw)
        end = max(start, _parse_ts(end_raw))
        text = " ".join(lines[ts_line_idx + 1 :]).strip()
        if text:
            segments.append({
                "id": f"seg-{idx}",
                "start": round(start, 3),
                "end": round(end, 3),
                "text": text,
            })
            idx += 1
    return segments
