# Test A/B w terenie: gogle + dron (analog 5,8 GHz)

> **TYLKO dla gogli DJI Goggles 3 z firmware 01.00.1400.**
> Na 01.00.1600 (także z Visorem) ten test **nie działa i nie wolno go zaczynać**: tor radiowy v0.3.1 (ring C) i
> daemon colour-live działają tylko na 01.00.1400, a `analog_start.sh` sam odmówi na innym firmware. Na 01.00.1600
> zostaje tylko test bez radia: `colour-live/tools/live_ab_bench.sh` (odtwarzanie nagrania, bez drona).
>
> **Dron nie lata.** Release v0.3.1 jest „bench only, never to fly”. W tym teście dron ma **zdjęte śmigła**,
> niesie go pomocnik. Gogle służą tylko do oglądania obrazu z nadajnika.
>
> **Nic nie odblokowujemy:** żadnego FCC, regionu ani mocy nadawania. Nadajnik (VTX) na najniższej mocy i na kanale
> dozwolonym tam, gdzie testujesz. Za nadajnik i lokalne przepisy odpowiadasz Ty.

## Co porównujemy

Dwie pary. W każdej parze **A** i **B** różnią się jednym ustawieniem dekodera, a wszystko inne jest takie samo.

| Para | A | B | Co B ma poprawić |
|---|---|---|---|
| P1 | v0.3.1, `dec7=64` (jak w release) | v0.3.1, `dec7=72` (64 + FLY) | mniej szarpania linii przy słabym sygnale |
| P2 | daemon colour-live (build OWNLVL), `dec7=72` (64 + FLY) | ten sam plik, `dec7=200` (64 + FLY + OWNLVL) | stabilniejsze linie, gdy jasność obrazu się zmienia (niebo/ziemia) |

W P2 A i B to **ten sam program** (te same bajty); różni się tylko bit `dec7` (128 = OWNLVL). FLY (8) jest włączony
w obu, bo OWNLVL był mierzony razem z FLY (`cvbs_stream_impl.h`, runda 10). P2 A to inny program niż P1 A (daemon
colour-live zamiast r13gw z release), więc wyników P1 A i P2 A **nie porównujemy** ze sobą: porównujemy tylko A z B
w tej samej parze. Kolor jest wyłączony (live na 1400 to
strumień 7,68 MS/s, kolor potrzebuje 15,36 MS/s). Daemon colour-live nie był jeszcze uruchamiany z dronem: P2 zaczynasz
dopiero po benchu bez radia z kroku 0.4 i po pełnej parze P1.

Trzy testy dla każdej pary: **statyczny**, **oddalanie się** (zasięg) i **niebo/ziemia** (obrót kamery).

## Oznaczenia

- **[RADIO]** — krok używa radia gogli (uruchamia `analog_start.sh`) i nadajnika drona.
- **[BEZ RADIA]** — krok nie dotyka radia (tylko PC albo odczyt/zapis plików przez adb).
- **ZAPIS** — krok coś zapisuje w goglach. Przy każdym ZAPISIE jest: co, oryginał (zapisany wcześniej, z SHA-256)
  i komenda cofnięcia.

## Co jest potrzebne

- Gogle DJI Goggles 3, firmware **01.00.1400**, naładowane. Żaden inny mod analogowy nie działa (Visor, tinkerglass).
- PC z Windows: Git Bash, adb (platform-tools), python 3, Shramko Goggles Link 1.6.6 (ten sam, którego używa v0.3.1).
- Rozpakowany release **v0.3.1**, który na tym PC przeszedł `bash analog_start.sh --dry` (kończy się `RESTORED`).
- Do P2: repozytorium na gałęzi `claude/live-sync-92` i zig 0.17.1 (`pip install ziglang==0.17.1`).
- Dron analogowy z kamerą NTSC, nadajnik z ustawioną najniższą mocą, **śmigła zdjęte**.
- Kamera (GoPro albo telefon) przyłożona do **prawego** okularu (tam jest obraz, VOP 0) i drugi telefon do notatek.
- Pomocnik. Otwarte miejsce bez ludzi i ruchu, z prostą linią na 200–400 m. Taśma lub aplikacja GPS do odległości.

