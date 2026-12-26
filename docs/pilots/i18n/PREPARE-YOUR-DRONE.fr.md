Translated from PREPARE-YOUR-DRONE.md at commit `5f640e0`

# Préparez votre drone : NTSC, puissance minimale et canal

Un guide en langage simple pour les pilotes. Ce projet affiche une image FPV analogique 5,8 GHz
dans les DJI Goggles 3, et le décodeur attend une vidéo **NTSC**. Pour les essais au banc, le
projet demande aussi de garder l'émetteur vidéo (VTX) à **faible puissance, à quelques mètres**
(voir le README du projet). Avant de commencer, réglez donc votre caméra sur NTSC et votre VTX sur
sa puissance la plus basse, sur un canal que vous choisissez. Cette page explique comment faire.

Quelques mots, expliqués une fois pour toutes :
- **NTSC / PAL** — les deux standards de vidéo analogique. Le NTSC fait environ 30 images par
  seconde, le PAL 25. Ce projet décode le NTSC. Beaucoup de caméras peuvent passer de l'un à
  l'autre ; certaines sont uniquement NTSC.
- **Menu OSD** (OSD menu) — le petit menu de réglages que la caméra dessine sur l'image vidéo. On
  l'ouvre avec une petite platine à joystick ou à boutons, ou avec la fonction « camera control »
  (commande de la caméra) du contrôleur de vol.
- **VTX** — l'émetteur vidéo, qui envoie l'image en 5,8 GHz.
- **SmartAudio / Tramp** — les deux moyens courants par lesquels le contrôleur de vol communique
  avec le VTX pour régler son canal et sa puissance.

---

## 1. Ma caméra est-elle en NTSC ou en PAL ? Trois façons de le savoir

1. **Lisez-le dans le menu de la caméra (le plus sûr).** Ouvrez le menu OSD de la caméra et
   cherchez la ligne du standard vidéo. Son nom change selon la marque, mais le sens est le même :
   `TV System` (système TV), `VIDEO STANDARD` (standard vidéo), `SYSTEM` (système) ou `N/P`. La
   valeur affichée (NTSC ou PAL) est le réglage actuel. (Les chemins de menu de chaque caméra sont
   dans le tableau plus bas.)

2. **Laissez les lunettes vous le dire.** Les lunettes et les moniteurs analogiques détectent le
   standard quand ils accrochent le signal, puis affichent ou enregistrent dans la résolution
   correspondante ; beaucoup ont un sélecteur `NTSC / PAL / Auto`. Exemple tiré du manuel des
   Skyzone Cobra X V2 : *"The NTSC and PAL system format can be supported to be automatically
   switched"* (le passage automatique entre les formats NTSC et PAL est pris en charge), et l'écran
   affiche la résolution détectée.
   Source : <https://defense.terra-drone.net/css/UserManual_Skyzone%20Cobra%20X%20V2.pdf>

3. **Regardez l'image ou l'enregistrement.** Le NTSC a **525 lignes au total (environ 480
   visibles), à environ 29,97 images/s** ; le PAL a **625 lignes (576 visibles), à 25 images/s**.
   Un fichier DVR en 640×480 ou 720×480 est donc du NTSC ; en 720×576, c'est du PAL. Le PAL paraît
   un peu plus haut et plus net, mais plus lent ; le NTSC a une latence légèrement plus faible.
   Sources : <https://pysdr.org/content/fpv_video.html> et
   <https://oscarliang.com/fpv-camera-latency/>

**Si le standard n'est pas le bon, vous le verrez.** Quand la caméra et les lunettes ne sont pas
réglées sur le même standard, on voit une **image qui défile, une bande noire, une perte de couleur
(noir et blanc) ou une image sombre**. Pour corriger, réglez la caméra et les lunettes sur le même
standard (NTSC pour ce projet).
Source (symptômes) : le manuel des Skyzone Cobra X V2, ci-dessus.

---

## 2. Caméra par caméra : comment passer en NTSC

Tous les liens ont été ouverts pendant les recherches, et leur chargement a été confirmé. Quand
seule la copie du manuel chez un revendeur ou un distributeur européen a pu être ouverte (les sites
des fabricants bloquent la lecture automatisée), c'est dit clairement, et la page du fabricant est
citée aussi. Quand le libellé exact d'un menu n'a pas pu être lu sur une page ouverte, c'est
signalé : vérifiez-le dans le manuel papier fourni dans la boîte avant de vous y fier.

