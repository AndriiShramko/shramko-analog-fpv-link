# DUML-зонд радиомодуля Sparrow2 через USB bulk iface 4 (без adb)

Дата: 2026-12-07. Источник: `wdunn001/dji-goggles3-device-reference` (клон в
`refs/wdunn001-device-ref`) + собственные зонды GGL-P6/P7.

## Зачем это здесь

Цель — найти конкретную команду перевода Sparrow2 в приём аналога 5.8 ГГц.
Офлайн-анализ зашёл в тупик (см. ниже «cp.img — тулуп»), поэтому командный
контракт надо снимать **живым DUML-зондом** по USB bulk interface 4, минуя
adb и SELinux-лок-файл `dji_mb_ctrl` (который ломал GGL-P3).

## Ключевые факты об очках (e3t_zv902)

- **Два wzаимноисключающих USB-режима** (из `setup_usb.sh` + DEVICE-REFERENCE §9/§11):
  - boot-конфиг `rndis,mass_storage,bulk,acm` — **есть** USB bulk iface 4 (DUML pipe,
    EP OUT `0x04` / IN `0x85`), но **adb выключен** (adbd не стартует);
  - `acm,adb` — **есть** adb (root, `u:r:su:s0`), но DUML bulk iface 4 **исчезает**.
  - Переключение: hardware power off ~5 с, или `echo b > /proc/sysrq-trigger`
    (нужен SELinux permissive). `adb reboot` **не работает** (init игнорирует).
- В GGL-P6 тестер зафиксировал очки именно в boot-конфиге (RNDIS «Ethernet 4» Up +
  mass_storage + MI03–MI07 как libusb-win32) → **iface 4 доступен, adb не нужен**.
- **Включение adb одним DUML-пакетом** (из boot-конфига):
  `python duml_dial.py once 01 1b 2a 07 64 40` (cmd_set `0x07`, cmd_id `0x64`,
  payload `01`, sender `0x2a`, receiver `0x1b`, attr `0x40`) → gadget станет
  `acm,adb`, iface 4 при этом отвалится до перезагрузки.
- **pigeon = host 14** (`dji.json`: `{"name":"pigeon","host":14,"index":1}`;
  `hdvt` = host 14 idx 0, `wlm` = host 14 idx 7). Опорная команда hw-version
  `dji_mb_ctrl -g 14 -t 0 -s 9 -c 0x2c 544D190500000000` → host `0x0e00`,
  ответ «Sparrow» (GGL-P4).
- **Консоль модема** = `/dev/ttyS1`, зеркалируется в blackbox SDR-логи
  (`/blackbox/flightNNNN/sdrs/SDRUART-*.log` через `idx/SDRUART_latest`).
  Также `dji_sdrs_agent` стримит DA-лог по **TCP 8902** (RNDIS-сеть,
  host `192.168.2.1` ↔ тестер `192.168.2.2`, без DHCP).

## Инструмент: duml_dial.py (wdunn001)

PC-side DUML v1 dialer через USB bulk iface 4 (pyusb, либо `usb0link.py` →
`libusb0.dll` от DJI Assistant 2 / libusb-win32). На Windows при libusb-win32
фильтре на MI03–MI07 нужен `libusb0.dll` (путь через `LIBUSB0_DLL`).
Режимы: `once`, `send`, `hello`, `addrsweep <cmd_set> <cmd_id> [payload] [lo] [hi]`,
`idscan <recv> <cmd_set> <lo> <hi>`, `probeall`, `sweep`, `listen`, `batch`.
DUML-кадр: `SOF 0x55 | len|ver | crc8 | sender | receiver | seq(2) | flags | cmd_set | cmd_id | payload | crc16`.
sender/receiver = `(module_type & 0x1f) | (index << 5)` — это **другое** пространство
нумерации, чем `cmd_set`/`cmd_id` и чем host-адрес шины (`0x0e00`). Типичный sender ПК = `0x2a`.