Czas: około 3 godziny na obie pary.

## Jak liczymy: zasady A/B

1. To samo miejsce, ten sam kanał (np. R1 = 5658 MHz), ta sama moc VTX, ta sama antena i jej ustawienie, to samo
   krzesło dla osoby w goglach. Zapisz to wszystko raz, na początku.
2. Kolejność **A, B, B, A**. Warunki (słońce, bateria, ludzie w okolicy) zmieniają się z czasem; ta kolejność to
   wyrównuje.
3. Każdy przebieg ma etykietę, np. `P1_stat_A1`. Ta sama etykieta jest w nazwie folderu z logami, w nagraniu
   (powiedz ją na głos na początku nagrania) i w notatkach.
4. Osoba w goglach nie wie, czy leci A czy B (ustawia je pomocnik przy PC). Jeżeli się nie da, zapisz to.

## Część 0. Przygotowanie i stan wyjściowy

### 0.1 [BEZ RADIA] PC: folder testu i kopia release

W Git Bash:

```bash
AB="$(cd ~ && pwd -W)/ab-1400"; mkdir -p "$AB"; cd "$AB"   # ścieżka w formie C:/... (adb.exe jej potrzebuje)
cp -r /c/sciezka/do/v0.3.1 "$AB/v0.3.1-ab"           # kopia; oryginalnego folderu nie zmieniamy
cd "$AB/v0.3.1-ab"
sed -i -e 's/D7=" dec7=64"; else/D7=" dec7=${AB_DEC7:-64}"; else/' \
       -e 's|^D=\./daemon_s2_sdr_daemon_r13gw |D=./${AB_DNAME:-daemon_s2_sdr_daemon_r13gw} |' analog_common.sh
sed -i 's|^gate_dev \$T/daemon_s2_sdr_daemon_r13gw e68c43044c316880 "\$BIN/daemon_s2_sdr_daemon_r13gw"|gate_dev $T/${AB_DNAME:-daemon_s2_sdr_daemon_r13gw} ${AB_DSHA:-e68c43044c316880} "${AB_DBIN:-$BIN/daemon_s2_sdr_daemon_r13gw}"|' analog_start.sh
diff -r /c/sciezka/do/v0.3.1 "$AB/v0.3.1-ab" | grep -c '^[<>]'
```

Ostatnia komenda musi wypisać **6** (3 linie zmienione, każda pokazana jako stara i nowa). Inna liczba: usuń
`v0.3.1-ab` i zacznij 0.1 od nowa.

Bez zmiennych `AB_*` kopia robi dokładnie to samo co v0.3.1. Sprawdź:

```bash
bash analog_start.sh --dry --channel R1 > "$AB/dry_A.txt" 2>&1
AB_DEC7=72 bash analog_start.sh --dry --channel R1 > "$AB/dry_B.txt" 2>&1
grep -c 'dec7=64' "$AB/dry_A.txt"; grep -c 'dec7=72' "$AB/dry_B.txt"
```

Obie liczby muszą być **3**, a oba pliki muszą mieć linię `RESTORED`. (W linii `path:` zostaje słowo „r13gw”;
to tylko tekst.)

### 0.2 [BEZ RADIA] Funkcja „stan” (odczyt, nic nie zapisuje w goglach)

Wklej do Git Bash (w każdym nowym oknie od nowa):

