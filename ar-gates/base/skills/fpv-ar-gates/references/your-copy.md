# An own copy, sending a change, the licence

1 January 2027. An own copy needs nobody's permission and no pull request. Sharing is the person's choice, after they have said "it works".

## An own copy

1. Clone the repository, go into `ar-gates/`, make a branch with a name of its own (`git switch -c my-gates`). Leave `main` as it is: then a newer version is one `git pull` away.
2. What the agent may change freely on the PC: the drawing of the gates, colours, texts other than warnings, the tracker, tests, tools. What needs a yes each time: installing something, changes of Windows, drivers, anything on the goggles. What it does not do: see "Never" in `references/goggles.md`.
3. Fault first, then the check that is red because of it, then the smallest change, then the check again.
4. The person says whether it works. A green check alone is not that.
5. Something other than the code, a track of their own or a start with another recording, needs no change at all: the control door does it (`gates_track_put`, `gates_fly`; SKILL.md, "Two doors"). After a change of `ar.py` or `ar_mcp.py` the agent's program has to start the door anew.
6. A newer version came out: when it holds the repair, take it. When not, bring your branch over it and run the checks again.
7. Back to the official state: `git switch main`.

A repair by an agent helps often and is never certain. Do not promise it.

## Sending a change

Offer it once. A no is final, do not ask again.

1. Look whether it is mended already or an open pull request does it.
2. Show your person everything that will be public: the text, the changes, the commits, the name and the e-mail in them. Set the e-mail to GitHub's hidden address before the first commit. Take out serial numbers, names, folders with a name in them, keys, whole logs, pictures of a home.
3. Run `python -X utf8 tools/open_check.py --stay`; it has to end with `open_left 0`. A new source file gets its licence line by `python -X utf8 tools/licence_note.py --write`.
4. Wait for a clear yes before you make the fork and before you push. The person signs in to GitHub themself; never ask for a password or a code.
5. One thing in one pull request against `main`, only files in `ar-gates/`, the title begins with `ar-gates:`, commits with `git commit -s`: what was, what is now, how it was tried and on what, the output before and after, which AI helped. Nobody but the maintainer writes into the repository, so do not ask for access.
6. No proof? Then an issue with the diagnosis. No GitHub account? The page for people of this base takes a finding without one: `fpvar_share_link` makes the link, the person reads the text and sends it.

One person decides what goes in. An answer may take a day or longer.

## Mending this knowledge

The rules, the answers and these pages are files in `base/`. A pull request there changes what every agent gets, after a review. A rule says one thing, how it is known and the day; what did not work is `kind: failed` with what works in its place. Texts for people stand in English, Spanish, Polish, Russian and Ukrainian: write the ones you can and say which are missing. `python -X utf8 tools/base_check.py` looks at it all (it needs PyYAML).

## The licence

GNU AGPL, version 3 or later. In plain words: use it, change it, share it, sell it; but whoever gives a program with this code to others, or lets them use it over a network, gives them the whole source under the same licence. At home you owe nobody anything. `LICENSE` is what counts, not this paragraph. Code of other projects goes in only when its licence allows that together with the AGPL, keeps its own notice and gets a line in `CREDITS.md`. Closed code, code "for research only" and files of DJI do not go in. A few files keep the licence of their authors: their first lines say so.
