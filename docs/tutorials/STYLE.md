# Video tutorials: one style for everyone

Short videos, one per menu item, that show how a part of the program works. They will open from the **?** icons
next to each menu item, in Shramko Goggles Link and in its Analog FPV panel. Anyone can make one with their own
screen recorder and editor; this page keeps the look the same for all of them.

This file is the same in both repositories:
[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/tutorials/STYLE.md) and
[Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/tutorials/STYLE.md).
The list of lessons is the issue labelled `tutorial` called "Video tutorials for every menu item" in each repository;
the lessons themselves are in [`tutorials.json`](tutorials.json) (`topics`). Prompts for your AI chat or editing
assistant: [PROMPT.md](PROMPT.md).

## At a glance

| | |
|---|---|
| Length | 30 to 90 seconds; the overview video 2 to 4 minutes |
| One lesson | one menu item, from where you find it to the result on screen; no detours |
| Picture | 1920×1080, 30 fps (60 fps is fine for footage from the goggles or a flight), MP4, H.264, AAC 48 kHz |
| Voice | English, calm, short sentences; at most about 200 words in 90 seconds |
| Captions | English action captions burnt into the picture; RU and PL subtitles as caption tracks are welcome |
| Music | none, or CC0 / CC BY 4.0 with its source credited |
| Licence | CC BY 4.0 |
| Templates | [`templates/`](templates/): title card, menu plate, end card (SVG, change the text only) |

## Timeline of a lesson

| Time | What is on screen |
|---|---|
| 0:00–0:02 | **Title card**: project name, lesson title, program version and goggles (`Shramko Goggles Link 1.8.0 · DJI Goggles 3`) |
| 0:02–0:05 | One sentence: what you will be able to do after this video |
| steps | Each step: the **menu plate** says where you are, an **action caption** says what you press, then the result |
| last 3 s | **End card**: project name, repository link, "Tutorial by <your name or GitHub login>", "CC BY 4.0", music credit if any |

Nothing before the title card, nothing after the end card. One line about your own channel on the end card is fine.

## Look

