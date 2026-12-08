# OpenDJI — внутренний Sparrow2 SDR: готовый «ключ доступа» к аналогу 5.8 ГГц

Источник: **LAP87/OpenDJI** (MIT), https://github.com/LAP87/OpenDJI — открытые исследования/моддинг
для DJI Goggles N3 (`e3t_zv300`) и Goggles 3 (`e3t_zv902`). Клон: `refs/OpenDJI` (shallow).
Активный (коммиты 07–08.12.2026). Используем их метод (не изобретаем велосипед), лицензия MIT —
атрибуция здесь и в FEASIBILITY/README.

## Почему это именно наша разблокировка

- **Подтверждено live на Goggles 3 `e3t_zv902`, build `32055`** — тот же build, что у наших очков
  (Rosiv/FEASIBILITY/OpenDJI сходятся на build 32055).
- **Размеры образов Sparrow2 у них == у нас, байт-в-байт:** `ap.img 317344`, `l1c.img 644736`,
  `cp.img 509312`, `dsp.img 255648`, `scp.img 46816`, `bootarea.img 131072`. Значит их G3-профиль
  (адреса hook/omc/L1C-band4) применим к нашим очкам; рантайм-гейт `omc_init` (ожидание `0000a625`
  в слоте `0x898`) это проверит и безопасно abort-нёт при несовпадении.
- **Живое аналоговое видео уже декодировано на самих очках:** real 5805 MHz (Band A4, −38 dBm) NTSC
  VTX → `s2_sdr_daemon --analog 5805` → `ANALOG RX OK ... hsync/vsync/cvbs=1` → 640×360 ARGB
  `sdr-canvas.bin` на E3T ARM64. Прямой ответ done-when #1/#2.
- **Решает наш тупик с `cp.img` (путь b):** все 6 образов Sparrow2 расшифровываются В RAM через LK
  fastboot (аппаратные ключи самого die) + RAM-дамп (`sdr/sparrow2_lk_dump.py`) → 100% plaintext.
  Извлекать ключ из secure-world/bootrom НЕ нужно.

## Метод («ключ доступа») — как они включают приём аналога

Это НЕ DUML-команда `cmd_set 0x09` (наши пробы 0x34/0x35/0x55 в GGL-P14 дали ноль — штатная прошивка
слепа к аналогу, подтверждено Rosiv). OpenDJI вешает **volatile ITCM-hook на Sparrow2 AP (Cortex-M7)**
и гонит сырой I/Q через новый USB-интерфейс:

1. `setprop dji.sdrs_agent_service 0` + пульс `gpio0` (11 ms) → Sparrow2 в BootROM `2ca3:0040`.
2. `sdr/die-usb/die_probe.c` — **raw usbfs ioctls** (обходит: штатный `brload` из `su:s0` падает, бо
   `libusb` `GET_CAPABILITIES` xperm-restricted) → brload-handshake (`enuflag 0x7c2a5260`, `'D'→'J'→'I'`)
   → Little Kernel fastboot `18d1:d00d` (`eagle-fpga`).
3. LK-консоль `] ` на **`/dev/ttyS1`** (921600 8N1 — та самая, что мы читаем), 20 команд
   (`dw/dh/db`, `mw/mh/mb`, `mc`, `chain <addr>`…). Патч `mb 0x6110bcc9 0x57` (одинаков на N3 0900 и
   G3 1400) — чтобы `flash:modem-sparrow-ap` расшифровал `ap.img` в `0x400`, но НЕ прыгал.
4. Staging 12 стоковых образов через fastboot (`modem-pub_key, scp, info, amt, pwr, cpnvram, rfnvram,
   ipc, dsp, l1c, cp, ap`) — расшифровываются в RAM аппаратными ключами die.
5. Загрузка `s2_ap_hook_g3.bin` (4729 B) в свободный AP ITCM **`0x00051000`** + патч одного слова
   `do_system_init[omc_init]` (G3: check `0x894`, slot `0x898`, expected `0000a625`) → `0x00051001`.
6. Расширение L1C Band 4 (5.8 ГГц) из 5725.5–5874.5 в полные **5470.5–5969.5 МГц** (NF 0x08ec..0x0adf,
   все 48 analog-каналов: Raceband R1–R8 5658–5917, Boscam E4–E8 5645–5945). L1C band4 check `0x71047084`.
7. Прыжок на AP + `setprop dji.sdrs_agent_service 1` → стоковый `2ca3:1020` (USB 3.0) + 5.8 GHz RFIC +
   RXDFE0..3. **iface 10 (`usb0bulk10`)** свободен (stock-интерфейсы 4,7,8,9 держит `dji_sdrs_agent`).
