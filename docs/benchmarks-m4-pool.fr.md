# Expériences RefTracker 0.9 sur le pool, Apple M4

[English](benchmarks-m4-pool.md) · Français · [Campagne M4 complète](benchmarks-m4.fr.md)

Ces comparaisons ciblées utilisent 190 JVM indépendantes, JMH 1.37 et HotSpot 27.0.1.1+4-22. Chaque scénario est trié sur sa médiane de débit non arrondie. L’écart apparié se calcule dans chaque ronde, par rapport au témoin de chaque expérience. L’étendue donne le plus petit et le plus grand écart apparié. Trois pipelines indépendants utilisent neuf threads applicatifs actifs et trois stocks séparés. Le classement peut varier entre rondes lorsque les résultats sont proches.

## Restitution d’un droit

Un thread JMH rend plusieurs fois le seul droit. Dans le cas avec texte, il définit un identifiant avant chaque retour. Le débit correspond à la boucle de mesure sur une instance déjà allouée.

![Restitution d’un droit](charts/m4-pool-core-cycles-fr.svg)

| Scénario | Rang | Mode | Restitutions/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| Sans identifiant | 1 | **RefTracker 0.9** | **521 218 118** | **519 044 169 – 521 973 157** | **<0,001** | **+123,7** | **+123,3 – +124,1** |
| Sans identifiant | 2 | Témoin avec CAS | 232 931 118 | 232 481 379 – 232 981 474 | <0,001 | 0,0 | 0,0 – 0,0 |
| Avec identifiant texte | 1 | **RefTracker 0.9** | **246 865 579** | **239 841 371 – 248 635 774** | **<0,001** | **+6,6** | **+5,7 – +9,1** |
| Avec identifiant texte | 2 | Témoin avec CAS | 227 987 745 | 226 938 906 – 231 572 571 | <0,001 | 0,0 | 0,0 – 0,0 |

[Données JMH brutes](../benchmarks/results-m4/supplements/core)

## Restitution avec des workers concurrents

Chaque pipeline asynchrone utilise ArrayBlockingQueue comme stock et partage des instances de 64 o sans identifiant. La diffusion fixe regroupe un producteur et neuf lecteurs. Chaque ligne mesure les messages terminés.

![Restitution avec des workers concurrents](charts/m4-pool-core-pipelines-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
|---|---|---|---|---|---|---|---|
| 64 o · 1 pipeline | 1 | Témoin avec CAS | 1 784 889 | 1 745 391 – 1 799 645 | 0,076 | 0,0 | 0,0 – 0,0 |
| 64 o · 1 pipeline | 2 | **RefTracker 0.9** | **1 282 591** | **1 206 101 – 1 389 306** | **0,417** | **-28,7** | **-32,4 – -20,4** |
| 64 o · 3 pipelines | 1 | **RefTracker 0.9** | **1 729 175** | **1 547 696 – 1 842 756** | **1,156** | **+21,6** | **+14,7 – +31,7** |
| 64 o · 3 pipelines | 2 | Témoin avec CAS | 1 399 215 | 1 349 667 – 1 421 931 | 0,982 | 0,0 | 0,0 – 0,0 |
| 64 o · neuf lecteurs | 1 | Témoin avec CAS | 2 245 999 | 2 023 192 – 2 264 363 | 0,024 | 0,0 | 0,0 – 0,0 |
| 64 o · neuf lecteurs | 2 | **RefTracker 0.9** | **2 195 144** | **2 164 381 – 2 202 443** | **0,023** | **-2,3** | **-2,7 – +7,0** |

[Données JMH brutes](../benchmarks/results-m4/supplements/core)

## Jusqu’à un million d’instances

Le banc préalloue un stock ArrayBlockingQueue. Chacun des 1, 9 ou 64 producteurs JMH emprunte, remplit, vérifie et rend une instance à la fois. Le nombre d’instances limite à 64 Mio le total des charges utiles. Le tas G1 est réglé à 512 Mio. Le témoin utilise un seul producteur avec le même stock.

![Jusqu’à un million d’instances](charts/m4-pool-large-stock-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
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

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/opération | Écart apparié % | Étendue appariée % |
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

[Reproduire les mesures de stock et de transport](../benchmarks/m4_supplements.py) · [Empreinte du tracker et des transports](footprint.fr.md)
