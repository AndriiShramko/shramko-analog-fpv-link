Translated from FAQ.md at commit `733772c`

# FAQ des pilotes : la FPV analogique dans les DJI Goggles 3

Des réponses simples pour celles et ceux qui pilotent en FPV sans écrire de logiciel. Chaque réponse renvoie à la page
d'où elle vient. Cette page suit le README, les pages de version et la liste signée des versions tels qu'ils étaient
le 26 décembre 2026. Quand une chose n'est vraie que pour une version, la réponse précise laquelle, et pour quel
firmware des lunettes. Rien ici n'est une promesse sur les versions futures.

**1. Que fait ce projet ?**

Il affiche l'image d'une caméra FPV analogique 5,8 GHz ordinaire dans les DJI Goggles 3, reçue par la radio des
lunettes elles-mêmes. Aucun module récepteur n'est ajouté et rien n'est soudé. Il y a deux modes. Dans le mode
permanent (firmware 01.00.1600 uniquement), ANALOG (analogique) devient un appareil de plus dans la liste *Select
Aircraft* (choisir l'appareil) des lunettes et y reste après leur extinction. Dans le mode temporaire, tout est effacé
quand vous éteignez les lunettes (rien n'en fonctionne après une extinction ; quelques fichiers ou dossiers vides
peuvent rester jusqu'à ce que vous les supprimiez, voir la question 13). ([README : les deux
modes](../../../README.md#two-modes), [README : où en est le projet](../../../README.md#where-it-is-now),
[instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**2. Pourquoi l'utiliser ?**

Une seule paire de lunettes peut afficher l'analogique et le numérique DJI, sans module récepteur analogique séparé.
Avec le firmware 01.00.1600 (v0.6.0-alpha), vous passez d'ANALOG à votre O4 dans les lunettes mêmes, dans *Status >
Switch* (état > changer). Avec le firmware 01.00.1400, vous lancez l'analogique depuis un PC Windows, puis vous
éteignez et rallumez les lunettes avant de les réutiliser avec un drone DJI. Sur les DJI Goggles 3, cela marche
aujourd'hui (voir la question 7). ([README : les deux modes](../../../README.md#two-modes), [instructions de la
v0.6.0](../../../release/v0.6.0/README.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**3. Quelle est la différence avec un récepteur analogique classique ?**

Il n'y a pas de module récepteur. La radio 5,8 GHz déjà présente dans les Goggles 3 reçoit le signal analogique, et un
logiciel dans les lunettes le transforme en image. La radio d'origine n'a pas de mode de réception analogique : on y
entre par un hook (point d'accroche) volatil sur le cœur radio. Le logiciel qui produit l'image dépend de la version.
La v0.3.1 utilise le décodeur noir et blanc du projet. La v0.4.1 utilise le moteur de tinkerglass, de Zuim (hook
radio, décodeur couleur, écriture à l'écran). La v0.6.0 installe tinkerglass, de Zuim, avec son mod analogique de
MacieGx, comme le faisait la v0.5.4. ([README : la version courte et
honnête](../../../README.md#the-short-honest-version), [README : où en est le
projet](../../../README.md#where-it-is-now), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md), [README :
les deux modes](../../../README.md#two-modes))

**4. De quel matériel ai-je besoin ?**

Des DJI Goggles 3 et une caméra analogique 5,8 GHz avec son émetteur vidéo (pour la v0.6.0 : « une caméra ou un drone
analogique 5,8 GHz à regarder »). Le reste dépend de votre firmware et de la version :

- **Firmware 01.00.1600, v0.6.0-alpha :** Windows 10 ou 11. Son script télécharge lui-même adb et Python, une seule
  fois, et vérifie chacun d'eux. Ou bien n'importe quel ordinateur avec Python 3.9 ou plus récent et adb. Il faut
  aussi l'installateur de Shramko Goggles Link (versions 1.6.6 à 1.7.0) dans votre dossier Téléchargements : après un
  allumage, les lunettes n'ont pas adb, donc le script lance l'installateur pour activer le mode service. Cela vaut
  pour la ligne de commande ; avec Shramko Goggles Link 1.7.1 ou plus récent, vous ne tapez aucune commande (voir la
  question 14). Tant que le mode permanent fonctionne, adb est disponible tout seul.
- **Firmware 01.00.1400, v0.4.1-alpha (couleur) :** un câble USB de données, un PC Windows avec Git Bash et adb,
  l'installateur de Shramko Goggles Link (1.6.6 à 1.7.0 ; testé avec la 1.6.6) dans votre dossier Téléchargements, et
  la fréquence de votre émetteur en MHz.
- **Firmware 01.00.1400, v0.4.2-alpha en un clic (couleur, version d'essai pour les testeurs) :** un câble USB-C
  branché sur un port du PC lui-même, le drone et son émetteur vidéo allumés avant le démarrage, la caméra réglée sur
  NTSC, et l'installateur de Shramko Goggles Link (1.6.6 à 1.7.0) dans Téléchargements. Windows uniquement.
- **Firmware 01.00.1400, v0.3.1 en un clic (noir et blanc) :** un câble USB-C de données et un PC Windows. Le paquet
  télécharge lui-même adb, Python et Git Bash, et demande l'installateur de Shramko Goggles Link (la v0.3.1 demande la
  1.6.6 ; les versions plus récentes n'ont pas été vérifiées). Réglez la caméra sur NTSC et l'émetteur sur sa
  puissance la plus basse.

Fermez d'abord DJI Assistant 2. ([README : téléchargement](../../../README.md#download), [instructions de la
v0.6.0](../../../release/v0.6.0/README.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md), [paquet en
un clic v0.4.2](../../../release/oneclick-v0.4/README.md), [paquet en un clic](../../../release/oneclick/README.md),
[instructions de la v0.3.1](../../../release/v0.3.1/README.md))

**5. Quels lunettes, ordinateurs et firmwares sont pris en charge ?**

Les DJI Goggles 3. Pour les DJI Goggles N3 et les DJI Goggles 2, il existe des paquets expérimentaux que le projet n'a
pas lancés sur de telles lunettes (voir la question 17) ; la page de la version v0.4 indique que les Integra ne sont
pas prises en charge. Le firmware 01.00.1400 a la v0.3.1 et la v0.4.1, toutes deux temporaires et lancées depuis un PC
Windows, et la v0.4.2 comme version d'essai, pas encore lancée sur des lunettes. Le firmware 01.00.1600 a la v0.6.0,
avec les deux modes. Sur tout autre firmware des Goggles 3, la v0.6.0 refuse `try` (essayer) et `install` (installer)
et ne change rien, et la liste signée de Shramko Goggles Link ne propose aucune version analogique. Ne mettez pas
votre firmware à jour pour cela ; revenir à un firmware plus ancien n'est ni nécessaire ni conseillé. Sur Mac : pour
la v0.3.1, l'essai à blanc fonctionne, mais l'utilisation réelle n'est pas encore prise en charge ; la page de la v0.4
indique que le Mac n'est pas pris en charge ; la v0.6.0 peut se lancer depuis n'importe quel ordinateur avec Python
3.9 ou plus récent et adb, mais la documentation ne dit pas encore si elle a été essayée sur un Mac. Les vérifications
citées dans les pages de version ont été faites sur les lunettes du projet. (Voir aussi la question 16.) ([README :
les deux modes](../../../README.md#two-modes), [README : téléchargement](../../../README.md#download), [instructions
de la v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[instructions de la v0.4.2](../../../release/v0.4/README.md), [instructions de la
v0.6.0](../../../release/v0.6.0/README.md), [contrat Goggles Link](../../goggles-link-contract.md))

**6. Puis-je garder mes caméras et émetteurs analogiques actuels ?**

La documentation ne donne pas encore de liste des caméras et émetteurs qui fonctionnent ; les testeurs sont invités à
signaler les leurs. Le choix du canal dépend de la version. Avec le 01.00.1600 (v0.6.0), vous choisissez la bande et
le canal de votre caméra dans les lunettes. Avec le 01.00.1400, la v0.4.1 demande votre fréquence en MHz, par exemple
5658 pour R1. La recherche de canal de la v0.4.2 (bandes A B E F R) n'a pas encore été lancée sur de vraies lunettes.
La v0.3.1 parcourt 68 canaux et demande que l'émetteur soit à sa puissance la plus basse. Avec le 01.00.1400, réglez
la caméra sur NTSC (v0.3.1, v0.4.2) ; aucune caméra PAL n'a été essayée avec un drone sur la v0.4. Pour la v0.6.0, la
documentation ne dit pas encore s'il faut du NTSC ou du PAL. ([instructions de la
v0.6.0](../../../release/v0.6.0/README.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[instructions de la v0.4.2](../../../release/v0.4/README.md), [instructions de la
v0.3.1](../../../release/v0.3.1/README.md))

**7. Puis-je voler avec ?**

Oui. Avec le firmware 01.00.1600, ANALOG se trouve dans le menu des lunettes et affiche votre drone analogique en
couleur ; volez comme avec n'importe quel équipement FPV analogique, en suivant les règles de l'endroit où vous vivez.
Dites-nous ce que vous avez vu, en bien ou en mal. ([instructions de la v0.6.0](../../../release/v0.6.0/README.md))

**8. Qu'est-ce qui marche aujourd'hui ?**

- **Firmware 01.00.1400, v0.4.1-alpha (temporaire, depuis un PC) :** une image en couleur. Le 13 décembre, avec un
  drone équipé d'une caméra NTSC sur R1 (5658 MHz), l'image était propre : synchronisation 100 %, bruit 0 %. Après
  chaque utilisation, la radio de DJI et l'écran d'origine sont revenus. Cela représente un drone, un canal et une
  paire de lunettes, sur une table. La v0.4.1 est une préversion ; le [journal d'état](../../STATUS.md) note que son
  lanceur modifié n'a pas encore été exécuté sur des lunettes.
- **Firmware 01.00.1600, v0.6.0-alpha (les deux modes) :** ANALOG est dans le menu *Select Aircraft* des lunettes : un
  drone analogique en couleur, reçu par la radio des lunettes elles-mêmes. Sur les Goggles 3, c'est la même chose que
  la v0.5.4. Le 18 décembre, elle a été utilisée avec un drone : après un nouvel allumage, le mode permanent a démarré
  tout seul, ANALOG sur R1 (5658 MHz) a affiché une image en couleur avec les informations du drone à l'écran, un
  enregistrement de 29 s a été sauvegardé, `pause` (mettre en pause) et `resume` (reprendre) ont fonctionné, et le
  retour à l'O4 aussi. Le mode temporaire a été vérifié avec la v0.5.0 et la v0.5.1 : après un `try` et une
  extinction, plus rien n'en fonctionnait. `pause` vous rend l'écran de DJI et l'O4 en 30 secondes environ (sinon, il
  vous demande d'éteindre et de rallumer les lunettes), et `resume` ramène ANALOG. On peut parcourir la liste des
  canaux analogiques des lunettes pendant une recherche, et après la recherche la sélection reste sur le même canal
  s'il figure dans la nouvelle liste (sinon, elle passe à la ligne All channels (tous les canaux)).
- **Firmware 01.00.1400, v0.3.1 (aussi dans le paquet en un clic) :** une image en noir et blanc produite par le
  décodeur du projet, dans un seul oculaire, le droit quand vous portez les lunettes. En direct avec le drone, 82,2 %
  des lignes de l'image étaient rafraîchies en moyenne (75-88 %), soit environ 11 800 lignes par seconde. C'était la
  v0.3.1 elle-même ; le paquet en un clic n'a pas été lancé avec un drone.

([README : où en est le projet](../../../README.md#where-it-is-now), [README : les deux
modes](../../../README.md#two-modes), [README : téléchargement](../../../README.md#download), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[instructions de la v0.6.0](../../../release/v0.6.0/README.md), [instructions de la
v0.3.1](../../../release/v0.3.1/README.md), [paquet en un clic](../../../release/oneclick/README.md), [notes de la
v0.6.0](../../../release/RELEASE_NOTES-v0.6.0-alpha.md))

**9. Qu'est-ce qui est encore expérimental ou ne marche pas ?**

- **v0.4.1 (01.00.1400) :** une préversion ; le [journal d'état](../../STATUS.md) note que son lanceur modifié n'a pas
  encore été exécuté sur des lunettes.
- **v0.4.2 (01.00.1400) :** le paquet couleur en un clic et la recherche automatique de canal n'ont pas encore été
  lancés sur des lunettes, seulement sur un PC avec un simulateur à leur place. On cherche des testeurs.
- **v0.3.1 (01.00.1400) :** noir et blanc uniquement, et le gain est réglé pour un drone proche (testé jusqu'à 5 m).
  Les mouvements rapides de la caméra découpent l'image en bandes horizontales en retard (#58). Après une mise en
  route de la radio, la capture démarre au hasard dans un bon ou un mauvais état ; le script essaie donc jusqu'à 6
  mises en route.
- **v0.6.0 (01.00.1600) :** la sortie de secours par appuis sur BACK (retour) à l'allumage est dans le code de
  tinkerglass, mais n'a pas été essayée sur des lunettes. Si le mode permanent est installé et que vous utilisez le
  mode écran de PC de Shramko Goggles Link 1.7.0, éteignez et rallumez ensuite les lunettes.
- **v0.6.1 (01.00.1600) :** ajoute Screen Cast (l'écran des lunettes sur un PC), mais elle est retenue pour
  vérification. Après une session Screen Cast, les lunettes ne répondaient plus sur l'USB de service à l'allumage
  normal suivant, jusqu'à ce qu'on les éteigne et les rallume. La liste signée dit d'utiliser la v0.6.0 tant que ce
  point n'est pas réglé.
- **DJI Goggles N3 et DJI Goggles 2 :** expérimental, pas lancé par le projet sur de telles lunettes (voir la question
  17).
- **Mac :** v0.3.1 et v0.4 : l'utilisation réelle sur Mac n'est pas encore prise en charge. v0.6.0 : sa page dit
  qu'`analog_menu.sh` fonctionne sur Mac ; la documentation ne dit pas encore s'il y a été essayé.
- **Toutes versions :** la latence n'est encore prouvée sur aucune d'elles. Sur la v0.4, aucune caméra PAL n'a été
  essayée avec un drone. Les vérifications citées dans les pages de version ont été faites sur les lunettes du projet.

([README : les deux modes](../../../README.md#two-modes), [README : où en est le
projet](../../../README.md#where-it-is-now), [README : téléchargement](../../../README.md#download), [instructions de
la v0.4.2](../../../release/v0.4/README.md), [instructions de la v0.3.1](../../../release/v0.3.1/README.md),
[instructions de la v0.6.0](../../../release/v0.6.0/README.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md), [liste
signée des versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json))

**10. Quelle latence a vraiment été mesurée, et qu'est-ce qui n'est qu'un modèle ?**

La latence « glass-to-glass » (de l'objectif de la caméra à votre œil) n'est encore prouvée sur aucune version, v0.4.1
et v0.6.0 comprises. Lors d'un test au flash dans la nuit du 10 au 11 décembre, avec le décodeur noir et blanc du
projet (avant la v0.3.0 ; ni la v0.4.1 ni la v0.6.0), une réponse est apparue 35-55 ms après un flash (médiane
d'environ 48 ms), mais seulement pour 19 % des flashs ; le test en exige 25 %. Le modèle du projet, une estimation et
non un résultat, donne pour la version v0.1 environ 25-31 ms en moyenne (environ 45-70 ms dans les cas les plus
défavorables, 1 sur 20). Sur la v0.3.1, l'écriture par trame entière coûte environ +5 ms selon le modèle, ce qui n'est
pas encore prouvé ; `--writer front` supprime ce coût, mais ramène la déchirure de l'image. ([README : où en est le
projet](../../../README.md#where-it-is-now), [journal d'état](../../STATUS.md), [ce qui marche et ce qui ne marche
pas](../../KNOWLEDGE.md), [instructions de la v0.3.1](../../../release/v0.3.1/README.md))

**11. Quel est l'objectif de latence ?**

L'objectif annoncé est d'au plus 20 ms glass-to-glass, idéalement moins de 10 ms, avec 5 ms comme rêve. Au 11
décembre, la priorité annoncée était d'abord une image propre et pilotable, même à 30-50 ms, mais l'objectif d'au plus
20 ms demeure. C'est une cible vers laquelle le projet travaille, pas un résultat mesuré, et la question suivante
explique pourquoi « moins de 10 ms » ne peut concerner qu'une partie de la chaîne. ([journal d'état](../../STATUS.md),
[ce qui marche et ce qui ne marche pas](../../KNOWLEDGE.md))

**12. Pourquoi la latence moyenne ne peut-elle pas être inférieure à 10 ms ?**

Une caméra analogique capture chaque point de la scène une fois par trame. Cela coûte en moyenne 8,3 ms en NTSC et
10,0 ms en PAL, et la caméra ajoute environ 2 ms. Même avec un récepteur idéal, le plancher en NTSC est donc d'environ
10,3 ms, quoi que l'on construise. Ce qui peut passer sous 10 ms, c'est la part propre au projet (le récepteur et
l'affichage) : 7,1 ms en moyenne dans le modèle du 9 décembre du récepteur et de l'affichage du projet. Pour la v0.4.1
(décodeur couleur et écriture à l'écran de tinkerglass) et la v0.6.0 (tinkerglass avec son mod analogique), la
documentation ne le dit pas encore. ([étude du chemin d'affichage, section
3](../../latency/DISPLAY-ROUTE.md#3-why-under-10-ms-mean-glass-to-glass-is-impossible-with-an-analog-camera),
[instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**13. Est-ce sans danger pour mes lunettes, et qu'en est-il de ma garantie ?**

La seule ligne rouge du projet est que les lunettes doivent continuer à fonctionner : chaque changement est volatil ou
peut être annulé par une méthode testée. Ce qui reste dépend du mode :

- **Temporaire, 01.00.1400, v0.4.1 :** rien de ce qu'elle change ne survit à une extinction. Elle utilise
  l'installateur de Shramko Goggles Link uniquement pour activer le mode service.
- **Temporaire, 01.00.1400, v0.3.1 :** pendant son fonctionnement, elle modifie la mémoire de vos lunettes et de leur
  radio. Elle active le mode service (débogage USB) et met SELinux (un réglage de sécurité) en mode permissif jusqu'à
  l'extinction. Éteindre et rallumer les lunettes les ramène à leur état d'origine ; ses fichiers de programme restent
  dans un dossier des lunettes jusqu'à ce que vous les supprimiez.
- Avec le 01.00.1400, éteignez et rallumez les lunettes après une session, avant de les utiliser avec un drone DJI.
- **Temporaire, 01.00.1600 (`try` de la v0.6.0) :** tinkerglass fonctionne depuis un disque en mémoire vive ; ses
  réglages et son journal vont dans `/data/tinkerglass`. Après une extinction, plus rien ne tourne ni ne redémarre
  tout seul ; deux dossiers vides restent jusqu'à ce que vous lanciez `end` ou `remove` (supprimer).
- **Permanent, 01.00.1600 (`install` de la v0.6.0) :** il écrit tinkerglass et ses réglages dans les lunettes, plus
  deux petits fichiers de démarrage, d'abord sauvegardés dans les lunettes et sur votre PC. `remove` le retire, et
  `boot-off` (démarrage désactivé) le garde mais ne le lance pas à l'allumage. Si un démarrage se passe mal, le menu
  DJI d'origine revient tout seul. `install` laisse désactivé le mode USB de tinkerglass. Si vous l'activez (`usb-on`,
  USB activé), n'importe quel programme du PC peut écrire ou supprimer des fichiers dans les lunettes (partout sauf
  dans `/system` et `/vendor`), sans appairage.
- **Les deux modes de la v0.6.0** mettent SELinux en mode permissif jusqu'à l'extinction ; le mode permanent le refait
  à chaque allumage, jusqu'à `boot-off` ou `remove`. Rien n'est écrit dans `/system`, le chargeur de démarrage,
  l'emplacement de démarrage, les partitions brutes ou le firmware de la radio. Ces lunettes n'ont pas de partition de
  récupération, et on ne connaît aucun moyen de les reflasher.

C'est un projet indépendant et non officiel, qui n'est ni réalisé ni pris en charge par DJI. Toute modification des
lunettes peut avoir des conséquences sur votre garantie ou votre compte DJI ; le risque est pour vous. ([README : la
version courte et honnête](../../../README.md#the-short-honest-version), [README : la sécurité et vos
lunettes](../../../README.md#safety-and-your-goggles), [instructions de la v0.3.1](../../../release/v0.3.1/README.md),
[consignes de sécurité de la v0.3.1](../../../release/v0.3.1/SAFETY.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[instructions de la v0.6.0](../../../release/v0.6.0/README.md), [politique de sécurité](../../../SECURITY.md))

**14. Y a-t-il un installateur en un clic, et où sont les instructions ?**

- **Firmware 01.00.1400, noir et blanc (v0.3.1) :** oui. Décompressez, double-cliquez sur `START-HERE-WINDOWS.cmd`
  (commencer ici, Windows) et répondez à ses questions en langage simple. L'utilisation réelle demande les lunettes
  branchées en USB ; l'essai à blanc n'en a pas besoin. ([README : téléchargement](../../../README.md#download),
  [paquet en un clic](../../../release/oneclick/README.md))
- **Firmware 01.00.1400, couleur (v0.4.2) :** un paquet en un clic est sorti comme version d'essai. Il n'a pas encore
  été lancé sur des lunettes : [comment le
  tester](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134). ([paquet en un clic
  v0.4.2](../../../release/oneclick-v0.4/README.md))
- **Firmware 01.00.1400, couleur (v0.4.1) :** pas en un clic. Vous tapez quelques commandes dans Git Bash et indiquez
  la fréquence de votre caméra. Le [journal d'état](../../STATUS.md) note que son lanceur modifié n'a pas encore été
  exécuté sur des lunettes. ([README : les deux modes](../../../README.md#two-modes), [README :
  téléchargement](../../../README.md#download), [instructions de la
  v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))
- **Firmware 01.00.1600 (v0.6.0) :** pas besoin de Git Bash : vous tapez une commande PowerShell par étape. Son
  `install` est l'installation permanente, et `remove` retire tout. ([instructions de la
  v0.6.0](../../../release/v0.6.0/README.md))
- **Sans script :** oui, avec le firmware 01.00.1600. Shramko Goggles Link 1.7.1 ou plus récent installe l'analogique
  depuis son panneau Analog (analogique) : il choisit la bonne version pour votre firmware dans une liste signée et
  propose *Try it: gone after power-off* (essayer : disparaît à l'extinction), avec Start analog (démarrer
  l'analogique), et *Keep it: stays after power-off* (garder : reste après l'extinction), avec Install (installer) ;
  Stop analog (arrêter l'analogique) ou Remove (supprimer), dans la même fenêtre, le retire. Avec le firmware
  01.00.1400, il propose les paquets en un clic, la v0.4.2 (couleur) en premier. ([README :
  téléchargement](../../../README.md#download), [liste signée des
  versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [contrat
  Goggles Link](../../goggles-link-contract.md))

Le README donne le SHA-256 (une empreinte unique) des téléchargements v0.3.1 et v0.4.1, et les notes de version celui
de la v0.6.0 ; vérifiez-le avant de décompresser. Ne lancez que les zips des versions officielles ; ne lancez jamais
un programme pour lunettes que quelqu'un vous envoie. Fermez d'abord DJI Assistant 2, et ne démarrez jamais
l'analogique pendant une mise à jour du firmware des lunettes. ([README :
téléchargement](../../../README.md#download), [notes de la v0.6.0](../../../release/RELEASE_NOTES-v0.6.0-alpha.md),
[README : comment aider](../../../README.md#how-you-can-help))

**15. Comment suivre le projet, et comment aider sans écrire de code ?**

Lisez le [journal d'état](../../STATUS.md) pour suivre ce qui a été fait et ce qui vient ensuite. Signalez vos
résultats avec la v0.3.1 et la v0.6.0 dans l'[issue
#57](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57) ; pour la v0.4.1, ouvrez une
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues), comme l'indique sa page. On cherche des
testeurs avec le firmware 01.00.1400 pour la v0.4.2 dans l'[issue
#134](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134), et les propriétaires de Mac peuvent aider
dans l'[issue #29](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29). Sans écrire de code, vous
pouvez aussi prendre une tâche légère, ou aider pour les recherches, les traductions et la documentation : voir le
[guide du contributeur](../../contribute/README.md) et [CONTRIBUTING](../../../CONTRIBUTING.md). ([README :
téléchargement](../../../README.md#download), [instructions de la v0.6.0](../../../release/v0.6.0/README.md),
[instructions de la v0.3.1](../../../release/v0.3.1/README.md), [instructions de la
v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[instructions de la v0.4.2](../../../release/v0.4/README.md))

**16. Quelle version dois-je utiliser ?**

Cela dépend du firmware de vos lunettes. Ne mettez pas votre firmware à jour pour cela.

- **01.00.1600 :** v0.6.0-alpha, la version recommandée par la liste signée, depuis Shramko Goggles Link 1.7.1 ou plus
  récent, ou en ligne de commande : `try` pour le mode temporaire ou `install` pour le mode permanent. Une
  installation permanente faite par la v0.5.4 peut rester telle quelle. Si vous venez de la v0.5.3 ou d'une version
  plus ancienne : `remove` (ou `end`) d'abord, puis `install` (ou `try`). De même si vous avez la v0.6.1 : `remove`
  (ou `end`) d'abord. La v0.6.1 est plus récente, mais retenue pour vérification (voir la question 9). La v0.7.0 est
  pour les DJI Goggles N3 : sur les Goggles 3, son paquet installe le même tinkerglass que la v0.6.1 retenue ; restez
  donc sur la v0.6.0.
- **01.00.1400 :** v0.4.1-alpha pour la couleur, lancée depuis Git Bash. Ou le paquet en un clic v0.3.1 pour le noir
  et blanc, avec un double-clic. Ou, si vous êtes testeur, le paquet couleur en un clic v0.4.2, qui n'a pas encore été
  lancé sur des lunettes.
- **Tout autre firmware des Goggles 3 :** il n'existe pas de version analogique pour lui.

([README : téléchargement](../../../README.md#download), [README : les deux modes](../../../README.md#two-modes),
[README : où en est le projet](../../../README.md#where-it-is-now), [liste signée des
versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [notes de la
v0.6.0](../../../release/RELEASE_NOTES-v0.6.0-alpha.md), [page de la
v0.7.0](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.7.0-alpha), [contrat Goggles
Link](../../goggles-link-contract.md))

**17. J'ai des DJI Goggles N3 ou des DJI Goggles 2. Y a-t-il quelque chose pour moi ?**

Seulement des essais pour l'instant. Le projet ne possède ni les unes ni les autres et n'a pas lancé ses paquets
dessus ; les propriétaires sont invités à dire ce qu'ils constatent. Dans les deux cas, c'est temporaire uniquement :
il n'y a pas de mode permanent.

- **DJI Goggles N3, firmware 01.00.0900 uniquement :** v0.7.0-alpha, une préversion. Depuis la version 1.9.0, Shramko
  Goggles Link a un bouton de démarrage pour elle et ouvre tout seul, par le câble USB, l'accès dont il a besoin ;
  prenez la version la plus récente du programme. En ligne de commande, il faut un accès root par USB (adb root) déjà
  ouvert. Ses fichiers restent dans un seul dossier des lunettes jusqu'à ce que `end` les supprime.
- **DJI Goggles 2 :** `try` et `end` uniquement. Il vous faut votre propre accès root, et après chaque allumage la
  puce radio doit être mise en route depuis un PC, avec une étape d'un autre projet (OpenDJI).

Ne changez pas votre firmware pour cela. Pour signaler vos résultats : [issue
#73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73) pour les N3, [issue
#75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75) pour les Goggles 2. ([page de la
v0.7.0](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.7.0-alpha), [liste signée des
versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [module v0.6.0
pour les N3](../../../release/v0.6.0/models/n3/README.md), [module v0.6.0 pour les Goggles
2](../../../release/v0.6.0/models/g2/README.md))
