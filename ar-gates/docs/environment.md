# The environment: the PC part, the program for the goggles, a room's map

State: 29 December 2026. This is how it is set up on the one PC where all of it has run: Windows 10, WSL2, an RTX 4090. Nothing here is needed for [the first steps without goggles](try-without-goggles.md).

## Folders

Copy `folders.example.env` to `folders.env` and name what is different on your PC; without that file everything goes to `data/` in the checkout. No spaces in the paths. `python -X utf8 tools/folders.py` says what is there and what is missing.

## The PC part in its own WSL distro

The place program runs in WSL2 in a distro of its own called `fpv-ar`. It is not your everyday Ubuntu on purpose: the set-up overwrites the list of places packages come from, and refuses to run anywhere else.

You need Windows 10 or 11 with WSL2, a current NVIDIA driver, Git Bash, Python and [uv](https://docs.astral.sh/uv/) on Windows, and about 15 GB inside the distro.

1. The root filesystem of Ubuntu 24.04 (`ubuntu-noble-wsl-amd64-wsl.rootfs.tar.gz`, from Ubuntu's own server). Ours had the SHA-256 that stands at the top of `tracker/setup_wsl.sh`; Ubuntu puts out newer ones under the same name.
2. `wsl --import fpv-ar D:\wsl\fpv-ar <that file> --version 2`
3. In Git Bash, from the folder `ar-gates/` of the checkout, in this order. `R` is that folder as WSL sees it, for instance `/mnt/c/dev/shramko-analog-fpv-link/ar-gates`:

```bash
bash tracker/fetch_offline.sh indexes
MSYS_NO_PATHCONV=1 wsl -d fpv-ar -u root -- bash $R/tracker/setup_wsl.sh list
bash tracker/fetch_offline.sh debs
bash tracker/fetch_offline.sh cuda       # NVIDIA's compiler, from NVIDIA
bash tracker/fetch_offline.sh python     # PyTorch, gsplat, TensorRT and the rest, each by version and SHA-256
bash tracker/fetch_offline.sh models     # XFeat, LighterGlue, DINOv2
MSYS_NO_PATHCONV=1 wsl -d fpv-ar -u root -- bash $R/tracker/setup_wsl.sh install
```

`MSYS_NO_PATHCONV=1` stands only before the two lines with `wsl`. Set for all of them, it stops the steps `python` and `models`: uv and Python, both Windows programs, then get paths that begin with `/c/` and do not find their files.

Why the downloads are made on the Windows side: on our PC the network of WSL damages data. On yours it may not, and the way is the same.

By fetching NVIDIA's libraries you accept NVIDIA's terms yourself; they are in no package of ours ([CREDITS.md](../CREDITS.md)). The engines for TensorRT are built once for each card: `bash tracker/run.sh engines`.

*Our distro was made with these steps on 28.12.2026. A second PC was set up with them on 30.12.2026: Windows 11, WSL 3.0.5, an RTX 4070.*

## What `chain/do.sh build` needs besides

The [whole chain on one PC](try-without-goggles.md) builds the receiver and the layer. For that two more things have to be there:

- **The receiver's cache.** On Windows, from the root of the repository: `python -X utf8 addon/port.py --check`. It goes to `.cache/shramko-addon` in your Windows user folder, and the build looks for it there. If it lies elsewhere, name the folder in `SHRAMKO_ADDON_CACHE`: for `port.py` as Windows sees it, for `chain/do.sh build` as WSL sees it (`/mnt/c/...`).
- **WhoopGates** at commit `d9fd41c`, in `<data>/upstream/tinkerglass-mod-whoopgates` or where `FPVAR_WHOOPGATES` in `folders.env` says.

## The layer, to the same SHA-256

On Windows, in Git Bash. It needs the Android NDK r27d (`FPVAR_NDK`) and WhoopGates at commit `d9fd41c` (`FPVAR_WHOOPGATES`; `goggles/whoopgates.sh` looks whether it is that one).

```bash
N=21 bash goggles/layer/build.sh goggles
```

`<data>/build/far-layer-21/far-layer`, 273 304 bytes, SHA-256 `dd0688b9916f7819b24db7999351e62226e2a07f2599cd5d7d41398c868503cc`: on 1 January 2027 two builds in different folders gave these bytes, one of them out of this folder. It is the one that stands in `ar.json` under `cleared`. `ar.py setup` says whether yours is the same; `ar.py` sends no other to goggles. After a change of the source it is another program, give it another number: `N=22 bash goggles/layer/build.sh goggles`.

**Building it is harmless, putting it on goggles is not.** Start it on goggles only through `ar.py`: it lets on goggles no other file than the one that a safety review has cleared (its SHA-256 stands in `ar.json`), and it puts everything back at the end. A build of your own is another file and stays off the goggles. Nothing of it is for a person who flies.

## A room's map from a scan

The map is what the place program compares the video with: some hundred views of the room, drawn from the scan, with the points in them and where these lie in space.

What you need: a scan of the room as Gaussian splats, **in true metres**, close to how the room looks through the drone's camera. [Gigasplat](https://gigasplat.flyreelstudio.eu) shows how such a scan is made.

| Step | Command, in the distro | What comes out |
|---|---|---|
| clean and level it: floor at 0, y up, junk out of the air | `bash rooms/run.sh prep <scan folder> <name>` | `full.ply`, `light.ply`, `space.npz`, `prep.json`: read there how level the floor is |
| look at it | `bash rooms/run.sh views <name>` and `python3 rooms/freemap.py <data>/rooms/<name> plan.png` | pictures, and a plan of where there is room to fly |
| a flight and the places of the map | an entry for your room in `ROOMS` in `rooms/roomflight.py`, then `python3 rooms/roomflight.py <data>/rooms/<name> <name>` | `path.npz`, `poses.json`, `plan.png` |
| the camera | `cam.json`: the lens of the drone's camera, see `tracker/map_poses.py` | |
| the map | `bash rooms/run.sh map <name> light` | `maps/light.npz`; ours for the drawn room is 292 MB |

Three open tasks that make this way shorter: a converter for an ordinary `.ply` (`prep` reads streamed SOG scans, `lod-meta.json`, as superspl.at gives them out); a route that the program works out (today it is written by hand); and a map in one go from an ordinary phone or 360 film. Without a scan there is the quicker way: `ar.py scan` makes the map from a walk with the drone itself.

**Things to know before you scan:** a room with much bare wall gives wrong or no places near those walls. Two rooms with the same windows and doors look alike to the program: use the map of the right room. Light and furniture may differ a little; how much is in [how-it-was-measured.md](how-it-was-measured.md).
