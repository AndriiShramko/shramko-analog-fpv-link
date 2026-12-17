"""Builds and signs analog-manifest.json for a release zip, so Shramko Goggles Link's in-app
Analog receiver button can fetch and trust the current release without a program rebuild
(security rule item 1: "SHA-256 in a manifest signed by the program's key").

Run by hand, once per release, after the zip itself is built and uploaded:

    python release/sign_manifest.py --zip <path-to-zip> --tag v0.3.2-alpha-oneclick \
        --min-ggl-version 1.6.10 --key <path-to-private-key-seed> --out release/

Writes <out>/analog-manifest.json (the signed bytes, exactly as attached to the release) and
<out>/analog-manifest.json.sig (the raw 64-byte Ed25519 signature over those exact bytes).
Both are then uploaded as release assets alongside the zip, so Goggles Link can fetch
`releases/latest/download/analog-manifest.json` and `.sig` without knowing the tag in advance.

The private key never goes in this repo or its history: it is a 32-byte raw seed file kept
outside any git checkout (see the owner's 🔒 secrets note for where). Only the matching public
key is public, embedded in Shramko Goggles Link's gui/_ed25519.py.
"""
import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO = 'https://github.com/AndriiShramko/shramko-analog-fpv-link'
CHUNK = 1 << 20


def _sha256_and_size(path):
    h = hashlib.sha256()
    size = 0
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def build_manifest(zip_path, tag, min_ggl_version, repo=REPO, version=None, created=None):
    sha256, size = _sha256_and_size(zip_path)
    manifest = {
        'version': version or tag,
        'tag': tag,
        'zip_name': zip_path.name,
        'url': f'{repo}/releases/download/{tag}/{zip_path.name}',
        'sha256': sha256,
        'size': size,
        'min_ggl_version': min_ggl_version,
        'created': created or datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    return (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode('utf-8')


def sign(manifest_bytes, key_path):
    seed = Path(key_path).read_bytes()
    if len(seed) != 32:
        raise SystemExit(f'private key at {key_path} is {len(seed)} bytes, expected a raw 32-byte Ed25519 seed'
                          )
    priv = Ed25519PrivateKey.from_private_bytes(seed)
    sig = priv.sign(manifest_bytes)
    pub = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    return sig, pub


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--zip', required=True, type=Path, help='path to the built release zip')
    ap.add_argument('--tag', required=True, help='the release tag, e.g. v0.3.2-alpha-oneclick')
    ap.add_argument('--min-ggl-version', required=True,
                     help='lowest Shramko Goggles Link version that can run this release')
    ap.add_argument('--key', required=True, type=Path,
                     help='path to the raw 32-byte Ed25519 private key seed (outside this repo)')
    ap.add_argument('--out', default=Path('release'), type=Path,
                     help='directory to write analog-manifest.json(.sig) into (default: release/)')
    ap.add_argument('--version', help='manifest "version" field, if different from --tag')
    args = ap.parse_args(argv)

    if not args.zip.is_file():
        raise SystemExit(f'no such zip: {args.zip}')
    manifest_bytes = build_manifest(args.zip, args.tag, args.min_ggl_version, version=args.version)
    sig, pub = sign(manifest_bytes, args.key)

    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / 'analog-manifest.json'
    sig_path = args.out / 'analog-manifest.json.sig'
    manifest_path.write_bytes(manifest_bytes)
    sig_path.write_bytes(sig)

    # Self-check: the signature this script just wrote must verify against the public key it
    # just derived, over the exact bytes on disk (not the in-memory copy), before saying OK.
    priv_check = manifest_path.read_bytes()
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(sig_path.read_bytes(), priv_check)
    except InvalidSignature:
        raise SystemExit('self-check failed: the written signature does not verify; '
                          'nothing was published, fix before uploading')

    print(f'wrote {manifest_path} and {sig_path}')
    print('manifest:')
    print(manifest_bytes.decode('utf-8'))
    print(f'public key (hex, embed in Goggles Link if it changed): {pub.hex()}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
