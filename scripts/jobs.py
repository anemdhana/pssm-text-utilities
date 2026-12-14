"""Call the caption downloader and the self-knowledge reading tools."""

from __future__ import annotations

import base64
import os
import sys
import urllib.parse
import zipfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
SELF_SCRIPTS = ROOT.parent / "pssm-self-knowledge" / "scripts"
NEWS_SCRIPTS = ROOT.parent / "qlu-newsletter-tools" / "scripts"

for folder in (SELF_SCRIPTS, NEWS_SCRIPTS, ROOT / "scripts"):
    if folder.is_dir() and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def load_env() -> None:
    path = ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _need(folder: Path, label: str) -> None:
    if not folder.is_dir():
        raise RuntimeError(f"Could not find {label} at {folder}. Keep this project beside it.")


def run_captions(payload: dict) -> dict:
    _need(NEWS_SCRIPTS, "qlu-newsletter-tools")
    from download_youtube_captions import (
        captions_as_text,
        download_playlist,
        fetch_captions_yt_dlp,
        fetch_video_title,
        fetch_youtube_captions,
        parse_playlist_id,
        parse_youtube_id,
        safe_caption_filename,
    )

    lang = payload.get("lang") or "auto"
    if lang not in ("te", "en", "auto"):
        raise ValueError("Language must be auto, Telugu, or English.")
    engine = payload.get("engine") or "innertube"
    if engine not in ("innertube", "yt-dlp"):
        raise ValueError("Choose the standard download or the alternate method.")
    playlist = (payload.get("playlist") or "").strip()
    video = (payload.get("video") or "").strip()
    OUT.mkdir(parents=True, exist_ok=True)
    folder_tag = lang if lang != "auto" else "auto"
    try:
        if playlist:
            playlist_id = parse_playlist_id(playlist)
            if not playlist_id:
                raise ValueError("Enter a YouTube playlist ID or URL.")
            out_dir = OUT / f"{playlist_id}-{folder_tag}-captions"
            zip_path = download_playlist(playlist, lang, engine, out_dir, int(payload.get("maxVideos") or 80))
            zip_name = f"{playlist_id}-{folder_tag}-captions.zip"
            dest = OUT / zip_name
            src = Path(zip_path)
            if src.resolve() != dest.resolve():
                dest.write_bytes(src.read_bytes())
            return {
                "ok": True,
                "downloadUrl": f"/download/{urllib.parse.quote(dest.name)}",
                "filename": dest.name,
                "message": f"Playlist zip ready: {dest.name}",
            }
        if not video:
            raise ValueError("Enter a video or a playlist.")
        video_id = parse_youtube_id(video)
        if not video_id:
            raise ValueError("Enter a YouTube video ID or URL.")
        title = fetch_video_title(video_id)
        if engine == "yt-dlp":
            cues, used_lang = fetch_captions_yt_dlp(video_id, lang, ROOT / ".yt-dlp-cache" / video_id)
        else:
            cues, used_lang = fetch_youtube_captions(video_id, lang)
        text = captions_as_text(cues)
        if title and title != video_id:
            text = (
                f"# {title}\n"
                f"# https://www.youtube.com/watch?v={video_id}\n"
                f"# language={used_lang}\n\n"
                f"{text}"
            )
        filename = safe_caption_filename(None, video_id, title, used_lang)
        dest = OUT / filename
        dest.write_text(text, encoding="utf-8", newline="\n")
        return {
            "ok": True,
            "downloadUrl": f"/download/{urllib.parse.quote(filename)}",
            "filename": filename,
            "preview": "\n".join(text.splitlines()[:12]),
            "message": f"Downloaded {len(cues)} caption lines ({used_lang}).",
        }
    except SystemExit as exc:
        raise ValueError(str(exc) if exc.args else "Caption download failed.") from exc


def _clip_named(name: str, text: str, start: str, end: str) -> str:
    from clip_transcript import clip_transcript

    try:
        return clip_transcript(text, start, end)
    except ValueError as exc:
        raise ValueError(f"{name}: {exc}") from exc


def run_clip(name: str, text: str, start: str, end: str, ranges: list[dict] | None = None) -> dict:
    clipped = _clip_file(name, text, ranges, start, end)
    stem = Path(name).stem or "transcript"
    filename = f"{stem}-clip.txt"
    return {
        "ok": True,
        "message": "Clip ready.",
        "files": [{"filename": filename, "text": clipped}],
    }


