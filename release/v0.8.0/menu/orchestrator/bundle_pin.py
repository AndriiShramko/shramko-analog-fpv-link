# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tinkerglass bundle this package installs, named here and nowhere else.

analog_menu.py imports it. analog_cli.py and the two build scripts of the repository (release/build_bundle_v0.8.0.py,
release/build_zip_v0.8.0.py) read it as text, so every line below stays NAME = 'value'.

To change the bundle: put the new zip into goggles-mods/dist-tinkerglass/ and take the old one out, copy the lines that
`build_bundle_v0.8.0.py --new-pin` prints to here, then run `build_zip_v0.8.0.py --write-sums`.
"""
VERSION = '0.5.0-dev-0274146'
TAG = 'shramko2'
ZIP = 'tinkerglass-0.5.0-dev-0274146-zv902-shramko2.zip'
SHA256 = '713040ce6bc7d184a10679515cb8bcb389a4abbfb74eff5814c45da96263138b'
# the analog mod it was built from: the commit of tinkerglass-mod-analog (tag v0.9.0), and one SHA-256 over its files
MOD_COMMIT = 'bae86d2436886f311a7defcb132ba024c169c86f'
MOD_TREE_SHA256 = 'e82d096c3add03ea694301dc537cec6a3e39aeccb48be7f740540848454d35af'