## Таблица командных сетов (из DEVICE-REFERENCE §8.4)

`0x00` General · `0x01` Special · `0x02` Camera · `0x03` Flight Control ·
`0x04` Gimbal · `0x06` Remote Control · `0x07` Wi-Fi · `0x08` DM36x ·
**`0x09` HD Link** · `0x0a` Vision · `0x0b` Simulator · `0x0d` Battery ·
`0x11` ADSB · `0x12` BVision · `0x15` Glass.

Известные id: `0x00/0x01` Version Inquiry, `0x00/0x0b` Reboot Chip,
`0x07/0x64` enable-ADB, `0x09/0x2c` hw-version («Sparrow»), `0x09/0x1a` CP-команда
(при подключении дрона, Rosiv), локальные capture-команды `0x8018`/`0x8001` (консоль SDRUART).
Пер-id имена для многих сетов — в публичных Wireshark-диссекторах `o-gs/dji-firmware-tools`.

**Важно:** `-c 0x2f` (cmd_set `0x06` Remote Control) из прошлой цели — команда
**спаривания** (`sa_pair.c`, peer-хост `0x0900`), а не аналогового тюнинга (см. FEASIBILITY «Вывод», GGL-P4/P5 п.4).

## cmd_set 0x09 (HD Link) — таблица команд из диссектора o-gs

Источник: `o-gs/dji-firmware-tools` → `comm_dissector/wireshark/dji-dumlv1-proto.lua`,
таблица `HD_LINK_UART_CMD_TEXT`. **Совпадение с Goggles 3 подтверждено:** опорная
команда `-s 9 -c 0x2c 544D190500000000` → «Sparrow» = `[0x2c] = 'HDLnk SDR Amt Process'`.
Значит этот сет — рабочая карта радиокманд Sparrow2.

Кандидаты на перевод радиотракта в аналог / RF-тюнинг (cmd_set `0x09`):

| cmd_id | Имя (из диссектора) | Зачем кандидат |
|---|---|---|
| `0x06` | TCX Hardware Reg **Write** (register in AD9363) | прямая запись регистра RF-трансивера (частота/режим) |
| `0x07` | TCX Hardware Reg **Read** (from AD9363) | чтение регистра RF-трансивера |
| `0x09` | Sweep Frequency **Set** (Req Freq Energy) | установка частоты / запрос энергии спектра |
| `0x0a` | Sweep Frequency Get/Push | чтение энергии спектра (поиск сигнала) |
| `0x12` | Factory Test **Set** (Set Transceiver Config to test) | фиксированная конфигурация трансивера |
| `0x13` | Factory Test Get | чтение factory-теста |
| `0x26` | SDR Debug/Assistant **Read** | произвольное чтение SDR |
| `0x27` | SDR Debug/Assistant **Write** | произвольная запись SDR |
| `0x31` | SDR Scan Freq Cfg | сканирование частот |
| `0x34` | **SDR Liveview Mode Set** (Image Transmission Mode Set) | смена режима передачи (кандидат на «analog mode») |
| `0x35` | SDR Liveview Mode Get | чтение режима |
| `0x39` | SDR Config Info Set | конфиг SDR |
| `0x3a` | Dl Freq Energy Push (SDR Nf Params) | шумовой порог / энергия вниз |

Полная таблица сета 0x09 (0x01…0x72) — в диссекторе; здесь только RF-релевантные.
**План:** после GGL-P7 (receiver-адрес радиомодуля) — `idscan <recv> 09 00 ff`
отобразит, какие из этих cmd_id реально отвечают на очках, и payload-формат
(диссектор `hd_link_write_hardware_reg_dissector` и соседние дают структуру:
reg_addr uint16 + reg_val uint8 для 0x06/0x07). Кандидат №1 на аналог — `0x34`
(Liveview Mode Set) и/или `0x06` (Hardware Reg Write в RF-трансивер).

## cp.img — тулуп (офлайн-расшифровка)

