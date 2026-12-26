# How it works: from the drone's camera to the goggles' screen

A picture of each mode, for pilots. There are two ways to see an analog drone in DJI Goggles 3. Which one you
use depends on your goggles' firmware. Every box and arrow below comes from a page in this repository, linked under
each diagram.

## Temporary mode ("Try it") on firmware 01.00.1400: started from a Windows PC

```mermaid
flowchart LR
    CAM["Analog drone camera"] --> VTX["Video transmitter on the drone"]
    VTX -->|"5.8 GHz FM video"| RADIO
    subgraph PC["Windows PC, goggles connected by USB cable"]
        SCRIPT["analog_v04.sh start in Git Bash,<br/>with your frequency"]
        GGL["Shramko Goggles Link installer"]
        SCRIPT -->|"runs it, only if its<br/>SHA-256 is one it knows"| GGL
    end
    subgraph GOG["DJI Goggles 3, firmware 01.00.1400"]
        RADIO["The goggles' own radio,<br/>with the radio hook"]
        DEC["Colour decoder"]
        WR["Display writer"]
        SCREEN["Goggles screen"]
        RADIO --> DEC
        DEC --> WR
        WR --> SCREEN
    end
    GGL -.->|"switches on service mode"| GOG
    SCRIPT -.->|"starts it, then stops it and restores<br/>DJI's radio and screen"| GOG
```

- The drone's camera and video transmitter send ordinary 5.8 GHz FM video. No receiver module, nothing soldered:
  the goggles' own radio picks it up.
- You start a script on a Windows PC. It runs the Shramko Goggles Link installer only to switch on service mode,
  and only if the installer's SHA-256 is one it knows. Then it runs the engine on the goggles for the time you give
  it (`--seconds`, at most 3600).
- The engine is a radio hook, a colour decoder and a display writer. They come from tinkerglass by Zuim.
- When the time is up, or you press Ctrl+C, the script puts DJI's radio firmware and screen back and prints
  `RESTORED`. Nothing it changes survives a power-off.
- It runs on 01.00.1400 only, and you give the frequency of your transmitter.
- Do not double-tap the goggles while analog runs.
- v0.4.1-alpha is a pre-release: its changed launcher has not yet been run on goggles.

**Where this comes from:**
[README: Two modes](../../README.md#two-modes) ·
[README: Download](../../README.md#download) ·
[README: The short, honest version](../../README.md#the-short-honest-version) ·
[release README of v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[docs/STATUS.md (the v0.4.1 launcher change has not yet been run on goggles)](../STATUS.md) ·
[docs/ARCHITECTURE.md (the signal: 5.8 GHz FM video, NTSC)](../ARCHITECTURE.md)

## Permanent mode ("Keep it") on firmware 01.00.1600: ANALOG in the goggles' own menu

```mermaid
flowchart LR
    CAM["Analog drone camera"] --> VTX["Video transmitter on the drone"]
    VTX -->|"5.8 GHz FM video"| RADIO
    subgraph GOG["DJI Goggles 3, firmware 01.00.1600:<br/>after the install, no PC needed"]
        MENU["Select Aircraft list:<br/>Status > Switch"]
        RADIO["The goggles' own radio"]
        TG["tinkerglass with its analog mod"]
        SCREEN["Goggles screen"]
        O4["DJI digital link"]
        MENU -->|"ANALOG, then band and channel"| TG
        MENU -.->|"or your O4"| O4
        RADIO --> TG
        TG --> SCREEN
    end
    subgraph SETUP["Permanent mode: once, from a PC"]
        CMD["analog_menu.ps1 install"]
        GGL["Shramko Goggles Link installer:<br/>switches on service mode"]
        CMD -->|"runs it if the goggles have no adb"| GGL
    end
    CMD -.->|"installs tinkerglass"| GOG
```

- In the Permanent mode you use a PC once, to install. After a power-on the goggles have no adb, so the script runs
  the Shramko Goggles Link installer to switch on service mode. Then `install` puts tinkerglass by Zuim, with its
  analog mod by MacieGx, in the goggles.
- After that no PC is needed. ANALOG is one more aircraft in the goggles' *Select Aircraft* list
  (*Status > Switch*). Pick ANALOG and the band and channel of your camera.
- To go back to DJI digital, pick your O4 in the same list.
- The install stays after power-off; `remove` takes it all off.
- If you'd rather nothing stays, there is the Temporary mode ("Try it") on 01.00.1600 too: `try` puts the same
  ANALOG entry in the goggles' memory only, until you switch them off. `try` is run from the PC, and after a
  power-off nothing of it runs or starts, so you run `try` from the PC again after each power-on.
- It runs on 01.00.1600. Do not update your firmware for this: on 01.00.1400 use the mode above.

**Where this comes from:**
[README: Two modes](../../README.md#two-modes) ·
[README: Download](../../README.md#download) ·
[README: Start here](../../README.md#start-here-even-if-you-cant-code) ·
[README: The short, honest version](../../README.md#the-short-honest-version) ·
[release README of v0.5.0-alpha](../../release/v0.5/README.md) ·
[release README of v0.6.0-alpha](../../release/v0.6.0/README.md) ·
[docs/ARCHITECTURE.md (the signal: 5.8 GHz FM video, NTSC)](../ARCHITECTURE.md)

## What is the same in both modes

- The goggles' own radio picks up the analog drone. There is no extra receiver.
- The engine comes from tinkerglass by Zuim.
- Close DJI Assistant 2 first, and never start analog while the goggles are updating firmware.

**Where this comes from:**
[README: Download](../../README.md#download) ·
[README: Start here](../../README.md#start-here-even-if-you-cant-code) ·
[release README of v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[release README of v0.5.0-alpha](../../release/v0.5/README.md)