8. `s2_sdr_daemon` (freestanding static ARM64, `-nostdlib`) по `usb0bulk10` шлёт hook-команды и льёт I/Q.

## Команды / регистры / ioctl (что спрашивал Андрей)

### Точный контракт «ключа доступа» (cmd_id / host / payload)

**Host (транспорт):** Sparrow2 die `2ca3:1020` (USB 3.0 SuperSpeed), **interface 10 (`usb0bulk10`)**,
EP OUT **`0x0b`** / EP IN **`0x8b`**, доступ через **raw usbfs** (`ioctl`, без libusb — детерминированно
из `su`/`usbfs`). Команды принимает volatile ITCM-хук на AP (Cortex-M7).

**Формат пакета** (packed, little-endian):
- Запрос `odji_req` (24 B → EP 0x0b): `{u32 magic=0x494a444f ("ODJI"), u32 cmd, u32 a0, u32 a1, u32 a2, u32 a3}`
- Ответ `odji_rsp` (16 B ← EP 0x8b): `{u32 magic, u32 cmd, u32 status, u32 len}` + `len` байт payload.

**Команда, переводящая радиотракт на приём аналога 5.8 ГГц — `CMD_TUNE_5G` (cmd=9):**
`a0` = номер NF-канала Sparrow2. Для 5805 МГц (Band A4): `NF = 2284 + (5805 − 5470) = 2619 = 0x0A3B`
(расширенный Band 4 покрывает 5470.5–5969.5 МГц = NF 0x08EC..0x0ADF). Последовательность аналога:
`CMD_SET_BW(bw_code=3)` → **`CMD_TUNE_5G(0x0A3B)`** → `CMD_IQ_STREAM_RAW`/`CMD_IQ_DEMOD_S8` → FM-CVBS демод.
Возврат в сток O4 digital — `CMD_RESTORE_DIGITAL` (cmd=14, target-agnostic, <100 мс).

Полная таблица cmd_id (из `sdr/s2_sdr_daemon.c`):

| cmd | id | payload (a0..) | назначение |
|---|---|---|---|
| `CMD_PING` | 1 | — | проверка живости хука |
| `CMD_R32` / `CMD_W32` | 2 / 3 | адрес[, значение] | чтение/запись 32 бита |
| `CMD_READ_MEM` | 4 | адрес, len | чтение памяти |
| `CMD_IQ_CAPTURE` | 5 | `0x00103100`, размер, ant_mask, `0xffff` | разовый захват I/Q |
| `CMD_BENCH_TX` | 6 | — | бенчмарк USB |
| `CMD_IQ_ARM_ONLY` | 7 | — | arm без стрима |
| `CMD_W32_BATCH` | 8 | — | пакетная запись |
| **`CMD_TUNE_5G`** | **9** | **`a0`=NF-канал (5805 МГц→`0x0A3B`)** | **тюнинг радиотракта на 5.8 ГГц — ключ аналога** |
| `CMD_SET_BW` | 10 | `bw_code` (3=широкий) | ширина полосы |
| `CMD_SCAN_CH` | 11 | NF-канал | скан канала (RMS/dBm) |
| `CMD_IQ_STREAM_I8` | 12 | ant_sel, decim=2, размер | int8 I/Q стрим |
| `CMD_IQ_STREAM_RAW` | 13 | размер, ant_mask, 0, 1 | сырой I/Q стрим (**25.52 MB/s** live на G3) |
| `CMD_RESTORE_DIGITAL` | 14 | — | возврат сток O4 digital |
| `CMD_IQ_DEMOD_S8` | 15 | `0x00040000`, ant_mask, 4, flags | on-AP FM-S8 демод |

- **USB:** Sparrow2 die `2ca3:1020` (USB3 5000M, 11 vendor-iface); hook использует **iface 10**;
  BootROM `2ca3:0040`; LK fastboot `18d1:d00d`.
- **Адреса (G3):** hook ITCM `0x00051000`; `omc_init` slot `0x898`; L1C Band4 table `0x71047e0c`
  (check `0x71047084`); RXDFE dump engine `0x50020000`/`0x52081000`; digital-restore регистры O4
  `0x71286ab0..c8` (G3) / `0x7125331c..28` (N3).
