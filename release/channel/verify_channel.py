#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check the analog channel the way Shramko Goggles Link reads it (contract 1).

    python -X utf8 -I release/channel/verify_channel.py            # both published addresses
    python -X utf8 -I release/channel/verify_channel.py --zips --min-serial N   # and every zip; N = what you signed
    python -X utf8 -I release/channel/verify_channel.py --file analog-channel.json   # a local pair (.sig beside it)

"People get the version" means: this passes on the raw address, the version is in the list of its firmware, and with
--zips its zip matches. A release on GitHub alone is not that. The CDN address may lag the raw one by hours; it is
reported, and a lower serial there is not an error.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location('shramko_sign_channel', Path(__file__).resolve().parent / 'sign_channel.py')
_sign = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sign)      # by path: the script's folder stays off sys.path
cl, fetch = _sign.cl, _sign.fetch


def show(doc, key, where):
    print('%s: serial %d, published %s, signed by %s' % (where, doc['serial'], doc['published'], key))
    for fw in doc['firmwares']:
        for v in fw['versions']:
            print('  %s (%s)  %-14s %-11s %s  %s' % (fw['name'], fw['incremental'], v['version'], v['status'],
                                                    '+'.join(v['modes']), v['entry']['protocol']))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--file')
    ap.add_argument('--zips', action='store_true')
    ap.add_argument('--min-serial', type=int, default=0)
    a = ap.parse_args(argv)
    bad = 0
    docs = []
    if a.file:
        pairs = [(a.file, lambda: Path(a.file).read_bytes(), lambda: Path(a.file + '.sig').read_bytes())]
    else:
        pairs = [(u, (lambda u=u: fetch(u, cl.MAX_FILE)), (lambda u=u: fetch(u + '.sig', 64)))
                 for u in (cl.RAW_URL, cl.CDN_URL)]
    for where, get_data, get_sig in pairs:
        try:
            doc, key = cl.verify_bytes(get_data(), get_sig(), min_serial=a.min_serial)
            show(doc, key, where)
            docs.append(doc)
        except Exception as e:  # noqa: BLE001 - every address is reported
            print('%s: FAILED: %s' % (where, e))
            bad += 1 if where != cl.CDN_URL else 0
    if docs and len({d['serial'] for d in docs}) > 1:
        print('note: the addresses differ in serial (the CDN lags); a program takes the highest valid one')
    if a.zips and docs:
        doc = max(docs, key=lambda d: d['serial'])
        for fw in doc['firmwares']:
            for v in fw['versions']:
                if v['status'] == 'withdrawn':
                    continue
                try:
                    cl.check_zip(fetch(v['zip_url'], v['zip_size']), v)
                    print('  zip OK: %s %s' % (fw['name'], v['version']))
                except Exception as e:  # noqa: BLE001
                    print('  zip FAILED: %s %s: %s' % (fw['name'], v['version'], e))
                    bad += 1
    print('RESULT: %s' % ('OK' if docs and not bad else 'FAILED'))
    return 0 if docs and not bad else 1


if __name__ == '__main__':
    sys.exit(main())
