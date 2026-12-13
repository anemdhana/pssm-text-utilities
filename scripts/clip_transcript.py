"""Keep the part of a timed transcript between a start and an end."""

from __future__ import annotations

import re

_CLOCK = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})(?:[.,](\d+))?$")
_BRACKET = re.compile(
    r"^\[((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d+)?)\]\s*(.*)$"
)
_ARROW = re.compile(
    r"((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d+)?)\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d+)?)"
)


def parse_clock(value: str) -> float | None:
    text = (value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    match = _CLOCK.fullmatch(text)
    if not match:
        raise ValueError("Use a time like 12:40 or 1:02:05.")
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    frac = match.group(4)
    extra = float(f"0.{frac}") if frac else 0.0
    if minutes > 59 or seconds > 59:
        raise ValueError("Use a time like 12:40 or 1:02:05.")
    return hours * 3600 + minutes * 60 + seconds + extra


def _format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _cues_from_arrows(text: str) -> list[dict]:
    cues: list[dict] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    for block in blocks:
        start = None
        lines: list[str] = []
        for line in block.split("\n"):
            match = _ARROW.search(line)
            if match:
                start = parse_clock(match.group(1))
                lines = []
                continue
            if start is None:
                continue
            stripped = re.sub(r"<[^>]+>", "", line).strip()
            if stripped and not re.fullmatch(r"\d+", stripped) and stripped != "WEBVTT":
                lines.append(stripped)
        if start is not None and lines:
            cues.append({"start": start, "text": " ".join(lines)})
    return cues


def _cues_from_brackets(text: str) -> list[dict]:
    cues: list[dict] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = _BRACKET.match(raw.strip())
        if not match:
            continue
        cues.append({"start": parse_clock(match.group(1)) or 0, "text": match.group(2).strip()})
    return cues


def parse_cues(text: str) -> list[dict]:
    if "-->" in text:
        cues = _cues_from_arrows(text)
        if cues:
            return cues
    return _cues_from_brackets(text)


def clip_transcript(text: str, start: str = "", end: str = "") -> str:
    """Return the same transcript limited to [start, end). Blank times keep the whole file."""
    start_sec = parse_clock(start)
    end_sec = parse_clock(end)
    if start_sec is None and end_sec is None:
        return text
    if start_sec is not None and end_sec is not None and end_sec <= start_sec:
        raise ValueError("End time must be after the start time.")
    cues = parse_cues(text)
    if not cues:
        raise ValueError(
            "This file has no timestamps. Use caption lines like [12:40], or an SRT or VTT file."
        )
    kept = []
    for cue in cues:
        moment = float(cue["start"])
        if start_sec is not None and moment < start_sec:
            continue
        if end_sec is not None and moment >= end_sec:
            continue
        if cue["text"]:
            kept.append(cue)
    if not kept:
        raise ValueError("No lines fall between those times.")
    return "\n".join(f"[{_format_clock(cue['start'])}] {cue['text']}" for cue in kept)
