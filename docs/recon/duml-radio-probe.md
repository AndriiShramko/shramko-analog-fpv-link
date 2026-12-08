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

## GGL-P8 РЕЗУЛЬТАТ: живая карта команд радиомодуля (cmd_set 0x09 @ 0x0e)

`idscan 0e 09 00 ff` (пустой payload) — радиомодуль ответил на cmd_id:
`00, 09, 0d, 15, 1a, 27, 28, 2f, 39, 45, 5c, 80, 89, 94, a4, a5, a7, b8, ec, ee, f1`
+ `2c` (hw-ver «Sparrow»). Сопоставление с таблицей диссектора:

- **Ответили (документированные):** `0x09` Sweep Freq Set→`00`, `0x0d` VT Config
  Set→`00`, `0x15` Max Video BW→`00`, `0x27` SDR Debug/Assistant Write→`fe`,
  `0x28` SDR Start Log Set→`fe`, `0x2f` SDR Link Test→`00`, `0x39` Liveview Config
  Set→`00`, `0x2c` Amt Process→«Sparrow».
- `0x1a`→`00` — CP-команда «set to cp» (Rosiv), в таблице диссектора её нет.
- **НЕ ответили** (на пустой payload): `0x06`/`0x07` (HW Reg AD9363 — это
  Lightbridge дронов, **не Sparrow2, отброшены**); `0x34` Liveview Mode Set и
  `0x55` sdr_shell — требуют payload.
- **Не документированы в диссекторе** (вероятно Sparrow2-специфичные): `0x45`
  (10 байт `01 00 02 00 00 00 00 00 00 00`), `0x89` (`16 00 00 16`), `0x5c` (`00 00`),
  `0x80`/`0xb8`/`0xec`/`0xee` (`01`), `0x94`/`0xa5`/`0xa7`/`0xf1` (`00`), `0xa4` (`00 00`).
- Пробы `0x07` (HW Reg Read) и `0x0c` (VT Config) на `0x0e` ответа не дали — только
  heartbeat glass «ZV902» (set=00 id=81, sender=bc). Подтверждает: HW Reg — не Sparrow2.

## План зонда (GGL-P9 — следующая задача тестеру)

1. **Консоль SDRUART по TCP 8902** (RNDIS, host 192.168.2.1, без adb) — «окно в
   радиомодуль» (Rosiv: `mode: GND`, `[LOCAL_CMD][capture][RX] 0x8018`, `cmd 0x091a
   set to cp`). RNDIS-сеть поднята («Ethernet 4», DJI VID_2CA3).
2. **sdr_shell-текст** (cmd_set `0x09`, cmd_id `0x55`, payload `00640018`+«help\r») —
   проверить, слушает ли S2 CLI (Rosiv: молчал через dji_mb_ctrl;_iface 4 — другой транспорт).
3. **Прицельный зонд кандидатов аналога с payload** (одновременно с захватом консоли):
   `0x34` Liveview Mode Set (00/01), `0x09` Sweep Freq Set (08/09).

## GGL-P9/P10/P11: консоль, adb-root, скан прошивки — аналога в открытой прошивке нет

**GGL-P9 (консоль + зонд).** Консоль SDRUART по TCP 8902 — **недоступна**: на
тестере нет прав админа на статик-IP (192.168.2.2), остался APIPA 169.254.x →
маршрута к 192.168.2.1 нет. DUML-зонд по iface 4 отработал: `0x2c`→«Sparrow»,
`0x09`→`00`; кандидаты аналога `0x34` (Liveview Mode Set) и `0x55` (sdr_shell)
**промолчали** даже с payload.

**GGL-P10 (adb-root через DUML — прорыв).** adb включается из boot-режима **одним
DUML-пакетом** `duml_dial.py once 01 1b 2a 07 64 40` (cmd_set `0x07`/`0x64`,
payload `01`, sender `0x2a`, receiver `0x1b`, attr `0x40`) — **без админа на ПК**.
Гаджет → `acm,adb`, root (`uid=0`, `u:r:su:s0`). Консоль модема `/dev/ttyS1`
читается — живой лог SDRAP: `mode: GND`, `gfsk cfg`, `sdr_band:2`,
`cp_role=2 conn_state=0 sdr state=6`, `LOCAL_CMD 0x8018`. Радио в простое (GND,
дрона нет).

**GGL-P11 (скан прошивки + ttyS1).** Строки нешифрованной прошивки Sparrow2
(l1c.img 644 КБ, dsp.img, scp.img, ap.img) по ключам
`analog|demod|fmrx|cvbs|ntsc|pal|composite|fm|tuner` — **ноль осмысленных
совпадений** (4 случайных байтовых комбинации в l1c). ttyS1 — **только на вывод**
(запись `help` → пусто, эхо/промпта нет). Персоналии (wa520/za530_pro/wm1695) —
полные наборы прошивки вариантов железа, не режимы радио.

