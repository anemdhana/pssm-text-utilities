# PSSM text utilities

A local page for preparing class text. The menu stays on the left so each form can use a two-column grid. On a narrow screen the menu becomes a row across the top.

```powershell
python serve.py
```

Open http://127.0.0.1:8767/

Put `GEMINI_API_KEY` in `.env` in this folder, or leave the key in `pssm-self-knowledge/.env`. Reading tools call Gemini flash lite through that project. Caption download uses `qlu-newsletter-tools`. Keep this folder beside both of those repositories.

| Tool | What it does |
| --- | --- |
| Captions | YouTube video or playlist, timed text, Telugu, English, or auto |
| Clip transcript | Keep lines from a start time up to an end time |
| Beautify | Format or beautify a transcript. Original, English, or Hindi |
| Series summary | Card and Read more. PSSM rephrases the session. QLU, in its own menu, writes the Quantum Life University card and Read more |
| Kindle reading | Rephrase HTML, or clip, beautify, and write the Kindle reading from a transcript |
| Kindle reading (Book) | The same reading as a Word book: title page, introduction, and contents. Several transcripts become chapters. Edit the file in Google Drive, then export a PDF |
| Precise translation | Close translation into English, Hindi, or Telugu |

Start and end times are optional on every tool that takes a file. Use `12:40` or `1:02:05`. The file needs times such as `[12:40]` or an SRT or VTT cue. A blank start keeps the beginning. A blank end keeps through the last line. Clip and Series summary can add more than one span. + adds a span, and − removes it. Series summary sets the spans on each transcript.