def run_beautify(name: str, text: str, *, mode: str, lang: str, speaker: str, start: str, end: str) -> dict:
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError, beautify_downloads

    body = _clip_named(name, text, start, end)
    try:
        pages = beautify_downloads(
            body,
            name or "reading.txt",
            mode=mode or "beautify",
            speaker=speaker or None,
            langs=lang or "original",
        )
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    return {"ok": True, "message": "Download started.", "files": pages}


def _clip_file(name: str, text: str, windows: list[dict] | None, start: str, end: str) -> str:
    if windows is None:
        return _clip_named(name, text, start, end)
    filled = [window for window in windows if (window.get("start") or "").strip() or (window.get("end") or "").strip()]
    if not filled:
        return text
    parts = [
        _clip_named(name, text, (window.get("start") or "").strip(), (window.get("end") or "").strip())
        for window in filled
    ]
    return "\n\n".join(parts)


def run_series(
    files: list[tuple[str, str]],
    *,
    title: str,
    lang: str,
    kind: str,
    start: str,
    end: str,
    ranges: list[list[dict]] | None = None,
) -> dict:
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError

    clipped = [
        (name, _clip_file(name, text, None if ranges is None else ranges[index], start, end))
        for index, (name, text) in enumerate(files)
    ]
    try:
        if kind == "qlu":
            from qlu_summary import summarize_transcripts
        else:
            from series_summary import summarize_transcripts
        result = summarize_transcripts(clipped, title=title, lang=lang or "original")
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    warning = str(result.get("warning") or "")
    return {
        "ok": True,
        "message": warning or "Download started.",
        "files": [
            {"filename": result["filename"], "html": result["html"]},
            {"filename": result["markdown_filename"], "text": result["markdown"]},
        ],
    }


def _caption_text(video_id: str, title: str) -> str:
    from download_youtube_captions import (
        captions_as_text,
        fetch_captions_yt_dlp,
        fetch_youtube_captions,
    )

    try:
        cues, used_lang = fetch_youtube_captions(video_id, "te")
    except Exception:
        cues, used_lang = fetch_captions_yt_dlp(video_id, "te", ROOT / ".yt-dlp-cache" / video_id)
    text = captions_as_text(cues)
    if not text.strip():
        raise ValueError(f"No captions for {title}.")
    return f"# {title}\n# https://www.youtube.com/watch?v={video_id}\n# language={used_lang}\n\n{text}"


def _store_reading(bundle: zipfile.ZipFile, folder: str, index: int, result: dict) -> None:
    bundle.writestr(f"{folder}/{index:02d}-{result['filename']}", str(result["html"]))
    bundle.writestr(f"{folder}/{index:02d}-{result['markdown_filename']}", str(result["markdown"]))


def run_qlu_month(since_raw: str) -> dict:
    """Scan Telugu live streams, then write a coverage reading and a 1200–1500 reading."""
    _need(NEWS_SCRIPTS, "qlu-newsletter-tools")
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError
    from qlu_month import group_streams, list_streams, parse_since
    from qlu_summary import summarize_transcripts as summarize_band
    from series_summary import summarize_transcripts as summarize_coverage

    since = parse_since(since_raw)
    videos = list_streams(since)
    if not videos:
        raise ValueError("No live streams were found from that date.")
    groups = group_streams(videos)
    archive = BytesIO()
    written: list[str] = []
    problems: list[str] = []
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for index, group in enumerate(groups, start=1):
            label = group["title"]
            print(f"QLU {index} of {len(groups)}: {label}", file=sys.stderr, flush=True)
            files: list[tuple[str, str]] = []
            try:
                for video in group["videos"]:
                    files.append((f"{video['video_id']}.txt", _caption_text(video["video_id"], video["title"])))
            except (BeautifyError, ValueError, OSError, RuntimeError) as exc:
                problems.append(f"{label}: {exc}")
                continue
            place = "series" if group["kind"] == "series" else "classes"
            saved = 0
            for tag, summarize in (("coverage", summarize_coverage), ("band-1200", summarize_band)):
                try:
                    result = summarize(files, title=label, lang="original")
                except (BeautifyError, ValueError, OSError, RuntimeError) as exc:
                    problems.append(f"{label} ({tag}): {exc}")
                    continue
                _store_reading(bundle, f"{tag}/{place}", index, result)
                saved += 1
            if saved:
                written.append(label)
    if not written:
        raise ValueError(problems[0] if problems else "The readings could not be written.")
    OUT.mkdir(parents=True, exist_ok=True)
    filename = f"qlu-{since.isoformat()}.zip"
    (OUT / filename).write_bytes(archive.getvalue())
    names = ", ".join(written)
    message = f"Wrote {len(written)} classes, each as a coverage reading and a 1200–1500 reading: {names}."
    if problems:
        message += " Could not finish " + "; ".join(problems) + "."
    return {
        "ok": True,
        "downloadUrl": f"/download/{urllib.parse.quote(filename)}",
        "filename": filename,
        "message": message,
        "groups": [
            {"kind": group["kind"], "title": group["title"], "count": len(group["videos"])}
            for group in groups
        ],
    }


