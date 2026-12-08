# Вопрос в комьюнити: команда аналогового приёма Sparrow2 (DJI Goggles 3)

Статус: готов к публикации (путь c цели) — параллельно зонду своего железа GGL-P14
(permissive + probe 0x34/0x35/0x55) и frida-трассу GGL-P15. Расшифровка `cp.img`
опубликованными ключами TBIE исключена (перебраны все 6 — mismatch plain_cksum);
prior-art Rosiv-analog-rx подтверждает тупик «логика в зашифрованном CP-образе».

## Суть вопроса (EN, для публикации)

> **DJI Goggles 3 — what command switches the internal Sparrow2 radio into analog
> 5.8 GHz FM receive (or raw-IQ capture) mode?**
>
> We have root ADB + a working DUML path to the radio (USB bulk iface 4, receiver
> `0x0e`). The hw-version query `cmd_set 0x09 / cmd_id 0x2c / payload 544D190500000000`
> returns ASCII "Sparrow" + hw ver `0x8ccd`. We mapped the `cmd_set 0x09` (HD Link)
> surface by probing. But the stock firmware ignores an analog VTX (radio stays in
> digital `mode: GND`, `cps: link0 search`), and the capture/tune logic appears to live
> in the encrypted CP image (`cp.img`, IM*H container, entropy ~8.0).
>
> Visor's (closed) Analog VRX beta demonstrated analog on Goggles 3 (fw 01.00.1600), so
> the hardware can do it. Questions:
> 1. Is analog RX a CP-firmware DUML command (which `cmd_set`/`cmd_id`/payload), or a
>    tap on the RX-capture path (`[LOCAL_CMD][capture][RX] 0x8018` we see on the SDRUART
>    console)?
> 2. How does Visor switch the radio to analog — a private diag command, or an S2
>    firmware patch?
> 3. Is there a documented DUML command for raw-IQ / FM-demod mode on Sparrow2?

## Что уже известно (контекст для ответа)

- Радиомодуль Sparrow2 (pigeon) достижим по DUML: receiver `0x0e`, USB bulk iface 4
  (без adb). Опорная команда hw-version (`0x09/0x2c`) → «Sparrow», hw ver `0x8ccd`.
- Карта cmd_set `0x09` (HD Link) снята зондом: ответили `0x09` (Sweep Freq Set),
  `0x0d` (VT Config Set), `0x27` (SDR Debug/Assistant Write), `0x28` (SDR Start Log),
  `0x2f` (SDR Link Test), `0x39` (Liveview Config Set), `0x34` (Liveview Mode Set —
  только с payload), плюс Sparrow2-специфичные `0x45/0x5c/0x80/0x89/0x94/0xa4/...`
  (нет в публичных диссекторах o-gs).
- Штатная прошивка аналог игнорирует (с включённым VTX радиомодуль неreactировал).
- Логика захвата/тюнинга — в зашифрованном CP-образе (`cp.img`, IM*H, энтропия ≈8.0);
  в userspace (`dji_sdrs_agent`/`dji_wlm`) только форвард непрозрачных payload'ов.
- Консоль радиомодуля (SDRUART, `/dev/ttyS1` → blackbox `sdrs/SDRUART-*.log`): в покое
  `[LOCAL_CMD][capture][RX] 0x8018`, при подключении дрона `cmd 0x091a set to cp`.

## Куда публиковать

- GitHub issues/discussions: `grom-labs/toolya`, `grom-labs/natartos`,
  `juliensnz/goggles3-analog`, `gilankpam/kepyur`, `wdunn001/dji-goggles3-device-reference`.
- FPV-сообщества: r/djiFPV, WatchFind, RC-Groups.

## Кого спрашивать

- **grom-labs** (авторы toolya/natartos — root + DUML-доступ к G3 + permissive-toggle).
- Авторы **kepyur** / **tinkerglass** (внешний SDR-путь, но знают железо G3).
- Авторы **o-gs/dji-firmware-tools** (инструменты IM*H — могут знать новый ключ TBIE
  для cp.img или способ его расшифровки).
- ~~Разработчики **Visor**~~ — НЕ пишем напрямую (коммерческий проект, конфликт
  интересов с open source; решение Андрея 07.12). Их closed beta упоминаем в вопросе
  только как факт «железо может», а не как источник ответа.

## Черновик сообщения (RU, для Андрея)

> Привет! Реверсю аналоговый FPV на внутренних радиомодулях DJI Goggles 3 (Sparrow2).
> Есть root ADB + рабочий DUML-путь к радиомодулю (USB bulk iface 4, receiver 0x0e);
> hw-version команда `0x09/0x2c` возвращает «Sparrow». Сняли карту команд сета 0x09
> (HD Link) зондом. Но штатная прошивка игнорирует аналоговый VTX (радиомодуль остаётся
> в цифровом `mode: GND`), а логика захвата/тюнинга — в зашифрованном CP-образе.
> Visor (closed) показал аналог на G3 (fw 01.00.1600) — значит железо может.
> Вопрос: какая команда (DUML cmd_set/cmd_id/payload) переводит Sparrow2 в приём аналога
> 5.8 ГГц (или raw-IQ capture)? Это приватная diag-команда или патч S2-прошивки?
> Видим на консоли SDRUART `[LOCAL_CMD][capture][RX] 0x8018` — это путь захвата?