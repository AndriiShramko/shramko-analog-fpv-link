# Credits

This program stands on other people's work. Thank you to all of them.

A file taken from another project keeps its licence header and gets a line here: project, author, licence, commit, what was taken.
"Fits" means: may be used together with our licence, AGPL-3.0-or-later. That is our own reading of the licences, not a lawyer's.
"Not found" means that we looked and found no licence, so nothing is copied from there. The notices that go with every copy are in `NOTICE`.

## In this repository

| Project | Author | Licence | Fits | What is here |
|---|---|---|---|---|
| [ghostline](https://github.com/Saqoosha/ghostline), commit c682597 | Saqoosha | MIT, `tracker/ghostline/LICENSE`; our changes AGPL-3.0-or-later | yes | `tracker/ghostline/`: the program that finds the camera's place in live video (`rt_track.py`), its map maker (`rt_map.py`) and renderer (`rt_render.py`), changed, our changes marked `AR:`; `rt_trt.py`, `rt_signal.py`, `frustum.py` unchanged but for the header |
| [WhoopGates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates) v0.2.4, commit d9fd41c | Quintin-Online | AGPL-3.0-or-later, with the term about toolya (below) | yes | `goggles/layer/tube.c` is made from its `src/draw/neon.c`, `goggles/layer/plane.c` from its `src/fly/display/pane.c`; what was changed is said in both. `gates.c` follows its `tubes.c`, `guard.c` its `ar.c`, `show_goggles.c` its `wg_panel_place`, `main.c` its `first.c`, `draw_gate` in `goggles/bench/arbench.c` its `tubes.c`. `goggles/layer/screen.c` reads the picture that the goggles show through its `panel.c`, `half.c`, `torn.c` and `pace.c`; the made-up driver texts of `goggles/layer/test/screen_test.c` follow its tests, and the numbers of `scan/lens-dji-o4-guess.json` are those of its `test/support/flight.ts` |
| [OverLap](https://github.com/juliensnz/tinkerglass-mod-overlap) | juliensnz | AGPL-3.0-or-later (as WhoopGates' notices say) | yes | through WhoopGates: its `pane.c`, and so our `plane.c`, comes after OverLap's `src/pane.c` |
| [fpvOS for tinkerglass](https://github.com/bkleiner/tinkerglass-mod-fpvos), commit 3b70b1e | Benedikt Kleiner | AGPL-3.0-or-later | yes | the calls of the goggles' 2D engine in `goggles/c2d/engine.c` follow its `service/fpvos_enlarge.c` and `service/video_out.c` |

**The term about toolya.** WhoopGates and OverLap are mods of tinkerglass, and tinkerglass is based on [toolya](https://toolya.dev) and natartos by grom-labs. toolya's notice asks, under
section 7(b) of the licence, that "toolya — https://toolya.dev" and the NOTICE stay in every copy and every changed version, and in what the program says about itself.
They are in `NOTICE` and in what the layer says of itself (`ABOUT` in `goggles/layer/main.c`), and `goggles/layer/build.sh` lays our `NOTICE`, which holds WhoopGates' word for word, and `LICENSE` beside what it builds for the goggles.

## Tracks

| Who | What |
|---|---|
| [RaceGOW](https://racegow.com/), the whoop race flown at home | the ten tracks in `gates/racegow/`, from RaceGOW5 Track 6 to RaceGOW6 Track 7: how the gates stand and in which order they are flown is RaceGOW's design. The numbers were worked out here from its public pages and videos, each named in the file under `[source]`. No drawing, text or file of theirs is here. Its site states no licence (read on 30.12.2026); should RaceGOW want a track out, an issue is enough |

## People who sent changes

| Who | What |
|---|---|
| [dominikbundz-ui](https://github.com/dominikbundz-ui) | the course file: its page `docs/course-file.md`, the example `courses/example.toml`, the checker `tools/course_check.py` and its test (commit 552fc38) |
| [Canaill51](https://github.com/Canaill51), in git as CedRic | `chain/signal.c` puts the picture where the receiver takes it from, and `chain/judge.py` measures it there (eab4a8d); the times of an RTX 4070, and what the set-up page `docs/environment.md` had left out (6ed9fa5) |

## Built in from their own checkout, not copied here

| Project | Licence | Fits | What for |
|---|---|---|---|
| WhoopGates v0.2.4, d9fd41c | AGPL-3.0-or-later | yes | its `lens.c`, `hal.c`, `panel.c`, `half.c`, `torn.c` and `pace.c` in the layer, `neon.c` in the benches and tests, `lines.h` in `goggles/c2d/`. Its tag finder (NAPA, GPL-3.0-only; tag codes from AprilTag, BSD-2-Clause) is **not** used |
| [Shramko Analog Link](https://github.com/AndriiShramko/shramko-analog-fpv-link), 8a6a9b5 | AGPL-3.0-or-later | yes | the analog receiver, for the tests of the whole chain and later on the goggles. Its own list of authors goes with it |
| [tinkerglass](https://github.com/tinkerglass-org/tinkerglass), f5042f0 (Zuim; the analog mod by MacieGx) | AGPL-3.0-or-later, same term about toolya | yes | the receiver runs on it. From its `mods/analog/view/picture.c` we learned where the two halves of a frame lie and how its text blocks are told; no file is taken |
| `gatereplay`, [pull request 14](https://github.com/dominikbundz-ui/shramko-analog-fpv-link/pull/14) of a fork of Analog Link | AGPL-3.0 | yes | `goggles/offline/gatereplay_offline.sh` is written to run it |

## Used while it runs, installed by whoever uses the tracker, not in this repository

| Project | Licence | Fits | What for |
|---|---|---|---|
| [XFeat and LighterGlue](https://github.com/verlab/accelerated_features), code and models ([paper](https://arxiv.org/abs/2404.19174)) | Apache-2.0 | yes | points in a picture, and which of them are the same |
| [DINOv2](https://github.com/facebookresearch/dinov2), code and the model ViT-S/14 | Apache-2.0. **Its folder also holds other models (Cell-DINO, XRay-DINO) that are not for commercial use: not used** | yes | the first guess in which part of the room the camera is |
| [PoseLib](https://github.com/PoseLib/PoseLib) 2.0.5 | BSD-3-Clause | yes | the place of the camera from pairs of points |
| [gsplat](https://github.com/nerfstudio-project/gsplat) 1.5.3 | Apache-2.0 | yes | draws the scan of the room from any place |
| [kornia](https://github.com/kornia/kornia) 0.8.3 | Apache-2.0 | yes | LighterGlue's network |
| PyTorch 2.11, torchvision 0.26 | BSD-3-Clause | yes, but its CUDA package brings NVIDIA's libraries: next lines | everything on the graphics card |
| **NVIDIA CUDA, cuDNN and the other libraries of the CUDA package** | **NVIDIA's own, closed** | **no** | see "What does not fit" |
| **NVIDIA TensorRT 11.3** | **NVIDIA's own, closed** ("Proprietary") | **no** | makes XFeat and LighterGlue faster. By its code the tracker also runs without it; how fast was not measured |
| [plyfile](https://github.com/dranjan/python-plyfile) 1.1.5 | GPL-3.0-or-later | yes | reads the scan |
| OpenCV 5 | Apache-2.0 | yes | pictures, the lens |
| [stella_vslam](https://github.com/stella-cv/stella_vslam), commit c85cbec, with FBoW and tinycolormap in it | BSD-2-Clause, MIT, MIT | yes | the map out of the drone's own video, before a flight or during it. Fetched and built for Windows by `slam/build_win.py`, for WSL by `slam/setup_wsl.sh`; one small change lies here as `slam/small_picture.patch` |
| [g2o](https://github.com/RainerKuemmerle/g2o) 20230223_git, with Eigen and, in WSL, SuiteSparse of Ubuntu | BSD-2-Clause, some of its libraries LGPL-3.0-or-later; MPL-2.0; LGPL and GPL-2.0-or-later parts | yes | the sums of stella_vslam |
| OpenCV 4.10.0 | Apache-2.0 | yes | pictures for stella_vslam, built by the same two |
| CXSparse out of [SuiteSparse](https://github.com/DrTimothyAldenDavis/SuiteSparse) 7.6.1 | LGPL-2.1-or-later | yes | the sums of g2o in `live_stella.exe`; its source lies beside the program in the package |
| [yaml-cpp](https://github.com/jbeder/yaml-cpp) 0.8.0, [SQLite](https://sqlite.org) 3.45.1 | MIT, public domain | yes | settings and storage of stella_vslam in `live_stella.exe` |
| [FBoW_orb_vocab](https://github.com/stella-cv/FBoW_orb_vocab), commit 708407a | MIT | yes | the words of stella_vslam, 45 MB, fetched by its SHA-256 |
| **[LingBot-Map 2.0](https://github.com/Robbyant/lingbot-map-v2) by Robbyant**, code at commit 27cf2bde, weights [lingbot-map-v2-base-streaming](https://huggingface.co/robbyant/lingbot-map-v2-base-streaming) at b089a8a9; [paper](https://arxiv.org/abs/2611.36099) | **CC BY-NC 4.0; its encoder, by Meta, under the DINOv3 License and the FAIR Noncommercial Research License v1** | **not in this repository and in no package of ours** | the room that grows on the screen while it is scanned (`grow/`). A program of its own: whoever wants it fetches it from its authors with `ar.py setup --grow`, by commit and SHA-256, and accepts its terms himself. **Not for commercial use.** Our part of `grow/` is under the AGPL |
| NumPy, SciPy | BSD-3-Clause (NumPy: also 0BSD, MIT, Zlib, CC0) | yes | sums |
| ONNX, onnxscript | Apache-2.0, MIT | yes | on the way to TensorRT |
| Pillow, psutil, websockets | MIT-CMU, BSD-3-Clause, BSD-3-Clause | yes | captions, load of the PC, tests of pages |
| cyndilib with NDI | **not found:** never installed, never looked at. ghostline's code can take video from NDI with it, we do not use that | not judged | nothing |

DJI's display library (`libduml_hal.so`) is a part of the goggles. The layer finds it there when it starts. No file of DJI's is in this repository or in its history.

## Programs called from outside, each on its own

Spirula Studio (GPL-3.0; trains the scan), FFmpeg (films), Android NDK r27d and adb, QEMU (tests of the goggles' program on a PC), Google Chrome (tests of pages),
Ubuntu 24.04 in WSL2. None of them is in this repository. Only Spirula's licence was looked at.

## Scenes, sound and letters

| What | Licence | Where it goes |
|---|---|---|
| Test flat from the photo set of [Zip-NeRF](https://jonbarron.info/zipnerf/) (Barron and others): `berlin.zip`, and the flat we call NYC | **not found** in our copy | on our PC only. No picture, film or file from it may be published. Numbers measured in it may |
| Scans of furnished rooms | Andrii Shramko's own; he may use and show them | not in this repository |
| Noise of an analog picture | Andrii Shramko's own recording | not in this repository |
| DejaVu Sans, for captions in films | not looked at here | on the PC that makes the film. Not in this repository |
| Bahnschrift, for captions of `rich/` | Microsoft's, comes with Windows | the font file must not be passed on. Not in this repository |

## Read, and learned from; nothing is taken

| Project or paper | Licence | What we learned |
|---|---|---|
| [G3AR](https://github.com/hambats/g3ar), and its fork [GhostGates Core](https://github.com/Xalies/GhostGates-Core) | MIT; the fork: not looked at | gates in Goggles 3 by GPS, how a race is run in them |
| [kestrel-gnd, pull request 38](https://github.com/gehee/kestrel-gnd/pull/38) | GPL-3.0 | gates by gyroscope and GPS, how far off they are |
| [Bangguseok Drone AR](https://github.com/devilcg/bangguseok-drone-ar) | MIT | gates by printed marks, a format for courses |
| [Track Overlay](https://github.com/drone-racing-projections/track-overlay) | GPL-3.0 | gates by a drone's telemetry |
| [MonoRaceGate](https://github.com/tudelft/MonoRaceGate) and [MonoRace](https://arxiv.org/abs/2601.15222) | MIT; a paper | racing with one camera |
| [Geles and others, 2024](https://arxiv.org/abs/2406.12505); [arXiv 2512.20475](https://arxiv.org/abs/2512.20475) | papers | flying from video alone on a computer outside of the drone; known places take the drift away |
| [AnalogDepth](https://arxiv.org/abs/2609.24312) | a paper | noise has to come from a real analog picture |
| [Splat-Nav](https://arxiv.org/abs/2403.02751) | a paper | a place in a scan of this kind from plain video |
| [arXiv 2607.06023](https://arxiv.org/abs/2607.06023), [DPVO](https://github.com/princeton-vl/DPVO) (MIT), [DROID-SLAM](https://github.com/princeton-vl/DROID-SLAM) (BSD-3-Clause), [ORB-SLAM3](https://github.com/UZ-SLAMLab/ORB_SLAM3) (GPL-3.0) | as named | how good other ways are |
| [LightGlue](https://github.com/cvg/LightGlue), [ALIKED](https://github.com/Shiaoming/ALIKED), [pycolmap](https://colmap.github.io/) | Apache-2.0, BSD-3-Clause, BSD-3-Clause | kept in mind, should XFeat not do |
| [FlightAR](https://arxiv.org/abs/2410.16943) | a paper | video windows in a headset |
| [autonomous-whoop-drone](https://github.com/bryanlear/autonomous-whoop-drone), [DroneAR_Game](https://github.com/alikomuska/DroneAR_Game) | **not found** | only read about |

**Never to be used here,** they are not for commercial use or forbid it: MASt3R and MASt3R-SLAM, SuperPoint, ACE and ACE0, the first 3D Gaussian Splatting code of Inria.
GPL-2.0 programs (fpvDROID, kepyur) may only run beside ours: their code cannot be put into it.

## What does not fit

**NVIDIA's closed libraries.** `tracker/` is under the AGPL and runs with CUDA and TensorRT. Decided on 29 December 2026: **no package of ours holds them.** `tracker/fetch_offline.sh` takes them
from NVIDIA's own servers and from the indexes of PyTorch and Python, on the PC of whoever uses the tracker, each by its version and SHA-256. Whoever installs them there does nothing wrong,
and accepts NVIDIA's terms himself. So neither a permission of ours nor another reader in place of plyfile (GPL) is needed. A package that holds them would need both.

**Our changes to ghostline are not free for closed programs.** `rt_track.py`, `rt_map.py` and `rt_render.py` say `MIT AND AGPL-3.0-or-later`: Saqoosha's part stays MIT, with his line and his
`LICENSE`; ours, marked `AR:`, is under the AGPL. `rt_trt.py`, `rt_signal.py` and `frustum.py` are unchanged and stay MIT. Who wants the MIT version alone takes it from
[ghostline](https://github.com/Saqoosha/ghostline).
