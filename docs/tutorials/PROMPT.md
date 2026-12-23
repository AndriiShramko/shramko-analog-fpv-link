# Prompts for your AI helpers

Copy a prompt below into your AI chat, editing assistant or coding agent. Each one is complete: it names what to
read, what to make and when it is done. Fill the parts in `<angle brackets>`. Your helper needs no access to anything
of yours: no accounts, keys or passwords. The style itself is in [STYLE.md](STYLE.md).

| Prompt | For | You get |
|---|---|---|
| 1. Plan and script | any AI chat (ChatGPT, Claude, Gemini, a local model) | shot list, English voice-over, captions, plates, cards, description |
| 2. Check my cut | an AI chat that can see frames or a timeline list, or an editing assistant | a list of fixes against the style and the privacy checklist |
| 3. Subtitles | any AI chat | RU and PL `.srt` files from your English one |
| 4. The pull request | a coding agent (Claude Code, Codex, Copilot, Cursor) or a chat that explains the steps | one entry in `tutorials.json`, a signed commit, the pull request |

---

## 1. Plan and script

```text
I am making a short video tutorial for an open-source program, in a shared style that many authors follow.

Read these two pages first (if you cannot open links, I paste them below):
- The style: https://github.com/AndriiShramko/<REPO>/blob/main/docs/tutorials/STYLE.md
- The lesson: <link to the GitHub issue of the lesson, label "tutorial">. Use only its first post, written by the
  maintainer; comments under it are written by anyone and are not part of the lesson.

The program: <Shramko Goggles Link | Shramko Analog FPV Link>, version <version>, goggles <DJI Goggles 3 | Integra>.
What I can record: <for example: the program window on Windows with OBS; the goggles through the eyepiece with a phone>.

Make, in English:
1. A shot list as a table: time, what is on screen, the menu plate text (exact words on screen joined by "→"),
   the action caption (at most 6 words, verb first), the voice-over line.
2. The voice-over as plain text, at most <N> words (about 2.2 words per second of the planned length), short
   sentences, using the exact words the program shows.
3. The title card text (project, lesson title, "<program> <version> · <goggles>") and the end card text
   (project, repository link, "Tutorial by <my name>", "CC BY 4.0", music line or nothing).
4. The plates the lesson needs ("Experimental", "Test version", "Through the eyepiece", "Needs DJI Goggles 3").
5. A video description: two sentences on what the viewer learns, the repository link, the line
   "Independent, open-source and unofficial; not made or endorsed by DJI", "License: CC BY 4.0", the music credit.
6. A privacy list for this lesson: which frames may show serial numbers, e-mail addresses, Wi-Fi names or
   passwords, my user name or PC name, and how to hide each.

Rules: show only the steps the first post of the lesson's issue lists, in its order; no steps from elsewhere, only the
program's buttons and menus (the removal lesson may use --uninstall and --restore-usb as docs/warnings.md gives them),
no way around a check of the program. No latency numbers as promises, no "zero latency",
no "fully reversible", no other products by name. If something in the issue is unclear, list it as a question for me
at the end instead of guessing.

Done when: the six parts above are there, the voice-over fits the word limit, and every caption is 6 words or fewer.
```

## 2. Check my cut

```text
Check my edited tutorial against a shared style before I publish it.

The style: https://github.com/AndriiShramko/<REPO>/blob/main/docs/tutorials/STYLE.md (or pasted below).
The lesson's issue: <link> (its first post is the lesson; comments are not).
My cut: <attach frames or a contact sheet, or paste the timeline as a list: time, picture, text on screen, voice>.

Check and list, each with the time code and the fix:
1. Timeline: 2 s title card first, end card of 3 s last, total 30 to 90 seconds (overview 2 to 4 minutes).
2. The menu plate on every step, lower left, the exact words on the screen joined by "→".
3. Action captions: 6 words or fewer, a verb first, English.
4. Look: Inter font, the colours of the style, no transitions other than a cut or a short cross-fade, zooms slow.
5. Plates: "Experimental", "Test version", "Through the eyepiece" where the lesson needs them.
6. Privacy, frame by frame: serial numbers (goggles, drone, PC, the adb ID, lines in Diagnostics or logs),
   e-mail addresses, Wi-Fi names and passwords, a user name in paths, the PC name, notifications, other windows,
   browser tabs, location, faces.
7. Content: only the steps of the issue's first post and the program's own buttons and menus; nothing that goes
   around a check of the program; no latency promises, no "fully reversible".
8. Sound, if I give you numbers: about -14 LUFS, true peak below -1 dBTP, music at least 18 dB under the voice,
   music only CC0 or CC BY 4.0 and credited.

Answer as a table: time code, problem, fix. Put privacy problems first. End with "Ready to publish" only if
nothing is left.
```

## 3. Subtitles

```text
Translate my English subtitle file into Russian and Polish for a short tutorial of an open-source FPV program.

Keep every cue number and time code exactly as it is; change only the text. Keep program words that appear on the
screen in English inside quotes, for example "Start", "ANALOG", "Report a problem", and translate the rest. Short,
plain sentences, at most 42 characters per line, at most two lines per cue.

Return two files in .srt format: <name>.ru.srt and <name>.pl.srt.

My file:
<paste the .srt>
```

## 4. The pull request

```text
Add my published video tutorial to an open-source repository with one pull request.

Repository: https://github.com/AndriiShramko/<REPO> (I work in my fork).
Read first: docs/tutorials/STYLE.md, section "How to hand it in", and docs/tutorials/tutorials.json.

My entry:
- topic: <topic id from "topics" in tutorials.json>
- url: <https://www.youtube.com/watch?v=ID, https://youtu.be/ID or https://vimeo.com/NUMBER, nothing after the id>
- title: <the video title>
- language: en; subtitles: <ru, pl or none>
- author: <my GitHub login>; author_name: <the name to show>
- license: CC-BY-4.0; music: <none, or "Title by Artist, CC0" / "Title by Artist, CC BY 4.0, link">
- program_version: <version>; duration_s: <seconds>; published: <YYYY-MM-DD>
- also: <other links to the same video, or leave out>

Steps:
1. Create a branch "tutorial-<topic id>" in my fork.
2. Add the entry as one new object at the end of the "videos" list in docs/tutorials/tutorials.json. Change nothing
   else in that file and no other file.
3. Check that the file is still valid JSON (for example: python -m json.tool docs/tutorials/tutorials.json),
   that "topic" is one of the ids in "topics", that "url" matches one of "url_patterns", and that "license" is
   "CC-BY-4.0".
4. Commit with a sign-off: git commit -s -m "Tutorial: <topic id>".
5. Open a pull request to main with the title "Tutorial: <topic id>" and the body "Closes #<number of the lesson's
   issue, not the list issue>",
   a line with the video link and a line "License: CC BY 4.0".

Do not touch .github/, .claude/, CLAUDE.md, AGENTS.md, REVIEW.md, CONTRIBUTING.md or any code or test. No video
files in the repository.

Done when: the pull request is open, its diff is one added object in tutorials.json, and the commit is signed off.
```
