Translated from HOW-IT-WORKS.md at commit `dd6f7eb`

# Comment ça marche : de la caméra du drone à l'écran des lunettes

Un schéma de chaque mode, pour les pilotes. Il y a deux façons de voir un drone analogique dans les DJI Goggles 3.
Celle que vous utilisez dépend du firmware de vos lunettes. Chaque case et chaque flèche ci-dessous vient d'une page
de ce dépôt, dont le lien figure sous chaque schéma.

## Mode temporaire (« Try it », essayer) avec le firmware 01.00.1400 : lancé depuis un PC Windows

```mermaid
flowchart LR
    CAM["Caméra analogique du drone"] --> VTX["Émetteur vidéo du drone"]
    VTX -->|"Vidéo FM 5,8 GHz"| RADIO
    subgraph PC["PC Windows, lunettes branchées par câble USB"]
        SCRIPT["analog_v04.sh start dans Git Bash,<br/>avec votre fréquence"]
        GGL["Installateur de Shramko Goggles Link"]
        SCRIPT -->|"le lance, seulement si son<br/>SHA-256 fait partie de ceux qu'il connaît"| GGL
    end
    subgraph GOG["DJI Goggles 3, firmware 01.00.1400"]
        RADIO["La radio des lunettes,<br/>avec le hook radio"]
        DEC["Décodeur couleur"]
        WR["Écriture à l'écran"]
        SCREEN["Écran des lunettes"]
        RADIO --> DEC
        DEC --> WR
        WR --> SCREEN
    end
    GGL -.->|"active le mode service"| GOG
    SCRIPT -.->|"le démarre, l'arrête, puis<br/>rétablit radio et écran DJI"| GOG
```

- La caméra et l'émetteur vidéo du drone envoient une vidéo FM 5,8 GHz ordinaire. Pas de module récepteur, rien à
  souder : la radio des lunettes elles-mêmes la capte.
- Vous lancez un script sur un PC Windows. Il exécute l'installateur de Shramko Goggles Link uniquement pour activer
  le mode service, et seulement si le SHA-256 de l'installateur fait partie de ceux qu'il connaît. Il fait ensuite
  fonctionner le moteur dans les lunettes pendant la durée que vous indiquez (`--seconds`, 3600 au maximum).
- Le moteur se compose d'un hook radio (point d'accroche dans la radio), d'un décodeur couleur et d'un module
  d'écriture à l'écran. Ils viennent de tinkerglass, de Zuim.
- Quand le temps est écoulé, ou si vous appuyez sur Ctrl+C, le script remet en place le firmware radio et l'écran de
  DJI, puis affiche `RESTORED` (rétabli). Rien de ce qu'il change ne survit à une extinction.
- Il fonctionne uniquement avec le 01.00.1400, et c'est vous qui indiquez la fréquence de votre émetteur.
- Ne tapotez pas deux fois les lunettes pendant que l'analogique fonctionne.
- La v0.4.1-alpha est une préversion : son lanceur modifié n'a pas encore été exécuté sur des lunettes.

**D'où viennent ces informations :**
[README : les deux modes](../../../README.md#two-modes) ·
[README : téléchargement](../../../README.md#download) ·
[README : la version courte et honnête](../../../README.md#the-short-honest-version) ·
[README de la version v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[docs/STATUS.md (le lanceur modifié de la v0.4.1 n'a pas encore été exécuté sur des lunettes)](../../STATUS.md) ·
[docs/ARCHITECTURE.md (le signal : vidéo FM 5,8 GHz, NTSC)](../../ARCHITECTURE.md)

## Mode permanent (« Keep it », garder) avec le firmware 01.00.1600 : ANALOG dans le menu des lunettes

```mermaid
flowchart LR
    CAM["Caméra analogique du drone"] --> VTX["Émetteur vidéo du drone"]
    VTX -->|"Vidéo FM 5,8 GHz"| RADIO
    subgraph GOG["DJI Goggles 3, firmware 01.00.1600 :<br/>après l'installation, plus besoin de PC"]
        MENU["Liste Select Aircraft (choisir l'appareil) :<br/>Status > Switch (état > changer)"]
        RADIO["La radio des lunettes"]
        TG["tinkerglass avec son mod analogique"]
        SCREEN["Écran des lunettes"]
        O4["Liaison numérique DJI"]
        MENU -->|"ANALOG (analogique), puis bande et canal"| TG
        MENU -.->|"ou votre O4"| O4
        RADIO --> TG
        TG --> SCREEN
    end
    subgraph SETUP["Mode permanent : une seule fois, depuis un PC"]
        CMD["analog_menu.ps1 install"]
        GGL["Installateur de Shramko Goggles Link :<br/>active le mode service"]
        CMD -->|"le lance si les lunettes n'ont pas adb"| GGL
    end
    CMD -.->|"installe tinkerglass"| GOG
```

- En mode permanent, vous utilisez un PC une seule fois, pour l'installation. Après un allumage, les lunettes n'ont
  pas adb ; le script exécute donc l'installateur de Shramko Goggles Link pour activer le mode service. Ensuite,
  `install` (installer) met dans les lunettes tinkerglass, de Zuim, avec son mod analogique de MacieGx.
- Après cela, plus besoin de PC. ANALOG est un appareil de plus dans la liste *Select Aircraft* des lunettes
  (*Status > Switch*). Choisissez ANALOG, puis la bande et le canal de votre caméra.
- Pour revenir au numérique DJI, choisissez votre O4 dans la même liste.
- L'installation reste après une extinction ; `remove` (supprimer) retire tout.
- Si vous préférez que rien ne reste, le mode temporaire (« Try it ») existe aussi avec le 01.00.1600 : `try`
  (essayer) met la même entrée ANALOG uniquement dans la mémoire des lunettes, jusqu'à ce que vous les éteigniez.
  `try` se lance depuis le PC et, après une extinction, plus rien ne tourne ni ne redémarre tout seul : vous relancez
  donc `try` depuis le PC après chaque allumage.
- Il fonctionne avec le 01.00.1600. Ne mettez pas votre firmware à jour pour cela : avec le 01.00.1400, utilisez le
  mode décrit plus haut.

**D'où viennent ces informations :**
[README : les deux modes](../../../README.md#two-modes) ·
[README : téléchargement](../../../README.md#download) ·
[README : commencer ici](../../../README.md#start-here-even-if-you-cant-code) ·
[README : la version courte et honnête](../../../README.md#the-short-honest-version) ·
[README de la version v0.5.0-alpha](../../../release/v0.5/README.md) ·
[README de la version v0.6.0-alpha](../../../release/v0.6.0/README.md) ·
[docs/ARCHITECTURE.md (le signal : vidéo FM 5,8 GHz, NTSC)](../../ARCHITECTURE.md)

## Ce qui est identique dans les deux modes

- La radio des lunettes elles-mêmes capte le drone analogique. Il n'y a pas de récepteur supplémentaire.
- Le moteur vient de tinkerglass, de Zuim.
- Fermez d'abord DJI Assistant 2, et ne démarrez jamais l'analogique pendant une mise à jour du firmware des lunettes.

**D'où viennent ces informations :**
[README : téléchargement](../../../README.md#download) ·
[README : commencer ici](../../../README.md#start-here-even-if-you-cant-code) ·
[README de la version v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[README de la version v0.5.0-alpha](../../../release/v0.5/README.md)
