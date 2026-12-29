# Feasibility: analog FPV on DJI Goggles 3

This is the honest engineering picture, synthesized from public community research (the Visor demos and
discussion, `Ammaar-Alam/goggles-bridge`, `ggurov/dji-goggles3-display-unit`, `grom-labs/toolya`, the
`shramko-goggles-link` work) and FCC filings. It describes **what is possible, what is unproven, and where the
hard wall is**, so contributors spend effort where it can pay off — and don't brick a €/$500 device chasing a
dead end. The owner's rule for this project is stated in
[«Where this project stops»](#where-this-project-stops): on the maintainer's own test goggles, and only there
([whose goggles are these?](../AGENTS.md#whose-goggles-are-these)), writing to the device and bypassing a firmware
signature are both allowed, and the hard constraint is that the goggles stay bootable and working.

## The goal

Turn on an analog drone (e.g. a BetaFPV Air65 II: analog 5.8 GHz FM video, NTSC camera) and see its picture in
**DJI Goggles 3**, with the lowest latency we can reach. The owner's priority is a **software-only** path with
no extra hardware.

## The hardware reality

- Goggles 3 internal platform: **Unisoc (AArch64)** host SoC + a separate **Sparrow2** radio/modem subsystem
  (DSP + RF transceiver). Device codename `e3t_zv902`; FCC ID `SS3-TKGS323`.
- The 5.8 GHz path is certified around **5727.5–5847.2 MHz** (centre 5775 MHz). The analog Raceband grid spans
  wider (5658–5917 MHz), so the edge channels may be attenuated by the goggles' input filters.
- The goggles have **no analog video input and no analog receiver reachable from software**. Their radio is
  built for DJI's digital protocol, not analog FM video.
- `shramko-goggles-link` already provides a **temporary, in-memory root** on Goggles 3 over USB (a single DUML
  frame; no flash write), which is enough to *inspect* the system — this is the launch pad for Phase 1 below.

## The two software-only routes (and why the direct one is walled)

For the goggles to show analog "by software only", the RF has to become pixels somewhere on the device. There
are only two places that can happen:

**Route A — raw I/Q, demodulated in software.** Take the modem's raw complex samples and run an FM + NTSC decoder
on them.
- Blocking facts from the research: a usable analog FM demod needs roughly **≥20–25 MSPS**, i.e. **~40–100 MB/s
  of raw I/Q** — far more than the Goggles 3 USB 2.0 link can carry, so it can't go to an external PC; and
  internally **no known driver or DMA path exposes raw wideband I/Q to Linux userspace** (only already-demodulated
  digital packets). So there is no demonstrated *authorized* way to get I/Q at all.
- Scope of the bandwidth argument: it rules out streaming raw I/Q **to a host**, not decoding **inside the goggles**,
  where samples never leave the SoC. Route A should be read as "demodulate on-device"; a host-side raw capture is an
  analysis aid, not the product.
- **This is exactly what Phase 1 tests, read-only.** If — against the current evidence — such a channel exists on
  your firmware, Route A becomes buildable with no signature bypass, and we build the whole demodulator.

**Route B — use the modem's DSP/RF (what Visor did).** Get analog frames out of Sparrow2 rather than out of a
generic I/Q pipe.
- This is the only route that has been *demonstrated*. The closed, paid **Visor Analog** plugin is **released** for
  Goggles 3 (firmware v01.00.1600), uses the goggles' own radio and antennas with **no extra hardware**, and is
  reviewed at **~20 ms average glass-to-glass with 8–12 ms lows** — see
  [sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md).
  Third-party numbers, not measured by us.
- The research is explicit that, on open tools, this route **"is blocked until the ap.img and cp images are
  disassembled, the DSP core's instruction set is determined, and the firmware-signature check in the brload /
  LK bootloader is bypassed."**
- Important nuance from the Visor evidence: its published method is root + reverse-engineering the **existing,
  already-signed** SDR firmware and decoding in software. That suggests the practical wall is **private knowledge of
  the command contract**, not the signature check itself. Defeating the signature would only be required to load our
  *own* unsigned modem firmware — which remains out of scope below.

## Where this project stops

The owner's standing rule (2026-12-07, superseding the earlier "no signature bypass" wording that used to live
here):

> «Если, чтобы прийти к цели, нам надо что-то и записывать в очки, изменять, то ты это должен делать, только
> должен продумывать, как возвращать это все к исходному варианту… Если нужно обходить подписи — то обходи.
> Мне нужен результат любыми методами, при которых у меня останутся рабочие очки, а не кирпич.»

That rule is about the owner's own goggles, so everything below is **for the maintainer's own test goggles only**
([whose goggles are these?](../AGENTS.md#whose-goggles-are-these)). For them the project boundary is **not** a
signature rule. It is one constraint plus a procedure:

1. **The goggles must survive.** No step may leave the device unbootable or its radio dead. Before any write we
   take an offline copy of the original and record its SHA-256, and we have a written restore command ready.
   `bootarea.img`, `cali/`, `env/` and the modem NVRAM are never written without such an offline copy first.
2. **Signature bypass is allowed, on those goggles only,** when it is the only way to reach the goal — including loading our own
   Sparrow2 firmware. It is a means, not a deliverable: we do not rewrite `/system`, and we do not run the
   reflash/OTP scripts (`burn_otp_sparrow2_0.sh`, `pro_sparrow2_0.sh`, `get_upload_sparrow2_0.sh`) without a
   recovery path in hand.
3. **Everything reversible is preferred.** Diagnostics and mode switches that live in RAM are free; flash writes
   need the copy-and-restore procedure above.

The practical consequence: the wall on the internal-radio route is **knowledge** — the private command contract
for putting Sparrow2 into analog reception — not a signing rule. On our own test goggles we may cross the signing
line if that is what it takes; we may not brick the device.

## Вывод: аналог через внутренний тракт — работает / не работает / что для этого нужно

**Статус на 2026-12-08 (GGL-P16 = PASS на наших очках): «ключ доступа» НАЙДЕН и РАБОТАЕТ — штатная
DUML-команда не нужна; аналог включается volatile ITCM-хуком на Sparrow2 AP + сырой I/Q по `usb0bulk10`
+ FM-CVBS демодом на хосте. Тестер поднял хук на НАШИХ Goggles 3 (`e3t_zv902`): гейт `omc_init` прошёл
(`0000a625` — адаптация не понадобилась), хук встал (`omc_hook ret=0`), `usb0bulk10` открыт, AP
зачислен как `2ca3:1020` USB3 5000 Mbps, L1C Band 4 расширен на 5470.5–5969.5 МГц, `PING→PONG`
(RXDFE/RFIC живы) — смена состояния радиомодуля доказана. 7 UI-модов загружено в `dji_glasses`,
отрендерен живой RF-спектр/водопад на 5805 МГц (`sdr-canvas.bin`, 120 кадров). Осталось для «живого
видео с дрона»: скан 47 каналов дал самый сильный сигнал на **5865 МГц (Band A1, −57 dBm)**, а не на
5805 — перенастроить зонд на 5865 (`--analog 5865`) и снять экран (GoPro/камера или `sdr-canvas.bin`
по ADB); если `cvbs=0` — уточнить канал и включён ли VTX у Андрея.**
Подробно + сырой вывод bringup: [recon/opendji-internal-sdr.md](recon/opendji-internal-sdr.md)
(метод LAP87/OpenDJI, MIT).

История до этого (07.12, GGL-P4/P5): штатными средствами — НЕ РАБОТАЛО; DUML-путь жив, но `-c 0x2f` оказалась
спариванием, а не переключением в аналог; GGL-P14 подтвердил: DUML-зонд `0x34`/`0x35`/`0x55` с permissive даёт
ноль смены состояния — штатная прошивка аналог игнорирует (как и говорил Rosiv). Барьер был не в доступе и не
в подписи, а в неизвестной команде — и она оказалась НЕ DUML-командой вовсе (см. выше).

### OpenDJI (2026-12-08): как именно включается аналог

LAP87/OpenDJI (MIT) — открытые исследования/моддинг для Goggles N3/G3. Их метод (детали и адреса — в
[recon/opendji-internal-sdr.md](recon/opendji-internal-sdr.md)):

1. Sparrow2 перезагружается в BootROM → Little Kernel fastboot (через `die_probe`, raw usbfs — обходит
   libusb-проблемы домена `su:s0`); LK-консоль — тот же `/dev/ttyS1`, что мы читаем.
2. 12 стоковых образов Sparrow2 стаджируются и **расшифровываются в RAM** аппаратными ключами die
   (это закрывает и наш тупик с `cp.img`: secure-world-ключ извлекать не нужно).
3. В свободный AP ITCM `0x00051000` грузится маленький хук (`s2_ap_hook_g3.bin`, ~4.7 KB) и патчится одно
   слово `do_system_init[omc_init]` → хук. гейт `omc_init` (ожидание `0000a625` @ `0x898` для fw 01.00.1400)
   безопасно abort-ит при несовпадении.
4. L1C Band 4 расширяется с 5725.5–5874.5 до полных **5470.5–5969.5 МГц** (все 48 analog-каналов).
5. Хук открывает **iface 10 (`usb0bulk10`)** для сырого I/Q (`CMD_IQ_STREAM_RAW`, 25.52 MB/s на G3);
   host-демон `s2_sdr_daemon` гонит FM-CVBS демодулятор (`fm_cvbs_demod.c`) и рисует NTSC/PAL
   (640×360 ARGB `sdr-canvas.bin`); оверлеи `analog-menu`/`sdr-view` (LD_PRELOAD) выводят на экран очков.
6. **100% volatile**: ноль записей во флеш, power-cycle = 100% сток. Откат — `CMD_RESTORE_DIGITAL` / power-cycle.

Команды хука: `CMD_TUNE_5G`, `CMD_SCAN_CH`, `CMD_IQ_CAPTURE`, `CMD_IQ_STREAM_RAW`, `CMD_IQ_DEMOD_S8`,
`CMD_RESTORE_DIGITAL`. Бинарники собраны у нас (arm-none-eabi-gcc 15.2.1 + clang 19.1.7) и лежат в vault
(`GGL-P15-opendji/sdr/`, SHA-256 в задаче GGL-P15).

### Что уже доказано на реальных очках (e3t_zv902, fw 01.00.1600, build 32055)

1. **Доступ есть.** Root-ADB по USB держится после обычных сеансов Goggles Link; `/vendor` смонтирован
   `ext4 ro`, но файлы радиомодуля `-rw-r--r-- root root`, то есть читаемы без записи. Сняты 7 образов
   (`cp.img l1c.img dsp.img ipc.bin bootarea.img ap.img rf_nvram.bin`), SHA-256 сошлись с очками (тест GGL-P2).
   Тест GGL-P3 снял остальные 5 файлов папки (`amt.bin cp_nvram.bin pwr.bin scp.img share_info.bin`) —
   SHA-256 совпали с GGL-P1, папка `/vendor/modem_firmware/sparrow2` прочитана целиком.
2. **Сырого сигнала в Android нет.** В `dji_sdrs_agent` / `dji_wlm` / `dji_amt` отсутствуют символы
   `iq`/`adc`/`spectrum`/`capture`; в `/sys/class` нет узлов `sdr`/`iq`/`rf`. Значит приём и оцифровка живут
   **внутри радиомодуля**, и наружу их надо командой, а не вызовом из userspace.
3. **Штатная прошивка аналог игнорирует.** С включённым аналоговым VTX консоль радиомодуля не изменилась:
   осталась цифра `mode: GND`, `cps: link0 search`. Готового «аналогового режима» в прошивке нет — приёмник
   нужно **переключать командой** (raw-RX), а не ждать.
4. **Шину мы умеем дёргать и читать ответы.**DUML-чтение `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c 0x2c
   544D190500000000` вернуло `Resp message len=28 … 53 70 61 72 72 6f 77` = ASCII **"Sparrow"**,
   `hw ver=0x8ccd0000`. Транспорт рабочий, это не гипотеза.
5. **Интерфейс захвата найден.** В консоли SDRUART виден `[LOCAL_CMD][capture][RX]local cmd: 0x8018`
   (периодически, в покое) и `0x8001` (однократно при смене состояния) — это и есть «ручки» приёма.
6. **Команды к сопроцессору срабатывают на переходе.** При подключении дрона: `cmd 0x091a set to cp ret 0`,
   а набор прыжков частот расширяется с 8–11 до 9,10,11,18,21,22,26,31,38 (индексы, не МГц). В покое новых
   команд нет → нужно ловить **смену состояния**, а не покой.
7. **Образы зашифрованы — открытого текста в них нет.** Офлайн-скан снятых образов
   (`tools/analyze_sparrow2/scan_images.py`, отчёт `docs/recon/sparrow2-strings-scan.md`): SHA-256 всех образов
   совпал с очками, но `ap.img`, `cp.img`, `dsp.img`, `l1c.img` и добавленный в GGL-P3 `scp.img` дают энтропию
   ≈8.0 и магию `IM*H` (0x494d2a48) — это зашифрованные/сжатые контейнеры DJI, поэтому строк
   `analog|NTSC|PAL|channel|freq|tune|rf_mode` в открытом виде там **принципиально нет**. Нерасшифрованы только
   `ipc.bin`, `rf_nvram.bin` и добавленные в GGL-P3 `amt.bin`, `cp_nvram.bin`, `pwr.bin`, `share_info.bin`
   (магия `SDRH`, энтропия 0.02–2.8) — это бинарные данные/калитровки, и в них тех же ключевых слов тоже нет.
   Итог: **вся папка радиомодуля просканирована (12/12 файлов), грепом команду найти нельзя** — её надо снимать
   живой командой или трассировкой (шаг 3 ниже).

### GGL-P4/P5 (07.12.2026): проба выполнена — команда оказалась спариванием, транспорт к радиомодулю жив

Тестер выполнил GGL-P4 (SELinux permissive + повтор пробы) и GGL-P5 (забор host-бинарников). Сырые выводы — в
vault-почте (`GGL-P4-out/`, `GGL-P5-out/`). Ключевое:

1. **SELinux-блокёр снят.** `busybox devmem 0x17b6648 32` показал `0x01000100` (шаблон toolya), poke байта
   `selinux_state` отработал (`poked 0x17b6648`). Лок-файл `/tmp/dji_mb_ctrl_*.flock` больше не блокирует —
   в отличие от GGL-P3, команда теперь реально уходит на шину.
2. **Транспорт к радиомодулю доказан.** Опорная команда `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c 0x2c
   544D190500000000` → `to machine 0 host 0e00 … Resp len=28 … 53 70 61 72 72 6f 77` = **«Sparrow»**, hw ver
   `cd 8c` (= `0x8ccd`), `EXIT=0`. host `0x0e00` = **pigeon** = Sparrow2 (в `dji.json`: `pigeon` → host 14).
3. **Проба аналога выполнена, реальный ответ очков — `-1002`.** Обе версии (`-c 0x2f -1 0x01` и `-1 0x00`):
   `to machine 0 host 0900, msg_id: 0006002f … duss_event_send_sync_v2() error: -1002 … EXIT=255`.
4. **ГЛАВНОЕ: `-c 0x2f` — это команда спаривания, а не переключения в аналог.** В бинарнике `dji_sdrs_agent`
   (sha256 `d803984d…`, забран в GGL-P5) строка `dji_mb_ctrl -S test -R diag -g 9 -t 0 -s 6 -c 0x2f -1 0x01`
   лежит в разделе `src/sa_pair.c` рядом со `shtl_pair: start pairing` (единственный xref — функция ~`0x20eac`).
   Адресация из вывода: host = `-g`<<8, msg_id = (`-s`<<16)|`-c`. Проба (`-g 9`) ушла в host **`0x0900`** — это
   **peer-хост** (дрон), а не pigeon (`0x0e00`). В `dji.json` map host-ов: `pigeon`=14, `wm169`=8,
   `remote_control`=13; host 9 — динамический peer. Рядом в строках есть `[multi_type]:recv a empty peer host!`.
   Без подключённого дрона peer-хост пуст → `-1002` (нет ответа) — это **ожидаемо** и не говорит ни «за», ни
   «против» аналога. Вывод: цель-проба `-c 0x2f` подтверждает лишь живость командного пути, но **не** является
   той командой, что переводит радиотракт в приём аналога.
5. **Скрипты DJI не содержат аналоговой команды.** Забранные в GGL-P5 тесты (`test_sparrow2_link.sh`,
   `test_sparrow2_hw_ver.sh`, `test_sparrow2_tsync.sh`, `test_reset_s2_link.sh`, `test_rf.sh`) используют только:
   `-c 0x2c` (board id), `-c 0x55` (link-test, фрейминг sdr_shell: payload `00640005…`), `-c ad` (GFSK UART4),
   `-s 0 -c 01` (ping/загрузка S2) и анализ лога SDRUART. **Ни одной команды RF-тюнинга/аналога** — это
   подтверждает вывод Rosiv: команда аналога живёт в зашифрованном образе Sparrow2, а не в userspace/скриптах.
6. **Правильный путь к консоли радиомодуля** (из `test_rf.sh`): `/blackbox/flightNNNN/sdrs/SDRUART-*.log`, где
   `NNNN` — из `/blackbox/flight_latest`, а номер файла — из `/blackbox/flightNNNN/sdrs/idx/SDRUART_latest`.
   Прямой глоб `flight*/sdrs/SDUART-*.log` в GGL-P4 не сработал — нужен этот индексный путь.

### Что мешает прямо сейчас

- Логика захвата и настройки живёт в **зашифрованном** образе радиомодуля (`bootarea.img` / cmpu-blob);
  в читаемом userspace её нет, а «безопасные» скрипты прошивки её не отдают.
- Текстовая оболочка радиомодуля (`sdr_shell`, cmd 0x55) молчит: всегда `error -1002`.
- Фабричный RF-тест `dji_amt` закрыт: `mp_state=production`, `secure_debug=0`.
- **SELinux-блокёр с лок-файлом СНЯТ (GGL-P4, 07.12.2026).** Сессионный permissive-poke через `busybox devmem`
  сработал (`poked 0x17b6648`), и команды теперь реально уходят на шину (опорная `-c 0x2c` вернула «Sparrow»).
  Текущее состояние — уже не «команда не запускается» (как в GGL-P3, где всё падало на
  `/tmp/dji_mb_ctrl_*.flock: Permission denied`), а: проба `-c 0x2f` уходит в **peer-хост `0x0900`** и получает
  `-1002` (нет ответа, потому что дрон не подключён) — это ожидаемо для команды спаривания. Настоящий блокер
  сместился на уровень знания: **команда перевода Sparrow2 в приём аналога всё ещё неизвестна** — она в
  зашифрованном образе, а `-c 0x2f`, как установлено в GGL-P4/P5, таковой не является.
- Лог консоли радиомодуля SDRUART по пути `/blackbox/flight*/sdrs/` на этом запуске не найден (пусто);
  03.12.2026 он был виден как `/blackbox/flight0153/sdrs/SDRUART-*.log` — путь надо перепроверить (GGL-P4).

### Что для этого нужно (порядок шагов)

1. **Активная команда отправлена (GGL-P4) — результат `-1002`, и команда оказалась спариванием** (см. раздел
   GGL-P4/P5, пункт 4). Разрешение Андрея получено (07.12.2026: «можно слать эту команду моим очкам, цели дальше»).
   Командный путь жив (транспорт к pigeon доказан), но `-c 0x2f` — не переключение в аналог, а peer-команда
   спаривания. **Следующий шаг к настоящей аналоговой команде:** frida-трассировка `write`/`ioctl` к дескриптору CP
   с диффом по переходам состояний (загрузка / подключение дрона / смена канала / потеря сигнала) — рекомендация
   Rosiv «do first»; либо подключить дрон и снять консоль SDRUART правильным путём (`idx/SDRUART_latest`).
2. **Офлайн-скан снятых образов — ВЫПОЛНЕН, папка прочитана целиком** (`docs/recon/sparrow2-strings-scan.md`):
   SHA-256 всех 12 образов совпал с очками, но пять контейнеров (`ap/cp/dsp/l1c/scp`) зашифрованы (энтропия
   ≈8.0), открытого текста `analog/freq/tune/rf_mode` нет ни в одном. Значит греп по образам команду не даёт —
   переходим к шагу 3.
3. **Если образов недостаточно — frida-трассировка** `write`/`ioctl` к дескриптору CP с диффом по
   загрузке / подключению / смене канала / потере сигнала (задача GGL-P3).
4. **Только если и это не даст команду — обход подписи** и своя прошивка Sparrow2. По правилу проекта это
   разрешено только на собственных испытательных очках автора ([AGENTS.md](../AGENTS.md#whose-goggles-are-these));
   тогда обязательны офлайн-копия оригинала, SHA-256 и готовый план возврата.

### Состояние очков после тестов

**Ничего не записывалось.** Все выполненные команды — чтения (`getprop`, `ls`, `df`, `sha256sum`, `adb pull`,
`which`, `mount`, `ps`). GGL-P3 зафиксировал состояние до и после: root жив (`uid=0`), `/vendor` по-прежнему
`ext4 ro`. Единственное изменение среды — root-ADB, оно живёт в памяти и исчезает при выключении очков.
Отдельной команды возврата не требуется; `/system` не тронут, `/vendor` смонтирован read-only.

### Состояние репозитория (снимок 2026-12-07 14:41)

```
$ git ls-remote origin recon/phase1-goggles3 main
83d2c38c9ba66d327ecec65d1692734481720fbd        refs/heads/main
8fea05333a0fd8de61ac2a9e150e87f4582fd418        refs/heads/recon/phase1-goggles3
```

`main` не тронут (`83d2c38`); вся работа — в ветке `recon/phase1-goggles3` (HEAD `8fea053`).

## What we build

- **Phase 1 — read-only recon (`tools/recon/`).** Using the existing temporary root, read SoC/transceiver/bus,
  kernel drivers, `/dev`, and the presence/metadata of modem firmware, and determine whether any authorized
  raw-I/Q or unsigned-microcode path exists. No writes. This answers the make-or-break question with evidence
  instead of hope. See [ROADMAP.md](ROADMAP.md).
- **Phase 2 — FM/NTSC software demodulator (`demod/`).** The signal→picture core (FM discriminator / PLL, NTSC
  sync + line decode, luma/chroma). Pure software, testable on recorded I/Q, useful regardless of the source. If
  Phase 1 finds an authorized I/Q channel, this slots straight in.
- **Fallback (documented, for whoever wants it).** Feed analog into the existing Goggles Link bridge via a small
  external USB analog receiver + low-latency capture (no device modification). A working open implementation exists:
  analog quad → RTL8822B USB WiFi dongle → `kp_live` SDR RX → H.264 ultrafast/zerolatency → tinkerglass "PC Display"
  bridge → goggles as a USB monitor, measured **46.6 ms median glass-to-glass**. The owner has set this aside as a
  "software-only" goal — and it is roughly 2× the latency of the internal route — so it lives here as a path for
  contributors (and as our test harness), not the main line.

## Latency notes

The latency yardstick we use is recorded in
[sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md):
Goggles 3 + Visor Analog ≈ 20 ms average (8–12 ms lows); Goggles 3 + O4 Pro Race ≈ 19 ms; analog goggles class
16–30 ms (SkyZone 04X Pro ≈ 16 ms); the external USB-bridge fallback ≈ 46.6 ms. All are **third-party numbers using
the half-frame method and are not verified by us**; camera latency inflates absolute values (the Ratel 2 camera adds
~40 ms of the total in some chains). Consequence for planning: the internal (software) route is the only one that
lands inside the analog-goggles latency class, which is why it is the main line. Any latency claim in this repo must
come with how it was measured.

## Sources

- [sources/2026-12-06-analog-architecture-comparison.md](sources/2026-12-06-analog-architecture-comparison.md) —
  the layer map (host SoC, Sparrow2 radio, DUML control surface) and route comparison this document builds on.
- [sources/2026-12-06-gemini-research-digest.md](sources/2026-12-06-gemini-research-digest.md) — research digest.
- [sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md) —
  public research of 2026-12-06: the released Visor Analog plugin, the latency comparison table, device-access
  evidence from real goggles, the working external-dongle route, and corrections to earlier claims in this file.
- Community research and demos referenced above (Visor discussion; `goggles-bridge`, `dji-goggles3-display-unit`,
  `toolya`, `shramko-goggles-link`) and the FCC filing for `SS3-TKGS323`. Where a claim is an inference, it says so.
