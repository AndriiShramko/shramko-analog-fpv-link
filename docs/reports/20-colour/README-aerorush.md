# Colour cross-check — AERORUSH decoder confirms the +20 ppm crystal (#20)

Re: [#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20) and
[`20-colour-andriishramko-fpv.md`](../20-colour-andriishramko-fpv.md). A second, fully independent decoder
([AERORUSH demod](https://github.com/devilcg/aerorush-demod), `aerorush_demod.demodulate_color`) run on the
same two single-antenna recordings, to check the colour against your `demod/dsp/chroma/chroma.py` reference.

**It reproduces your result: the colour burst is real and strong, and it locks only once the subcarrier is
fitted ~+20 ppm above nominal — a free-running crystal, exactly as #20 concluded.**

## Method

- Input: `demod/data/s8_1.iq`, `s8_6.iq` — single `[I,Q]`, 16-bit LE, **15.36 MS/s**, NTSC.
- Decoder: AERORUSH, `devilcg/aerorush-demod@417faaa`, independent code (FM discriminator → 3.579545 MHz
  chroma separation → field-averaged burst reference → YUV→RGB `1.140 V`, `−0.395 U −0.581 V`, `2.032 U`,
  vertical sync framed by the broad-pulse half-line method). The subcarrier is locked by `fit_subcarrier`,
  which searches a ±ppm window for the frequency that maximises burst coherence.
- Reproduce: `python3 colour_check.py --rate 15360000 . path/to/s8_1.iq path/to/s8_6.iq`
  (needs `aerorush_demod.py` from the AERORUSH repo on `PYTHONPATH`).

## Result — the crystal is off nominal, and that is the whole story

Burst coherence = |field-averaged burst| / mean per-line burst amplitude (~1 clean, ~0.1 noise):

| File | at **nominal** 3.579545 MHz | **fitted** subcarrier | fit offset |
|---|---|---|---|
| `s8_1` | **0.29** (looks like noise) | **0.999** | **+20 ppm** |
| `s8_6` | **0.29** | **0.998** | **+20 ppm** |

At nominal the per-line burst phase is incoherent (0.29) and the hue is unrecoverable — this matches your
`R = 0.289` at nominal. Fitting the subcarrier +20 ppm raises coherence to 0.999 — your `R = 0.994` at the same
+20 ppm, found independently. The crystal is free-running; nothing is wrong with the colour or either decoder.

| File | AERORUSH colour (fitted) | your reference |
|---|---|---|
| `s8_1` | ![aerorush](s8_1_aerorush_colour.png) | [`s8_1_colour.png`](s8_1_colour.png) |
| `s8_6` | ![aerorush](s8_6_aerorush_colour.png) | [`s8_6_colour.png`](s8_6_colour.png) |

With the crystal locked, the hues agree with your reference: a green cast across the lit ceiling and a magenta
highlight at the bright window, over an otherwise dim indoor scene. **Your colour is right.** (The scene itself
is low-saturation — a dim room — so the picture reads muted even at coherence 0.999; this is the content, not
the decoder.)

## Notes

- This is an *independent* confirmation: AERORUSH shares no code with this project's `chroma.py` and landed on
  the same +20 ppm and the same hue from first principles.
- A recording of a **known colour target** (SMPTE/EBU bars, or a saturated red/blue object) would turn "the hues
  agree" into a measured hue error against ground truth. Happy to run AERORUSH on such a capture, and on the
  live-goggles path ([#71](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/71)).
