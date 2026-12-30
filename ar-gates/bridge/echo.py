"""In place of the place program, without a card: each field is answered at once with "no place", so that only the way counts. echo.py PORT. FAR_LOG as in tracker/far_line.py
SPDX-License-Identifier: AGPL-3.0-or-later"""
import os, signal, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tracker")); import far_line
signal.signal(signal.SIGTERM, signal.default_int_handler); l = far_line.Line(sys.argv[1]); print("listening", flush=True)
try: l.run(lambda n, *a: l.answer(n, False))
except KeyboardInterrupt: pass
print(f"ECHO-DONE met {l.meets}", flush=True)