**Вывод.** В открытой части прошивки Sparrow2 FM/аналогового демодулятора нет.
«Ключ доступа» — в зашифрованном `cp.img` (IM*H v2, ключ в secure-world/bootrom)
либо в живых командах радиомодуля.

**Софт-онли разворот (решение Андрея, 07.12).** Никаких внешних донглов и
«запасных путей» через железо; не пишем Visor (коммерческий проект, конфликт
интересов — мы open source, разрабатываем отдельно). Разблокировку ищем сами,
только софтом внутри очков.

**GGL-P12 РЕЗУЛЬТАТ (recon в acm,adb+root).** Критично: **`dji_sdrs_agent` НЕ
запущен** в acm,adb (pidof/ps пусто; вариантов имени нет) — поэтому 0x34/0x55 в
GGL-P9 промолчали (мёртв респондер, а не «команд нет»). Модем жив (ttyS1 стримит
SDRAP: `mode: GND`, `sdr_band:2`, `cp_role=2`, `conn_state=0`, `sdr state=6`), но
host-агент, который грузит/переключает персоналити, в этом режиме не поднят.
OS = Linux 5.4.123-rt59 PREEMPT_RT aarch64. Радиоконфиги (`/system/etc`,
`/vendor/etc`) по `analog|demod|tuner|fm|5.8` — пусто; `gfsk_agent_cfg.json` =
только 2.4 ГГц GFSK-канал управления (center 2467 МГц, bw 16) + service_type GND
+ product_type ZV902 + spi `/dev/master_nrf52810_rx`. Активная персоналити модема
(nvram `pigeon_current_type`) = `za530_pro`. Аналогового пути нет ни в одном
конфиге.

**GGL-P13 РЕЗУЛЬТАТ (PARTIAL).** Запуск агента — PASS: `start dji_sdrs_agent`
(init ctl, бинарник `/system/bin/dji_sdrs_agent`, старт из `/system/etc/init/init.boot.rc`)
→ `init.svc.dji_sdrs_agent=running`. Живое состояние с ttyS1 — PASS:
`hw ver=0x8ccd0000, cp_role=2, conn_state=0, sdr state=6, sdr_band=2`.
Активный зонд — BLOCKED: `dji_mb_ctrl`/`duss_shell` не могут инициализировать
DUSS-шину — `lock_client:126: Unable to open file '/tmp/dji_mb_ctrl_*.flock'!
Permission denied` → `Create route table fail! -1001`. Домен шелла `u:r:su:s0`,
SELinux enforcing, из него не пишется ни один tmpfs (/tmp, /dev, /data/local/tmp),
даже `getenforce` → Permission denied. Все 8 проб (0x34/0x55 × 00–03) на шину не
ушли; состояние до/после идентично (нечего сравнивать). `logcat` на сборке нет;
`pidof`/`ps` из su:s0 не видят процессы чужого домена. Агент возвращён в stopped.

**Текущая стратегия (GGL-P14).** Блокер — SELinux-клэмп на flock в /tmp, а не
радио. Device-reference §10.6 (проверено на этой же модели): permissive разблокирует
под su `/tmp`, `/dev`, `/proc/sysrq-trigger`. Permissive берётся НЕ через setenforce
(отбит под su:s0), а записью байта 0x00 в физ. адрес `selinux_state+1` через
`busybox devmem`; адрес выводится из kdump-дампа THIS-прошивки
(`kallsyms_from_dump.py`, §10.3–10.5), действует сразу без перезагрузки, откат —
байт 0x01 обратно или power-off. GGL-P14: kdump → kallsyms → проверка структуры
(статус-слово `0x01000100`, pointers +16/+24 = selinux_avc/ss) → permissive →
sanity шины (`0x2c`→«Sparrow») → живой зонд `0x34`/`0x35`/`0x55` × payload 00–03 ×
target_idx 0/1/7 (hdvt/pigeon/wlm) с наблюдением ttyS1 до/после. Ноль изменений →
эмпирическое «строго цифровой OcuSync». Расшифровку `cp.img` по-прежнему отложить.

## Rosiv-analog-rx — prior-art (refs/Rosiv-analog-rx/PLAN.md)

Почти полный RE аналогового RX на Sparrow2 / Goggles 3 (fw 32055, 2026-12-03).
Подтверждает и уточняет нашу стратегию:

- Permissive через `busybox devmem` poke `selinux_state` (у toolya есть готовый
  session-toggle) — с ним `dji_mb_ctrl`/`sdr_shell` работают из ADB. Подтверждённая
  команда: `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c 0x2c 544D190500000000`
  → «Sparrow» (host `0x0e00`, sdr_agent).
- **0x55 (sdr_shell текстовый CLI) мёртв** — `error -1002` (нет ответа) даже с
  permissive. Лёгкий путь закрыт, только бинарный DUML.