`cp.img` (509312 B) — контейнер DJI `IM*H` v2: магия `IM*H`, теги секций
`cp`/`TBLD`/`BLLK`/`CP2`, префикс `PRAKTBIE`+2 байта на образ. Payload (от 640 B)
**сильно зашифрован**: 31792 блока по 16 байт — все уникальны (0 повторов → не ECB,
значит AES-CBC/CTR или потоковой шифр), энтропия ≈8.0, ключа в заголовке нет.
Ключ — в secure-world/bootrom (Unisoc), как писал Rosiv. **Офлайн-расшифровка
cp.img отложена** как тулуп; путь к команде — живой DUML-зонд.

## GGL-P7 РЕЗУЛЬТАТ: receiver радиомодуля = `0x0e` (iface 4, без adb)

Тестер выполнил GGL-P7 (07.12 16:16–16:19; libusb0.dll из DJI Assistant, pyusb 1.2.1,
adb не использовался, записей на очки нет):

- `hello` → `set=00 id=01 sender=bc` ACK от glass `0xbc` — DUML-линк по iface 4 жив.
- `addrsweep 09 2c 544D190500000000` → **только receiver `0x0e`** дал содержательный
  ответ: `len=28 54 4d 1a 05 14 … cd 8c 53 70 61 72 72 6f 77` = «Sparrow» + hw ver
  `0x8ccd`. Остальные ответившие (0a, 2a, 4a, 4f, 6a, aa, e7) — эхо запроса (len 8).
  **Значит receiver-адрес радиомодуля Sparrow2 = `0x0e`** (= host 14 / pigeon из
  dji.json; совпадает с `dji_mb_ctrl -g 14` → host `0x0e00` из GGL-P4).
- `listen 10000` → glass (0xbc) периодически пушит identity «ZV902» (set=00 id=81).

**Прорыв:** теперь в Sparrow2 можно слать DUML-команды напрямую (receiver `0x0e`)
через USB bulk iface 4 — **без adb, без SELinux, без лок-файла `dji_mb_ctrl`**.
Вся поверхность cmd_set `0x09` (HD Link) доступна для зонда.

## Payload-структуры cmd_set 0x09 (из диссектора o-gs `dji-dumlv1-proto.lua`)

- `0x06` HDLnk HW Reg **Write**: request = `reg_addr`(uint16 LE) + `reg_val`(uint8)
  = 3 байта; response = status-байт. Регистр — «within AD9363, FPGA or special
  value recognized by Lightbridge MCU».
- `0x07` HDLnk HW Reg **Read**: request = `reg_addr`(uint16 LE) = 2 байта;
  response = `reg_val`(uint8).
- `0x0c` HDLnk VT Config Info Get/Push: response = channel, unknown, is_auto,
  is_master, mcs, single_or_double, band_width_percent, working_freq, …
- `0x09`/`0x0a` Sweep Frequency Set / Freq Energy Push: response = 32 байта
  энергии спектра.

## План зонда (GGL-P8 — следующая задача тестеру)

1. `idscan 0e 09 00 ff` — отобразить все cmd_id сета `0x09` (HD Link), которые
   отвечают на receiver `0x0e` → живая карта команд радиомодуля.
2. `listen` вокруг скана — unsolicited-кадры (статус радиомодуля).
3. По карте — прицельный зонд кандидатов аналога (`0x34` Liveview Mode Set,
   `0x06`/`0x07` HW Reg, `0x09` Sweep Freq, `0x12` Factory Test, `0x26`/`0x27`
   SDR Debug Read/Write) с их payload; параллельно консоль SDRUART (TCP 8902 /
   `/blackbox/.../sdrs/`) вокруг переходов.

## Безопасность

Зонд — только чтение/DUML-запросы по iface 4. Записи во флеш нет. Очки не
перезагружаются, adb не включается (boot-конфиг сохраняется). Radio-команды
пишут только в RAM радиомодуля (сброс при выключении). Перезагрузка очков —
единственная «дорогая» операция, по правилам проекта.