# T1 — живой тест на очках DJI Goggles 3

**Эта страница только для собственных тестовых очков мейнтейнера**; на какие очки что можно записывать: [AGENTS.md, «Whose goggles are these?»](../AGENTS.md#whose-goggles-are-these).

Цель: проверить, что на **твоих** очках работает весь тракт: радиохук OpenDJI
встаёт в RAM, сырой I/Q идёт по USB 3.0 на Linux-сторону очков, демон с
декодером `cvbs_snap` рисует картинку аналогового видео на экране.

Всё volatile: хук живёт в RAM радиоядра Sparrow2, файлы — в
`/data/local/tmp/odji/`. Перезагрузка очков = стоковое поведение. Ноль записей
во флеш.

## Что нужно

- Ноутбук с `adb` (в PATH или полный путь к `adb.exe`).
- DJI Goggles 3, заряженные, включённые, подключённые к ноутбуку USB-кабелем.
- Аналоговый дрон или VTX на 5.8 ГГц (NTSC), включённый рядом с очками.
  Канал и частоту уточнить у владельца (в прошлый раз это был R1 5658 МГц,
  но самый сильный сигнал на наших очках дал 5865 МГц).
- Артефакты OpenDJI: папка `GGL-P15-opendji/` из vault-почты тестера
  (`s2_ap_bringup.py`, `s2_sdr_daemon`, UI-моды, `p16_ui.sh`) либо
  репозиторий [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI).
- Тулчейн для пересборки демона (только если будешь применять патч сам):
  `python -m pip install ziglang` (проверено на zig 0.17.1).

## Ход теста

### Шаг 1. Проверить связь с очками

```sh
adb devices
```

Ожидаем: устройство видно (транспорт вида `1`). Если не видно — проверить
кабель/режим USB на очках и поставить драйверы; это единственная заминка,
которая может понадобиться.

### Шаг 2. Bringup радиохука

Из папки с артефактами OpenDJI (где лежит `s2_ap_bringup.py`):

```sh
set ODJI_PRODUCT=e3t_zv902
python s2_ap_bringup.py
```

Что ищем в выводе (эталон — [`docs/recon/opendji-internal-sdr.md`](../docs/recon/opendji-internal-sdr.md)):

- `Pre-patch 0x894: ... 0000a625` — гейт `omc_init` пройден (прошивка очков
  совпадает с проверенным OpenDJI-набором). Если слово другое — **стоп**,
  приложить вывод владельцу: понадобится адаптация хука.
- `omc_hook ret=0` — хук встал на AP-ядро.
- `usb0bulk10 OPEN OK` и `speed=5000 Mbps` — USB 3.0 тракт открыт.
- `POST-SDRS_AGENT USB 3.0 PING OK: PONG` — хук пережил сток-агент.

Если хук не встаёт или PING не проходит — приложить полный вывод, не чинить.

### Шаг 3. Демон с декодером cvbs_snap

Если у тестера уже есть собранный демон с применённым патчем
`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch` — использовать его.
Если нужно собрать самому (из дерева OpenDJI, файл `sdr/s2_sdr_daemon.c`):

```sh
patch -p1 < demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch
python -m ziglang cc -target aarch64-linux-none -mcpu=cortex_a53 -O3 -g0 -Wall -Wextra ^
  -fno-stack-protector -fno-sanitize=all -ffreestanding -fno-builtin -nostdlib -static ^
  -Wl,--build-id=none -Wl,-s -o s2_sdr_daemon ^
  s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c
```

Запуск (частоту подставить свою, см. «Что нужно»):

```sh
adb shell "cd /data/local/tmp/odji && ./s2_sdr_daemon --analog 5865 --route host16 --ant auto --target g3"
```

### Шаг 4. Проверить картинку и статус

Смотреть на экран очков: должно появиться декодированное аналоговое видео
(NTSC-поле, OSD дрона читаем). Параллельно читать статус демона — в нём
ключи `snap_lines`, `snap_clicks_pm`, `snap_fps_x10`, `snap_loop_ms`,
`snap_decode_ms`, `snap_ant`.

Эталонные живые числа (LIVE-2026-12-08, наши очки, дрон в 1 м):
`snap_clicks_pm` = 0–2 ‰, `snap_lines` = 132–158, `snap_loop_ms` = 110–142.
Примерно 1 снимок из 3 без вертикальной развёртки (`vref=0`) — это нормально
для snapshot-режима, он не считается провалом теста.

Сфотографировать экран очков (или снять на видео) — приложить к отчёту.

### Шаг 5. Откат

```sh
adb shell setprop dji.glasses_service 1
```

Потом power-cycle очков → 100 % сток. Удалить `/data/local/tmp/odji/` — опционально.

## Отчёт

```
T1: PASS/FAIL
- adb devices: <вывод>
- bringup: гейт omc_init <слово>, omc_hook ret=<n>, USB speed=<n> Mbps, PING <OK/FAIL>
- демон: snap_lines=<n>, snap_clicks_pm=<n>‰, snap_fps_x10=<n>, snap_loop_ms=<n>
- картинка на экране: <что видел>
- фото/видео экрана: <приложить>
```