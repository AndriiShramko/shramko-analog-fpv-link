# Architecture comparison supplied by the project owner (2026-12-06)

Provenance: text the owner pasted into the agent session (originally a text transcription of a
diagram comparing two ways of processing the same 5.8 GHz analog FPV signal). Reproduced verbatim
below, with one caveat the transcription itself carries: **the chip names in the comparison
(RichWave RTC6715, DJI S2, DJI E3T) are NOT a confirmed specification of DJI Goggles 3.**
This repo does not treat them as verified hardware facts. See `docs/FEASIBILITY.md`.

---

# DJI Goggles 3 Analog — Architecture and Signal Processing

**Topic:** 5.8 GHz analog FPV signal processing.

The diagram compares two different ways of processing the same analog FPV signal:

1. **Dedicated receiver IC** — e.g. RichWave RTC6715 / RTC6715A.
2. **SDR + CPU processing** — DJI S2 SDR chip + DJI E3T CPU performing digital signal processing (DSP).

Both systems receive the same RF signal over the air, but use fundamentally different processing architectures between the antenna and the display.

# 1. HARDWARE ARCHITECTURE

## Dedicated Receiver IC — e.g. RichWave RTC6715 / RTC6715A

**Core concept:** A dedicated analog receiver chip handles almost all signal processing in specialized hardware. The signal remains analog until the final display conversion stage.

**Diagram notation:**

- Orange = processing inside the receiver chip.
- Analog signal path continues until the final display stage.

### Signal processing pipeline

**Stage 1 — Antenna**

- Input: 5.8 GHz RF signal.
- Receives an FM carrier carrying PAL / NTSC video.
- Also carries an audio subcarrier.

**Stage 2 — Front End: Filter + LNA**

- Band filter.
- Low-noise amplifier (LNA).
- Boosts the weak received signal.
- Front-end processing occurs before the receiver chip's internal demodulation stages.

**Stage 3 — Tune: Mixer + PLL / VCO**

- Channel selection through SPI (or pins).
- RF signal is shifted down to a fixed intermediate frequency (IF).
- Mixer and local oscillator perform frequency conversion.

**Stage 4 — IF Stage: IF Filter + Limiter**

- Selects one channel.
- Filters the intermediate-frequency signal.
- Strips amplitude variations.
- RSSI output is tapped at this stage.

**Stage 5 — Demodulate: Analog FM Demodulator**

- Performs analog FM demodulation.
- Converts frequency deviation directly into voltage.
- The result is an analog video signal.

**Stage 6 — Output: CVBS Video + Audio**

- Outputs composite video (CVBS).
- Audio is recovered from its subcarrier.
- Video and audio remain analog at this stage.

**Stage 7 — Digitise: Video Decoder (ADC)**

- Samples the CVBS signal.
- Locks to video synchronization.
- Decodes the colour information.
- Converts the analog video into digital RGB/YUV for the display panel.

**Stage 8 — Display: LCD / OLED Panel**

- Receives the digital image.
- Scales the image to the resolution of the goggles' display or monitor.

### Hardware signal domains

The processing pipeline consists of the following signal domains:

1. Analog RF.
2. Analog IF.
3. Analog baseband (CVBS).
4. Digital video.
5. Screen output.

**Simplified signal chain:**

```
5.8 GHz RF Antenna
    ↓
Filter + LNA
    ↓
Mixer + PLL / VCO
    ↓
IF Filter + Limiter
    ↓
Analog FM Demodulator
    ↓
CVBS Video + Audio
    ↓
Video Decoder (ADC)
    ↓
Digital RGB/YUV
    ↓
LCD / OLED Display
```

# 2. SOFTWARE ARCHITECTURE

## DJI S2 SDR + DJI E3T CPU Performing the DSP

**Core concept:** Instead of using a dedicated analog demodulator, the system digitizes the received signal earlier and performs demodulation, synchronization, decoding and rendering in software.

**Diagram notation:**

- Shaded blocks = SDR chip.
- Purple blocks = DJI E3T CPU software processing.
- Processing occurs in buffered blocks.

### Signal processing pipeline

**Stage 1 — Antenna**

- Input: 5.8 GHz RF signal.
- Receives the same over-the-air analog signal as the dedicated receiver architecture.

**Stage 2 — Front End: Filter + LNA**