### Caméras à régler (NTSC/PAL au choix)

| Caméra | Comment passer en NTSC | Manuel / source (ouvert, se charge) |
|---|---|---|
| **Caddx Ratel 2** | Branchez la platine de menu (joystick), mettez sous tension, ouvrez le menu OSD et réglez **TV System → NTSC** (système TV → NTSC). Livrée en PAL. | [team-blacksheep.com](https://team-blacksheep.com/products/prod:caddx_ratel_2_r) — indique "TV System: NTSC & PAL (switchable)" (NTSC et PAL, commutable). Le libellé exact du menu vient du manuel papier de la Ratel 2 (non lu sur une page ouverte) : à vérifier dans la boîte. |
| **Caddx Baby Ratel 2** | Appui court sur le joystick de la platine de menu → **MAIN MENU → VIDEO setting → NTSC/PAL → SAVE EXIT** (menu principal → réglage vidéo → NTSC/PAL → enregistrer et quitter). | [Manuel de la Baby Ratel 2 (copie d'un distributeur européen)](https://www.rotorama.com/assets/docs/cceb27227ad5fca864de5ca2565e099a/46382-1/caddx-baby-ratel-2-manual-en.pdf). Page du fabricant : caddxfpv.com (n'a pas pu être ouverte). |
| **Caddx Ant** | Utilisez le câble de commande 3 broches fourni → ouvrez le menu → **VIDEO SETTING → VIDEO STANDARD → NTSC** (réglage vidéo → standard vidéo → NTSC). | [team-blacksheep.com](https://team-blacksheep.com/products/product:4383) — "TV System: NTSC or PAL" (système TV : NTSC ou PAL), "MENU: Support" (menu : pris en charge). Attention : la **Ant AIO** (caméra et VTX combinés) est uniquement NTSC. |
| **Foxeer Razer Micro** | Pas de boutons sur la caméra : utilisez le câble OSD et la platine fournis. Appuyez sur le bouton central (menu), allez avec haut/bas jusqu'à **Standard** (standard), choisissez **NTSC** avec gauche/droite, puis quittez. | [newbeedrone.com](https://newbeedrone.com/a/p/products/foxeer-micro-razer-fpv-camera-1200tvl) — "PAL/NTSC Switchable" (PAL/NTSC commutable). Les étapes exactes viennent du guide de Foxeer (non lu sur une page ouverte) : à vérifier. |
| **Foxeer Predator 5 (Mini)** | Sur la platine OSD à 5 boutons, **maintenez UP (haut) 3 s → menu DISPLAY (affichage) → `N/P` → LEFT/RIGHT (gauche/droite) jusqu'à NTSC → SAVE ALL (tout enregistrer)**. PAL par défaut. | [Manuel de la Predator 5 Mini (copie d'un distributeur européen)](https://www.rotorama.com/assets/docs/4869b2d0a3ca8508d7eb4543a1d4ce7e/49196-1/foxeer-predator-5-mini-manual-en.pdf). Page du fabricant : foxeer.com (n'a pas pu être ouverte). |
| **RunCam Phoenix 2** | Branchez le joystick RunCam, ouvrez le menu OSD et réglez **VIDEO STANDARD → NTSC** (standard vidéo → NTSC). (Peut aussi se commander depuis le contrôleur de vol, par la broche « camera control ».) | [Fiche du composant, qui se charge](https://docs.cirkitdesigner.com/component/3ff509c3-7c76-465a-8042-f7ba2dcdbc39/runcam-phoenix-2) — "PAL/NTSC (Switchable)" (PAL/NTSC, commutable). Page du fabricant : <https://www.runcam.com/runcam-phoenix-2/> (accès limité, non lue). |
| **RunCam Racer Nano 4** | Maintenez le **bouton UP (haut) de la caméra environ 3 s** pour ouvrir l'OSD → **SYSTEM → NTSC** (système → NTSC). | Manuel de la Racer Nano 4 (SYSTEM = NTSC/PAL) lu via une recherche, par exemple la [copie de kiwiquads](https://web.archive.org/web/20250505112948/https://www.kiwiquads.co.nz/wp-content/uploads/Racer-Nano4-Manual_EN.pdf). Page du fabricant : runcam.com (accès limité). **Attention au nom** : voir plus bas. |
| **RunCam Robin 3** | Choisissez **NTSC/PAL dans le menu OSD**, par le câble « camera control ». | La page du fabricant <https://shop.runcam.com/runcam-robin-3> n'a **pas** pu être ouverte pendant cette session ; la méthode par le menu OSD vient d'un manuel tiers. Considérez le chemin exact comme **pas entièrement vérifié** tant que vous n'avez pas lu le manuel de RunCam. |

### Caméras et whoops uniquement NTSC (rien à régler)

Ces modèles sont livrés en NTSC et n'ont pas de réglage PAL : ils conviennent déjà à ce projet.
Réglez simplement vos lunettes sur NTSC (ou Auto) et choisissez un canal.

| Drone / caméra | Pourquoi il n'y a rien à régler | Source (ouverte, se charge) |
|---|---|---|
| **RunCam Nano 4 ("NTSC ONLY")** (NTSC uniquement) | La page de téléchargement de RunCam nomme le produit "RunCam Nano 4 (NTSC ONLY)" : NTSC fixe. | <https://www.runcam.com/download/racernano/Racer-Nano-Manual.pdf> (a renvoyé la liste de téléchargements de RunCam). |
| **Happymodel Mobula6** (RunCam Nano 3) | La fiche technique indique seulement "Signal System: NTSC" (système de signal : NTSC). | <https://www.happymodel.cn/index.php/2019/11/22/happymodel-mobula6-1s-65mm-brushless-whoop-drone/> |
| **EMAX Tinyhawk II** (RunCam Nano 2) | La RunCam Nano 2 montée d'origine est une caméra NTSC ; pas de réglage PAL. | <https://shop.emax-usa.com/products/emax-tinyhawk-2-indoor-fpv-racing-drone-rtf> (le manuel PDF ne contient que des images, impossible à citer). |
| **BetaFPV Cetus FPV Kit** (caméra C02) | La caméra C02 est en NTSC ; VTX fixé à 25 mW. | <https://betafpv.com/products/cetus-fpv-kit> |
| **BetaFPV Meteor65 (analogique)** (caméra C01/C02) | La caméra d'origine est uniquement NTSC ; **aucun** réglage de Betaflight ne change le standard d'une caméra analogique. | Les pages BetaFPV des C01/C02 n'ont **pas** pu être ouvertes pendant cette session (accès limité) ; l'information « uniquement NTSC » vient de fiches de revendeurs : **non vérifiée auprès du fabricant** ici. |

**Piège de nom : la RunCam « Nano 4 ».** Il existe deux caméras différentes : la **« RunCam Nano 4
(NTSC ONLY) »** (fixe, rien à régler) et la **« RunCam Racer Nano 4 »** (réglable dans l'OSD, sous
SYSTEM). Vérifiez laquelle vous avez vraiment.

> **À propos de `not found` (non trouvé).** Quand ce guide dit qu'une page de fabricant « n'a pas pu
> être ouverte » ou qu'un libellé de menu est « non vérifié », c'est un manque signalé
> honnêtement : les sites des fabricants ont bloqué la lecture automatisée pendant les recherches.
> Le manuel papier fourni avec votre caméra a le dernier mot : vérifiez-y le chemin exact du menu
> avant de vous y fier.

---

## 3. Régler la puissance minimale et un canal

Deux façons de faire : depuis Betaflight, ou avec le bouton du VTX.

### A) Depuis Betaflight

1. **Déclarez le VTX dans Betaflight.** Dans l'onglet Ports, réglez l'UART du VTX sur **"TBS
   SmartAudio"** ou **"IRC Tramp"**. À partir de Betaflight 4.1, il faut aussi charger une **VTX
   Table** (table VTX) : Configurator → onglet **Video Transmitter** (émetteur vidéo) → **Load from
   file** (charger depuis un fichier) → **Save** (enregistrer), ce qui écrit la table dans le
   contrôleur de vol.
2. **Choisissez la puissance la plus basse.** Citation exacte du guide VTX de Betaflight :
   *"If the VTX can be turned off then POWER 0 will turn off the VTX and POWER 1 will set the
   VTX into its lowest power output. If the VTX cannot be turned off then POWER 0 will set the
   VTX into its lowest power output."* (Si le VTX peut être éteint, POWER 0 l'éteint et POWER 1 le
   met à sa puissance la plus basse. S'il ne peut pas être éteint, POWER 0 le met à sa puissance la
   plus basse.) **POWER 1 est donc la plus basse puissance réelle** (en général 25 mW) ; POWER 0
   correspond à l'arrêt ou au « pit mode » (mode stand). Niveaux de puissance dans la CLI, citation
   exacte : *SmartAudio "0=25mW, 1=25mW, 2=200mW, 3=500mW, 4=800mW"* ; *IRC-Tramp "0=25mW, 1=25mW,
   2=100mW, 3=200mW, 4=400mW, 5=600mW"*.
3. **Choisissez un canal** dans la CLI : `set vtx_band = 4`, `set vtx_channel = 6`, puis `save`
   (numéros de bande et de canal à votre choix).
4. **Pratique au banc :** `set vtx_low_power_disarm = ON`. Citation exacte : *"If ON and the flight
   controller is disarmed, the video transmitter output power will be set to its lowest value
   (vtx_power=1)."* (Avec ON, quand le contrôleur de vol est désarmé, la puissance de l'émetteur
   vidéo est mise à sa valeur la plus basse, vtx_power=1.)
5. **Ou utilisez le menu OSD dans vos lunettes :** ouvrez le menu OSD (gaz au centre + lacet à
   gauche + tangage vers l'avant), allez dans **Feature → VTX SA** (fonctions → VTX SmartAudio) ou
   **VTX TR** (Tramp), réglez **Band / Channel / Power** (bande / canal / puissance) en choisissant
   la puissance la plus basse, puis **SET → Confirm** (appliquer → confirmer). Activez l'élément OSD
   "VTX Channel" (canal du VTX) pour voir à l'écran le canal et la puissance en cours.

Sources : guide VTX de Betaflight <https://betaflight.com/docs/wiki/guides/current/VTX> (toutes les
citations ci-dessus) et le pas-à-pas OSD <https://oscarliang.com/vtx-control/>.

### B) Avec le bouton du VTX

Beaucoup de VTX ont un seul bouton. Voici le fonctionnement documenté par Betaflight (maintenir,
puis relâcher) :

| Maintenez le bouton pendant… | Effet | Clignotements de la LED |
|---|---|---|
| 25 ms – 1 s | Passe au **canal** suivant | 4 |
| 1 s – 3 s | Passe à la **bande** suivante | 3 |
| 3 s – 5 s | Passe à la **puissance** suivante | 2 |
| 5 s ou plus | **Enregistre** dans le contrôleur de vol | 1 |

Citations exactes : *"While the VTX button is held the STATUS 2 LED will flash N times per second
indicating the action that will be taken when the button is released."* (Tant que le bouton du VTX
est maintenu, la LED STATUS 2 clignote N fois par seconde pour indiquer l'action qui sera faite au
relâchement.) et *"The VTX button works with ALL VTX systems including onboard RTC6705, Tramp and
SmartAudio."* (Le bouton VTX fonctionne avec TOUS les systèmes VTX, y compris RTC6705 intégré,
Tramp et SmartAudio.) Un appui court change donc le canal, un appui plus long change la bande, et
un appui encore plus long change la puissance.
Source : <https://betaflight.com/docs/wiki/guides/current/VTX>

