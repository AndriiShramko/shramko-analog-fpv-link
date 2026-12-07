# Sparrow2 images: offline strings scan

Source dir: `C:\dev\vault-goggles\01 - Projects\Shramko Goggles Link\Ноутбук-тестер — почта\herdr-qwen\GGL-P2-out`

## Integrity

| file | sha256 | matches GGL-P2 |
|---|---|---|
| ap.img | b619c7aa83859201b436f5cc47304a77616cea8e35afc9dc5007d38b7a85469b | yes |
| bootarea.img | dea39f592c13af365c4ead309160e62e9894519a24adac298848a0ec90c91b46 | yes |
| cp.img | 93586b518f44e16e69361c3454df8fc86b79f9e670dee4fdaf9eeb1d9054cb33 | yes |
| dsp.img | 44862532af144af8f71dbec0dc5482df9752b1feab8777dd62df242db3b5069d | yes |
| ipc.bin | 48062f16d7ca416c9c3b3364d9da5955ee8f2d73bf8b133e7de474281f4b57e5 | yes |
| l1c.img | 668ccb3d25386beb6d2f7d71df0ef9cd978086a9aa21cf6805555c2b338bf3f2 | yes |
| rf_nvram.bin | c9e59a112d25eec6e965bc53bc5dfc3c37bbfd9f846ffaf36311679a8e0788d7 | yes |

## Encryption / entropy

Shannon entropy near 8.0 means the blob is encrypted or compressed, so a plaintext
strings/grep for `analog|NTSC|PAL|channel|freq|tune|rf_mode` can never hit it. The
`IM*H` magic (0x494d2a48) is DJI's image-container header.

| file | header (8 bytes) | entropy | verdict |
|---|---|---|---|
| ap.img | 494d2a4802000000 | 7.999 | encrypted/compressed — no plaintext |
| bootarea.img | 60000000a56da224 | 6.289 | mixed / partly structured |
| cp.img | 494d2a4802000000 | 8.000 | encrypted/compressed — no plaintext |
| dsp.img | 494d2a4802000000 | 7.999 | encrypted/compressed — no plaintext |
| ipc.bin | 53445248fe000000 | 2.784 | plaintext-readable |
| l1c.img | 494d2a4802000000 | 8.000 | encrypted/compressed — no plaintext |
| rf_nvram.bin | 53445248fe000000 | 1.507 | plaintext-readable |

## Keyword hits

### ap.img — 16 matched strings

- **sdr** (1)
  - `SDRg$`
- **iq** (9)
  - `~+iq`
  - `iqkh%T`
  - ` ,IqO`
  - `Kgiq`
  - `$IQe#`
  - `KiqR`
  - `m{iQ`
  - `iQ!}`
  - `Yi0IQ`
- **FM** (6)
  - `YfM~`
  - `FM&V`
  - `LSFMpQ{\|`
  - `UP,Fme`
  - `FMU^`
  - `FMoa`

### bootarea.img — 1 matched strings

- **adc** (1)
  - `JaDc`

### cp.img — 16 matched strings

- **iq** (7)
  - `iQ*K`
  - `uOIQU`
  - `Iqvw+\l`
  - `iqCE`
  - `piQ*`
  - `iQ[b`
  - `IQ:7`
- **FM** (9)
  - `vifMC(n`
  - `#fm$`
  - `*3FM(`
  - `T!\|fM`
  - `fMBHy`
  - `0sFm`
  - `Cfmo`
  - `O!nFM`
  - `o.hFm`

### dsp.img — 3 matched strings

- **iq** (1)
  - `BiQc`
- **FM** (2)
  - `ThFM`
  - `1^FfM7`

### ipc.bin — 1 matched strings

- **sdr** (1)
  - `SDRH`

### l1c.img — 23 matched strings

- **iq** (6)
  - `q"IqZ`
  - `Iqf7`
  - `Zr(iQ]`
  - `Ziq7`
  - `iQY]`
  - `#IQh9`
- **FM** (17)
  - `P)WFm`
  - `yJEfm`
  - `.;fM`
  - `7Fm8`
  - `A`;LFM`
  - `,yFM`
  - `go{fM`
  - `vJfMO`
  - `\J!fM`
  - `fm>d`
  - `d'fM`
  - `}9]Fm`
  - ` fM0Q`
  - `\|Fmg`
  - `DfML`
  - `5'-fm`
  - `aaFM`

### rf_nvram.bin — 2 matched strings

- **sdr** (2)
  - `SDRH`
  - `SDRH `

