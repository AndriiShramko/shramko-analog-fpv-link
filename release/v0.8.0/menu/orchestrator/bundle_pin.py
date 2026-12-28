# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tinkerglass bundle this package installs, named here and nowhere else.

analog_menu.py imports it. analog_cli.py and the two build scripts of the repository (release/build_bundle_v0.8.0.py,
release/build_zip_v0.8.0.py) read it as text, so every line below stays NAME = 'value'.

To change the bundle: put the new zip and patch into goggles-mods/dist-tinkerglass/ and take the old ones out, copy the lines
that `build_bundle_v0.8.0.py --new-pin` prints to here, then run `build_zip_v0.8.0.py --write-sums`.
"""
VERSION = '0.5.0-dev-0274146'
TAG = 'shramko3'
ZIP = 'tinkerglass-0.5.0-dev-0274146-zv902-shramko3.zip'
SHA256 = 'a45a766d126a6b1f19756ed624f2d873c68f953e2ab6fb9e3f2b527c960d439f'
# the analog mod it was built from: upstream's commit of tinkerglass-mod-analog (tag v0.9.0), one SHA-256 over the files with
# our add-on in them, and the commit of this project (shramko-analog-fpv-link) whose folder addon/ made that tree
MOD_COMMIT = 'bae86d2436886f311a7defcb132ba024c169c86f'
MOD_TREE_SHA256 = '845011de53b2176318a90033b2f01f4543776f0fffdad75f3b05a8bdb37c1960'
ADDON_COMMIT = '4cc74b65313a52fb6e548f1caecfaf92da3a4a01'