- Band filtering.
- Low-noise amplification.
- Located externally to the SDR chip in the illustrated architecture.

**Stage 3 — SDR Chip: Mixer / IQ + ADC**

- Mixer converts the received RF signal to I/Q components.
- ADC digitizes the I/Q signal.
- Samples are generated at tens of MSPS (million samples per second).
- Sampling covers approximately the 20 MHz-wide channel.

**Stage 4 — SDR: DJI S2 SDR**

- Raw I/Q samples are streamed into memory.
- Data is stored in buffers for further processing.

**Stage 5 — DJI E3T CPU: Digital FM Demodulation**

- Performs digital FM demodulation.
- Applies channel filtering.
- Performs decimation.
- Calculates phase difference using:

```
atan2(I, Q)
```

- Phase difference is calculated per sample.

**Stage 6 — DJI E3T CPU: Synchronization + PAL/NTSC Decoding**

- Detects horizontal and vertical synchronization (H/V sync).
- Reconstructs video lines.
- Decodes colour information.
- Reconstructs audio.

**Stage 7 — Render: Frame Buffer / GPU**

- Builds the final image.
- Scales the image.
- Adds OSD (On-Screen Display).
- Adds DVR functionality in software.
- Uses frame buffers and GPU rendering.

**Stage 8 — Display: HDMI / Digital Panel**

- Outputs the processed digital image.
- Displayed through the normal operating-system display pipeline.

### SDR signal domains

The processing pipeline consists of:

1. Analog RF.
2. Digitized I/Q samples.
3. Software processing on CPU / GPU.
4. Buffered video blocks and frames.
5. Digital screen output.

**Simplified signal chain:**

```
5.8 GHz RF Antenna
    ↓
Filter + LNA
    ↓
Mixer / I-Q Conversion + ADC
    ↓
DJI S2 SDR
    ↓
Raw I/Q Samples in Memory Buffers
    ↓
DJI E3T CPU: Digital FM Demodulation
    ↓
Channel Filtering + Decimation
    ↓
Phase Difference Calculation (atan2)
    ↓
H/V Synchronization
    ↓
PAL/NTSC Video + Audio Decoding
    ↓
Frame Buffer / GPU
    ↓
Scaling + OSD + DVR
    ↓
HDMI / Digital Display
```

# 3. COMPARISON OF BOTH ARCHITECTURES

## 3.1 Latency

**HW — Dedicated hardware receiver:**

- Near-instant processing from RF to CVBS.
- Only the display decoder and panel introduce additional delay.
- Very low processing latency.

**SW — SDR + CPU:**

- Additional buffering delay.
- Processing is performed in software.
- Typically introduces milliseconds of additional delay.
- May add up to one frame or more.

## 3.2 Power Consumption and Physical Size

**HW — Dedicated hardware receiver:**

- One small, inexpensive, low-power receiver chip.
- Compact implementation.
- Lower power and heat generation.

**SW — SDR + CPU:**

- Requires an SDR chip and a capable processing CPU.
- Higher power consumption.
- More heat generation.
- Higher component cost.
- Requires more PCB space.

## 3.3 Flexibility

**HW — Dedicated hardware receiver:**

- Fixed functionality.
- Fixed frequency bands and filters.
- Dedicated demodulator.
- Limited possibilities for modifying the signal processing architecture.

**SW — SDR + CPU:**

- Programmable signal processing.
- Custom filters can be implemented.
- Diversity reception can be implemented.
- Channel scanning can be implemented.
- Signal recording can be implemented.
- New receiving modes can be added through software.

## 3.4 Weak Signal Behaviour

**HW — Dedicated hardware receiver:**

- Signal gradually degrades into snow and noise.
- The picture continues to be displayed as the signal gets weaker.

**SW — SDR + CPU:**

- Allows implementation of more advanced DSP algorithms.
- However, loss of synchronization or delayed processing buffers can cause dropped frames.
- Processing quality depends on signal recovery and software implementation.

# 4. KEY TECHNICAL DIFFERENCES

