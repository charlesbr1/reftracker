# Pools, transports et workers sur Apple M4

[English](benchmarks-m4-pool.md) · Français · [Campagne M4 complète](benchmarks-m4.fr.md) · [Guide mémoire](footprint.fr.md)

Ces comparaisons ciblées utilisent 1343 JVM indépendantes, JMH 1.37 et HotSpot 27.0.1.1+4-22. Chaque scénario est trié sur sa médiane de débit non arrondie. L’écart apparié se calcule dans chaque ronde, par rapport au témoin de chaque expérience. L’étendue donne le plus petit et le plus grand écart apparié. Trois pipelines indépendants utilisent neuf threads applicatifs actifs et trois stocks séparés. Le classement peut varier entre rondes lorsque les résultats sont proches.

## Résultats par scénario

- [Stocks d’instances réutilisables](#stocks-dinstances-réutilisables)
- [Parité par emplacement face à ArrayBlockingQueue](#parité-par-emplacement-face-à-arrayblockingqueue)
- [Transport avec le même stock RefTracker](#transport-avec-le-même-stock-reftracker)
- [Transport SPSC minimal avec RefTracker](#transport-spsc-minimal-avec-reftracker)
- [Capacité de l’anneau SPSC](#capacité-de-lanneau-spsc)
- [Droits par message ou par groupe](#droits-par-message-ou-par-groupe)
- [Diffusion fixe avec davantage de lecteurs](#diffusion-fixe-avec-davantage-de-lecteurs)
- [Taille du pool et lecteurs par emprunt](#taille-du-pool-et-lecteurs-par-emprunt)
- [Producteurs concurrents sur un seul pool](#producteurs-concurrents-sur-un-seul-pool)
- [Producteurs concurrents sur un seul anneau](#producteurs-concurrents-sur-un-seul-anneau)
- [Jusqu’à un million d’instances](#jusquà-un-million-dinstances)
- [Aides à l’emprunt côté producteur](#aides-à-lemprunt-côté-producteur)
- [Débit pour des lots de télémétrie NDJSON](#débit-pour-des-lots-de-télémétrie-ndjson)
- [Tas occupé par les grands stocks](#tas-occupé-par-les-grands-stocks)
- [Allocations en télémétrie NDJSON](#allocations-en-télémétrie-ndjson)
- [Débit des workers natifs et virtuels](#débit-des-workers-natifs-et-virtuels)
- [Allocations des workers natifs et virtuels](#allocations-des-workers-natifs-et-virtuels)

## Stocks d’instances réutilisables

Tous les cas utilisent RefTracker 0.9, Disruptor pour le transport, un stock de 16 instances et des charges utiles sans identifiant. Chaque pipeline a un seul emprunteur et deux workers qui peuvent rendre le dernier droit. JCTools MPSC suppose un seul emprunteur. Les masques de bits et les indicateurs par emplacement ont la même hypothèse et choisissent les emplacements sans ordre FIFO. Chaque stock utilise une capacité fixe.

![Stocks d’instances réutilisables](charts/m4-pool-stock-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 pipeline | 1 | Indicateurs par emplacement | 1 667 948 | 1 577 411 – 1 757 656 | 0,042 | +61,6 | +57,1 – +79,0 |
| 64 o · 1 pipeline | 2 | JCTools MpscArrayQueue | 1 030 488 | 1 018 667 – 1 101 131 | 0,074 | +3,3 | +0,8 – +5,7 |
| 64 o · 1 pipeline | 3 | Masque de bits partagé | 1 004 599 | 971 298 – 1 036 138 | 0,072 | 0,0 | -4,3 – +1,4 |
| 64 o · 1 pipeline | 4 | ArrayBlockingQueue | 996 446 | 974 484 – 1 083 187 | 0,544 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 pipeline | 5 | Masque de bits vidé par lot | 674 179 | 671 766 – 680 097 | 0,103 | -32,5 | -37,2 – -30,8 |
| 64 o · 3 pipelines | 1 | Masque de bits partagé | 1 997 564 | 1 914 168 – 2 236 764 | 0,088 | +25,6 | +12,3 – +37,7 |
| 64 o · 3 pipelines | 2 | ArrayBlockingQueue | 1 633 500 | 1 520 538 – 1 733 981 | 1,299 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 pipelines | 3 | Indicateurs par emplacement | 1 586 843 | 1 498 632 – 1 680 524 | 0,107 | -0,6 | -11,8 – +3,4 |
| 64 o · 3 pipelines | 4 | JCTools MpscArrayQueue | 1 311 923 | 1 251 286 – 1 448 761 | 0,137 | -16,9 | -27,8 – -10,8 |
| 64 o · 3 pipelines | 5 | Masque de bits vidé par lot | 1 203 192 | 1 104 122 – 1 238 642 | 0,143 | -27,9 | -32,1 – -20,1 |
| 4 Kio · 1 pipeline | 1 | JCTools MpscArrayQueue | 556 139 | 555 782 – 556 990 | 0,135 | +1,2 | -1,2 – +4,5 |
| 4 Kio · 1 pipeline | 2 | Masque de bits vidé par lot | 556 018 | 553 387 – 574 812 | 0,125 | +0,8 | -1,0 – +8,0 |
| 4 Kio · 1 pipeline | 3 | ArrayBlockingQueue | 549 339 | 532 095 – 563 944 | 0,147 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 pipeline | 4 | Masque de bits partagé | 545 532 | 537 597 – 546 007 | 0,127 | -1,4 | -3,2 – +2,4 |
| 4 Kio · 1 pipeline | 5 | Indicateurs par emplacement | 545 018 | 542 086 – 547 404 | 0,127 | -0,8 | -3,8 – +2,9 |
| 4 Kio · 3 pipelines | 1 | Masque de bits vidé par lot | 1 231 578 | 1 189 840 – 1 273 285 | 0,138 | +3,4 | +2,2 – +13,1 |
| 4 Kio · 3 pipelines | 2 | JCTools MpscArrayQueue | 1 166 571 | 1 094 233 – 1 297 211 | 0,160 | -1,2 | -5,1 – +12,5 |
| 4 Kio · 3 pipelines | 3 | ArrayBlockingQueue | 1 153 140 | 1 125 954 – 1 240 801 | 1,592 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 pipelines | 4 | Masque de bits partagé | 1 065 929 | 1 022 303 – 1 149 331 | 0,161 | -9,2 | -14,6 – +2,1 |
| 4 Kio · 3 pipelines | 5 | Indicateurs par emplacement | 1 053 093 | 1 039 044 – 1 148 009 | 0,159 | -7,8 | -15,9 – -0,4 |

[Données JMH brutes](../benchmarks/results-m4/supplements/stock)

## Parité par emplacement face à ArrayBlockingQueue

Les deux modes utilisent RefTracker 0.9, un stock de 16 instances, Disruptor pour le transport et des charges utiles sans identifiant. Le stock à parité a un seul emprunteur, qui mémorise la parité prise pour chaque emplacement. Le dernier détenteur publie la parité suivante par une écriture de type release sur cet emplacement. L’emprunteur cherche la nouvelle parité par des lectures de type acquire. Le choix des emplacements suit l’ordre du balayage.

![Parité par emplacement face à ArrayBlockingQueue](charts/m4-pool-parity-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 pipeline | 1 | ArrayBlockingQueue | 994 356 | 955 471 – 1 257 487 | 0,526 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 pipeline | 2 | Parité par emplacement | 801 193 | 677 804 – 924 612 | 0,088 | -27,4 | -32,8 – -6,4 |
| 64 o · 3 pipelines | 1 | ArrayBlockingQueue | 1 663 609 | 1 545 087 – 1 913 185 | 1,324 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 pipelines | 2 | Parité par emplacement | 1 232 142 | 1 184 464 – 1 259 695 | 0,138 | -25,8 | -38,1 – -18,5 |
| 4 Kio · 1 pipeline | 1 | ArrayBlockingQueue | 558 275 | 529 880 – 569 063 | 0,355 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 pipeline | 2 | Parité par emplacement | 547 373 | 546 915 – 547 459 | 0,125 | -2,0 | -3,8 – +3,3 |
| 4 Kio · 3 pipelines | 1 | ArrayBlockingQueue | 1 235 129 | 1 141 520 – 1 253 095 | 1,566 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 pipelines | 2 | Parité par emplacement | 1 150 353 | 1 092 716 – 1 232 276 | 0,147 | -6,9 | -12,8 – +8,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/parity)

## Transport avec le même stock RefTracker

Chaque transport utilise le même stock RefTracker 0.9 et les mêmes trois threads par pipeline. Le producteur affecte un identifiant textuel réutilisé et les workers transfèrent des droits déjà détenus. Le premier étage admet au plus quatre messages jusqu’à la fin du relais. Chaque chemin utilise l’attente active. Chaque lot vérifie une lecture retardée après le réemploi de la position d’origine dans le transport.

![Transport avec le même stock RefTracker](charts/m4-pool-transport-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 pipeline | 1 | Disruptor | 1 887 168 | 1 839 787 – 1 916 057 | 0,312 | +22,9 | +19,5 – +25,2 |
| 64 o · 1 pipeline | 2 | ArrayBlockingQueue | 1 535 631 | 1 529 788 – 1 540 038 | 14,998 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 pipelines | 1 | Disruptor | 3 832 092 | 3 734 691 – 3 915 562 | 1,104 | +36,9 | +24,5 – +46,1 |
| 64 o · 3 pipelines | 2 | ArrayBlockingQueue | 2 798 834 | 2 555 400 – 3 145 442 | 18,513 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 pipeline | 1 | Disruptor | 562 941 | 549 998 – 576 012 | 0,047 | +8,8 | +4,7 – +12,4 |
| 4 Kio · 1 pipeline | 2 | ArrayBlockingQueue | 517 542 | 511 536 – 525 071 | 43,231 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 pipelines | 1 | Disruptor | 970 018 | 890 677 – 1 010 320 | 0,391 | +11,5 | -3,9 – +13,5 |
| 4 Kio · 3 pipelines | 2 | ArrayBlockingQueue | 894 594 | 841 049 – 926 472 | 32,631 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 1 pipeline | 1 | Disruptor | 3 111 | 2 971 – 3 116 | 6,804 | +0,1 | -4,2 – +3,6 |
| 1 Mio · 1 pipeline | 2 | ArrayBlockingQueue | 3 106 | 3 003 – 3 113 | 49,569 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 3 pipelines | 1 | Disruptor | 5 582 | 5 329 – 5 609 | 4,414 | +0,1 | -3,4 – +2,5 |
| 1 Mio · 3 pipelines | 2 | ArrayBlockingQueue | 5 544 | 5 474 – 5 583 | 30,226 | 0,0 | 0,0 – 0,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/transport)

## Transport SPSC minimal avec RefTracker

Chaque transport utilise le même stock RefTracker 0.9 et les mêmes trois threads par pipeline. Le producteur affecte un identifiant textuel réutilisé et les workers transfèrent des droits déjà détenus. Le premier étage admet au plus quatre messages jusqu’à la fin du relais. Chaque chemin utilise l’attente active. Chaque lot vérifie une lecture retardée après le réemploi de la position d’origine dans le transport. Les deux tableaux SPSC utilisent un Object[] du JDK et des accès release/acquire via VarHandle, avec un producteur et un relais. ArrayBlockingQueue, Disruptor et la première variante SPSC publient l’avancement du relais dans un objet Sequence de LMAX. Le tableau autonome garde chaque emplacement occupé jusqu’à la fin du relais. Les accès release/acquire à cet emplacement appliquent la même limite de quatre éléments.

![Transport SPSC minimal avec RefTracker](charts/m4-pool-minimal-transport-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 pipeline | 1 | Tableau SPSC autonome | 1 895 300 | 1 866 432 – 1 920 866 | 0,123 | +13,1 | +11,2 – +13,7 |
| 64 o · 1 pipeline | 2 | Tableau SPSC avec séquence partagée | 1 881 828 | 1 877 816 – 1 901 165 | 0,040 | +11,2 | +11,1 – +15,4 |
| 64 o · 1 pipeline | 3 | Disruptor | 1 847 629 | 1 842 231 – 1 915 364 | 0,212 | +10,7 | +9,0 – +13,1 |
| 64 o · 1 pipeline | 4 | ArrayBlockingQueue | 1 690 341 | 1 646 987 – 1 693 643 | 8,466 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 pipelines | 1 | Tableau SPSC autonome | 3 902 372 | 3 884 687 – 3 994 885 | 0,940 | +27,5 | +23,3 – +44,3 |
| 64 o · 3 pipelines | 2 | Tableau SPSC avec séquence partagée | 3 877 310 | 3 806 291 – 3 893 004 | 0,878 | +25,4 | +20,8 – +43,5 |
| 64 o · 3 pipelines | 3 | Disruptor | 3 863 125 | 3 726 371 – 3 912 247 | 1,153 | +24,9 | +19,2 – +43,0 |
| 64 o · 3 pipelines | 4 | ArrayBlockingQueue | 3 094 561 | 2 710 294 – 3 151 847 | 17,716 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 pipeline | 1 | Tableau SPSC autonome | 572 516 | 570 741 – 573 518 | 0,043 | +12,6 | +10,3 – +13,6 |
| 4 Kio · 1 pipeline | 2 | Disruptor | 563 937 | 550 303 – 578 603 | 0,039 | +10,4 | +8,2 – +13,6 |
| 4 Kio · 1 pipeline | 3 | Tableau SPSC avec séquence partagée | 560 264 | 559 471 – 572 532 | 0,043 | +10,7 | +9,1 – +11,4 |
| 4 Kio · 1 pipeline | 4 | ArrayBlockingQueue | 508 438 | 502 444 – 519 634 | 39,430 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 pipelines | 1 | Tableau SPSC autonome | 997 444 | 984 573 – 1 006 737 | 0,372 | +9,4 | +6,8 – +16,4 |
| 4 Kio · 3 pipelines | 2 | Tableau SPSC avec séquence partagée | 992 614 | 959 664 – 1 029 488 | 0,359 | +9,0 | +3,1 – +19,8 |
| 4 Kio · 3 pipelines | 3 | Disruptor | 984 849 | 903 433 – 1 008 140 | 0,472 | +10,2 | -3,0 – +13,2 |
| 4 Kio · 3 pipelines | 4 | ArrayBlockingQueue | 910 324 | 859 289 – 931 197 | 33,409 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 1 pipeline | 1 | Tableau SPSC autonome | 3 116 | 3 114 – 3 117 | 6,680 | +0,1 | +0,1 – +0,3 |
| 1 Mio · 1 pipeline | 2 | Disruptor | 3 116 | 3 112 – 3 122 | 6,706 | +0,2 | 0,0 – +0,3 |
| 1 Mio · 1 pipeline | 3 | Tableau SPSC avec séquence partagée | 3 116 | 3 112 – 3 120 | 6,682 | +0,1 | +0,1 – +0,3 |
| 1 Mio · 1 pipeline | 4 | ArrayBlockingQueue | 3 111 | 3 108 – 3 114 | 46,564 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 3 pipelines | 1 | Disruptor | 5 595 | 5 537 – 5 638 | 4,383 | +0,3 | -1,2 – +1,6 |
| 1 Mio · 3 pipelines | 2 | ArrayBlockingQueue | 5 571 | 5 476 – 5 696 | 35,371 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 3 pipelines | 3 | Tableau SPSC autonome | 5 563 | 5 519 – 5 602 | 4,387 | -0,1 | -3,1 – +2,3 |
| 1 Mio · 3 pipelines | 4 | Tableau SPSC avec séquence partagée | 5 539 | 5 338 – 5 546 | 4,394 | -0,5 | -6,3 – +1,1 |

[Données JMH brutes](../benchmarks/results-m4/supplements/minimal-transport)

## Capacité de l’anneau SPSC

Un producteur, un relais et un lecteur asynchrone utilisent le même pool de 128 instances à toutes les capacités. Le relais garde sa case jusqu’à la restitution de son droit. Le lecteur asynchrone vérifie encore la première instance après 64 publications supplémentaires. Chaque résultat compte les messages entièrement traités sous charge continue. Quatre cases servent de témoin apparié.

![Capacité de l’anneau SPSC](charts/m4-pool-spsc-capacity-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o | 1 | 4 cases | 2 004 457 | 1 958 906 – 2 031 931 | 0,038 | 0,0 | 0,0 – 0,0 |
| 64 o | 2 | 64 cases | 1 998 646 | 1 937 035 – 2 033 862 | 0,037 | -0,3 | -4,7 – +3,8 |
| 64 o | 3 | 16 cases | 1 990 494 | 1 984 312 – 2 039 420 | 0,028 | -0,3 | -2,1 – +3,1 |
| 64 o | 4 | 8 cases | 1 976 842 | 1 975 601 – 1 979 471 | 0,030 | -1,3 | -2,8 – +0,9 |
| 64 o | 5 | 2 cases | 1 946 999 | 1 922 909 – 1 971 101 | 0,035 | -2,8 | -5,3 – +0,5 |
| 64 o | 6 | 1 case | 1 792 340 | 1 768 873 – 1 812 019 | 0,023 | -10,9 | -12,2 – -7,5 |
| 4 Kio | 1 | 8 cases | 550 518 | 513 970 – 561 388 | 0,047 | -0,4 | -5,4 – +2,2 |
| 4 Kio | 2 | 4 cases | 545 581 | 543 140 – 563 521 | 0,046 | 0,0 | 0,0 – 0,0 |
| 4 Kio | 3 | 64 cases | 545 453 | 544 735 – 546 696 | 0,046 | +0,1 | -3,3 – +0,4 |
| 4 Kio | 4 | 16 cases | 545 421 | 542 464 – 563 457 | 0,046 | -0,1 | -3,2 – +3,3 |
| 4 Kio | 5 | 2 cases | 544 845 | 544 628 – 563 759 | 0,045 | +0,1 | -3,3 – +3,3 |
| 4 Kio | 6 | 1 case | 525 939 | 523 044 – 526 757 | 0,048 | -3,6 | -7,2 – -3,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/spsc-capacity)

## Droits par message ou par groupe

Chaque case Disruptor contient un groupe de messages de 64 o. Trois lecteurs fixes vérifient tous les octets. Le témoin apparié utilise seulement les séquences Disruptor. Les autres cas suivent aussi les droits par message ou par groupe. Dans ce banc, chaque mode réutilise le tableau entier d’un groupe. Les comparaisons mesurent le coût du suivi pour chaque taille de groupe. Le débit compte les messages terminés.

![Droits par message ou par groupe](charts/m4-pool-batch-ownership-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 1 message par groupe | 1 | Disruptor | 15 229 691 | 14 900 910 – 15 576 379 | 0,005 | 0,0 | 0,0 – 0,0 |
| 1 message par groupe | 2 | **RefTracker par groupe** | **8 427 909** | **8 410 580 – 8 563 405** | **0,008** | **-44,3** | **-45,8 – -43,5** |
| 1 message par groupe | 3 | **RefTracker par message** | **8 413 420** | **8 189 778 – 8 605 902** | **0,008** | **-44,4** | **-47,4 – -43,0** |
| 4 messages par groupe | 1 | Disruptor | 23 982 123 | 23 818 395 – 24 253 609 | 0,003 | 0,0 | 0,0 – 0,0 |
| 4 messages par groupe | 2 | **RefTracker par groupe** | **19 344 734** | **19 274 186 – 19 822 359** | **0,004** | **-19,0** | **-20,4 – -17,7** |
| 4 messages par groupe | 3 | **RefTracker par message** | **12 484 337** | **12 348 850 – 12 810 556** | **0,006** | **-47,7** | **-48,6 – -47,2** |
| 16 messages par groupe | 1 | Disruptor | 33 566 374 | 32 724 941 – 41 597 138 | 0,002 | 0,0 | 0,0 – 0,0 |
| 16 messages par groupe | 2 | **RefTracker par groupe** | **29 470 140** | **27 271 951 – 29 510 268** | **0,002** | **-14,8** | **-29,1 – -11,4** |
| 16 messages par groupe | 3 | **RefTracker par message** | **23 805 598** | **23 783 727 – 23 852 084** | **0,003** | **-29,1** | **-42,7 – -27,3** |

[Données JMH brutes](../benchmarks/results-m4/supplements/batch-ownership)

## Diffusion fixe avec davantage de lecteurs

Un seul producteur envoie seize messages par lot dans le même anneau Disruptor. Chaque lecteur parcourt chaque charge utile. L’application fait tourner un producteur et 1, 3, 9, 16, 32 ou 64 lecteurs en attente active. Au-delà de dix threads actifs, le M4 partage ses cœurs entre plusieurs threads. Disruptor natif sert de témoin apparié. La case redevient libre quand tous les lecteurs fixes ont terminé.

![Diffusion fixe avec davantage de lecteurs](charts/m4-pool-ring-scale-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 lecteur | 1 | Disruptor | 16 905 167 | 16 710 232 – 16 943 085 | 0,004 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 lecteur | 2 | synchronized | 14 813 232 | 14 687 118 – 15 233 825 | 0,005 | -11,9 | -13,3 – -9,7 |
| 64 o · 1 lecteur | 3 | Netty | 13 197 648 | 13 101 790 – 15 307 872 | 0,005 | -21,5 | -22,4 – -9,7 |
| 64 o · 1 lecteur | 4 | Neuf + GC | 13 187 015 | 13 097 988 – 13 192 192 | 104,005 | -22,0 | -22,2 – -21,6 |
| 64 o · 1 lecteur | 5 | **RefTracker** | **12 899 312** | **12 770 662 – 13 185 929** | **0,005** | **-23,7** | **-24,6 – -21,1** |
| 64 o · 1 lecteur | 6 | Jetty | 5 151 558 | 4 765 764 – 5 171 339 | 0,043 | -69,6 | -71,8 – -69,1 |
| 64 o · 3 lecteurs | 1 | Disruptor | 13 446 999 | 13 209 064 – 13 672 800 | 0,005 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 lecteurs | 2 | Neuf + GC | 10 332 463 | 9 950 339 – 10 541 554 | 104,007 | -23,1 | -25,4 – -22,3 |
| 64 o · 3 lecteurs | 3 | Netty | 5 775 468 | 5 773 368 – 6 793 537 | 0,012 | -57,0 | -57,8 – -48,6 |
| 64 o · 3 lecteurs | 4 | synchronized | 5 595 327 | 5 134 566 – 5 612 645 | 0,013 | -58,3 | -62,4 – -57,7 |
| 64 o · 3 lecteurs | 5 | **RefTracker** | **5 586 468** | **5 514 525 – 5 620 233** | **0,013** | **-58,6** | **-59,1 – -57,7** |
| 64 o · 3 lecteurs | 6 | Jetty | 3 690 082 | 3 571 266 – 4 276 863 | 0,060 | -72,7 | -73,6 – -67,6 |
| 64 o · 9 lecteurs | 1 | Disruptor | 5 085 969 | 4 912 154 – 5 308 327 | 0,014 | 0,0 | 0,0 – 0,0 |
| 64 o · 9 lecteurs | 2 | Neuf + GC | 3 276 755 | 2 615 420 – 3 749 361 | 104,022 | -34,1 | -50,7 – -27,1 |
| 64 o · 9 lecteurs | 3 | **RefTracker** | **2 026 171** | **1 921 098 – 2 071 908** | **0,034** | **-60,1** | **-63,8 – -58,0** |
| 64 o · 9 lecteurs | 4 | Netty | 1 990 715 | 1 818 774 – 2 079 268 | 0,036 | -61,0 | -63,8 – -59,6 |
| 64 o · 9 lecteurs | 5 | Jetty | 1 289 220 | 893 212 – 1 374 047 | 0,177 | -74,1 | -83,2 – -73,3 |
| 64 o · 9 lecteurs | 6 | synchronized | 1 244 591 | 949 674 – 1 375 794 | 0,059 | -75,6 | -81,5 – -72,6 |
| 64 o · 16 lecteurs | 1 | **RefTracker** | **1 604** | **1 548 – 1 712** | **41,661** | **+7,7** | **-1,9 – +15,3** |
| 64 o · 16 lecteurs | 2 | Netty | 1 600 | 1 544 – 1 631 | 42,005 | +3,6 | +0,3 – +15,0 |
| 64 o · 16 lecteurs | 3 | synchronized | 1 594 | 1 565 – 1 676 | 43,611 | +3,3 | -0,3 – +20,1 |
| 64 o · 16 lecteurs | 4 | Jetty | 1 581 | 1 519 – 1 671 | 126,561 | +2,5 | -6,6 – +24,5 |
| 64 o · 16 lecteurs | 5 | Neuf + GC | 1 559 | 1 524 – 1 645 | 146,960 | +0,4 | -5,2 – +22,6 |
| 64 o · 16 lecteurs | 6 | Disruptor | 1 545 | 1 343 – 1 627 | 43,803 | 0,0 | 0,0 – 0,0 |
| 64 o · 32 lecteurs | 1 | Neuf + GC | 570 | 564 – 584 | 233,227 | +13,3 | -5,1 – +20,9 |
| 64 o · 32 lecteurs | 2 | **RefTracker** | **555** | **526 – 587** | **126,066** | **+9,2** | **-9,6 – +20,6** |
| 64 o · 32 lecteurs | 3 | Jetty | 546 | 531 – 639 | 378,719 | +11,8 | -6,8 – +19,2 |
| 64 o · 32 lecteurs | 4 | Netty | 530 | 467 – 600 | 128,466 | +4,2 | -10,6 – +11,8 |
| 64 o · 32 lecteurs | 5 | synchronized | 530 | 483 – 572 | 132,099 | +5,2 | -18,7 – +18,0 |
| 64 o · 32 lecteurs | 6 | Disruptor | 510 | 474 – 594 | 131,656 | 0,0 | 0,0 – 0,0 |
| 64 o · 64 lecteurs | 1 | synchronized | 202 | 173 – 207 | 282,960 | +2,7 | -9,0 – +13,5 |
| 64 o · 64 lecteurs | 2 | Jetty | 200 | 186 – 207 | 1 044,050 | +4,4 | -6,9 – +13,2 |
| 64 o · 64 lecteurs | 3 | Neuf + GC | 199 | 184 – 211 | 432,681 | +1,1 | -2,8 – +15,9 |
| 64 o · 64 lecteurs | 4 | Netty | 199 | 183 – 208 | 313,945 | +5,2 | -8,4 – +11,1 |
| 64 o · 64 lecteurs | 5 | **RefTracker** | **197** | **194 – 218** | **331,163** | **+4,5** | **-2,2 – +15,1** |
| 64 o · 64 lecteurs | 6 | Disruptor | 191 | 182 – 200 | 333,644 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 lecteur | 1 | Neuf + GC | 606 701 | 606 386 – 608 400 | 4 136,115 | +14,6 | +14,4 – +15,0 |
| 4 Kio · 1 lecteur | 2 | Netty | 596 590 | 593 698 – 604 823 | 0,118 | +12,9 | +11,9 – +14,1 |
| 4 Kio · 1 lecteur | 3 | synchronized | 590 690 | 590 443 – 610 350 | 0,118 | +11,7 | +11,4 – +15,1 |
| 4 Kio · 1 lecteur | 4 | Jetty | 578 879 | 576 781 – 579 490 | 0,376 | +9,2 | +8,8 – +9,8 |
| 4 Kio · 1 lecteur | 5 | **RefTracker** | **576 276** | **574 878 – 578 030** | **0,122** | **+9,0** | **+8,5 – +9,0** |
| 4 Kio · 1 lecteur | 6 | Disruptor | 529 932 | 527 572 – 530 409 | 0,133 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 lecteurs | 1 | Neuf + GC | 568 388 | 552 204 – 578 973 | 4 136,122 | +22,8 | +7,2 – +38,3 |
| 4 Kio · 3 lecteurs | 2 | **RefTracker** | **532 827** | **527 670 – 534 552** | **0,133** | **+16,0** | **-1,4 – +30,5** |
| 4 Kio · 3 lecteurs | 3 | Netty | 531 918 | 531 251 – 532 082 | 0,135 | +15,4 | -1,3 – +31,6 |
| 4 Kio · 3 lecteurs | 4 | Jetty | 512 578 | 509 974 – 513 269 | 0,428 | +11,4 | -5,0 – +26,2 |
| 4 Kio · 3 lecteurs | 5 | synchronized | 512 335 | 511 640 – 515 514 | 0,138 | +11,2 | -5,1 – +27,5 |
| 4 Kio · 3 lecteurs | 6 | Disruptor | 460 635 | 404 203 – 538 983 | 0,153 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 9 lecteurs | 1 | Neuf + GC | 293 104 | 226 121 – 312 268 | 4 136,248 | +13,9 | -14,4 – +33,9 |
| 4 Kio · 9 lecteurs | 2 | Netty | 266 737 | 220 505 – 272 553 | 0,261 | +0,2 | -14,7 – +22,0 |
| 4 Kio · 9 lecteurs | 3 | Disruptor | 261 293 | 218 689 – 274 324 | 0,268 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 9 lecteurs | 4 | **RefTracker** | **252 350** | **197 123 – 263 777** | **0,271** | **-2,4** | **-23,7 – +11,1** |
| 4 Kio · 9 lecteurs | 5 | synchronized | 251 514 | 202 697 – 267 915 | 0,286 | -1,4 | -21,6 – +9,8 |
| 4 Kio · 9 lecteurs | 6 | Jetty | 250 718 | 245 240 – 257 409 | 0,858 | -3,5 | -7,2 – +12,1 |
| 4 Kio · 16 lecteurs | 1 | Netty | 1 531 | 1 330 – 1 545 | 46,042 | +2,5 | -12,7 – +5,1 |
| 4 Kio · 16 lecteurs | 2 | **RefTracker** | **1 508** | **1 427 – 1 564** | **46,144** | **+1,0** | **-6,4 – +6,3** |
| 4 Kio · 16 lecteurs | 3 | Disruptor | 1 499 | 1 445 – 1 541 | 48,334 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 16 lecteurs | 4 | Neuf + GC | 1 461 | 1 362 – 1 583 | 4 182,923 | -4,2 | -8,5 – +9,5 |
| 4 Kio · 16 lecteurs | 5 | synchronized | 1 446 | 1 439 – 1 543 | 47,121 | -3,9 | -5,9 – +6,8 |
| 4 Kio · 16 lecteurs | 6 | Jetty | 1 441 | 1 407 – 1 486 | 145,654 | -3,1 | -6,4 – -1,3 |
| 4 Kio · 32 lecteurs | 1 | **RefTracker** | **495** | **472 – 516** | **134,774** | **+1,3** | **-2,6 – +9,5** |
| 4 Kio · 32 lecteurs | 2 | synchronized | 489 | 455 – 494 | 135,463 | +2,3 | -9,6 – +3,7 |
| 4 Kio · 32 lecteurs | 3 | Jetty | 484 | 428 – 538 | 420,600 | -1,0 | -11,8 – +14,0 |
| 4 Kio · 32 lecteurs | 4 | Disruptor | 480 | 472 – 503 | 141,829 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 32 lecteurs | 5 | Neuf + GC | 467 | 399 – 484 | 4 277,562 | -2,4 | -20,7 – +1,6 |
| 4 Kio · 32 lecteurs | 6 | Netty | 455 | 424 – 492 | 135,362 | -6,5 | -12,6 – +3,4 |
| 4 Kio · 64 lecteurs | 1 | synchronized | 198 | 167 – 205 | 335,488 | +14,4 | -21,1 – +24,7 |
| 4 Kio · 64 lecteurs | 2 | Neuf + GC | 195 | 170 – 212 | 4 421,413 | +12,5 | -19,6 – +29,1 |
| 4 Kio · 64 lecteurs | 3 | **RefTracker** | **185** | **156 – 195** | **337,142** | **+8,7** | **-26,5 – +14,8** |
| 4 Kio · 64 lecteurs | 4 | Jetty | 183 | 145 – 213 | 897,662 | -5,4 | -14,9 – +29,4 |
| 4 Kio · 64 lecteurs | 5 | Disruptor | 173 | 164 – 212 | 346,344 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 64 lecteurs | 6 | Netty | 170 | 162 – 173 | 390,628 | -1,8 | -23,6 – +5,6 |

[Données JMH brutes](../benchmarks/results-m4/supplements/ring-scale)

## Taille du pool et lecteurs par emprunt

Ces cas utilisent le même cœur RefTracker, des charges utiles de 64 octets et un seul producteur. En mode individuel, chaque instance va à un worker à tour de rôle. En mode partagé, chaque worker lit la même instance et rend son propre droit. Le mode partagé effectue plus de travail par message. Le tableau compte les messages terminés et les lectures individuelles. L’écart apparié porte sur le débit de messages et prend la répartition individuelle pour témoin.

![Taille du pool et lecteurs par emprunt](charts/m4-pool-topology-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % | Lectures/s |
|---|---|---|---|---|---|---|---|---|
| 1 instance · 1 worker | 1 | Un worker par instance | 1 002 145 | 981 307 – 1 066 688 | 81,852 | 0,0 | 0,0 – 0,0 | 1 002 145 |
| 1 instance · 3 workers | 1 | Un worker par instance | 946 555 | 545 997 – 1 107 099 | 66,531 | 0,0 | 0,0 – 0,0 | 946 555 |
| 1 instance · 3 workers | 2 | Même instance partagée entre tous les workers | 548 922 | 431 528 – 613 571 | 165,684 | -36,7 | -61,0 – -3,8 | 1 646 765 |
| 1 instance · 9 workers | 1 | Un worker par instance | 478 092 | 417 189 – 503 381 | 65,837 | 0,0 | 0,0 – 0,0 | 478 092 |
| 1 instance · 9 workers | 2 | Même instance partagée entre tous les workers | 74 753 | 58 641 – 110 523 | 352,110 | -85,1 | -85,9 – -75,7 | 672 777 |
| 16 instances · 1 worker | 1 | Un worker par instance | 5 386 302 | 5 339 216 – 5 431 055 | 1,054 | 0,0 | 0,0 – 0,0 | 5 386 302 |
| 16 instances · 3 workers | 1 | Un worker par instance | 1 669 787 | 1 516 526 – 2 038 809 | 33,142 | 0,0 | 0,0 – 0,0 | 1 669 787 |
| 16 instances · 3 workers | 2 | Même instance partagée entre tous les workers | 661 323 | 568 039 – 893 030 | 108,975 | -58,5 | -66,0 – -56,2 | 1 983 968 |
| 16 instances · 9 workers | 1 | Un worker par instance | 647 519 | 465 541 – 755 367 | 36,706 | 0,0 | 0,0 – 0,0 | 647 519 |
| 16 instances · 9 workers | 2 | Même instance partagée entre tous les workers | 137 884 | 104 055 – 193 192 | 243,794 | -78,7 | -80,2 – -71,2 | 1 240 956 |
| 64 instances · 1 worker | 1 | Un worker par instance | 5 312 538 | 5 244 676 – 5 454 321 | 1,006 | 0,0 | 0,0 – 0,0 | 5 312 538 |
| 64 instances · 3 workers | 1 | Un worker par instance | 1 910 794 | 1 485 885 – 2 089 641 | 34,659 | 0,0 | 0,0 – 0,0 | 1 910 794 |
| 64 instances · 3 workers | 2 | Même instance partagée entre tous les workers | 867 291 | 665 916 – 973 610 | 94,275 | -54,3 | -58,6 – -50,1 | 2 601 874 |
| 64 instances · 9 workers | 1 | Un worker par instance | 716 687 | 587 425 – 760 927 | 33,959 | 0,0 | 0,0 – 0,0 | 716 687 |
| 64 instances · 9 workers | 2 | Même instance partagée entre tous les workers | 116 828 | 104 805 – 155 420 | 295,425 | -82,7 | -85,4 – -78,0 | 1 051 451 |

[Données JMH brutes](../benchmarks/results-m4/supplements/pool-topology)

## Producteurs concurrents sur un seul pool

De un à 64 threads producteurs JMH empruntent au même stock ArrayBlockingQueue. Chacun remplit puis vérifie 64 octets et rend l’instance avant son prochain emprunt. Chaque producteur détient sa propre instance pendant le traitement. Cette boucle utilise le pool directement. Le cas avec un seul producteur sert de témoin apparié.

![Producteurs concurrents sur un seul pool](charts/m4-pool-multi-producer-fr.svg)

| Scénario | Rang | Mode | Emprunts/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 1 instance | 1 | 1 producteur | 49 704 930 | 49 381 230 – 49 748 520 | <0,001 | 0,0 | 0,0 – 0,0 |
| 1 instance | 2 | 3 producteurs | 16 656 462 | 16 314 690 – 17 929 454 | 0,645 | -66,5 | -67,2 – -63,7 |
| 1 instance | 3 | 9 producteurs | 13 445 110 | 11 560 440 – 13 624 176 | 0,860 | -73,0 | -76,6 – -72,6 |
| 1 instance | 4 | 16 producteurs | 10 017 245 | 9 399 983 – 10 276 377 | 1,240 | -79,8 | -81,1 – -79,3 |
| 1 instance | 5 | 32 producteurs | 6 320 569 | 4 899 787 – 6 789 599 | 2,073 | -87,3 | -90,1 – -86,3 |
| 1 instance | 6 | 64 producteurs | 2 794 067 | 2 105 347 – 3 546 280 | 4,446 | -94,4 | -95,7 – -92,9 |
| 16 instances | 1 | 1 producteur | 49 879 690 | 49 794 778 – 49 909 336 | <0,001 | 0,0 | 0,0 – 0,0 |
| 16 instances | 2 | 16 producteurs | 21 907 841 | 21 296 848 – 23 337 817 | 0,417 | -56,0 | -57,3 – -53,2 |
| 16 instances | 3 | 9 producteurs | 21 888 134 | 21 626 575 – 21 952 815 | 0,447 | -56,1 | -56,7 – -55,9 |
| 16 instances | 4 | 3 producteurs | 21 443 044 | 21 116 073 – 21 933 146 | 0,501 | -57,0 | -57,7 – -56,0 |
| 16 instances | 5 | 32 producteurs | 21 439 895 | 21 274 309 – 23 636 617 | 0,396 | -57,0 | -57,4 – -52,6 |
| 16 instances | 6 | 64 producteurs | 17 982 828 | 17 532 121 – 18 095 228 | 0,496 | -63,9 | -64,8 – -63,7 |
| 64 instances | 1 | 1 producteur | 50 362 073 | 48 109 491 – 50 375 362 | <0,001 | 0,0 | 0,0 – 0,0 |
| 64 instances | 2 | 64 producteurs | 19 854 893 | 19 119 926 – 20 626 436 | 0,407 | -60,6 | -62,0 – -57,1 |
| 64 instances | 3 | 3 producteurs | 19 232 323 | 18 905 571 – 19 615 176 | 0,572 | -61,5 | -62,5 – -60,0 |
| 64 instances | 4 | 32 producteurs | 19 018 799 | 18 498 938 – 19 682 468 | 0,502 | -61,8 | -63,3 – -60,0 |
| 64 instances | 5 | 16 producteurs | 18 774 571 | 18 173 005 – 18 946 693 | 0,510 | -62,4 | -63,9 – -61,3 |
| 64 instances | 6 | 9 producteurs | 18 161 546 | 17 946 218 – 19 092 131 | 0,510 | -63,1 | -64,4 – -62,1 |

[Données JMH brutes](../benchmarks/results-m4/supplements/multi-producer)

## Producteurs concurrents sur un seul anneau

JMH lance 1, 3, 9, 16, 32 ou 64 producteurs sur un même anneau Disruptor multiproducteur de 64 cases. Trois lecteurs fixes parcourent chacun toute la charge utile. Chaque producteur réserve seize cases par lot et attend ses lecteurs. Le témoin apparié est Disruptor natif au même nombre de producteurs. Même avec un producteur, ce banc conserve le mode multiproducteur.

![Producteurs concurrents sur un seul anneau](charts/m4-pool-ring-producers-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 producteur | 1 | Disruptor | 12 991 593 | 12 662 016 – 13 027 031 | 0,005 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 producteur | 2 | Neuf + GC | 10 189 580 | 9 496 222 – 10 258 987 | 104,007 | -21,6 | -27,1 – -19,0 |
| 64 o · 1 producteur | 3 | Netty | 5 813 651 | 5 784 409 – 5 828 407 | 0,012 | -55,2 | -55,6 – -54,1 |
| 64 o · 1 producteur | 4 | synchronized | 5 741 690 | 5 578 999 – 6 078 497 | 0,012 | -55,8 | -57,2 – -52,0 |
| 64 o · 1 producteur | 5 | **RefTracker** | **5 564 725** | **5 547 327 – 5 614 071** | **0,013** | **-57,0** | **-57,2 – -56,2** |
| 64 o · 1 producteur | 6 | Jetty | 3 742 767 | 3 651 554 – 3 857 768 | 0,059 | -71,1 | -71,4 – -70,4 |
| 64 o · 3 producteurs | 1 | Disruptor | 12 923 413 | 11 621 538 – 16 255 093 | 0,006 | 0,0 | 0,0 – 0,0 |
| 64 o · 3 producteurs | 2 | Neuf + GC | 12 044 050 | 11 894 545 – 12 520 420 | 104,006 | -5,0 | -26,5 – +4,4 |
| 64 o · 3 producteurs | 3 | synchronized | 5 483 957 | 4 961 575 – 5 678 092 | 0,014 | -58,5 | -65,1 – -55,2 |
| 64 o · 3 producteurs | 4 | Netty | 5 329 269 | 4 500 163 – 6 174 157 | 0,014 | -55,7 | -72,3 – -53,8 |
| 64 o · 3 producteurs | 5 | **RefTracker** | **5 122 747** | **4 331 174 – 5 947 910** | **0,015** | **-61,2** | **-69,9 – -50,7** |
| 64 o · 3 producteurs | 6 | Jetty | 2 894 291 | 2 828 081 – 3 407 862 | 0,077 | -75,9 | -82,5 – -74,6 |
| 64 o · 9 producteurs | 1 | Disruptor | 4 031 130 | 4 016 576 – 4 078 807 | 0,022 | 0,0 | 0,0 – 0,0 |
| 64 o · 9 producteurs | 2 | Neuf + GC | 3 941 278 | 3 892 573 – 4 121 036 | 104,022 | -1,9 | -4,6 – +2,0 |
| 64 o · 9 producteurs | 3 | synchronized | 2 936 570 | 2 844 269 – 3 008 819 | 0,030 | -27,0 | -29,6 – -26,2 |
| 64 o · 9 producteurs | 4 | **RefTracker** | **2 848 849** | **2 474 088 – 3 378 059** | **0,031** | **-29,3** | **-38,4 – -17,2** |
| 64 o · 9 producteurs | 5 | Netty | 2 598 866 | 2 434 681 – 3 349 503 | 0,034 | -35,3 | -39,7 – -17,9 |
| 64 o · 9 producteurs | 6 | Jetty | 1 962 438 | 1 768 761 – 2 218 347 | 0,121 | -51,3 | -56,6 – -44,8 |
| 64 o · 16 producteurs | 1 | Disruptor | 569 352 | 506 707 – 642 019 | 0,183 | 0,0 | 0,0 – 0,0 |
| 64 o · 16 producteurs | 2 | synchronized | 521 237 | 362 063 – 553 888 | 0,205 | -10,3 | -39,3 – +8,0 |
| 64 o · 16 producteurs | 3 | Neuf + GC | 496 540 | 460 495 – 584 889 | 104,238 | -15,4 | -23,7 – +15,4 |
| 64 o · 16 producteurs | 4 | Netty | 471 336 | 447 184 – 508 287 | 0,239 | -19,2 | -21,4 – -6,5 |
| 64 o · 16 producteurs | 5 | Jetty | 453 484 | 411 155 – 638 421 | 0,533 | -16,1 | -31,3 – +7,0 |
| 64 o · 16 producteurs | 6 | **RefTracker** | **425 207** | **318 734 – 593 965** | **0,224** | **-24,9** | **-50,4 – +17,2** |
| 64 o · 32 producteurs | 1 | Neuf + GC | 6 855 | 5 862 – 7 162 | 109,912 | +11,8 | -4,1 – +42,0 |
| 64 o · 32 producteurs | 2 | Netty | 6 248 | 5 617 – 6 601 | 9,727 | +6,0 | -2,7 – +14,7 |
| 64 o · 32 producteurs | 3 | Jetty | 6 076 | 5 795 – 29 436 | 21,610 | +10,4 | -0,9 – +351,3 |
| 64 o · 32 producteurs | 4 | synchronized | 6 045 | 5 640 – 6 591 | 10,193 | +1,9 | -13,5 – +30,7 |
| 64 o · 32 producteurs | 5 | Disruptor | 5 934 | 5 044 – 6 523 | 9,492 | 0,0 | 0,0 – 0,0 |
| 64 o · 32 producteurs | 6 | **RefTracker** | **5 591** | **5 225 – 5 975** | **12,262** | **-5,7** | **-8,4 – +3,6** |
| 64 o · 64 producteurs | 1 | **RefTracker** | **6 130** | **5 166 – 6 410** | **11,358** | **+14,6** | **-10,5 – +40,4** |
| 64 o · 64 producteurs | 2 | Neuf + GC | 5 514 | 5 403 – 6 106 | 112,276 | +0,4 | -6,4 – +40,6 |
| 64 o · 64 producteurs | 3 | Disruptor | 5 501 | 4 341 – 5 771 | 8,776 | 0,0 | 0,0 – 0,0 |
| 64 o · 64 producteurs | 4 | Netty | 5 497 | 5 132 – 5 852 | 11,233 | +0,5 | -11,1 – +33,2 |
| 64 o · 64 producteurs | 5 | synchronized | 5 441 | 4 866 – 6 507 | 9,857 | +9,9 | -15,7 – +23,1 |
| 64 o · 64 producteurs | 6 | Jetty | 4 744 | 4 204 – 5 188 | 22,442 | -11,1 | -27,2 – +12,6 |
| 4 Kio · 1 producteur | 1 | Disruptor | 604 269 | 576 223 – 604 846 | 0,116 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 1 producteur | 2 | Neuf + GC | 577 212 | 576 291 – 578 190 | 4 136,123 | -4,4 | -4,6 – 0,0 |
| 4 Kio · 1 producteur | 3 | **RefTracker** | **545 127** | **544 099 – 545 956** | **0,130** | **-9,8** | **-10,0 – -5,3** |
| 4 Kio · 1 producteur | 4 | synchronized | 543 460 | 469 992 – 549 996 | 0,133 | -10,1 | -18,4 – -8,9 |
| 4 Kio · 1 producteur | 5 | Netty | 533 901 | 500 983 – 539 139 | 0,138 | -11,7 | -13,1 – -10,7 |
| 4 Kio · 1 producteur | 6 | Jetty | 511 322 | 509 695 – 512 009 | 0,429 | -15,3 | -15,4 – -11,5 |
| 4 Kio · 3 producteurs | 1 | Disruptor | 730 933 | 719 464 – 731 618 | 0,103 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 3 producteurs | 2 | Neuf + GC | 706 126 | 698 409 – 712 744 | 4 136,107 | -3,1 | -4,5 – -1,6 |
| 4 Kio · 3 producteurs | 3 | synchronized | 686 936 | 684 678 – 689 090 | 0,109 | -6,1 | -6,3 – -4,2 |
| 4 Kio · 3 producteurs | 4 | **RefTracker** | **681 882** | **661 979 – 688 808** | **0,109** | **-6,6** | **-9,5 – -4,4** |
| 4 Kio · 3 producteurs | 5 | Netty | 676 584 | 654 773 – 689 998 | 0,113 | -7,4 | -9,0 – -5,7 |
| 4 Kio · 3 producteurs | 6 | Jetty | 600 807 | 580 616 – 612 637 | 0,365 | -17,2 | -20,5 – -16,3 |
| 4 Kio · 9 producteurs | 1 | Disruptor | 735 659 | 703 888 – 800 045 | 0,124 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 9 producteurs | 2 | Neuf + GC | 713 819 | 705 352 – 752 468 | 4 136,129 | -3,2 | -5,9 – +0,8 |
| 4 Kio · 9 producteurs | 3 | Netty | 708 418 | 693 949 – 728 120 | 0,124 | -4,7 | -11,4 – +3,4 |
| 4 Kio · 9 producteurs | 4 | **RefTracker** | **689 034** | **638 015 – 728 666** | **0,128** | **-7,2** | **-16,1 – +0,3** |
| 4 Kio · 9 producteurs | 5 | synchronized | 681 286 | 663 468 – 716 252 | 0,129 | -8,7 | -10,5 – -3,0 |
| 4 Kio · 9 producteurs | 6 | Jetty | 615 468 | 591 197 – 652 614 | 0,372 | -17,3 | -18,7 – -13,7 |
| 4 Kio · 16 producteurs | 1 | Disruptor | 548 399 | 526 321 – 559 525 | 0,202 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 16 producteurs | 2 | Netty | 540 855 | 477 945 – 577 922 | 0,197 | -2,9 | -11,8 – +9,8 |
| 4 Kio · 16 producteurs | 3 | Neuf + GC | 540 793 | 523 235 – 592 951 | 4 136,190 | -1,3 | -6,5 – +12,7 |
| 4 Kio · 16 producteurs | 4 | **RefTracker** | **538 036** | **511 862 – 568 307** | **0,197** | **+0,7** | **-7,7 – +1,6** |
| 4 Kio · 16 producteurs | 5 | synchronized | 518 722 | 469 982 – 551 617 | 0,207 | -4,5 | -15,3 – +1,8 |
| 4 Kio · 16 producteurs | 6 | Jetty | 442 101 | 368 568 – 481 990 | 0,618 | -19,7 | -30,0 – -13,0 |
| 4 Kio · 32 producteurs | 1 | Jetty | 4 747 | 3 856 – 34 588 | 34,043 | +9,8 | -27,0 – +616,8 |
| 4 Kio · 32 producteurs | 2 | synchronized | 4 718 | 4 511 – 5 234 | 16,203 | +0,1 | -12,6 – +27,1 |
| 4 Kio · 32 producteurs | 3 | Disruptor | 4 660 | 4 119 – 5 281 | 15,764 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 32 producteurs | 4 | **RefTracker** | **4 558** | **4 201 – 4 965** | **16,538** | **+1,0** | **-20,5 – +14,0** |
| 4 Kio · 32 producteurs | 5 | Netty | 4 380 | 3 544 – 5 139 | 17,360 | -1,5 | -32,9 – +14,3 |
| 4 Kio · 32 producteurs | 6 | Neuf + GC | 4 195 | 4 067 – 4 912 | 4 153,226 | -5,5 | -22,7 – +9,3 |
| 4 Kio · 64 producteurs | 1 | synchronized | 4 609 | 4 247 – 20 564 | 15,537 | +17,4 | +5,1 – +393,1 |
| 4 Kio · 64 producteurs | 2 | Netty | 4 234 | 3 890 – 4 800 | 16,229 | +8,0 | -6,7 – +18,7 |
| 4 Kio · 64 producteurs | 3 | **RefTracker** | **4 154** | **3 695 – 4 524** | **16,185** | **+2,7** | **-8,6 – +15,4** |
| 4 Kio · 64 producteurs | 4 | Jetty | 4 135 | 4 024 – 4 354 | 27,855 | +4,6 | -2,0 – +7,6 |
| 4 Kio · 64 producteurs | 5 | Disruptor | 4 074 | 3 752 – 4 170 | 14,888 | 0,0 | 0,0 – 0,0 |
| 4 Kio · 64 producteurs | 6 | Neuf + GC | 3 900 | 3 685 – 4 582 | 4 152,609 | +0,1 | -11,6 – +11,6 |

[Données JMH brutes](../benchmarks/results-m4/supplements/ring-producers)

## Jusqu’à un million d’instances

Le banc préalloue un stock ArrayBlockingQueue. Chacun des 1, 9 ou 64 producteurs JMH emprunte, remplit, vérifie et rend une instance à la fois. Le nombre d’instances limite à 64 Mio le total des charges utiles. Le tas G1 est réglé à 512 Mio. Le témoin utilise un seul producteur avec le même stock.

![Jusqu’à un million d’instances](charts/m4-pool-large-stock-fr.svg)

| Scénario | Rang | Mode | Emprunts/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 16 o · 1 000 000 instances | 1 | 1 producteur | 80 964 120 | 80 334 865 – 81 738 198 | 0,002 | 0,0 | 0,0 – 0,0 |
| 16 o · 1 000 000 instances | 2 | 64 producteurs | 31 422 557 | 26 070 551 – 33 686 436 | 0,229 | -61,4 | -67,5 – -58,4 |
| 16 o · 1 000 000 instances | 3 | 9 producteurs | 29 597 032 | 28 783 178 – 29 920 477 | 0,300 | -63,5 | -64,4 – -63,0 |
| 64 o · 64 instances | 1 | 1 producteur | 44 568 147 | 44 362 306 – 44 834 959 | <0,001 | 0,0 | 0,0 – 0,0 |
| 64 o · 64 instances | 2 | 64 producteurs | 17 648 762 | 17 088 426 – 18 081 683 | 0,441 | -60,2 | -61,8 – -59,7 |
| 64 o · 64 instances | 3 | 9 producteurs | 17 583 314 | 16 393 283 – 17 900 445 | 0,606 | -60,4 | -63,4 – -60,0 |
| 64 o · 4 096 instances | 1 | 1 producteur | 43 682 439 | 42 938 192 – 43 699 580 | <0,001 | 0,0 | 0,0 – 0,0 |
| 64 o · 4 096 instances | 2 | 9 producteurs | 17 653 992 | 17 281 849 – 17 805 820 | 0,605 | -59,5 | -59,9 – -59,2 |
| 64 o · 4 096 instances | 3 | 64 producteurs | 17 052 070 | 16 770 272 – 17 635 154 | 0,532 | -60,6 | -61,6 – -59,6 |
| 64 o · 65 536 instances | 1 | 1 producteur | 43 381 859 | 42 888 745 – 43 536 622 | <0,001 | 0,0 | 0,0 – 0,0 |
| 64 o · 65 536 instances | 2 | 9 producteurs | 16 052 789 | 15 953 231 – 16 180 823 | 0,606 | -62,8 | -63,3 – -62,7 |
| 64 o · 65 536 instances | 3 | 64 producteurs | 14 036 471 | 13 380 369 – 14 606 828 | 0,666 | -67,5 | -69,3 – -66,3 |
| 64 o · 1 000 000 instances | 1 | 1 producteur | 43 122 858 | 42 997 051 – 43 281 337 | 0,003 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 000 000 instances | 2 | 9 producteurs | 19 289 718 | 18 840 578 – 19 487 888 | 0,536 | -55,2 | -56,3 – -55,0 |
| 64 o · 1 000 000 instances | 3 | 64 producteurs | 18 964 467 | 18 476 806 – 20 447 526 | 0,518 | -56,1 | -57,2 – -52,4 |
| 4 Kio · 16 384 instances | 1 | 9 producteurs | 1 776 846 | 1 700 498 – 1 820 987 | 2,475 | +180,2 | +163,5 – +183,1 |
| 4 Kio · 16 384 instances | 2 | 64 producteurs | 1 688 269 | 1 602 791 – 1 715 001 | 2,998 | +163,7 | +152,1 – +168,0 |
| 4 Kio · 16 384 instances | 3 | 1 producteur | 639 487 | 632 380 – 645 269 | 0,036 | 0,0 | 0,0 – 0,0 |
| 64 Kio · 1 024 instances | 1 | 64 producteurs | 273 972 | 273 660 – 274 400 | 1,257 | +559,7 | +545,8 – +568,8 |
| 64 Kio · 1 024 instances | 2 | 9 producteurs | 255 122 | 254 670 – 256 458 | 1,031 | +516,0 | +500,4 – +522,3 |
| 64 Kio · 1 024 instances | 3 | 1 producteur | 41 489 | 41 001 – 42 488 | 0,515 | 0,0 | 0,0 – 0,0 |
| 1 Mio · 32 instances | 1 | 64 producteurs | 55 855 | 53 813 – 57 730 | 15,557 | +2064,3 | +1936,9 – +2148,7 |
| 1 Mio · 32 instances | 2 | 9 producteurs | 16 252 | 16 227 – 16 269 | 2,350 | +528,1 | +515,8 – +535,8 |
| 1 Mio · 32 instances | 3 | 1 producteur | 2 588 | 2 552 – 2 642 | 8,217 | 0,0 | 0,0 – 0,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/large-stock)

## Aides à l’emprunt côté producteur

Chaque producteur JMH possède sa propre ArrayBlockingQueue. À chaque opération, il remplit, vérifie et rend une instance de 64 octets. Chaque aide a pour témoin les appels équivalents à la file. Les deux chemins d’allocation utilisent le même fournisseur, avec le stock disponible puis vide. Les octets alloués par opération incluent l’instance temporaire.

![Aides à l’emprunt côté producteur](charts/m4-pool-checkout-policy-fr.svg)

| Scénario | Rang | Mode | Emprunts/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| takeOrWait · stock disponible · 1 producteur | 1 | Appels directs à la file | 50 041 527 | 50 033 814 – 50 057 124 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrWait · stock disponible · 1 producteur | 2 | PoolCheckout | 50 028 326 | 49 680 581 – 50 048 565 | <0,001 | 0,0 | -0,7 – 0,0 |
| takeOrWait · stock disponible · 3 producteurs | 1 | PoolCheckout | 140 671 788 | 140 603 210 – 140 730 218 | <0,001 | 0,0 | 0,0 – +6,4 |
| takeOrWait · stock disponible · 3 producteurs | 2 | Appels directs à la file | 140 586 785 | 132 233 469 – 140 780 039 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrThrow · stock disponible · 1 producteur | 1 | PoolCheckout | 47 172 330 | 46 628 623 – 47 193 664 | <0,001 | 0,0 | -0,1 – +1,4 |
| takeOrThrow · stock disponible · 1 producteur | 2 | Appels directs à la file | 47 163 451 | 45 976 749 – 47 244 251 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrThrow · stock disponible · 3 producteurs | 1 | Appels directs à la file | 136 870 295 | 136 790 523 – 136 948 014 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrThrow · stock disponible · 3 producteurs | 2 | PoolCheckout | 136 865 071 | 136 804 198 – 137 078 332 | <0,001 | 0,0 | -0,1 – +0,1 |
| takeOrAllocate · stock disponible · 1 producteur | 1 | Appels directs à la file | 47 205 926 | 47 095 063 – 47 222 675 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrAllocate · stock disponible · 1 producteur | 2 | PoolCheckout | 45 811 660 | 45 701 549 – 45 817 816 | <0,001 | -3,0 | -3,2 – -2,7 |
| takeOrAllocate · stock disponible · 3 producteurs | 1 | PoolCheckout | 137 384 200 | 134 780 112 – 137 474 692 | <0,001 | +0,2 | -1,9 – +0,6 |
| takeOrAllocate · stock disponible · 3 producteurs | 2 | Appels directs à la file | 137 046 271 | 136 600 299 – 137 520 486 | <0,001 | 0,0 | 0,0 – 0,0 |
| takeOrAllocate · stock vide · 1 producteur | 1 | PoolCheckout | 49 811 513 | 48 710 156 – 49 864 969 | 160,000 | +3,1 | +0,7 – +3,1 |
| takeOrAllocate · stock vide · 1 producteur | 2 | Appels directs à la file | 48 354 607 | 48 323 923 – 48 384 394 | 160,000 | 0,0 | 0,0 – 0,0 |
| takeOrAllocate · stock vide · 3 producteurs | 1 | Appels directs à la file | 136 254 650 | 135 295 183 – 136 286 953 | 160,000 | 0,0 | 0,0 – 0,0 |
| takeOrAllocate · stock vide · 3 producteurs | 2 | PoolCheckout | 133 764 560 | 133 487 626 – 134 253 663 | 160,000 | -1,6 | -2,0 – -1,2 |

[Données JMH brutes](../benchmarks/results-m4/supplements/checkout-policy)

## Débit pour des lots de télémétrie NDJSON

Le producteur formate des relevés NDJSON pour du matériel de stockage frigorifique. Un worker répartit les relevés par appareil et par baie. L’autre vérifie les horodatages, cumule les températures et les vitesses des ventilateurs, puis compte les alertes. Les trois variantes effectuent le même travail. Le builder local publie une String immuable par message. Le builder par case ressert après le passage des deux lecteurs fixes. Le pool RefTracker leur donne deux droits sur le même buffer pendant la lecture.

![Débit pour des lots de télémétrie NDJSON](charts/m4-pool-telemetry-throughput-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 4 Kio | 1 | Builder par case | 639 932 | 630 906 – 649 207 | 0,032 | +1,7 | +1,0 – +4,0 |
| 4 Kio | 2 | Builder local → String | 626 359 | 624 374 – 630 017 | 4 136,033 | 0,0 | 0,0 – 0,0 |
| 4 Kio | 3 | **RefTracker + builder** | **620 315** | **529 246 – 624 531** | **0,034** | **-1,4** | **-15,2 – 0,0** |
| 16 Kio | 1 | **RefTracker + builder** | **172 634** | **145 204 – 173 068** | **0,121** | **+4,8** | **-10,3 – +5,0** |
| 16 Kio | 2 | Builder par case | 165 875 | 142 234 – 166 909 | 0,125 | +1,0 | -13,7 – +2,5 |
| 16 Kio | 3 | Builder local → String | 164 620 | 161 794 – 164 993 | 16 424,128 | 0,0 | 0,0 – 0,0 |
| 64 Kio | 1 | Builder local → String | 41 866 | 41 716 – 41 958 | 65 576,497 | 0,0 | 0,0 – 0,0 |
| 64 Kio | 2 | **RefTracker + builder** | **40 611** | **37 356 – 44 144** | **0,513** | **-2,8** | **-11,0 – +5,3** |
| 64 Kio | 3 | Builder par case | 39 632 | 36 155 – 42 459 | 0,527 | -5,3 | -13,3 – +1,2 |
| 256 Kio | 1 | Builder par case | 11 087 | 10 669 – 11 145 | 1,863 | +8,0 | +2,8 – +9,7 |
| 256 Kio | 2 | **RefTracker + builder** | **11 042** | **10 699 – 11 088** | **1,966** | **+7,2** | **+3,1 – +9,9** |
| 256 Kio | 3 | Builder local → String | 10 302 | 10 089 – 10 378 | 262 186,021 | 0,0 | 0,0 – 0,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/text-telemetry)

## Tas occupé par les grands stocks

La mesure utilise le même stock que le banc de débit. Elle relève cinq fois le tas après des GC explicites avant d’allouer le stock, puis cinq fois après. L’écart est la différence entre les deux médianes. Quatre JVM indépendantes par cas. Les chiffres portent sur le tas JVM et incluent les charges utiles.

![Tas occupé par les grands stocks](charts/m4-pool-large-stock-heap-fr.svg)

| Scénario | Rang | Mode | Hausse du tas (Mio) | Étendue observée |
|---|---|---|---|---|
| 16 o | 1 | 1 000 000 instances | 110,85 | 110,83 – 110,87 |
| 64 o | 1 | 64 instances | 0,01 | 0,01 |
| 64 o | 2 | 4 096 instances | 0,64 | 0,64 |
| 64 o | 3 | 65 536 instances | 10,25 | 10,25 |
| 64 o | 4 | 1 000 000 instances | 156,61 | 156,61 |
| 4 Kio | 1 | 16 384 instances | 66,33 | 66,22 – 66,38 |
| 64 Kio | 1 | 1 024 instances | 64,10 | 64,10 |
| 1 Mio | 1 | 32 instances | 64,00 | 64,00 |

[summary.csv](../benchmarks/results-m4/supplements/large-stock-heap/summary.csv)

## Allocations en télémétrie NDJSON

Le producteur formate des relevés NDJSON pour du matériel de stockage frigorifique. Un worker répartit les relevés par appareil et par baie. L’autre vérifie les horodatages, cumule les températures et les vitesses des ventilateurs, puis compte les alertes. Les trois variantes effectuent le même travail. Le builder local publie une String immuable par message. Le builder par case ressert après le passage des deux lecteurs fixes. Le pool RefTracker leur donne deux droits sur le même buffer pendant la lecture.

![Allocations en télémétrie NDJSON](charts/m4-pool-telemetry-allocation-fr.svg)

| Scénario | Rang | Mode | Octets alloués/opération | Étendue observée |
|---|---|---|---|---|
| 4 Kio | 1 | Builder par case | 0,032 | 0,032 – 0,033 |
| 4 Kio | 2 | **RefTracker + builder** | **0,034** | **0,034 – 0,040** |
| 4 Kio | 3 | Builder local → String | 4 136,033 | 4 136,033 |
| 16 Kio | 1 | **RefTracker + builder** | **0,121** | **0,120 – 0,145** |
| 16 Kio | 2 | Builder par case | 0,125 | 0,124 – 0,146 |
| 16 Kio | 3 | Builder local → String | 16 424,128 | 16 424,126 – 16 424,130 |
| 64 Kio | 1 | **RefTracker + builder** | **0,513** | **0,472 – 0,553** |
| 64 Kio | 2 | Builder par case | 0,527 | 0,489 – 0,568 |
| 64 Kio | 3 | Builder local → String | 65 576,497 | 65 576,496 – 65 576,505 |
| 256 Kio | 1 | Builder par case | 1,863 | 1,847 – 1,949 |
| 256 Kio | 2 | **RefTracker + builder** | **1,966** | **1,871 – 2,032** |
| 256 Kio | 3 | Builder local → String | 262 186,021 | 262 186,000 – 262 186,091 |

[text-telemetry](../benchmarks/results-m4/supplements/text-telemetry)

## Débit des workers natifs et virtuels

Un producteur natif confie des instances de 64 o à des workers qui attendent dans des files bloquantes. Les workers vérifient la charge utile et rendent leurs droits. Le scénario d’attente ajoute une attente simulée de 1 ms pendant laquelle le worker garde son droit. Chaque panneau indique la capacité du stock et le nombre de destinataires par envoi. Trois JVM indépendantes par cas. Les essais vont jusqu’à 256 threads natifs et 4 096 threads virtuels. Le débit des tâches est calculé à partir du débit des publications et du nombre de destinataires. Le banc vérifie toutes les tâches à la fin. L’allocation est mesurée sur toute la JVM. Avec 4 096 workers virtuels et l’attente simulée, un stock de 64 instances donne 41 955 publications/s. Un stock de 4 096 instances porte ce débit à 1 145 720 publications/s.

![Débit des workers natifs et virtuels](charts/m4-pool-virtual-workers-fr.svg)

| Scénario | Rang | Mode | Publications/s | Étendue observée | Tâches/s | Octets alloués/publication |
|---|---|---|---|---|---|---|
| Somme de contrôle · stock de 64 · 1 lecteur | 1 | 1 thread natif | 5 688 526 | 5 376 937 – 5 705 873 | 5 688 526 | 0,2 |
| Somme de contrôle · stock de 64 · 1 lecteur | 2 | 1 thread virtuel | 5 569 798 | 5 482 123 – 5 638 203 | 5 569 798 | 0,2 |
| Somme de contrôle · stock de 64 · 1 lecteur | 3 | 16 threads virtuels | 2 564 117 | 2 306 792 – 2 683 578 | 2 564 117 | 25,2 |
| Somme de contrôle · stock de 64 · 1 lecteur | 4 | 1 024 threads virtuels | 2 124 355 | 1 890 578 – 2 227 224 | 2 124 355 | 63,0 |
| Somme de contrôle · stock de 64 · 1 lecteur | 5 | 256 threads virtuels | 2 067 346 | 1 973 235 – 2 113 157 | 2 067 346 | 62,9 |
| Somme de contrôle · stock de 64 · 1 lecteur | 6 | 64 threads virtuels | 1 960 690 | 1 909 339 – 2 035 767 | 1 960 690 | 61,2 |
| Somme de contrôle · stock de 64 · 1 lecteur | 7 | 4 096 threads virtuels | 1 700 888 | 1 690 871 – 1 711 201 | 1 700 888 | 65,9 |
| Somme de contrôle · stock de 64 · 1 lecteur | 8 | 16 threads natifs | 754 966 | 751 065 – 757 457 | 754 966 | 32,6 |
| Somme de contrôle · stock de 64 · 1 lecteur | 9 | 64 threads natifs | 682 530 | 677 436 – 694 618 | 682 530 | 32,1 |
| Somme de contrôle · stock de 64 · 1 lecteur | 10 | 256 threads natifs | 446 299 | 433 307 – 449 293 | 446 299 | 32,7 |
| Attente 1 ms · stock de 64 · 1 lecteur | 1 | 4 096 threads virtuels | 41 955 | 41 855 – 42 007 | 41 955 | 174,9 |
| Attente 1 ms · stock de 64 · 1 lecteur | 2 | 1 024 threads virtuels | 41 859 | 41 821 – 42 073 | 41 859 | 170,4 |
| Attente 1 ms · stock de 64 · 1 lecteur | 3 | 64 threads virtuels | 41 856 | 41 820 – 41 860 | 41 856 | 167,7 |
| Attente 1 ms · stock de 64 · 1 lecteur | 4 | 256 threads virtuels | 41 813 | 41 767 – 41 847 | 41 813 | 169,9 |
| Attente 1 ms · stock de 64 · 1 lecteur | 5 | 64 threads natifs | 40 546 | 40 111 – 41 126 | 40 546 | 30,9 |
| Attente 1 ms · stock de 64 · 1 lecteur | 6 | 256 threads natifs | 38 744 | 38 236 – 39 272 | 38 744 | 36,2 |
| Attente 1 ms · stock de 64 · 1 lecteur | 7 | 16 threads natifs | 10 783 | 10 763 – 10 838 | 10 783 | 9,1 |
| Attente 1 ms · stock de 64 · 1 lecteur | 8 | 16 threads virtuels | 10 605 | 10 605 – 10 615 | 10 605 | 111,5 |
| Attente 1 ms · stock de 64 · 1 lecteur | 9 | 1 thread natif | 666 | 665 – 668 | 666 | 97,3 |
| Attente 1 ms · stock de 64 · 1 lecteur | 10 | 1 thread virtuel | 656 | 654 – 657 | 656 | 209,7 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 1 | 16 threads virtuels | 2 020 637 | 1 973 788 – 2 033 060 | 8 082 546 | 54,3 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 2 | 256 threads virtuels | 1 079 081 | 1 055 890 – 1 128 924 | 4 316 322 | 228,9 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 3 | 4 096 threads virtuels | 961 520 | 880 072 – 982 598 | 3 846 082 | 234,4 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 4 | 16 threads natifs | 195 791 | 193 766 – 197 482 | 783 166 | 126,2 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 5 | 256 threads natifs | 115 453 | 110 735 – 116 766 | 461 813 | 128,2 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 1 | 4 096 threads virtuels | 1 145 720 | 802 550 – 1 174 401 | 1 145 720 | 194,6 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 2 | 1 024 threads virtuels | 923 585 | 876 093 – 928 935 | 923 585 | 118,5 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 3 | 256 threads virtuels | 187 164 | 186 337 – 187 763 | 187 164 | 119,7 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 4 | 256 threads natifs | 177 243 | 176 639 – 177 618 | 177 243 | 3,6 |

[summary.csv](../benchmarks/results-m4/supplements/virtual-workers/summary.csv)

## Allocations des workers natifs et virtuels

Un producteur natif confie des instances de 64 o à des workers qui attendent dans des files bloquantes. Les workers vérifient la charge utile et rendent leurs droits. Le scénario d’attente ajoute une attente simulée de 1 ms pendant laquelle le worker garde son droit. Chaque panneau indique la capacité du stock et le nombre de destinataires par envoi. Trois JVM indépendantes par cas. Les essais vont jusqu’à 256 threads natifs et 4 096 threads virtuels. Le débit des tâches est calculé à partir du débit des publications et du nombre de destinataires. Le banc vérifie toutes les tâches à la fin. L’allocation est mesurée sur toute la JVM.

![Allocations des workers natifs et virtuels](charts/m4-pool-virtual-allocations-fr.svg)

| Scénario | Rang | Mode | Octets alloués/publication | Étendue observée |
|---|---|---|---|---|
| Somme de contrôle · stock de 64 · 1 lecteur | 1 | 1 thread virtuel | 0,2 | 0,2 – 0,3 |
| Somme de contrôle · stock de 64 · 1 lecteur | 2 | 1 thread natif | 0,2 | 0,1 – 0,3 |
| Somme de contrôle · stock de 64 · 1 lecteur | 3 | 16 threads virtuels | 25,2 | 24,5 – 26,1 |
| Somme de contrôle · stock de 64 · 1 lecteur | 4 | 64 threads natifs | 32,1 | 32,0 – 32,8 |
| Somme de contrôle · stock de 64 · 1 lecteur | 5 | 16 threads natifs | 32,6 | 32,6 – 32,7 |
| Somme de contrôle · stock de 64 · 1 lecteur | 6 | 256 threads natifs | 32,7 | 32,5 – 33,0 |
| Somme de contrôle · stock de 64 · 1 lecteur | 7 | 64 threads virtuels | 61,2 | 61,2 – 61,6 |
| Somme de contrôle · stock de 64 · 1 lecteur | 8 | 256 threads virtuels | 62,9 | 62,8 – 63,7 |
| Somme de contrôle · stock de 64 · 1 lecteur | 9 | 1 024 threads virtuels | 63,0 | 62,5 – 64,2 |
| Somme de contrôle · stock de 64 · 1 lecteur | 10 | 4 096 threads virtuels | 65,9 | 65,9 – 66,5 |
| Attente 1 ms · stock de 64 · 1 lecteur | 1 | 16 threads natifs | 9,1 | 8,9 – 9,1 |
| Attente 1 ms · stock de 64 · 1 lecteur | 2 | 64 threads natifs | 30,9 | 30,2 – 31,5 |
| Attente 1 ms · stock de 64 · 1 lecteur | 3 | 256 threads natifs | 36,2 | 35,8 – 36,3 |
| Attente 1 ms · stock de 64 · 1 lecteur | 4 | 1 thread natif | 97,3 | 97,3 |
| Attente 1 ms · stock de 64 · 1 lecteur | 5 | 16 threads virtuels | 111,5 | 111,4 – 111,8 |
| Attente 1 ms · stock de 64 · 1 lecteur | 6 | 64 threads virtuels | 167,7 | 167,7 |
| Attente 1 ms · stock de 64 · 1 lecteur | 7 | 256 threads virtuels | 169,9 | 169,4 – 171,1 |
| Attente 1 ms · stock de 64 · 1 lecteur | 8 | 1 024 threads virtuels | 170,4 | 169,5 – 170,5 |
| Attente 1 ms · stock de 64 · 1 lecteur | 9 | 4 096 threads virtuels | 174,9 | 171,8 – 176,1 |
| Attente 1 ms · stock de 64 · 1 lecteur | 10 | 1 thread virtuel | 209,7 | 209,7 – 210,3 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 1 | 16 threads virtuels | 54,3 | 52,1 – 59,5 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 2 | 16 threads natifs | 126,2 | 123,2 – 127,3 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 3 | 256 threads natifs | 128,2 | 127,4 – 128,2 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 4 | 256 threads virtuels | 228,9 | 227,8 – 228,9 |
| Somme de contrôle · stock de 64 · 4 lecteurs | 5 | 4 096 threads virtuels | 234,4 | 234,2 – 234,7 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 1 | 256 threads natifs | 3,6 | 3,6 – 3,7 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 2 | 1 024 threads virtuels | 118,5 | 117,2 – 118,9 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 3 | 256 threads virtuels | 119,7 | 119,3 – 119,9 |
| Attente 1 ms · stock de 4 096 · 1 lecteur | 4 | 4 096 threads virtuels | 194,6 | 194,5 – 200,1 |

[summary.csv](../benchmarks/results-m4/supplements/virtual-workers/summary.csv)

[Reproduire les mesures de stock et de transport](../benchmarks/m4_supplements.py) · [Faire varier la capacité SPSC](../benchmarks/m4_spsc_capacity.py) · [Comparer les droits par groupe](../benchmarks/m4_batch_ownership.py) · [Reproduire la télémétrie NDJSON](../benchmarks/m4_text_telemetry.py) · [Reproduire les mesures de débit avec des threads natifs et virtuels](../benchmarks/m4_virtual_workers.py) · [Empreinte du tracker et des transports](footprint.fr.md)

Avec `JAVA_HOME` renseigné, reproduire les deux tailles de messages SPSC depuis la racine du dépôt.

```sh
python3 benchmarks/m4_spsc_capacity.py --payloads 64 4096
```
