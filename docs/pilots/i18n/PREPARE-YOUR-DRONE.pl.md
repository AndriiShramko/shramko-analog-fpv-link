Translated from PREPARE-YOUR-DRONE.md at commit `15c0ace`

# Przygotuj drona: NTSC, najniższa moc i kanał

Poradnik prostym językiem dla pilotów. Ten projekt pokazuje analogowy obraz FPV 5,8 GHz w
goglach DJI Goggles 3, a dekoder oczekuje wideo w standardzie **NTSC**. Do testów na stole
projekt prosi też, żeby nadajnik wideo (VTX) pracował z **niską mocą, w odległości kilku metrów**
(zobacz README projektu). Dlatego zanim zaczniesz, ustaw kamerę na NTSC, a VTX na najniższą
moc na wybranym przez siebie kanale. Ta strona pokazuje, jak to zrobić.

Najpierw kilka pojęć:
- **NTSC / PAL** — dwa analogowe standardy wideo. NTSC to ok. 30 obrazów na sekundę; PAL to 25.
  Ten projekt dekoduje NTSC. Wiele kamer można przełączać między nimi; niektóre mają tylko NTSC.
- **Menu OSD** (OSD menu) — małe menu ustawień, które kamera rysuje na obrazie wideo. Otwierasz
  je małą płytką z joystickiem/przyciskami albo z kontrolera lotu, funkcją „camera control”
  (sterowanie kamerą).
- **VTX** — nadajnik wideo, który wysyła obraz 5,8 GHz.
- **SmartAudio / Tramp** — dwa popularne sposoby, którymi kontroler lotu komunikuje się z VTX,
  żeby ustawić jego kanał i moc.

---

## 1. Czy moja kamera to NTSC czy PAL? Trzy sposoby, żeby to sprawdzić

1. **Odczytaj to w menu samej kamery (najpewniejsze).** Otwórz menu OSD kamery i znajdź
   pozycję standardu wideo. Producenci nazywają ją różnie, ale znaczy to samo:
   `TV System` (system TV), `VIDEO STANDARD` (standard wideo), `SYSTEM` (system) albo `N/P`.
   To, co tam widać (NTSC lub PAL), jest bieżącym ustawieniem. (Ścieżki w menu dla
   poszczególnych kamer są w tabeli poniżej.)

2. **Niech gogle ci to powiedzą.** Analogowe gogle i monitory wykrywają standard w chwili
   złapania sygnału i wyświetlają/nagrywają w pasującej rozdzielczości; wiele ma przełącznik
   `NTSC / PAL / Auto`. Przykład z instrukcji Skyzone Cobra X V2: *"The NTSC and PAL system
   format can be supported to be automatically switched"* (pol.: „formaty NTSC i PAL mogą być
   przełączane automatycznie”), a ekran pokazuje wykrytą rozdzielczość.
   Źródło: <https://defense.terra-drone.net/css/UserManual_Skyzone%20Cobra%20X%20V2.pdf>

3. **Rozpoznaj po obrazie albo po nagraniu.** NTSC to **525 linii łącznie (ok. 480 widocznych),
   ok. 29,97 fps**; PAL to **625 linii (576 widocznych), 25 fps**. Plik DVR o rozdzielczości
   640/720×480 to więc NTSC; 720×576 to PAL. PAL ma nieco więcej linii i ostrzejszy obraz, ale jest
   wolniejszy; NTSC ma odrobinę mniejsze opóźnienie.
   Źródła: <https://pysdr.org/content/fpv_video.html> oraz
   <https://oscarliang.com/fpv-camera-latency/>

**Jeśli standard jest zły, zobaczysz to.** Niezgodność między kamerą a goglami objawia się
**przewijającym się („płynącym”) obrazem, czarnym pasem, utratą koloru (obraz czarno-biały) albo
ciemnym obrazem**. Rozwiązanie: ustaw kamerę i gogle na ten sam standard (w tym projekcie NTSC).
Źródło (objawy): instrukcja Skyzone Cobra X V2, powyżej.

---

## 2. Kamera po kamerze: jak przełączyć na NTSC

Wszystkie linki zostały otwarte podczas zbierania materiałów i działały.
Tam, gdzie udało się otworzyć tylko kopię instrukcji producenta u sprzedawcy albo dystrybutora
w UE (własne strony producentów blokują automatyczne odczytywanie), jest to napisane wprost,
a strona samego producenta też jest podana. Dokładne brzmienie pozycji menu, którego nie dało
się odczytać z otwartej strony, jest oznaczone, żeby można je było sprawdzić w papierowej instrukcji
z pudełka, zanim mu zaufasz.

