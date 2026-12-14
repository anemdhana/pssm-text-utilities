"""Group QLU Telugu live streams from a start date into series and classes.

A title that returns across several days is one series. A title that stands
alone is one class. The QLU card and Read more for each group come from
qlu_summary.py.
"""

from __future__ import annotations

import re
import subprocess
import sys
from datetime import date, datetime

STREAMS = "https://www.youtube.com/@qluglobaltelugu/streams"
STOP = {
    "జ్ఞానోదయం",
    "jnanodayam",
    "jnanaodayam",
    "gnanaodayam",
    "special",
    "live",
    "episode",
    "with",
    "from",
    "by",
    "the",
    "on",
    "of",
    "and",
    "a",
    "day",
    "morning",
    "meditation",
    "dr",
    "newton",
    "kondaveti",
}


def parse_since(raw: str) -> date:
    text = (raw or "").strip()
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("Use a date like 2026-12-01.") from exc


def first_of_month(today: date | None = None) -> date:
    current = today or date.today()
    return current.replace(day=1)


def _words(title: str) -> list[str]:
    text = title.replace("జ్ఞానోదయం", " ")
    text = re.sub(r"(?i)jnanodayam|jnanaodayam|gnanaodayam", " ", text)
    text = re.sub(r"(?i)\bday[\s-]*\d+\b", " ", text)
    found = re.findall(r"[A-Za-z]+|[\u0C00-\u0C7F]+", text)
    return [word.casefold() for word in found if word.casefold() not in STOP and len(word) > 1]


def _shared_keys(videos: list[dict]) -> dict[str, str]:
    """Map video id to the longest repeated phrase, when one exists."""
    bags = {video["video_id"]: _words(video["title"]) for video in videos}
    counts: dict[str, int] = {}
    for words in bags.values():
        seen: set[str] = set()
        for size in range(2, len(words) + 1):
            for index in range(len(words) - size + 1):
                seen.add(" ".join(words[index : index + size]))
        for gram in seen:
            counts[gram] = counts.get(gram, 0) + 1
    chosen: dict[str, str] = {}
    for video_id, words in bags.items():
        best: tuple[int, int, str] | None = None
        for size in range(len(words), 1, -1):
            for index in range(len(words) - size + 1):
                gram = " ".join(words[index : index + size])
                count = counts.get(gram, 0)
                if count < 2:
                    continue
                if best is None or size > best[0] or (size == best[0] and index < best[1]):
                    best = (size, index, gram)
            if best is not None:
                break
        if best is not None:
            chosen[video_id] = best[2]
    return chosen


def _phrase(title: str, key: str) -> str:
    words = re.findall(r"[A-Za-z]+|[\u0C00-\u0C7F]+", title)
    folded = [word.casefold() for word in words]
    key_words = key.split()
    for index in range(len(folded) - len(key_words) + 1):
        if folded[index : index + len(key_words)] == key_words:
            return " ".join(words[index : index + len(key_words)])
    return key


def class_title(title: str) -> str:
    text = title.replace("జ్ఞానోదయం", " ")
    text = re.sub(r"(?i)jnanodayam|jnanaodayam|gnanaodayam", " ", text)
    text = re.sub(r"(?i)\bday[\s-]*\d+\b", " ", text)
    text = re.sub(r"(?i)\b20\d{2}\b", " ", text)
    text = re.sub(r"(?i)\b(on|special live|special episode)\b", " ", text)
    text = re.sub(r"(?i)\bwith\s+dr\.?\s+newton(?:\s+kondaveti)?\b", " ", text)
    text = re.sub(r"(?i)\bby\s+[A-Z][\w.']*(?:\s+[A-Z][\w.']*){0,3}", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -~.,")
    return text or title.strip()


def group_streams(videos: list[dict]) -> list[dict]:
    """Return series first, then single classes, each with its videos in date order."""
    keys = _shared_keys(videos)
    buckets: dict[str, list[dict]] = {}
    singles: list[dict] = []
    for video in videos:
        key = keys.get(video["video_id"])
        if not key:
            singles.append(video)
            continue
        buckets.setdefault(key, []).append(video)
    groups: list[dict] = []
    for key, items in buckets.items():
        if len(items) < 2:
            singles.extend(items)
            continue
        items.sort(key=lambda item: (item.get("date") or "", item["title"]))
        groups.append(
            {
                "kind": "series",
                "title": _phrase(items[0]["title"], key),
                "videos": items,
            }
        )
    groups.sort(key=lambda group: group["videos"][0].get("date") or "")
    for video in sorted(singles, key=lambda item: (item.get("date") or "", item["title"])):
        groups.append(
            {
                "kind": "class",
                "title": class_title(video["title"]),
                "videos": [video],
            }
        )
    return groups


def _upload_date(raw: str) -> date | None:
    text = (raw or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return datetime.strptime(text, "%Y%m%d").date()
        except ValueError:
            return None
    if len(text) == 10 and text[4] == "-":
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    return None


def list_streams(since: date, *, limit: int = 120) -> list[dict]:
    """Live streams on the Telugu channel from `since`, oldest first."""
    from download_youtube_captions import ensure_yt_dlp_cmd

    cmd = ensure_yt_dlp_cmd() + [
        "--flat-playlist",
        "--playlist-end",
        str(limit),
        "--print",
        "%(id)s\t%(upload_date)s\t%(title)s",
        STREAMS,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The stream list took too long. Try again.") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise ValueError(detail[-1] if detail else "The live streams could not be listed.")
    rows: list[dict] = []
    missing: list[dict] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) < 3 or not parts[0].strip():
            continue
        video_id, uploaded, title = parts[0].strip(), parts[1].strip(), parts[2].strip()
        item = {"video_id": video_id, "title": title or video_id, "date": ""}
        happened = _upload_date(uploaded)
        if happened is None:
            missing.append(item)
        else:
            item["date"] = happened.isoformat()
            item["_date"] = happened
        rows.append(item)
    if missing:
        from list_playlist_videos import fetch_happened_on

        for item in missing:
            happened = fetch_happened_on(item["video_id"])
            if happened is not None:
                item["date"] = happened.isoformat()
                item["_date"] = happened
    kept = [item for item in rows if item.get("_date") and item["_date"] >= since]
    kept.sort(key=lambda item: (item["_date"], item["title"]))
    for item in kept:
        item.pop("_date", None)
    return kept
