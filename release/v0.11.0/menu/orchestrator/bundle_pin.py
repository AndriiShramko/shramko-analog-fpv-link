# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tinkerglass bundle this package installs, named here and nowhere else.

analog_menu.py imports it. analog_cli.py and the two build scripts of the repository (release/build_bundle_v0.11.0.py,
release/build_zip_v0.11.0.py) read it as text, so every line below stays NAME = 'value'.

To change the bundle: put the new zip and patch into goggles-mods/dist-tinkerglass/ and take the old ones out, copy the lines
that `build_bundle_v0.11.0.py --new-pin` prints to here, then run `build_zip_v0.11.0.py --write-sums`.
"""
VERSION = '0.5.0-dev-0274146'
TAG = 'shramko4'
ZIP = 'tinkerglass-0.5.0-dev-0274146-zv902-shramko4.zip'
SHA256 = 'd815b47b535608cd9e08111746b130aab2c35d2b2b07d2f35ff5a785cc8baab8'
# the analog mod it was built from: upstream's commit of tinkerglass-mod-analog (tag v0.9.0), one SHA-256 over the files with
# our add-on in them, and the commit of this project (shramko-analog-fpv-link) whose folder addon/ made that tree
MOD_COMMIT = 'bae86d2436886f311a7defcb132ba024c169c86f'
MOD_TREE_SHA256 = '9ccec9328a406735628a40d5546a1a0707f7cde88badad2836f8b5fc621b995b'
ADDON_COMMIT = '7210d9efbcb847bbb85bc478bb5a362469e72d32'
