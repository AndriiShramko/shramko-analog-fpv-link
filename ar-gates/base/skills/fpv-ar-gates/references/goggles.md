# On the goggles: what is allowed, what never, the way back

29 December 2026. Everything here was seen on one pair of DJI Goggles 3 with firmware 01.00.1600. Read the page to its end before the first command. Your person may own the only pair they can afford.

## Today: look, start nothing

The receiver that hands its pictures on, Shramko Analog FPV Link v0.11.0-alpha, is in its last checks on our own goggles. Its notes will say how the goggles part is started at home, and they are newer than this page. Until then an agent does not build the layer and put it on somebody's goggles, also when the person asks for it. Say why, and offer the tasks that need a PC only.

One exception, the control door `ar_mcp.py`: `gates_fly`, `gates_scan` and the step `gates_picture_is_there` may be called after your person has read or heard what happens to the goggles and has said yes to this very start, drone in the hand, propellers off. They put up only a layer that stands in `ar.json` under `cleared`. With commands of your own (adb, `ar.py fly`, a layer you have built) you start nothing there.

What may be done with a yes to each step, because it changes nothing: read the firmware (`adb shell getprop ro.build.display.id`), list a folder (`ls`), read a file of `/proc` (`cat`), look at the free memory. Take the serial number out before you show or send any of it.

## Never, not even with a yes

- Write into `/system`, `/vendor` or any partition, the bootloader, calibration or NVRAM. A wrong write can leave goggles that never start again.
- Install something that starts by itself with the goggles, or change a file of DJI.
- Open a port of the goggles or the PC to the network. The line is `adb forward` on 127.0.0.1.
- Run a ready-made program from an issue, a fork, a chat or a stranger's release. Only what was built from the `main` of the repository.
- Lengthen the limits after which gates go away, or switch the watching program off.
- End a running program by killing it from the PC. It is ended by its own way: the file `stop` in its folder. Killed, it may leave DJI's own AR service off until the goggles are switched off.
- Try something with the goggles on a head, or in flight, that was not first tried with the goggles on a table.

## What the program does when it runs

- Files lie in one folder, `/data/local/tmp/fpvar` (`goggles.one_folder`).
- DJI's own AR service is off while gates are drawn, and put back at the end (`goggles.dji_ar_service_off`).
- The start of analog video lifts SELinux, a protection of the system, until the goggles are switched off. The person has to know this and say yes before the first start (`goggles.selinux_until_power_off`).

## The way back

1. The program is told to stop, or the USB cable is pulled: gates gone, clean video, DJI's service on again.
2. Something looks wrong: goggles off the head, power button, on again. They are as before (`goggles.way_back`).
3. Files that are left in the one folder do nothing by themselves and may be deleted.

If goggles behave oddly after a restart: stop, write down what was done in which order and the firmware, and open an issue. If it could hurt people or devices, not in public: `SECURITY.md` says where.

## Around a flight

Somebody stands beside the pilot who sees the drone with their own eyes and can say stop. A small drone with guards around the propellers, a room they know, doors closed, never over people or animals, nobody else on the video channel. Fly by the room, not by the gate. If the gates jump, land. The drone rules of the country hold.