> **`not found` (non trouvé) :** les durées d'appui exactes varient selon la marque sur les
> **modules VTX autonomes**. Le manuel de chaque module fait autorité. Ce guide donne le
> fonctionnement de Betaflight, qui est le plus courant, mais vérifiez les durées dans le manuel de
> votre module.

---

## 4. Liste de contrôle rapide pour ce projet

1. Caméra réglée sur **NTSC** (section 2), ou caméra déjà en NTSC.
2. VTX à sa **puissance la plus basse** : POWER 1 / 25 mW (section 3).
3. Un **canal** que vous connaissez, pris dans la table que parcourt le script de démarrage (par
   exemple `R1 = 5658 MHz` ; la liste complète est dans `release/v0.3.1/analog_start.sh`).
4. Au banc, gardez le drone **à quelques mètres des lunettes** (README du projet).

---

*Rédigé pour l'issue #48. Les sources ont été ouvertes et confirmées pendant les recherches ; les
mentions `not found` / « non vérifié » signalent honnêtement les endroits où la page du fabricant
n'a pas pu être lue, et où le manuel papier fourni dans la boîte a le dernier mot. Fichiers de
référence : `release/v0.3.1/README.md`, `release/v0.3.1/analog_start.sh` (la table des canaux),
`docs/contribute/README.md`.*
