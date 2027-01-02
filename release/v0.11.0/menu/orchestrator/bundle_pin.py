# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tinkerglass bundle this package installs, named here and nowhere else.

analog_menu.py imports it. analog_cli.py and the two build scripts of the repository (release/build_bundle_v0.11.0.py,
release/build_zip_v0.11.0.py) read it as text, so every line below stays NAME = 'value'.

To change the bundle: put the new zip and patch into goggles-mods/dist-tinkerglass/ and take the old ones out, copy the lines
that `build_bundle_v0.11.0.py --new-pin` prints to here, then run `build_zip_v0.11.0.py --write-sums`.
"""
VERSION = '0.5.0-dev-0274146'
TAG = 'shramko5'
ZIP = 'tinkerglass-0.5.0-dev-0274146-zv902-shramko5.zip'
SHA256 = '70ce0691b65997a09304e4de690cd4d37bc7397aa7827e39b5eaffc2b79f03ee'
# the analog mod it was built from: upstream's commit of tinkerglass-mod-analog (tag v0.11.0), one SHA-256 over the files with
# our add-on in them, and the commit of this project (shramko-analog-fpv-link) whose folder addon/ made that tree
MOD_COMMIT = 'aa861f961c38309f946aae69f21e63e66662eec0'
MOD_TREE_SHA256 = '173b98f2399c08f01d6de354c3c7594dce786ef5fa6227ff9e7579ad1c213935'
ADDON_COMMIT = '81f4ba95039e06b62e61ae3cef7bd10104da436d'
