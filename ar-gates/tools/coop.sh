#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Where the queue of this PC lies (coop.py: one program at a time on the graphics card, quiet while somebody measures), read in by other scripts: COOP_DIR.
# Found, not written down: COOP_DIR if it is set; the user's own folder on Windows; that folder seen from WSL. A PC without it: a name that says so. Then no
# lock is seen (nobody measures), and a script that wants a place in the queue fails with that name in the message.
if [ -z "${COOP_DIR:-}" ]; then
  COOP_DIR=/no-coop.py-on-this-PC
  _home=$([ -n "${USERPROFILE:-}" ] && cygpath -m "$USERPROFILE" 2> /dev/null || true)
  for _d in "${_home:-$HOME}/.claude/coop" "$HOME/.claude/coop" /mnt/c/Users/*/.claude/coop; do
    if [ -e "$_d/coop.py" ]; then COOP_DIR=$_d; break; fi
  done
  unset _d _home
fi
export COOP_DIR