- **ioctl:** raw `usbfs` (die_probe / s2_usb3_ctl — без libusb, детерминированно из su/usbfs).
- **Демодулятор:** `sdr/fm_cvbs_demod.c` — amplitude-independent `fast_atan2f` FM-discriminator,
  450 kHz LM1881-style sync separator, flywheel PLL, ±½ subcarrier comb-notch, quadrature chroma,
  burst color killer. Живой OTT-декод на G3: `5805 MHz NTSC, hsync=70..154, vsync=1..2, cvbs=1`.
- **UI:** `odji_analog_start.sh` деплоит всё в `/data/local/tmp/odji/` (zero `/vendor` writes) и
  поднимает IPC (`menu.cmd`, `analog.cmd`, `analog-on`, `analog.status`, `sdr-canvas.bin`); оверлеи
  `analog-menu` v0.3.0 + `sdr-view` (LD_PRELOAD поверх `dji_glasses`) рисуют 640×360 ARGB (×2 → 1280×720).
- **Поляризация:** антенны очков LHCP; большинство analog-FPV cloverleaf — RHCP (−20…−30 dB). Для стенда
  ставить на VTX linear-whip или LHCP.

## Статус применения (08.12.2026): бинарники собраны, задачи GGL-P15/P16 у тестера

Бинарники **собраны у нас** (не нужно собирать на тестере): `arm-none-eabi-gcc 15.2.1` (Cortex-M7
hook/agent) + `clang 19.1.7` (aarch64 freestanding `die_probe`/`s2_sdr_daemon`/`s2_usb3_ctl`) +
NDK r27c (bionic aarch64, 8 UI-модов). Лежат в vault `GGL-P15-opendji/` (`sdr/` + `mods/bin/`,
SHA-256 в задаче GGL-P15).

**Верификация воспроизводимости (08.12.2026):** все 13 доставляемых артефактов пересобраны из
исходников этим же тулчейном и совпали **байт-в-байт** с vault-копиями (SHA-256). 5 бинарников:
`s2_ap_hook_g3.bin` + `s2_sdr_agent.bin` (arm-none-eabi-gcc 15.2.1, Cortex-M7),
`die_probe` + `s2_sdr_daemon` + `s2_usb3_ctl` (clang 19.1.7, aarch64, `max-page-size=4096`);
8 UI-модов (`libodji_loader` + 7 модов, NDK r27c bionic aarch64) — пересборка 8/8 MATCH.
Значит тестер получит подлинные рабочие файлы — артефакты сборки/передачи не битые. Дополнительно
проверены синтаксис+импорты `s2_ap_bringup.py`/`sparrow2_lk_dump.py`, синтаксис `p16_ui.sh`,
bionic-линковка модов (`libc.so`, не `libc.so.6`) и совпадение SHA-256 бинарников с таблицей задачи.

1. **GGL-P15** (у тестера): sanity + push `die_probe` + `ODJI_PRODUCT=e3t_zv902 python s2_ap_bringup.py`
   + живой зонд `s2_sdr_daemon --analog 5805`. Рантайм-гейт `omc_init` (expected `0000a625` @ `0x898`):
   совпал → hook встал; не совпал → безопасный abort, тестер вернёт реальное слово — адаптируем хук.
   Ожидание успеха высокое: все 6 размеров образов == их проверенному G3-набору (см. выше).