```bash
export MSYS_NO_PATHCONV=1; AB="$(cd ~ && pwd -W)/ab-1400"
stan() { adb shell 'getprop ro.product.device; getprop ro.build.version.incremental; pidof dji_glasses;
  ls /blackbox/system/coredump/ 2>/dev/null | wc -l; ls -A /data/local/tmp/odji /data/local/tmp/odji/plane4 2>&1;
  cd /data/local/tmp/odji 2>/dev/null && sha256sum daemon_s2_sdr_daemon_* s2_usb3_ctl_* plane4/sdr_plane_out 2>/dev/null;
  grep -A4 "plane 4 - video" /proc/display/plane | tail -1' | tr -d '\r' > "$AB/stan_$1.txt"; cat "$AB/stan_$1.txt"; }
porownaj() { diff "$AB/stan_$1.txt" "$AB/stan_$2.txt" && echo "STAN BEZ ZMIAN"; }
```

`stan` czyta: model (musi być `e3t_zv902`), numer builda, PID `dji_glasses`, liczbę zrzutów awarii, listę plików
w `/data/local/tmp/odji`, SHA-256 programów i stan płaszczyzny wideo 4. `stan` działa tylko, gdy adb jest włączone
(tryb serwisowy).

### 0.3 [BEZ RADIA] Tryb serwisowy i kopia oryginałów (przed pierwszym zapisem)

1. Włącz gogle. Podłącz tylko gogle (jedno urządzenie adb). `adb devices` musi pokazać dokładnie jedną linię `device`.
2. Jeżeli adb nie działa, włącz tryb serwisowy tym samym programem, którego używa v0.3.1 (do wyłączenia gogli):
   ```bash
   "$(cygpath -u "$USERPROFILE")/Downloads/ShramkoGogglesLink-Setup-1.6.6.exe" --cli --scan-report --no-update-check
   ```
3. Stan i kopia **przed czymkolwiek innym**:
   ```bash
   stan S0
   mkdir -p "$AB/oryginal"; adb pull /data/local/tmp/odji "$AB/oryginal/" ; (cd "$AB/oryginal" && find . -type f -exec sha256sum {} \; > ../oryginal.sha256)
   ```
   W `stan_S0.txt` pierwsza linia musi być `e3t_zv902`. Jeżeli `/data/local/tmp/odji` nie istnieje, kopia jest pusta:
   to też jest stan oryginalny (do przywrócenia: `adb shell rm -rf /data/local/tmp/odji`, tylko jeśli go nie było).

### 0.4 [BEZ RADIA] (P2) Daemon colour-live: build z kodu i bench bez radia

W repozytorium (gałąź `claude/live-sync-92`):

```bash
bash colour-live/tools/live_ab_bench.sh --build-only --allow-base-diff --variants base,ownlvl --out "$AB/build"
C1="$(cd "$AB/build/build/ownlvl" && pwd -W)/daemon_s2_sdr_daemon_c1"
C1SHA=$(sha256sum "$C1" | cut -c1-16); echo "$C1SHA" | tee "$AB/c1_sha16.txt"
```

Funkcja `c1_ok` (wklej w każdym nowym oknie, tak jak `stan`) sprawdza przed każdym startem P2, że `C1` i `C1SHA` są
ustawione i że plik ma **pełny** SHA-256 z listy buildu (`$AB/build/built.sha256`, wiersz `ownlvl`). v0.3.1 sprawdza
na goglach tylko pierwsze 16 znaków; puste zmienne bez tej funkcji po cichu uruchomiłyby r13gw pod nazwą c1ab:

```bash
c1_ok() { [ -n "${C1:-}" ] && [ -n "${C1SHA:-}" ] || { echo "C1/C1SHA puste: ustaw jak w 0.4. NIE startuj P2"; return 1; }
  local f; f=$(sha256sum "$C1" 2>/dev/null | cut -c1-64)
  grep -q "^$f  build/ownlvl/daemon_s2_sdr_daemon_c1\$" "$AB/build/built.sha256" && [ "${f:0:16}" = "$C1SHA" ] ||
    { echo "C1 to nie jest build ownlvl z 0.4. NIE startuj P2"; return 1; }; echo "C1 OK ${f:0:16}"; }
```