### Kamery, które przełączasz (NTSC/PAL do wyboru)

| Kamera | Jak ustawić NTSC | Instrukcja / źródło (otwarte, działa) |
|---|---|---|
| **Caddx Ratel 2** | Podłącz płytkę menu (joystick), włącz zasilanie, otwórz menu OSD, ustaw **TV System → NTSC** (system TV → NTSC). Fabrycznie ustawiona na PAL. | [team-blacksheep.com](https://team-blacksheep.com/products/prod:caddx_ratel_2_r) — podaje "TV System: NTSC & PAL (switchable)" (przełączany). Dokładna nazwa pozycji menu pochodzi z papierowej instrukcji Ratel 2 (nie odczytano jej z otwartej strony): sprawdź w pudełku. |
| **Caddx Baby Ratel 2** | Krótko naciśnij joystick na płytce menu → **MAIN MENU → VIDEO setting → NTSC/PAL → SAVE EXIT** (menu główne → ustawienia wideo → NTSC/PAL → zapisz i wyjdź). | [Instrukcja Baby Ratel 2 (kopia dystrybutora w UE)](https://www.rotorama.com/assets/docs/cceb27227ad5fca864de5ca2565e099a/46382-1/caddx-baby-ratel-2-manual-en.pdf). Strona producenta: caddxfpv.com (nie udało się otworzyć). |
| **Caddx Ant** | Użyj dołączonego 3-pinowego kabla sterującego → otwórz menu → **VIDEO SETTING → VIDEO STANDARD → NTSC** (ustawienia wideo → standard wideo → NTSC). | [team-blacksheep.com](https://team-blacksheep.com/products/product:4383) — "TV System: NTSC or PAL" (NTSC albo PAL), "MENU: Support" (menu: obsługiwane). Uwaga: **Ant AIO** (zestaw kamera+VTX) ma tylko NTSC. |
| **Foxeer Razer Micro** | Kamera nie ma przycisków — użyj dołączonego kabla OSD z płytką. Naciśnij przycisk środkowy (menu), przejdź w górę/w dół do **Standard** (standard), naciśnij w lewo/w prawo, żeby wybrać **NTSC**, i wyjdź. | [newbeedrone.com](https://newbeedrone.com/a/p/products/foxeer-micro-razer-fpv-camera-1200tvl) — "PAL/NTSC Switchable" (przełączany). Dokładne kroki z przyciskami pochodzą z poradnika Foxeer (nie odczytano ich z otwartej strony): sprawdź. |
| **Foxeer Predator 5 (Mini)** | Na 5-przyciskowej płytce OSD: **przytrzymaj UP 3 s → menu DISPLAY → `N/P` → LEFT/RIGHT na NTSC → SAVE ALL** (przytrzymaj „w górę” 3 s → menu „wyświetlanie” → `N/P` → „w lewo/w prawo” na NTSC → „zapisz wszystko”). Domyślnie PAL. | [Instrukcja Predator 5 Mini (kopia dystrybutora w UE)](https://www.rotorama.com/assets/docs/4869b2d0a3ca8508d7eb4543a1d4ce7e/49196-1/foxeer-predator-5-mini-manual-en.pdf). Strona producenta: foxeer.com (nie udało się otworzyć). |
| **RunCam Phoenix 2** | Podłącz joystick RunCam, otwórz menu OSD, ustaw **VIDEO STANDARD → NTSC** (standard wideo → NTSC). (Można też sterować z kontrolera lotu / przez pin „camera control”.) | [Dokumentacja podzespołu, która się ładuje](https://docs.cirkitdesigner.com/component/3ff509c3-7c76-465a-8042-f7ba2dcdbc39/runcam-phoenix-2) — "PAL/NTSC (Switchable)" (przełączany). Strona producenta: <https://www.runcam.com/runcam-phoenix-2/> (limit zapytań, nie odczytano). |
| **RunCam Racer Nano 4** | Przytrzymaj przycisk **UP** (w górę) na kamerze przez **ok. 3 s**, żeby otworzyć OSD → **SYSTEM → NTSC** (system → NTSC). | Instrukcja Racer Nano 4 (SYSTEM = NTSC/PAL) odczytana przez wyszukiwarkę, np. [kopia kiwiquads](https://web.archive.org/web/20250505112948/https://www.kiwiquads.co.nz/wp-content/uploads/Racer-Nano4-Manual_EN.pdf). Strona producenta: runcam.com (limit zapytań). **Uważaj na nazwę** — patrz niżej. |
| **RunCam Robin 3** | Przełącz **NTSC/PAL w menu OSD** przez kabel sterowania kamerą. | Strony producenta <https://shop.runcam.com/runcam-robin-3> **nie** udało się otworzyć w tej sesji; metoda przez menu OSD pochodzi z instrukcji strony trzeciej. Traktuj dokładną ścieżkę jako **nie w pełni zweryfikowaną**, dopóki nie przeczytasz instrukcji RunCam. |

### Kamery / whoopy tylko NTSC (nic do ustawiania)

Te urządzenia fabrycznie działają w NTSC i nie mają przełącznika PAL — są już gotowe dla tego
projektu. Wystarczy ustawić gogle na NTSC (albo Auto) i wybrać kanał.

| Dron / kamera | Dlaczego nic nie trzeba ustawiać | Źródło (otwarte i się ładuje) |
|---|---|---|
| **RunCam Nano 4 ("NTSC ONLY")** | Na własnej stronie pobierania RunCam produkt nazywa się "RunCam Nano 4 (NTSC ONLY)" (tylko NTSC) — stały NTSC. | <https://www.runcam.com/download/racernano/Racer-Nano-Manual.pdf> (adres zwrócił listę plików do pobrania RunCam). |
| **Happymodel Mobula6** (RunCam Nano 3) | Specyfikacja podaje wyłącznie "Signal System: NTSC" (system sygnału: NTSC). | <https://www.happymodel.cn/index.php/2019/11/22/happymodel-mobula6-1s-65mm-brushless-whoop-drone/> |
| **EMAX Tinyhawk II** (RunCam Nano 2) | Zamontowana RunCam Nano 2 to kamera NTSC; nie ma przełącznika PAL. | <https://shop.emax-usa.com/products/emax-tinyhawk-2-indoor-fpv-racing-drone-rtf> (instrukcja PDF to same obrazy, nie da się jej cytować). |
| **BetaFPV Cetus FPV Kit** (kamera C02) | Kamera C02 to NTSC; VTX ma stałe 25 mW. | <https://betafpv.com/products/cetus-fpv-kit> |
| **BetaFPV Meteor65 (analog)** (kamera C01/C02) | Fabryczna kamera ma tylko NTSC; w Betaflight **nie** ma ustawienia, które zmienia standard kamery analogowej. | Stron BetaFPV C01/C02 **nie** udało się otworzyć w tej sesji (limit zapytań); informacja „tylko NTSC” pochodzi z ofert sprzedawców — tutaj **niezweryfikowana u producenta**. |

**Pułapka w nazwie — RunCam „Nano 4”.** Istnieją dwie różne kamery: **"RunCam Nano 4 (NTSC
ONLY)"** (stała, nic do ustawiania) oraz **"RunCam Racer Nano 4"** (przełączana w OSD w pozycji
SYSTEM). Sprawdź, którą faktycznie masz.

> **Uwaga o oznaczeniu `not found` (nie znaleziono).** Tam, gdzie ten poradnik mówi, że strony
> producenta „nie udało się otworzyć” albo że nazwa pozycji menu jest „niezweryfikowana”, jest
> to uczciwie wskazana luka: własne strony producentów blokowały automatyczne odczytywanie
> podczas zbierania materiałów. Ostatnie słowo ma papierowa instrukcja z pudełka twojej kamery
> — sprawdź w niej dokładną ścieżkę w menu, zanim zaczniesz na niej polegać.

---

## 3. Ustaw najniższą moc i kanał

Dwa sposoby: z Betaflight albo przyciskiem na samym VTX.

### A) Z Betaflight

1. **Poinformuj Betaflight o VTX.** W zakładce Ports (porty) ustaw UART nadajnika VTX na **"TBS
   SmartAudio"** albo **"IRC Tramp"**. W Betaflight 4.1+ musisz też wczytać **VTX Table**
   (tabelę VTX): Configurator → zakładka **Video Transmitter** (nadajnik wideo) →
   **Load from file** (wczytaj z pliku) → **Save** (zapisz) — to zapisuje tabelę w kontrolerze lotu.
2. **Wybierz najniższą moc.** Z poradnika Betaflight o VTX, słowo w słowo:
   *"If the VTX can be turned off then POWER 0 will turn off the VTX and POWER 1 will set the
   VTX into its lowest power output. If the VTX cannot be turned off then POWER 0 will set the
   VTX into its lowest power output."* (pol.: „Jeśli VTX można wyłączyć, to POWER 0 wyłączy
   VTX, a POWER 1 ustawi VTX na najniższą moc wyjściową. Jeśli VTX nie można wyłączyć, to
   POWER 0 ustawi VTX na najniższą moc wyjściową.”) Czyli **POWER 1 to najniższa rzeczywista
   moc** (zwykle 25 mW); POWER 0 to wyłączenie / tryb pit (pit mode). Stopnie mocy w CLI,
   dosłownie: *SmartAudio "0=25mW, 1=25mW, 2=200mW, 3=500mW, 4=800mW"*; *IRC-Tramp "0=25mW,
   1=25mW, 2=100mW, 3=200mW, 4=400mW, 5=600mW"*.
3. **Wybierz kanał** w CLI: `set vtx_band = 4`, `set vtx_channel = 6`, potem `save`
   (numery pasma/kanału według uznania).
4. **Przydatne na stole:** `set vtx_low_power_disarm = ON` — dosłownie: *"If ON and the flight
   controller is disarmed, the video transmitter output power will be set to its lowest value
   (vtx_power=1)."* (pol.: „Jeśli ON, a kontroler lotu jest rozbrojony, moc wyjściowa nadajnika
   wideo zostanie ustawiona na najniższą wartość (vtx_power=1).”)
5. **Albo użyj menu OSD w goglach:** wejdź do menu OSD (gaz na środku + yaw w lewo + pitch
   w górę), przejdź do **Feature → VTX SA** (funkcje → VTX SA; SmartAudio) albo **VTX TR**
   (Tramp), ustaw **Band / Channel / Power** (pasmo / kanał / moc) — wybierz najniższą moc —
   potem **SET → Confirm** (ustaw → potwierdź). Włącz element OSD "VTX Channel" (kanał VTX),
   żeby widzieć na ekranie bieżący kanał i moc.

Źródła: poradnik Betaflight o VTX <https://betaflight.com/docs/wiki/guides/current/VTX>
(wszystkie cytaty powyżej) oraz omówienie OSD krok po kroku <https://oscarliang.com/vtx-control/>.

### B) Przyciskiem na VTX

Wiele nadajników VTX ma jeden przycisk. Schemat działania przycisku udokumentowany przez
Betaflight (przytrzymaj, potem puść):

| Przytrzymaj przycisk przez… | Co to robi | Mignięcia diody LED |
|---|---|---|
| 25 ms – 1 s | Przełącza **kanał** na kolejny | 4 |
| 1 s – 3 s | Przełącza **pasmo** na kolejne | 3 |
| 3 s – 5 s | Przełącza **moc** na kolejną | 2 |
| 5 s lub dłużej | **Zapisuje** w kontrolerze lotu | 1 |

Dosłownie: *"While the VTX button is held the STATUS 2 LED will flash N times per second
indicating the action that will be taken when the button is released."* (pol.: „Gdy przycisk
VTX jest przytrzymany, dioda STATUS 2 miga N razy na sekundę, wskazując czynność, która
zostanie wykonana po puszczeniu przycisku.”) oraz *"The VTX button works with ALL VTX systems
including onboard RTC6705, Tramp and SmartAudio."* (pol.: „Przycisk VTX działa ze WSZYSTKIMI
systemami VTX, w tym z wbudowanym RTC6705, Tramp i SmartAudio.”) Czyli krótkie naciśnięcie
zmienia kanał, dłuższe zmienia pasmo, a jeszcze dłuższe — moc.
Źródło: <https://betaflight.com/docs/wiki/guides/current/VTX>

> **`not found`:** dokładne czasy przytrzymania różnią się między markami w przypadku
> **samodzielnych modułów VTX**. Tam rozstrzyga instrukcja danego modułu — ten poradnik podaje
> schemat Betaflight, który jest najczęstszy, ale sprawdź w instrukcji swojego modułu jego
> własne czasy.

---

## 4. Szybka lista kontrolna dla tego projektu

1. Kamera ustawiona na **NTSC** (sekcja 2) albo kamera, która już jest NTSC.
2. VTX na **najniższej mocy** — POWER 1 / 25 mW (sekcja 3).
3. **Kanał**, który znasz, z tabeli skanowanej przez skrypt startowy (np. `R1 = 5658 MHz`; pełna
   lista jest w `release/v0.3.1/analog_start.sh`).
4. Na stole trzymaj drona **kilka metrów od gogli** (README projektu).

---

*Przygotowano dla zgłoszenia #48. Źródła zostały otwarte i potwierdzone w trakcie zbierania
materiałów; uczciwe oznaczenia `not found` / „niezweryfikowane” wskazują miejsca, w których nie
udało się odczytać strony samego producenta, i tam ostatnie słowo ma papierowa instrukcja
z pudełka. Pliki referencyjne: `release/v0.3.1/README.md`, `release/v0.3.1/analog_start.sh`
(tabela kanałów), `docs/contribute/README.md`.*