2. **GGL-P16** (у тестера, после P15): деплой 8 UI-модов в `/data/local/tmp/odji/` (ноль записей
   в `/vendor`), `s2_sdr_daemon --daemon --route host16 --ant auto --target g3`, рестарт `dji_glasses`
   с LD_PRELOAD (loader + display-hook/sounds/background/input-guard; sdr-view/analog-menu/menu-inject
   — через `ODJI_MODS_DIR`), скан 47 каналов + `set-mode analog band A ch 4 freq 5805` → декодированное
   видео/спектр на экране очков → GoPro-кадры (done-when #2). Скрипт `p16_ui.sh` делает всё автоматически.
   Примечание: `mod_menu_inject` build-gated на N3 fw 0900 — на G3 безвредно молчит; меню открывается
   долгим BACK (>1.2 с) или `touch /data/local/tmp/odji/analog-on`.
3. Включить VTX (Андрей) на 5.8 ГГц. Скан GGL-P16 дал самый сильный сигнал на **5865 МГц (Band A1)**,
   а не 5805 — поэтому зонд сначала настраивать на 5865 (`s2_sdr_daemon --analog 5865`); если `cvbs=0`,
   уточнить у Андрея канал и что VTX включён. Антенна VTX — linear-whip/LHCP, у очков LHCP.
4. Откат: `setprop dji.glasses_service 1` (стоковый UI) + power-cycle → 100% сток.
   **Ноль записей во флеш** — всё volatile RAM.

## Живой успех на наших очках (GGL-P16, 08.12.2026, тестер) — `RESULT: PASS`

Метод отработал на НАШИХ Goggles 3 (`e3t_zv902`) end-to-end. Сырой вывод bringup
(`s2_ap_bringup.py`, полное — vault `GGL-P16-out/p16_bringup.txt`), ключевые строки:

```
[*] Target Goggles 3 (e3t_zv902, fw 01.00.1400) detected at adb transport 1
[+] LK console ']' synced
[+] All 12 stock Sparrow2 images staged (ap.img decrypted @ 0x400)
[*] Pre-patch 0x894:  0x00000894: 0004b95c 0000a625      <- гейт omc_init ПРОЙДЕН (0000a625, адаптация НЕ нужна)
[+] L1C Band 4 expanded to full 5470.5..5969.5 MHz (NF 0x08ec..0x0adf)
<0.111>{root}INFO:<SDRAP> [ODJI-AP] omc_hook ret=0 task_rc=0 handle=2002d180   <- хук встал на AP
<1.611>{odji_sdr}[ODJI-AP] usb0bulk10 OPEN OK! dev=6100cadc id=0x00c1000a base=0x50020000
[+] Hooked AP enumerated 2ca3:1020 at /sys/bus/usb/devices/2-1 (speed=5000 Mbps)!
[*] Pre-sdrs_agent ping (rc=0): PONG tick=3204 ... rxdfetop=0xc4680000 rfc_id=0xc4680000
[+++] POST-SDRS_AGENT USB 3.0 PING OK: PONG tick=6816 ...             <- хук пережил сток sdrs_agent
```

**Смена состояния радиомодуля доказана** (done-when #1): штатная прошивка аналог игнорировала
(GGL-P14, 36 проб — ноль); volatile ITCM-хук + `usb0bulk10` (iface 10) открыли сырой I/Q-тракт —
`CMD_TUNE_5G` (cmd=9) гонит радиотракт на 5.8 ГГц, RXDFE/RFIC живы (`PING→PONG`), L1C Band 4
расширен на все 48 аналоговых каналов (5470.5–5969.5 МГц). Гейт `omc_init` прошёл по первый раз —
образы наших очков байт-в-байт совпали с проверенным OpenDJI G3-набором (адаптация хука не потребовалась).

**UI на экране очков** (done-when #2, часть): `p16_ui.sh` — 7 модов загружено в `dji_glasses`
(LD_PRELOAD), процесс жив, демон `s2_sdr_daemon --daemon --route host16 --target g3` отрендерил
` sdr-canvas.bin` (640×360 ARGB, `OSDR` seq=120, mode=1, freq=5805 MHz) — живой RF-спектр/водопад
на 5.8 ГГц. `analog.status`: `air_sw=s2-ap-hook-b4`, `route=host16`, 120 кадров / 71 с.
**Осталось для полного done-when #2** («живое видео с дрона + GoPro-кадры»). Скан 47 каналов
(GGL-P16, CHECKPOINT-5) дал самый сильный сигнал не на 5805, а на **5865 МГц (Band A1, `nf=0x0a77`,
−57 dBm, rms2≈197 — в ~2.5× сильнее остальных hit'ов)**; зонд же стоял на 5805 (A4), где шум
(`cvbs=0`, `signal_db=-97`). Бэнды скана (A1=5865 … A8=5725) — классический аналоговый Band A
видео-передатчиков, и A1=5865 — типичный канал VTX. Вывод: если VTX уже вещает, он почти наверняка
на **5865**, а не 5805. Следующий шаг (GGL-P17): `s2_sdr_daemon --analog 5865` (или `set-mode analog
band A ch 1 freq 5865`) → `cvbs` должен поймать лок → на экране декодированное аналоговое видео;
забрать `sdr-canvas.bin` по ADB (это и есть содержимое экрана) и/или снять экран на GoPro/камеру.
Если и на 5865 `cvbs=0` — попросить Андрея подтвердить канал и что VTX включён.

Откат выполнен тестером (`setprop dji.glasses_service 1` → стоковый UI); power-cycle → 100% сток.
**Ноль записей во флеш** — всё volatile RAM. Очки рабочие.

## Лицензия

Метод и код — **LAP87/OpenDJI, MIT**. При использовании их бинарников/кода в нашем репо сохранять
лицензию MIT + атрибуцию (этот док + FEASIBILITY/README).