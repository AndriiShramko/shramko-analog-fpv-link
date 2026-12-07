# Sparrow2 images: offline strings scan

Source dir: `E:\ANDRIEJ\AI-agents\Qwen\home\AppData\Local\Temp\sparrow2-all`

## Integrity

| file | sha256 | matches GGL-P2 |
|---|---|---|
| amt.bin | 4eb9af2c8bfed30e7ebccfe398649d488bf88a4a134220db052fc8b254db4639 | yes |
| ap.img | b619c7aa83859201b436f5cc47304a77616cea8e35afc9dc5007d38b7a85469b | yes |
| bootarea.img | dea39f592c13af365c4ead309160e62e9894519a24adac298848a0ec90c91b46 | yes |
| cp.img | 93586b518f44e16e69361c3454df8fc86b79f9e670dee4fdaf9eeb1d9054cb33 | yes |
| cp_nvram.bin | 04993c92ed3cc537bfa85856b765b85285c3da59858757a1e6aa94428039fdc9 | yes |
| dsp.img | 44862532af144af8f71dbec0dc5482df9752b1feab8777dd62df242db3b5069d | yes |
| ipc.bin | 48062f16d7ca416c9c3b3364d9da5955ee8f2d73bf8b133e7de474281f4b57e5 | yes |
| l1c.img | 668ccb3d25386beb6d2f7d71df0ef9cd978086a9aa21cf6805555c2b338bf3f2 | yes |
| pwr.bin | e23b9980a5d4d701f27af627fd0d0f70ada996b2a3be92fef27b938fbe357a7b | yes |
| rf_nvram.bin | c9e59a112d25eec6e965bc53bc5dfc3c37bbfd9f846ffaf36311679a8e0788d7 | yes |
| scp.img | c979d4669689d5b6f175c88d6244ff0851f39afbb341f5be0c40340c2687dcd9 | yes |
| share_info.bin | 15b4f6d6b296a86d11fd906db0e6147a093d20349a5708b46affc785b020400f | yes |

## Encryption / entropy

Shannon entropy near 8.0 means the blob is encrypted or compressed, so a plaintext
strings/grep for `analog|NTSC|PAL|channel|freq|tune|rf_mode` can never hit it. The
`IM*H` magic (0x494d2a48) is DJI's image-container header.

| file | header (8 bytes) | entropy | verdict |
|---|---|---|---|
| amt.bin | 53445248fe000000 | 0.021 | plaintext-readable |
| ap.img | 494d2a4802000000 | 7.999 | encrypted/compressed — no plaintext |
| bootarea.img | 60000000a56da224 | 6.289 | mixed / partly structured |
| cp.img | 494d2a4802000000 | 8.000 | encrypted/compressed — no plaintext |
| cp_nvram.bin | 53445248fe000000 | 0.424 | plaintext-readable |
| dsp.img | 494d2a4802000000 | 7.999 | encrypted/compressed — no plaintext |
| ipc.bin | 53445248fe000000 | 2.784 | plaintext-readable |
| l1c.img | 494d2a4802000000 | 8.000 | encrypted/compressed — no plaintext |
| pwr.bin | 53445248fe000000 | 2.493 | plaintext-readable |
| rf_nvram.bin | 53445248fe000000 | 1.507 | plaintext-readable |
| scp.img | 494d2a4802000000 | 7.995 | encrypted/compressed — no plaintext |
| share_info.bin | 53445248fe000000 | 2.183 | plaintext-readable |

## Keyword hits

### amt.bin — 2 matched strings

- **sdr** (2)
  - `SDRH`
  - `SDRH!`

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

### cp_nvram.bin — 1 matched strings

- **sdr** (1)
  - `SDRH`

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

### pwr.bin — 7 matched strings

- **5[67][0-9][0-9]** (4)
  - `.3335777799999999977755553111.*`
  - `56677778889:::;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;::98887766553`
  - `2333333333334445566777899:;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;:999887766655544444443333`
  - `333344444444444444555666777888899::998888766655555554444433333333`
- **sdr** (3)
  - `SDRH`
  - `SDRH"`
  - `}SDRH`

### rf_nvram.bin — 2 matched strings

- **sdr** (2)
  - `SDRH`
  - `SDRH `

### scp.img — 2 matched strings

- **iq** (1)
  - `S/iQ`
- **FM** (1)
  - `\yy4fM`

### share_info.bin — 1 matched strings

- **sdr** (1)
  - `SDRH`

