# Your own copy: run it, fix it, keep it

For you and your AI agent. You may change this program for yourself and never send us anything. Sending a fix is a
separate step, and only if you want it ([below](#offer-the-fix-to-everybody)).

This page is about the part that runs on your PC: the decoder that turns a recorded radio signal into a picture.
**It needs no goggles and changes nothing on them.** Your goggles have [their own rules](#your-goggles).

## Take it and run it

You need Git and Python 3.11 or newer. The rest is in [`requirements.txt`](../requirements.txt): numpy, pytest and
the C compiler (the `ziglang` package). They go into the folder `.venv` inside your copy, not into your system.

```sh
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m ziglang cc -O2 -I demod/cvbs_snap -o ../decode_data demod/data/decode_data.c demod/cvbs_snap/cvbs_snap.c
```

The last command builds the C decoder, only to try the compiler: the program lands next to your copy and nothing below
needs it. The first build also builds the compiler's own libraries: on our PC it took 3 minutes, and 10 when the PC was
busy. Let it finish. Later builds take seconds.

These commands are for Windows (PowerShell or Git Bash). On Mac and Linux write `.venv/bin/python` instead of
`.venv/Scripts/python`. We ran this page on Windows 10 only.

Now decode a real signal from a drone's camera:

```sh
.venv/Scripts/python -X utf8 demod/tools/gallery.py ../fpv-gallery
```

Open `index.html` in the new folder `fpv-gallery`, next to your copy. The first picture is the best one.

## Fix it

Work on a branch, so that the official version stays as it was:

```sh
git switch -c my-fix
```

1. **See the fault.** Run the program and look at it yourself. Write down what is wrong in one sentence. A fault that
   shows only at the first start of the C compiler comes back when `ZIG_GLOBAL_CACHE_DIR` and `ZIG_LOCAL_CACHE_DIR` name
   new empty folders; do not delete the compiler's cache.
2. **Write a test that fails** because of this fault. Name its file after the fault, and use that name wherever this page
   says `tests/test_my_fix.py`. Run it and see it fail.
3. **Make the smallest change** that repairs it. Nothing else in the same step.
4. **The test passes**, and so do [the checks](#the-checks).
5. **The person looks and says "it works".** A green test is not enough. Not yet? Back to step 1.

**An example,** a small real fault of December 2026. Ask the Python decoder for a picture in a folder that does not exist
yet:

```sh
.venv/Scripts/python -X utf8 demod/fm_ntsc.py ../pictures/out.pgm demod/data/s8_1.iq single
```

It decodes everything and then stops with `FileNotFoundError`. The test, a new file `tests/test_my_fix.py`:

```python
import subprocess
import sys


def test_decoder_makes_the_folder_for_the_picture(tmp_path):
    out = tmp_path / "pictures" / "out.pgm"
    run = subprocess.run([sys.executable, "demod/fm_ntsc.py", str(out), "demod/data/s8_1.iq", "single"])
    assert run.returncode == 0 and out.exists()
```

```sh
.venv/Scripts/python -X utf8 -m pytest -q tests/test_my_fix.py
```

It says `1 failed`. (If it passes at once, the official version has repaired this since.) The change in
`demod/fm_ntsc.py` is `import os` at the top, and one line at the start of `_write_pgm`:

```python
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
```

Run the test again: `1 passed`. Run the first command again: the picture is there.

Now keep the change in your branch. A name and an address go into every commit, so set them once, before the first
one. GitHub shows your `noreply` address in Settings > Emails.

```sh
git config user.name "your-login"
git config user.email "12345+your-login@users.noreply.github.com"
git add demod/fm_ntsc.py tests/test_my_fix.py
git commit -s -m "Decoder: make the folder for the picture"
```

## The checks

| Check | Command | On clean code | Time on our PC |
|---|---|---|---|
| The C decoder on five recordings | `.venv/Scripts/python -X utf8 tester/run_t0_offline.py` | `RESULT: PASS` | seconds |
| The tests of the Python decoder | `.venv/Scripts/python -X utf8 -m pytest -q tests/test_fm_ntsc.py tests/test_gallery.py tests/test_layout_check.py` | none failed, 3 skipped | under a minute |
| All tests | `.venv/Scripts/python -X utf8 -m pytest -q tests` | none failed, about two dozen skipped | 38 minutes, the PC was busy |

- **Nothing is red on clean code.** So a red test comes from your change, or something is missing on your PC.
- **Skipped is normal here:** on Windows about two dozen tests are skipped, most of them because they need Linux, a
  few because a recording gives no picture to compare. Without the Android NDK, a few tests of `addon/` are skipped too.
- After a small change the first two checks are enough. Run all tests before you offer the fix to others.
- The first check says `no C compiler found`, but you installed everything? The check used to wait only 60
  seconds for the first build. Run the build command from [Take it and run it](#take-it-and-run-it), wait for its end, and
  run the check again.
- To see that a red test is not yours: `git switch main`, run it there, `git switch my-fix`.

## Back to the official version

```sh
git switch main
git status --short
git diff origin/main
```

If the last two print nothing, you have the official version. Your change is safe in its branch: `git switch my-fix`
brings it back.

## When a new version comes out

```sh
git switch main
git pull --ff-only
```

Is your fault repaired there? Your own test tells you:

```sh
git checkout my-fix -- tests/test_my_fix.py
.venv/Scripts/python -X utf8 -m pytest -q tests/test_my_fix.py
git rm -q -f tests/test_my_fix.py
```

- **It passes:** use the official version. You do not need your change any more.
- **It fails:** carry your change over, then run the test and the checks again.

  ```sh
  git switch my-fix
  git merge --no-edit main
  ```

  If Git reports a conflict that you cannot solve, `git merge --abort` takes you back. Then use the official version,
  and tell the person plainly that their change is not in it.

Take code only from our `main`. A commit from somebody's fork can look like ours on GitHub. This check is silent and
ends without an error (exit code 0) only when the commit is in our `main`:

```sh
git fetch https://github.com/AndriiShramko/shramko-analog-fpv-link main
git merge-base --is-ancestor COMMIT FETCH_HEAD
```

## Offer the fix to everybody

The agent offers this once, after the person has said "it works". A "no" is final.

1. **Search first.** Maybe it is already repaired or somebody is on it: look through the
   [issues](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues?q=) and the
   [pull requests](https://github.com/AndriiShramko/shramko-analog-fpv-link/pulls?q=), open and closed.
2. **Show the person everything that becomes public:** the text of the pull request, every changed line, and the name
   and the address in the commits.

   ```sh
   git log --format=fuller origin/main..my-fix
   git diff origin/main...my-fix
   .venv/Scripts/python -X utf8 -I security/scan_contribution.py --all
   ```

   Take out serial numbers, names of people and computers, folder paths, keys and raw logs. The address in the commits
   is the `noreply` one. The scanner must say `0 BLOCK`; its `REVIEW` lines about files you did
   not touch are normal.
3. **Wait for a clear "yes"** before you make a fork, and again before you push. The person signs in to GitHub
   themselves; the agent never asks for a password or a code.
4. **One fix, one pull request, to `main`.** Say what was wrong, what changed, how you checked it, with the output before
   and after, and which AI helped. Fill in the form that GitHub shows. The rules: [CONTRIBUTING.md](../CONTRIBUTING.md).

No proof yet, or no wish to send code? An [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new)
that explains the fault helps just as much.

## Your goggles

What is true today:

- **On your goggles run only an official release, with its own commands**, as its README says: the Analog panel of
  Shramko Goggles Link, or the package from [Download](../README.md#download). The same README says how to take it off
  again.
- Shramko Goggles Link takes only versions from [our signed list](goggles-link-contract.md). The package refuses to
  run when one of its files differs from its `SHA256SUMS.txt`. This protects your goggles, and it stays.
- **There is no tested way yet to put a version you built yourself on your own goggles.** An agent does not invent one,
  and does not switch these checks off. It shows the person the text and, after their yes, opens an
  [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new) that says what they need, with the
  goggles model and the firmware version, without serial numbers.
- A fix that we take into `main` reaches goggles only with an official release.

What an agent may do on whose goggles: [AGENTS.md](../AGENTS.md#whose-goggles-are-these).