- **Штатная прошивка слепа к аналогу**: аналоговый VTX не вызвал вообще никакой
  реакции (осталась в цифровом GND-поиске). Аналоговый RX нужно *скомандовать*
  (raw-RX mode), а не ждать.
- **Tune/capture-логика — в зашифрованном CP-образе** (bootarea.img/cmpu), не в
  userspace-бинарях (`dji_sdrs_agent`/`dji_wlm`/`dji_amt` лишь форвардят opaque
  payload на шину).
- **LOCAL_CMD `0x8018`** = живой RX-capture (периодический), **`0x8001`** = RX
  init/config (на connect) — control surface радио, самый перспективный lead к raw
  IQ. CP-команда `0x091a` срабатывает на переходах линка.
- Пути Rosiv: (1) frida-трасс CP-команд на переходах (boot/link/channel-change),
  (2) поиск sample-buffer (mmap/ioctl), (3) расшифровка прошивки (ключ в
  bootrom/secure-world), (4) спросить авторов (grom-labs/toolya, kepyur/tinkerglass
  — НЕ Visor).

## cp.img-расшифровка — негативный результат (путь b, этот раунд)

o-gs инструмент `dji_imah_fwsig.py` (IM*H un-signer/decryptor; поставил
pycryptodome) разобрал заголовок cp.img: enc_key=`TBIE`, auth_key=`PRAK`, type
`TBLD`, payload 508672 Б, чанки `BLLK`+`CP2`. Контрольная сумма контейнера
совпала, но **ни один из 6 опубликованных ключей TBIE (2018–2021) не дешифрует в
plain_cksum `0xFEC70F3C`** — каждый даёт разное неверное значение. Вывод: ключ
новее опубликованных (прошивка Goggles 3 — дек 2026) либо в secure-world/bootrom.
Путь (b) через известные ключи — тупик; оценка Rosiv подтверждена.

## GGL-P14 РЕЗУЛЬТАТ (PASS) — шина жива, но DUML-зонд: ноль

GGL-P14 (тестер, 07.12 23:48): FAST PATH permissive сработал — `devmem 0x17b6648 32` = `0x01000100`
(прошивка не изменилась с GGL-P4), poke `devmem 0x17b6649 8 0x00` → `getenforce` = Permissive,
enforce=0. kdump не понадобился. Шина ожила: `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c 0x2c
544D190500000000` → «Sparrow» (hw 0x8ccd), EXIT=0. 36 живых проб (t=0/1/7 × 0x34/0x35/0x55 ×
payload 00–03) дошли до шины: t=0 (hdvt 0e00) → все `-1002`; t=1 (pigeon 0e01) → все `-1007`;
t=7 (wlm 0e07) → все `Resp len=1 data: e0` (фикс-байт). Состояние ttyS1 ДО=ПОСЛЕ идентично
(`cp_role=2 conn_state=0 sdr state=6 sdr_band:2 mode: GND`) — ноль смены состояния. Откат:
enforcing восстановлен. Вывод: DUML-путь зонда полностью рабочий, но штатная прошивка не реагирует
на 0x34/0x35/0x55 — как и ожидалось по Rosiv (сток слеп к аналогу).

## Разворот стратегии — OpenDJI есть ключ доступа (08.12)

Andrei передал LAP87/OpenDJI (MIT) — полный внутренний Sparrow2 SDR-стек для Goggles N3/G3,
live-проверенный на G3 build 32055 (= наш build) с реального 5805 MHz NTSC VTX. Метод и детали —
в [`opendji-internal-sdr.md`](opendji-internal-sdr.md). Ключевое:
- Аналог — НЕ DUML-команда, а ITCM-hook на Sparrow2 AP (Cortex-M7, `0x00051000`) + сырой I/Q по
  `usb0bulk10` (iface 10) + FM-CVBS демод на хосте → NTSC/PAL на экран очков (`analog-menu`/`sdr-view`).
- OpenDJI закрывает и наш тупик cp.img (путь b): все 6 образов Sparrow2 расшифровываются в RAM через
  LK fastboot (аппаратные ключи die) — secure-world-ключ извлекать не нужно.
- Их G3-профиль применим к нам: build 32055 совпадает, размеры образов байт-в-байт; рантайм-гейт
  `omc_init` (expected `0000a625` @ `0x898`) это проверит.

Следующий шаг (тестер): собрать бинарники OpenDJI (`sdr/build.sh`: arm-none-eabi-gcc + clang) →
`odji_analog_start.sh` на наших очках → omc-гейт → VTX (Андрей) → аналоговое видео на экран → GoPro.
Frida-трасс (a) и вопрос в комьюнити (c) — в запас, основной путь теперь OpenDJI.

## Безопасность

Зонд — только чтение/DUML-запросы по iface 4. Записи во флеш нет. Очки не
перезагружаются, adb не включается (boot-конфиг сохраняется). Radio-команды
пишут только в RAM радиомодуля (сброс при выключении). Перезагрузка очков —
единственная «дорогая» операция, по правилам проекта.