| Parameter                   | Dedicated Receiver IC   | SDR + CPU                      |
| --------------------------- | ----------------------- | ------------------------------ |
| RF reception                | Analog                  | Analog                         |
| Initial filtering           | Hardware                | Hardware                       |
| Frequency conversion        | Hardware mixer          | SDR mixer                      |
| ADC location                | After CVBS demodulation | Before FM demodulation         |
| Intermediate representation | Analog IF               | Digital I/Q samples            |
| FM demodulation             | Analog hardware         | Digital software               |
| Video synchronization       | Video decoder           | CPU software                   |
| PAL/NTSC decoding           | Dedicated decoder       | CPU software                   |
| Video rendering             | Display pipeline        | Frame buffer / GPU             |
| Processing latency          | Very low                | Higher due to buffering        |
| Power consumption           | Low                     | Higher                         |
| Heat generation             | Higher                  | Higher                         |
| Hardware complexity         | Dedicated receiver chip | SDR + CPU                      |
| Software flexibility        | Limited                 | High                           |
| Custom DSP                  | Limited                 | Programmable                   |
| Diversity support           | Hardware-dependent      | Can be implemented in software |
| Recording                   | Hardware-dependent      | Can be implemented in software |

# 5. IMPORTANT ARCHITECTURAL OBSERVATIONS

### Dedicated receiver architecture

The main advantage is that the analog signal is processed directly by specialized receiver hardware.

The FM demodulator produces CVBS without requiring the CPU to process individual RF samples. This minimizes latency, power consumption and software complexity.

### SDR + CPU architecture

The SDR architecture digitizes the signal much earlier in the receiving chain.

Instead of converting the signal into CVBS using a dedicated analog demodulator, it captures raw I/Q samples and transfers them to memory. The CPU then performs the demodulation and video reconstruction digitally.

This provides greater flexibility and allows more advanced signal processing techniques, but introduces additional computational requirements and buffering latency.

# 6. TECHNICAL TERMINOLOGY

| Term     | Meaning                                             |
| -------- | --------------------------------------------------- |
| RF       | Radio Frequency                                     |
| LNA      | Low-Noise Amplifier                                 |
| PLL      | Phase-Locked Loop                                   |
| VCO      | Voltage-Controlled Oscillator                       |
| IF       | Intermediate Frequency                              |
| FM       | Frequency Modulation                                |
| CVBS     | Composite Video Baseband Signal                     |
| ADC      | Analog-to-Digital Converter                         |
| SDR      | Software-Defined Radio                              |
| I/Q      | In-phase and Quadrature signal components           |
| MSPS     | Mega Samples Per Second                             |
| DSP      | Digital Signal Processing                           |
| PAL      | Phase Alternating Line video standard               |
| NTSC     | National Television System Committee video standard |
| H/V Sync | Horizontal / Vertical Synchronization               |
| GPU      | Graphics Processing Unit                            |
| OSD      | On-Screen Display                                   |
| DVR      | Digital Video Recording                             |

# 7. INSTRUCTIONS FOR AI AGENTS

The following is the technical objective implied by the architecture comparison. It is a research direction, not a confirmed description of every internal DJI hardware implementation.

**Research and investigate the analog video reception architecture used in DJI Goggles 3.**

The focus should be on understanding whether analog FPV reception is implemented using:

- A dedicated analog receiver IC with hardware FM demodulation.
- An SDR-based architecture with early I/Q digitization and software demodulation.
- Or a combination of dedicated hardware and software processing.

Investigate the following:

1. Identify the actual receiver chips and their functions.
2. Determine where analog-to-digital conversion takes place.
3. Identify whether the system outputs CVBS internally or processes digitized I/Q samples.
4. Identify which processing stages run on dedicated hardware and which run on the CPU.
5. Determine whether the architecture supports custom DSP, diversity reception, channel scanning and signal recording.
6. Investigate the achievable end-to-end video latency.
7. Determine whether it is technically possible to access intermediate signal data before video decoding.
8. Investigate whether custom software could replace or supplement the original video processing pipeline.

**Important:** The diagram is a simplified architectural comparison. It does not independently establish that DJI Goggles 3 actually use the exact RichWave receiver or DJI S2 / E3T components shown. The exact chipset, internal connections and processing stages must be verified through hardware documentation, PCB inspection, chip identification and technical research.

**Note for agents:** the text above conveys the content of the image, but section 7 separately formulates the research task. The chipset names given in the comparison diagram must not be taken as a confirmed specification of DJI Goggles 3. This matters because further development must not be built on an unverified hardware architecture.
