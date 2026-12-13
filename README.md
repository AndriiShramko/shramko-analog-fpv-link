# Shramko Analog FPV Link: version channel

This branch holds only the signed list of analog versions that Shramko Goggles Link reads:

- `analog-channel.json`: which version each DJI Goggles 3 firmware gets, with the zip's address, size and SHA-256;
- `analog-channel.json.sig`: an Ed25519 signature over `shramko-analog-channel/1\n` followed by the file's bytes.

A program trusts the file only when the signature checks against a key it carries, and only when the serial is not
lower than the highest one it has already seen. Nobody edits these files by hand. They are made by
`release/channel/sign_channel.py` on main and checked with `release/channel/verify_channel.py`.

Rules and the order of a release:
https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/goggles-link-contract.md