**Font:** [Inter](https://rsms.me/inter/) (SIL Open Font License 1.1) for every text: Bold for titles, SemiBold for
the menu plate, Medium for captions. [JetBrains Mono](https://www.jetbrains.com/lp/mono/) (OFL) only for commands
typed in a terminal.

**Colours** (the program's own dark theme):

| Name | Hex | Used for |
|---|---|---|
| Background | `#0e1116` | title and end card, caption boxes (80 % opacity) |
| Panel | `#171b22` | menu plate |
| Text | `#e6eaf0` | all text |
| Muted | `#9aa4b2` | second lines: version, licence |
| Accent | `#4f9cff` | project name, menu plate bar, click ring |
| Good | `#43c590` | "it works" moment, a short tick |
| Warning | `#f2c14e` | plates "Experimental", "Test version" |
| Problem | `#ff6b6b` | only for a real error on screen |

**Title card:** background colour, project name small in accent at the top left, lesson title large and white,
the version line muted under it. 2 seconds, cut in, no animation longer than 0.3 s.

**Menu plate:** lower left, panel colour, 6 px accent bar on its left edge, Inter SemiBold 40 px. It says where you
are with the exact words on the screen, joined by `→`: `Home → Start`, `More → Quality → Manual settings`,
`Status → Switch → ANALOG`. It stays on screen for the whole step and changes when the place changes.

**Action caption:** top centre (or next to the control when it is far from the top), at most 6 words, a verb first:
`Press Start`, `Pick ANALOG`, `Wait for the search`. Inter Medium 44 px on a background box at 80 %.

**Click and zoom:** a 4 px accent ring of about 48 px around the cursor or the pressed control, 0.4 s. Zoom in 1.5–2×
on small controls with a 0.4 s ease; no fast zooms, no shaking, no transitions other than a cut or a 0.2 s cross-fade.

**Plates for the state of a feature:** a warning-colour plate top right, the whole time it is on screen:
`Experimental`, `Test version`, `Needs DJI Goggles 3`, `Through the eyepiece` (a phone filming the goggles).

**End card:** background colour; project name in accent; repository link; `Tutorial by <name>`; `CC BY 4.0`;
the music line (`Music: <title> by <artist>, <licence>`) if there is music. 3 seconds.

## Sound

- **Voice:** English. Your own voice, or a synthetic voice from a service whose terms let you publish and share the
  result; say "synthetic voice" in the description if so. Say what the viewer sees, in the words on the screen.
- **Loudness:** about −14 LUFS integrated, true peak below −1 dBTP. Music at least 18 dB under the voice, or none.
- **Music:** only CC0 or CC BY 4.0 (not NC, ND or SA, and not libraries that are "free for YouTube only"), because we
  may show and re-cut the video elsewhere. Credit it on the end card, in the description and in the `music` field of
  your entry. Places to look: [Free Music Archive](https://freemusicarchive.org/) (filter by licence),
  [ccMixter](https://ccmixter.org/), [Openverse audio](https://openverse.org/); check the licence of each track, many
  are NC. Your own music is welcome.

## Captions and subtitles

- Action captions and plates are part of the look: English, burnt in.
- The spoken words: an English caption track (`.srt`) on the platform. Russian and Polish tracks are welcome; any
  other language too.

## How to record

| What you show | How to record it |
|---|---|
| The program's window on the PC | Record the window only, at 100 % Windows scaling: [OBS Studio](https://obsproject.com/) (free, "Window Capture") or the Windows Game Bar (Win+Alt+R) |
| What DJI Goggles 3 or Integra shows while Goggles Link streams your PC | The goggles show your PC screen, so the screen recording is that picture. A 1–2 s phone shot through the eyepiece as proof is welcome, with the `Through the eyepiece` plate |
| The goggles' own menus (ANALOG, tinkerglass, DJI's menu) | **Through the eyepiece** with a phone: steady, close, with the `Through the eyepiece` plate. Analog FPV Link's Screen Cast will send the goggles' screen to a PC, but its version (v0.6.1-alpha) is held back for a check: wait until the panel in Goggles Link offers it as the recommended version |
| A flight | Only where flying is allowed and not over people; the goggles' own DVR or a phone through the eyepiece |

Use the released program from the [official download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/)
or your own build from this repository's sources, never a build from anywhere else.

## What must not be in the frame

Check every frame for these before you publish, and blur or crop:

- **Serial numbers**: of the goggles, the drone, the PC; the adb device ID; lines in Diagnostics or logs that show them.
- **E-mail addresses**: in *Report a problem* and on the download page type `name@example.com`, or blur.
- **Wi-Fi names and passwords**: in the goggles' *Network* settings (network name, network password, hotspot name,
  hotspot password) and in Windows. Use a throwaway hotspot name and password for the video, or blur.
- **Your user name and PC name**: in paths (`C:\Users\<name>\...`), the title bar, the taskbar, a terminal prompt.
- Notifications, other windows, browser tabs and bookmarks, chat apps, payment details.
- Your location (maps, GPS in the OSD) unless you want it public; faces of people who did not agree.

## What to say, and what not to

- Show exactly what the lesson's issue asks, with the real result on screen. If your version shows something else,
  show what you see and put your version on the title card.
- Mark experimental and test features with their plate. Shramko Goggles Link works with DJI Goggles 3 and DJI Goggles
  Integra (Integra without head tracking); DJI Goggles 2 is experimental. DJI Goggles N3 is not supported by Goggles
  Link: leave it out of tutorials. Film Analog FPV Link lessons on DJI Goggles 3 with the version its panel
  recommends; its N3 and Goggles 2 support is a test version, so leave it out too.
- Screen Cast and the goggles' Network settings wait for a recommended version. When their lessons open, they say it
  on screen: the network stream has no password or encryption (your own network only); with Screen Cast on, the
  goggles start in tinkerglass' USB mode, where any program on the PC can write or delete files on the goggles without
  pairing (your own PC only) and Shramko Goggles Link does not run until that mode is off again.
- No latency numbers as promises, no "zero latency", no "fully reversible", no comparisons with other programs by name.
- Show the program's buttons and menus only. The only commands in these tutorials are `--uninstall` and
  `--restore-usb` in the removal lesson, exactly as [docs/warnings.md](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/warnings.md)
  gives them. No experimental flags, no developer tools, no edits of the goggles' files, no way around a check or a
  refusal of the program.
- In the description: one line "Independent, open-source and unofficial; not made or endorsed by DJI", and the
  repository link.

## Licence and credit

- **Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).** You keep the copyright; anyone, including
  us, may show, link, embed and re-cut the video (for the overview video, for example) as long as you are credited.
  Write `License: CC BY 4.0` in the description. YouTube's own "Creative Commons" option is CC BY 3.0, so leave
  YouTube's licence setting as it is and let the description line say it.
- **Your channel first.** Publish it where you like: YouTube, TikTok, Instagram, Facebook, anywhere. We encourage
  it. For the program we need one link on YouTube or Vimeo (`url`); list the others in `also`.
- **Credit:** a merged tutorial is a merged pull request. Your name goes into the contributors' list of the
  repository (Goggles Link: `CONTRIBUTORS.md`; Analog FPV Link: `CREDITS.md`), it shows on the Community screen of
  the program, and the entry keeps your name next to the video.

## How to hand it in

1. Open the issue of your lesson (label `tutorial`) and write "I'll take this" there, so two people do not film the
   same lesson in the same language. A lesson in another language is welcome even when one exists.
2. Record, edit and publish the video (public or unlisted).
3. Open a pull request that adds **one entry** to [`tutorials.json`](tutorials.json) (`videos`). No video files in the
   repository. Title: `Tutorial: <topic id>`; body: `Closes #<number of your lesson's issue>` (not the list issue).
4. Sign the commit: `git commit -s`. Editing on the GitHub website (pencil icon on `tutorials.json`, then *Propose
   changes*): add the line `Signed-off-by: Your Name <your e-mail>` to the commit description; GitHub's
   `...@users.noreply.github.com` address is fine there.
5. We watch the video, check the licence and the frames, and merge. Your next lesson is welcome.

An entry:

```json
{
  "topic": "home.start",
  "url": "https://www.youtube.com/watch?v=XXXXXXXXXXX",
  "title": "Show your PC screen in DJI Goggles 3",
  "language": "en",
  "subtitles": ["ru", "pl"],
  "author": "your-github-login",
  "author_name": "The name to show",
  "license": "CC-BY-4.0",
  "music": "none",
  "program_version": "1.8.0",
  "duration_s": 58,
  "published": "2026-12-21",
  "also": ["https://www.instagram.com/reel/..."]
}
```

Rules for an entry: `topic` is one of the ids in `topics`; `url` has exactly one of these forms (the patterns are in
`url_patterns`): `https://www.youtube.com/watch?v=<11-character id>`, `https://youtu.be/<11-character id>` or
`https://vimeo.com/<number>`, with nothing after the id; `license` is `CC-BY-4.0`; `music` is `none` or
`<title> by <artist>, CC0` / `<title> by <artist>, CC BY 4.0, <link>`. The program opens only `url`, in your browser,
and shows `title` and `author_name` as plain text; `also` is listed in the docs only.