def run_kindle(name: str, text: str, *, title: str, lang: str, start: str, end: str) -> dict:
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError
    from kindle_html import kindle_reading

    body = _clip_named(name, text, start, end)
    try:
        result = kindle_reading(body, source_name=name or "reading.html", title=title or None, lang=lang or "original")
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    return {
        "ok": True,
        "message": "Download started.",
        "files": [{"filename": result["filename"], "html": result["html"]}],
    }


def run_kindle_from_transcript(
    name: str,
    text: str,
    *,
    title: str,
    lang: str,
    mode: str,
    speaker: str,
    start: str,
    end: str,
    ranges: list[dict] | None = None,
) -> dict:
    """Clip the transcript, beautify it, then shape that reading for Kindle."""
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError, beautify_downloads
    from kindle_html import kindle_reading

    body = _clip_file(name, text, ranges, start, end)
    try:
        pages = beautify_downloads(
            body,
            name or "reading.txt",
            mode=mode or "beautify",
            speaker=speaker or None,
            langs=lang or "original",
        )
        shaped = kindle_reading(
            pages[0]["html"],
            source_name=pages[0]["filename"],
            title=title or None,
            lang="original",
        )
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    return {
        "ok": True,
        "message": "Download started.",
        "files": [{"filename": shaped["filename"], "html": shaped["html"]}],
    }


def _book_file(title: str, chapters: list[dict], lang: str) -> dict:
    from beautify_reading import BeautifyError
    from book_docx import book_filename, build_book, introduction_for

    try:
        introduction = introduction_for(title, chapters, lang)
        data = build_book(title, chapters, introduction, lang)
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    return {
        "ok": True,
        "message": "Download started.",
        "files": [{
            "filename": book_filename(title),
            "docx": base64.b64encode(data).decode("ascii"),
        }],
    }


def _as_chapter(fragment: str, source_name: str, book_title: str) -> dict:
    from book_docx import chapter_heading

    heading, skip = chapter_heading(fragment, source_name, book_title)
    return {"title": heading, "html": fragment, "source": source_name, "skip": skip}


def run_kindle_book(name: str, text: str, *, title: str, lang: str, start: str, end: str) -> dict:
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError
    from kindle_html import kindle_reading

    body = _clip_named(name, text, start, end)
    try:
        shaped = kindle_reading(body, source_name=name or "reading.html", title=title or None, lang=lang or "original")
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    book_title = (title or "").strip() or shaped["title"]
    return _book_file(book_title, [_as_chapter(shaped["fragment"], name or "reading.html", book_title)], shaped["lang"])


def run_kindle_book_from_transcripts(
    files: list[tuple[str, str]],
    *,
    title: str,
    lang: str,
    mode: str,
    speaker: str,
    start: str,
    end: str,
    ranges: list[list[dict]] | None = None,
) -> dict:
    """Clip each transcript, beautify it, shape a chapter, then write one Word book."""
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError, beautify_downloads
    from kindle_html import kindle_reading

    chapters = []
    book_title = (title or "").strip()
    try:
        for index, (name, text) in enumerate(files):
            windows = None if ranges is None else ranges[index]
            body = _clip_file(name, text, windows, start, end)
            pages = beautify_downloads(
                body,
                name or "reading.txt",
                mode=mode or "beautify",
                speaker=speaker or None,
                langs=lang or "original",
            )
            shaped = kindle_reading(
                pages[0]["html"],
                source_name=pages[0]["filename"],
                title=None,
                lang="original",
            )
            if not book_title:
                book_title = shaped["title"]
            chapters.append(_as_chapter(shaped["fragment"], name, book_title))
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    if not book_title:
        book_title = "Reading"
    return _book_file(book_title, chapters, lang or "original")


def run_translate(name: str, text: str, *, title: str, lang: str, start: str, end: str) -> dict:
    _need(SELF_SCRIPTS, "pssm-self-knowledge")
    from beautify_reading import BeautifyError
    from translate_html import translate_reading

    body = _clip_named(name, text, start, end)
    try:
        result = translate_reading(body, source_name=name or "reading.html", title=title or None, lang=lang or "en")
    except BeautifyError as exc:
        raise ValueError(str(exc)) from exc
    return {
        "ok": True,
        "message": "Download started.",
        "files": [{"filename": result["filename"], "html": result["html"]}],
    }
