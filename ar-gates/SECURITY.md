# Something that could hurt people or their devices

**Not in a public issue, please.** Write an e-mail to the address in the [SECURITY.md of the repository](../SECURITY.md#reporting-a-vulnerability), with `SECURITY ar-gates` in the subject. Only the maintainer reads it.

What belongs there: a way to run code on the goggles or the PC through this project, to reach either of them from the network, to get at somebody's room, scan or films, or a fault that takes the live video away from a pilot.

Write what you did, what you saw, which commit, and which goggles and firmware if goggles were in it. Please leave serial numbers out.

## What to expect of this code

- It is an alpha, for a table and a drone in the hand, propellers off. `main` is what is looked after: a repair lands there first.
- The layer on the goggles, the bridge and the place program listen on `127.0.0.1` only. Nothing listens to the network.
- The program on the goggles lies in `/data/local/tmp/fpvar` and is not built in. After they are switched off nothing of it starts by itself.
- Analog video on Goggles 3 needs [Shramko Analog FPV Link](../README.md). That one lifts a protection of the goggles' system until they are switched off; its own [SECURITY.md](../SECURITY.md) says what it does to the goggles.
- Everything that is fetched is fixed by version and SHA-256, or by commit (`tools/pins_test.py`, `tools/open_check.py`). The one exception is Ubuntu's packages: apt checks them by Ubuntu's signature, their version is Ubuntu's choice.
