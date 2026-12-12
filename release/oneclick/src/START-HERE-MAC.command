#!/bin/bash
# Shramko Analog FPV Link for macOS: double-click this file. Plain text: you can read it, and _oneclick/mac_launcher.sh.
# macOS may say it "cannot be opened because it is from an unidentified developer": right-click the file,
# choose Open, then Open (READ-ME-FIRST.txt explains it). Never run on a Mac by its author: see that file.
cd "$(dirname "$0")" || exit 1
exec bash _oneclick/mac_launcher.sh "$@"