`--allow-base-diff` jest potrzebne: domyślny dekoder tej gałęzi ma już poprawkę ACC koloru (#92), więc nie jest
bajt w bajt buildem z 12.12.2026. Przed testem z dronem sprawdź ten program na goglach bez radia (ZAPIS tylko plików
`lab_*`, skrypt sam je usuwa i sprawdza):

```bash
bash colour-live/tools/live_ab_bench.sh --accept-risk --allow-base-diff --variants base,ownlvl --inputs cbars
```

Ostatnia linia musi być `LIVE-AB-BENCH-DONE rc=0`, a wyżej linia `cleanup: no lab_ files left | ... same names as
before the run`; bez żadnego `STOP` ani `!!!`. (Inny kod niż `rc=0` to problem: `rc=1` — STOP w trakcie przebiegu
(adb zniknęło w trakcie, niezgodność SHA-256, kontrola płaszczyzny albo zmiana odcisku); `rc=4` — sam przebieg był
czysty, ale adb przestało odpowiadać przy sprzątaniu albo zostały pliki `lab_*`; `rc=5` — po czystym przebiegu
zmieniły się nazwy, odcisk, PID `dji_glasses` lub przybył zrzut awarii; `rc=3` — warunek wstępny zatrzymał skrypt
przed jakimkolwiek zapisem (dwa urządzenia, zajęty zamek itp.).) Wyniki są
w `~/live_ab_runs/ab_<data-godzina>` (poza repozytorium). Jeżeli skrypt napisze `adb unreachable`, podłącz gogle
znowu (tylko je), wykonaj komendę z linii `when adb answers again ... run:`, potem wyłącz i włącz gogle. Jeżeli
skrypt napisze, że `cbars_full.ph` ma inne SHA-256 niż w `colour-live/SHA256SUMS.txt` (zig na Windows może policzyć
plik inaczej), skopiuj do `colour-live/ph/` plik `cbars_full.ph` z SHA-256 `8e0f9361...` od nas i uruchom jeszcze raz.

### 0.5 [RADIO] Rozgrzewka: zwykły przebieg v0.3.1

Nadajnik drona włączony, dron 5 m od gogli. To jest normalny start release (to samo, co robisz zwykle):

```bash
cd "$AB/v0.3.1-ab"
ANALOG_OUT="$AB/R0_rozgrzewka" bash analog_start.sh --accept-risk --channel R1 --minutes 1
grep -E 'RESTORED|NOT FULLY' "$AB/R0_rozgrzewka/summary.txt"
stan S1
```

**ZAPIS (robi go v0.3.1, jak przy każdym użyciu):** programy release w `/data/local/tmp/odji` i
`/data/local/tmp/die_probe` (każdy sprawdzany SHA-256 z release), pamięć radia (hook, słowa mute-lock), wzmocnienie
RX, jeden bajt SELinux, tryb serwisowy, płaszczyzna wideo 4. **Cofnięcie:** pułapka wyjścia v0.3.1 (linia
`RESTORED`), a wszystko w pamięci znika po wyłączeniu gogli. Jeżeli okno zamknęło się twardo:
`bash analog_stop.sh`. Oryginały plików: `$AB/oryginal` (0.3).

`S1` to **stan odniesienia** dla wszystkich kroków dalej. W `stan_S1.txt` SHA-256 muszą zaczynać się tak jak
w release: `e68c4304` (daemon r13gw), `411790f7` (b9), `79c23d38` (b13), `366476f0` (plane4/sdr_plane_out).

## Część 1. Jeden przebieg: zawsze tak samo

Każdy przebieg w częściach 2–4 to te same kroki:

1. **[BEZ RADIA] Stan przed:** `stan przed_<etykieta>` i `porownaj S1 przed_<etykieta>` → musi być `STAN BEZ ZMIAN`
   (inny PID `dji_glasses` lub nowy zrzut awarii: **stop**, patrz część 6).
2. Kamera przy prawym okularze: start nagrywania, powiedz etykietę na głos. Zapisz godzinę startu.
3. **[RADIO]** Start (tylko zmienne z tabeli poniżej):
   ```bash
   cd "$AB/v0.3.1-ab"
   ANALOG_OUT="$AB/<etykieta>" <ZMIENNE> bash analog_start.sh --accept-risk --channel R1 --minutes <N>
   ```
4. Koniec: sam po `<N>` minutach (albo Ctrl-C). Poczekaj na `RESTORED`. Stop nagrywania.
5. **[BEZ RADIA] Sprawdzenie:** `grep -E 'RESTORED|NOT FULLY' "$AB/<etykieta>/summary.txt"` → musi być `RESTORED:`.
6. **[BEZ RADIA] Cofnięcie i stan po:** tylko w P2 (B i A) usuń nasz plik (ZAPIS tego przebiegu, oryginał: plik
   nie istniał, `stan_S1.txt` go nie ma):
   ```bash
   adb shell rm -f /data/local/tmp/odji/daemon_s2_sdr_daemon_c1ab
   ```
   Potem `stan po_<etykieta>` i `porownaj S1 po_<etykieta>` → musi być `STAN BEZ ZMIAN`.

| Ustawienie | `<ZMIENNE>` | ZAPIS ponad zwykły v0.3.1 | Cofnięcie |
|---|---|---|---|
| P1 A | `AB_DEC7=64` | nic | — |
| P1 B | `AB_DEC7=72` | nic (zmienia się tylko linia poleceń dekodera) | — |
| P2 A | `AB_DNAME=daemon_s2_sdr_daemon_c1ab AB_DBIN="$C1" AB_DSHA=$C1SHA AB_DEC7=72` | nowy plik `/data/local/tmp/odji/daemon_s2_sdr_daemon_c1ab` (SHA-256 = `$C1SHA`, sprawdzany przez v0.3.1) | `adb shell rm -f /data/local/tmp/odji/daemon_s2_sdr_daemon_c1ab` |
| P2 B | to samo, ale `AB_DEC7=200` | to samo | to samo |

W P2 start zawsze przez `c1_ok &&` (bez `C1 OK` nic nie startuje):

```bash
cd "$AB/v0.3.1-ab"
c1_ok && ANALOG_OUT="$AB/<etykieta>" AB_DNAME=daemon_s2_sdr_daemon_c1ab AB_DBIN="$C1" AB_DSHA=$C1SHA AB_DEC7=<72|200> \
  bash analog_start.sh --accept-risk --channel R1 --minutes <N>
```

W nowym oknie Git Bash ustaw `C1` znowu jak w 0.4 (bez budowania: tylko linia `C1=...`),
`C1SHA=$(cat "$AB/c1_sha16.txt")` i wklej `stan`, `porownaj`, `c1_ok`.

## Część 2. [RADIO] Test statyczny

Dron stoi 5 m od gogli na stojaku, kamera patrzy na stałą scenę z ostrymi krawędziami (np. wydrukowana szachownica,
płot). Nikt się nie rusza.

- Przebiegi: `P1_stat_A1`, `P1_stat_B1`, `P1_stat_B2`, `P1_stat_A2` (`--minutes 2`), potem to samo dla P2.
- Patrz na: drżenie pionowych krawędzi, poziome pasy, przewijanie obrazu.

## Część 3. [RADIO] Oddalanie się (zasięg)

Osoba w goglach siedzi na krześle w zaznaczonym miejscu, gogle zawsze tak samo ustawione. Pomocnik niesie drona
(śmigła zdjęte, kamera do przodu, antena VTX pionowo) po prostej linii od gogli.

1. Znaczniki co 25 m (taśma, GPS albo kroki). Pomocnik idzie około 1 m/s i na każdym znaczniku stoi 10 s.
2. Pomocnik mówi odległość przez telefon; osoba w goglach powtarza ją **na głos** (mikrofon kamery przy okularze ją
   nagra, to synchronizuje nagranie z odległością). Notatka: godzina każdego znacznika.
3. Pomocnik idzie, aż obraz zniknie na 10 s, potem wraca tą samą drogą.
4. Przebiegi: `P1_zas_A1`, `P1_zas_B1`, `P1_zas_B2`, `P1_zas_A2` (`--minutes 8` albo tyle, ile trwa spacer
   tam i z powrotem), potem to samo dla P2.

Zapisz dla każdego przebiegu trzy odległości: (a) pierwsze szarpanie/paski, (b) obraz się przewija lub traci
synchronizację, (c) obraz znika. W `status.txt` każda sekunda ma godzinę oraz `lines/s` (pełny obraz NTSC to około
15734) i `rows %`: porównaj je z godzinami znaczników.

## Część 4. [RADIO] Niebo / ziemia

Pomocnik stoi 10 m od gogli i trzyma drona. Cykl: kamera w ziemię 5 s, powolny obrót do nieba (3 s), niebo 5 s,
powrót (3 s). 6 cykli w jednym przebiegu, zawsze w tę samą stronę (najlepiej plecami do słońca).

- Przebiegi: `P1_pan_A1`, `P1_pan_B1`, `P1_pan_B2`, `P1_pan_A2` (`--minutes 2`), potem to samo dla P2.
- Patrz na: chwilę zmiany jasności. Czy linie się przesuwają w poziomie, czy obraz „pływa” albo przewija się w pionie.
  To jest test, na który ma działać OWNLVL (P2 B).

## Część 5. Koniec i stan końcowy

1. **[BEZ RADIA]** `stan koniec` i `porownaj S1 koniec` → `STAN BEZ ZMIAN` (pliku `daemon_s2_sdr_daemon_c1ab` nie ma).
2. Wyłącz i włącz gogle (release v0.3.1 każe to zrobić przed użyciem z dronem DJI). Wszystko w pamięci (tryb
   serwisowy, SELinux, radio, płaszczyzna) wraca do stanu fabrycznego.
3. Sprawdź tryb cyfrowy z dronem DJI albo samo menu gogli: działa jak przed testem.
4. Opcjonalnie: jeszcze raz Goggles Link (0.3 punkt 2), `stan po_restarcie` i `porownaj S1 po_restarcie`. PID
   `dji_glasses` będzie inny (nowe uruchomienie); reszta bez zmian.
5. Gdyby trzeba było przywrócić `/data/local/tmp/odji` do stanu sprzed testu (0.3): `adb shell rm -rf
   /data/local/tmp/odji && adb push "$AB/oryginal/odji" /data/local/tmp/odji`, potem `stan` i porównaj SHA-256
   z `$AB/oryginal.sha256`. Zwykle niepotrzebne: zostają tam tylko pliki release.

## Część 6. Kiedy przerwać

Przerwij (Ctrl-C, poczekaj na `RESTORED`, potem wyłącz i włącz gogle), gdy:

- summary ma `NOT FULLY RESTORED` albo `REFUSED`;
- `porownaj` pokazuje inną różnicę niż opisana w kroku;
- zmienił się PID `dji_glasses` albo przybył zrzut awarii (`/blackbox/system/coredump`);
- gogle są bardzo gorące, obraz DJI nie wraca, cokolwiek wygląda inaczej niż zwykle.

Nie próbuj niczego naprawiać na goglach ręcznie. Wyślij folder `$AB` (bez nagrań wideo) i opis.

## Co wysłać

- Folder `$AB` bez filmów: `stan_*.txt`, `oryginal.sha256`, `dry_*.txt`, `c1_sha16.txt`, foldery przebiegów
  (`summary.txt`, `status.txt`, `timeline.txt`), folder `build` z `log.txt` i `built.sha256`, wyniki benchu z 0.4 (`~/live_ab_runs/ab_*`; skrypt
  zastępuje w nich numer seryjny gogli słowem `[serial]`).
- Tabelkę: etykieta, godzina, A/B, odległości (a)(b)(c) z części 3, Twoja ocena 1–5 dla części 2 i 4.
- Filmy z okularu: link, nie załącznik.
- Przed wysłaniem usuń numery seryjne (np. z wyniku `adb devices`) i dane osobowe.
