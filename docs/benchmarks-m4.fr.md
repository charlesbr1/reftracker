# Benchmarks RefTracker sur Apple M4

[English](benchmarks-m4.md) · Français · [Pools et transports](benchmarks-m4-pool.fr.md)

Les variantes sont classées par médiane dans chaque scénario. RefTracker apparaît en gras. Les traits des graphiques indiquent les extrêmes observés.

| Élément | Configuration |
|---|---|
| Machine | Mac mini (Mac16,10) · Apple M4 · arm64 · 10 cœurs · 4 P + 6 E · 16 Gio de RAM |
| Système | macOS 27.0.1 |
| JVM | java 27.0.1.1 2026-11-17 · Java(TM) SE Runtime Environment (build 27.0.1.1+4-22) · Java HotSpot(TM) 64-Bit Server VM (build 27.0.1.1+4-22, mixed mode, sharing) |
| Révision au départ de la campagne | `f4f68ceb97d05daf86ae6c632f372ba1276e6566` |
| SHA-256 de RefTracker.java | `44ec7366792424931599b11e31cc478bb54d6338a1dcad2688aa4310c6623709` |
| Début et fin de la campagne (UTC) | `2026-11-30T03:31:02+00:00` · `2026-11-30T04:04:14+00:00` |
| Exécutions JVM mesurées | 664 |
| Manifeste | [manifest.json](../benchmarks/results-m4/manifest.json) |

## Débit en diffusion fixe

Un producteur et trois lecteurs. Chacun parcourt toute la charge utile dans l’anneau Disruptor. Quatre JVM par cas.

![Débit en diffusion fixe](charts/m4-fanout-throughput-fr.svg)

| Scénario | Rang | Mode | Millions de messages/s | Étendue observée | Octets alloués/message |
|---|---|---|---|---|---|
| 64 o | 1 | Disruptor | 13,427 | 13,350 – 13,622 | 0,004 |
| 64 o | 2 | Neuf + GC | 11,977 | 11,615 – 12,209 | 104,004 |
| 64 o | 3 | synchronized | 7,015 | 5,630 – 7,059 | 0,007 |
| 64 o | 4 | Netty | 6,673 | 5,863 – 7,195 | 0,008 |
| 64 o | 5 | **RefTracker** | **5,969** | **5,530 – 6,393** | **0,009** |
| 64 o | 6 | Jetty | 4,006 | 3,776 – 4,102 | 0,034 |
| 256 o | 1 | Neuf + GC | 6,891 | 6,873 – 6,908 | 296,008 |
| 256 o | 2 | Disruptor | 5,430 | 5,403 – 5,527 | 0,009 |
| 256 o | 3 | Netty | 4,012 | 3,894 – 4,119 | 0,013 |
| 256 o | 4 | **RefTracker** | **3,927** | **3,920 – 3,936** | **0,013** |
| 256 o | 5 | synchronized | 3,596 | 3,512 – 3,702 | 0,014 |
| 256 o | 6 | Jetty | 2,861 | 2,734 – 2,920 | 0,048 |
| 512 o | 1 | Neuf + GC | 3,997 | 3,967 – 4,012 | 552,013 |
| 512 o | 2 | Disruptor | 3,004 | 2,764 – 3,841 | 0,017 |
| 512 o | 3 | Netty | 2,705 | 2,672 – 2,725 | 0,019 |
| 512 o | 4 | **RefTracker** | **2,695** | **2,685 – 2,847** | **0,019** |
| 512 o | 5 | synchronized | 2,464 | 2,312 – 2,485 | 0,021 |
| 512 o | 6 | Jetty | 2,109 | 2,036 – 2,154 | 0,066 |
| 1 Kio | 1 | Neuf + GC | 2,152 | 2,122 – 2,168 | 1 064,024 |
| 1 Kio | 2 | Netty | 1,632 | 1,558 – 1,650 | 0,032 |
| 1 Kio | 3 | Disruptor | 1,606 | 1,570 – 1,635 | 0,032 |
| 1 Kio | 4 | **RefTracker** | **1,597** | **1,590 – 1,642** | **0,032** |
| 1 Kio | 5 | synchronized | 1,447 | 1,250 – 1,513 | 0,035 |
| 1 Kio | 6 | Jetty | 1,386 | 1,375 – 1,553 | 0,100 |
| 4 Kio | 1 | Neuf + GC | 0,574 | 0,569 – 0,580 | 4 136,091 |
| 4 Kio | 2 | Disruptor | 0,541 | 0,539 – 0,541 | 0,096 |
| 4 Kio | 3 | synchronized | 0,540 | 0,522 – 0,542 | 0,096 |
| 4 Kio | 4 | Netty | 0,534 | 0,510 – 0,538 | 0,098 |
| 4 Kio | 5 | **RefTracker** | **0,517** | **0,493 – 0,541** | **0,101** |
| 4 Kio | 6 | Jetty | 0,516 | 0,498 – 0,518 | 0,265 |
| 16 Kio | 1 | Disruptor | 0,153 | 0,153 | 0,337 |
| 16 Kio | 2 | synchronized | 0,150 | 0,147 – 0,152 | 0,346 |
| 16 Kio | 3 | **RefTracker** | **0,150** | **0,149 – 0,151** | **0,344** |
| 16 Kio | 4 | Netty | 0,149 | 0,148 – 0,150 | 0,354 |
| 16 Kio | 5 | Neuf + GC | 0,147 | 0,131 – 0,148 | 16 424,356 |
| 16 Kio | 6 | Jetty | 0,147 | 0,134 – 0,147 | 0,941 |
| 32 Kio | 1 | Disruptor | 0,077 | 0,076 – 0,077 | 0,683 |
| 32 Kio | 2 | **RefTracker** | **0,076** | **0,076 – 0,077** | **0,681** |
| 32 Kio | 3 | Netty | 0,076 | 0,076 – 0,077 | 0,691 |
| 32 Kio | 4 | synchronized | 0,076 | 0,076 – 0,077 | 0,684 |
| 32 Kio | 5 | Jetty | 0,076 | 0,076 | 1,832 |
| 32 Kio | 6 | Neuf + GC | 0,074 | 0,074 | 32 808,705 |
| 64 Kio | 1 | Disruptor | 0,039 | 0,038 – 0,039 | 1,355 |
| 64 Kio | 2 | **RefTracker** | **0,038** | **0,038 – 0,039** | **1,353** |
| 64 Kio | 3 | Netty | 0,038 | 0,038 – 0,039 | 1,362 |
| 64 Kio | 4 | synchronized | 0,038 | 0,038 | 1,351 |
| 64 Kio | 5 | Jetty | 0,038 | 0,038 | 3,607 |
| 64 Kio | 6 | Neuf + GC | 0,037 | 0,037 | 65 577,418 |

[forks.csv](../benchmarks/results-m4/results-ring/forks.csv)

## Allocations en diffusion fixe

Un producteur et trois lecteurs. Chacun parcourt toute la charge utile dans l’anneau Disruptor. Quatre JVM par cas.

![Allocations en diffusion fixe](charts/m4-fanout-allocation-fr.svg)

| Scénario | Rang | Mode | Octets alloués/message | Étendue observée |
|---|---|---|---|---|
| 64 o | 1 | Disruptor | 0,004 | 0,004 |
| 64 o | 2 | synchronized | 0,007 | 0,007 – 0,009 |
| 64 o | 3 | Netty | 0,008 | 0,007 – 0,009 |
| 64 o | 4 | **RefTracker** | **0,009** | **0,008 – 0,009** |
| 64 o | 5 | Jetty | 0,034 | 0,034 – 0,037 |
| 64 o | 6 | Neuf + GC | 104,004 | 104,004 – 104,005 |
| 256 o | 1 | Disruptor | 0,009 | 0,009 – 0,010 |
| 256 o | 2 | Netty | 0,013 | 0,013 |
| 256 o | 3 | **RefTracker** | **0,013** | **0,013** |
| 256 o | 4 | synchronized | 0,014 | 0,014 – 0,015 |
| 256 o | 5 | Jetty | 0,048 | 0,047 – 0,049 |
| 256 o | 6 | Neuf + GC | 296,008 | 296,008 |
| 512 o | 1 | Disruptor | 0,017 | 0,014 – 0,019 |
| 512 o | 2 | **RefTracker** | **0,019** | **0,018 – 0,020** |
| 512 o | 3 | Netty | 0,019 | 0,019 – 0,020 |
| 512 o | 4 | synchronized | 0,021 | 0,021 – 0,023 |
| 512 o | 5 | Jetty | 0,066 | 0,065 – 0,069 |
| 512 o | 6 | Neuf + GC | 552,013 | 552,013 |
| 1 Kio | 1 | Disruptor | 0,032 | 0,031 – 0,032 |
| 1 Kio | 2 | **RefTracker** | **0,032** | **0,032** |
| 1 Kio | 3 | Netty | 0,032 | 0,031 – 0,033 |
| 1 Kio | 4 | synchronized | 0,035 | 0,035 – 0,058 |
| 1 Kio | 5 | Jetty | 0,100 | 0,090 – 0,100 |
| 1 Kio | 6 | Neuf + GC | 1 064,024 | 1 064,024 |
| 4 Kio | 1 | Disruptor | 0,096 | 0,095 – 0,096 |
| 4 Kio | 2 | synchronized | 0,096 | 0,096 – 0,101 |
| 4 Kio | 3 | Netty | 0,098 | 0,097 – 0,099 |
| 4 Kio | 4 | **RefTracker** | **0,101** | **0,096 – 0,106** |
| 4 Kio | 5 | Jetty | 0,265 | 0,264 – 0,268 |
| 4 Kio | 6 | Neuf + GC | 4 136,091 | 4 136,090 – 4 136,094 |
| 16 Kio | 1 | Disruptor | 0,337 | 0,336 – 0,344 |
| 16 Kio | 2 | **RefTracker** | **0,344** | **0,343 – 0,349** |
| 16 Kio | 3 | synchronized | 0,346 | 0,343 – 0,357 |
| 16 Kio | 4 | Netty | 0,354 | 0,346 – 0,357 |
| 16 Kio | 5 | Jetty | 0,941 | 0,930 – 0,949 |
| 16 Kio | 6 | Neuf + GC | 16 424,356 | 16 424,354 – 16 424,381 |
| 32 Kio | 1 | **RefTracker** | **0,681** | **0,675 – 0,688** |
| 32 Kio | 2 | Disruptor | 0,683 | 0,671 – 0,689 |
| 32 Kio | 3 | synchronized | 0,684 | 0,674 – 0,688 |
| 32 Kio | 4 | Netty | 0,691 | 0,679 – 0,694 |
| 32 Kio | 5 | Jetty | 1,832 | 1,796 – 1,840 |
| 32 Kio | 6 | Neuf + GC | 32 808,705 | 32 808,698 – 32 808,710 |
| 64 Kio | 1 | synchronized | 1,351 | 1,348 – 1,352 |
| 64 Kio | 2 | **RefTracker** | **1,353** | **1,346 – 1,372** |
| 64 Kio | 3 | Disruptor | 1,355 | 1,342 – 1,369 |
| 64 Kio | 4 | Netty | 1,362 | 1,355 – 1,386 |
| 64 Kio | 5 | Jetty | 3,607 | 3,561 – 3,650 |
| 64 Kio | 6 | Neuf + GC | 65 577,418 | 65 577,392 – 65 577,425 |

[forks.csv](../benchmarks/results-m4/results-ring/forks.csv)

## Transfert asynchrone de 64 o à 1 Kio

Un producteur, un relais et un lecteur retardé. Chaque lot vérifie une lecture après réemploi de sa case. Quatre JVM par cas.

![Transfert asynchrone de 64 o à 1 Kio](charts/m4-async-small-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/message |
|---|---|---|---|---|---|
| 64 o | 1 | Neuf + GC | 1 870 186 | 1 816 480 – 1 947 709 | 104,037 |
| 64 o | 2 | **RefTracker** | **1 151 714** | **896 024 – 1 451 819** | **0,144** |
| 64 o | 3 | Netty | 970 033 | 788 098 – 1 005 073 | 0,154 |
| 64 o | 4 | Copie neuve | 900 828 | 779 588 – 968 214 | 104,080 |
| 64 o | 5 | Copie réutilisée | 666 808 | 660 499 – 678 825 | 0,126 |
| 256 o | 1 | Neuf + GC | 1 863 497 | 1 850 744 – 1 871 933 | 296,037 |
| 256 o | 2 | **RefTracker** | **1 675 596** | **1 668 288 – 1 680 019** | **0,156** |
| 256 o | 3 | Netty | 1 620 046 | 1 571 300 – 1 723 350 | 0,081 |
| 256 o | 4 | Copie neuve | 1 433 500 | 1 359 732 – 1 556 241 | 296,049 |
| 256 o | 5 | Copie réutilisée | 713 907 | 692 816 – 763 390 | 0,286 |
| 512 o | 1 | Neuf + GC | 1 598 380 | 1 543 962 – 1 646 934 | 552,044 |
| 512 o | 2 | Copie neuve | 1 583 121 | 1 527 729 – 1 611 428 | 552,044 |
| 512 o | 3 | **RefTracker** | **1 493 493** | **1 483 377 – 1 521 585** | **0,076** |
| 512 o | 4 | Netty | 1 471 555 | 1 401 129 – 1 531 255 | 0,088 |
| 512 o | 5 | Copie réutilisée | 1 189 853 | 1 158 787 – 1 223 204 | 0,144 |
| 1 Kio | 1 | Copie neuve | 1 274 067 | 1 212 235 – 1 275 494 | 1 064,055 |
| 1 Kio | 2 | Neuf + GC | 1 266 361 | 1 232 710 – 1 305 341 | 1 064,055 |
| 1 Kio | 3 | Netty | 1 239 674 | 1 196 668 – 1 245 667 | 0,075 |
| 1 Kio | 4 | **RefTracker** | **1 239 188** | **1 174 306 – 1 244 020** | **0,064** |
| 1 Kio | 5 | Copie réutilisée | 1 175 589 | 1 106 671 – 1 215 107 | 0,220 |

[forks.csv](../benchmarks/results-m4/results-slow/forks.csv) · [jmh.jsonl.gz](../benchmarks/results-m4/results-slow/jmh.jsonl.gz)

## Transfert asynchrone de 4 à 64 Kio

Un producteur, un relais et un lecteur retardé. Chaque lot vérifie une lecture après réemploi de sa case. Quatre JVM par cas.

![Transfert asynchrone de 4 à 64 Kio](charts/m4-async-medium-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/message |
|---|---|---|---|---|---|
| 4 Kio | 1 | Neuf + GC | 586 295 | 583 413 – 586 935 | 4 136,119 |
| 4 Kio | 2 | **RefTracker** | **574 488** | **572 008 – 575 789** | **0,146** |
| 4 Kio | 3 | Netty | 572 976 | 568 304 – 574 802 | 0,124 |
| 4 Kio | 4 | Copie réutilisée | 563 301 | 560 551 – 564 444 | 0,550 |
| 4 Kio | 5 | Copie neuve | 562 270 | 543 962 – 566 549 | 4 136,125 |
| 16 Kio | 1 | Netty | 181 867 | 181 799 – 181 933 | 0,380 |
| 16 Kio | 2 | **RefTracker** | **181 548** | **181 294 – 181 829** | **0,379** |
| 16 Kio | 3 | Neuf + GC | 178 633 | 178 179 – 179 039 | 16 424,389 |
| 16 Kio | 4 | Copie réutilisée | 173 767 | 173 465 – 173 944 | 0,504 |
| 16 Kio | 5 | Copie neuve | 172 933 | 172 825 – 177 107 | 16 424,403 |
| 32 Kio | 1 | **RefTracker** | **95 301** | **92 439 – 95 442** | **0,735** |
| 32 Kio | 2 | Netty | 95 293 | 94 245 – 95 446 | 0,729 |
| 32 Kio | 3 | Neuf + GC | 93 979 | 92 332 – 94 020 | 32 808,746 |
| 32 Kio | 4 | Copie réutilisée | 93 454 | 92 625 – 93 542 | 0,797 |
| 32 Kio | 5 | Copie neuve | 92 101 | 88 797 – 92 525 | 32 808,749 |
| 64 Kio | 1 | Netty | 48 933 | 48 336 – 48 948 | 1,431 |
| 64 Kio | 2 | **RefTracker** | **48 886** | **48 399 – 48 917** | **1,437** |
| 64 Kio | 3 | Copie réutilisée | 48 557 | 48 524 – 48 582 | 1,439 |
| 64 Kio | 4 | Neuf + GC | 48 130 | 47 985 – 49 086 | 65 577,451 |
| 64 Kio | 5 | Copie neuve | 48 029 | 47 931 – 48 119 | 65 577,453 |

[forks.csv](../benchmarks/results-m4/results-slow/forks.csv) · [jmh.jsonl.gz](../benchmarks/results-m4/results-slow/jmh.jsonl.gz)

## Transfert asynchrone de 128 Kio à 1 Mio

Un producteur, un relais et un lecteur retardé. Chaque lot vérifie une lecture après réemploi de sa case. Quatre JVM par cas.

![Transfert asynchrone de 128 Kio à 1 Mio](charts/m4-async-large-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/message |
|---|---|---|---|---|---|
| 128 Kio | 1 | Netty | 24 797 | 24 674 – 24 810 | 2,795 |
| 128 Kio | 2 | **RefTracker** | **24 790** | **24 734 – 24 800** | **2,809** |
| 128 Kio | 3 | Copie réutilisée | 24 597 | 24 592 – 24 628 | 2,821 |
| 128 Kio | 4 | Copie neuve | 24 338 | 24 014 – 24 415 | 131 114,882 |
| 128 Kio | 5 | Neuf + GC | 24 333 | 24 293 – 24 342 | 131 114,856 |
| 256 Kio | 1 | **RefTracker** | **12 279** | **12 246 – 12 295** | **5,619** |
| 256 Kio | 2 | Copie réutilisée | 12 232 | 12 158 – 12 240 | 5,704 |
| 256 Kio | 3 | Netty | 12 225 | 12 208 – 12 293 | 5,635 |
| 256 Kio | 4 | Copie neuve | 12 081 | 12 053 – 12 089 | 262 189,720 |
| 256 Kio | 5 | Neuf + GC | 12 022 | 11 848 – 12 039 | 262 189,814 |
| 512 Kio | 1 | Netty | 6 156 | 6 151 – 6 162 | 11,384 |
| 512 Kio | 2 | **RefTracker** | **6 139** | **6 048 – 6 155** | **11,444** |
| 512 Kio | 3 | Copie réutilisée | 6 135 | 6 124 – 6 144 | 11,372 |
| 512 Kio | 4 | Copie neuve | 5 978 | 5 963 – 5 993 | 524 339,696 |
| 512 Kio | 5 | Neuf + GC | 5 945 | 5 936 – 5 959 | 524 339,869 |
| 1 Mio | 1 | Netty | 3 080 | 3 075 – 3 082 | 22,697 |
| 1 Mio | 2 | **RefTracker** | **3 080** | **3 070 – 3 084** | **22,566** |
| 1 Mio | 3 | Copie réutilisée | 3 072 | 3 056 – 3 077 | 22,665 |
| 1 Mio | 4 | Copie neuve | 2 998 | 2 995 – 3 001 | 1 048 639,446 |
| 1 Mio | 5 | Neuf + GC | 2 992 | 2 982 – 2 995 | 1 048 639,130 |

[forks.csv](../benchmarks/results-m4/results-slow/forks.csv) · [jmh.jsonl.gz](../benchmarks/results-m4/results-slow/jmh.jsonl.gz)

## Recherche par identifiant d’emprunt

Les lecteurs prennent et rendent des droits sur le même emprunt vivant. Le Long encapsulé sert de témoin propre au banc. Quatre JVM par cas.

![Recherche par identifiant d’emprunt](charts/m4-checkout-ids-fr.svg)

| Scénario | Rang | Mode | Millions de couples/s | Étendue observée | Octets alloués/couple |
|---|---|---|---|---|---|
| 1 lecteur | 1 | **RefTracker · long primitif** | **139,08** | **138,89 – 139,49** | **<0,001** |
| 1 lecteur | 2 | **RefTracker · String égale** | **131,54** | **130,99 – 132,35** | **<0,001** |
| 1 lecteur | 3 | **RefTracker · même String** | **131,41** | **131,01 – 132,59** | **<0,001** |
| 1 lecteur | 4 | Long encapsulé | 124,42 | 121,82 – 124,45 | <0,001 |
| 1 lecteur | 5 | **RefTracker · String formatée** | **68,81** | **68,57 – 69,14** | **32,000** |
| 3 lecteurs | 1 | Long encapsulé | 26,68 | 15,64 – 26,94 | 0,001 |
| 3 lecteurs | 2 | **RefTracker · même String** | **24,24** | **8,61 – 25,19** | **0,001** |
| 3 lecteurs | 3 | **RefTracker · long primitif** | **23,87** | **13,81 – 24,73** | **0,001** |
| 3 lecteurs | 4 | **RefTracker · String égale** | **22,73** | **21,65 – 23,48** | **0,001** |
| 3 lecteurs | 5 | **RefTracker · String formatée** | **17,79** | **14,21 – 21,68** | **32,002** |

[public-api.csv](../benchmarks/results-m4/research/checkout-ids/public-api.csv)

## Tas occupé selon le pool

Le tas est mesuré par rapport au point de départ de chaque JVM échauffée. Le RSS est absolu. Trois JVM par cas et trois collectes complètes avant chaque relevé.

![Tas occupé selon le pool](charts/m4-stock-heap-fr.svg)

| Scénario | Rang | Mode | Tas en Mio | Étendue observée |
|---|---|---|---|---|
| 64 o · En cours | 1 | Neuf + GC | 1,583 | 1,583 |
| 64 o · En cours | 2 | Disruptor | 1,647 | 1,647 |
| 64 o · En cours | 3 | synchronized | 1,775 | 1,775 |
| 64 o · En cours | 4 | Netty | 2,016 | 2,016 |
| 64 o · En cours | 5 | **RefTracker** | **2,646** | **2,646** |
| 64 o · En cours | 6 | **RefTracker + ID** | **3,271** | **3,271** |
| 64 o · En cours | 7 | Jetty | 3,340 | 3,340 |
| 64 o · En cours | 8 | Commons Pool | 3,969 | 3,969 |
| 64 o · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 64 o · Après restitution | 2 | Disruptor | 1,584 | 1,584 |
| 64 o · Après restitution | 3 | synchronized | 1,713 | 1,713 |
| 64 o · Après restitution | 4 | Netty | 1,954 | 1,954 |
| 64 o · Après restitution | 5 | **RefTracker** | **2,584** | **2,584** |
| 64 o · Après restitution | 6 | **RefTracker + ID** | **3,209** | **3,208 – 3,209** |
| 64 o · Après restitution | 7 | Jetty | 3,912 | 3,912 |
| 64 o · Après restitution | 8 | Commons Pool | 4,656 | 4,656 |
| 256 o · En cours | 1 | Neuf + GC | 4,585 | 4,585 |
| 256 o · En cours | 2 | Disruptor | 4,648 | 4,648 |
| 256 o · En cours | 3 | synchronized | 4,782 | 4,782 |
| 256 o · En cours | 4 | Netty | 5,025 | 5,025 |
| 256 o · En cours | 5 | **RefTracker** | **5,646** | **5,646** |
| 256 o · En cours | 6 | **RefTracker + ID** | **6,273** | **6,273 – 6,274** |
| 256 o · En cours | 7 | Jetty | 6,342 | 6,342 – 6,343 |
| 256 o · En cours | 8 | Commons Pool | 6,969 | 6,969 |
| 256 o · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 256 o · Après restitution | 2 | Disruptor | 4,586 | 4,586 |
| 256 o · Après restitution | 3 | synchronized | 4,720 | 4,720 |
| 256 o · Après restitution | 4 | Netty | 4,963 | 4,963 |
| 256 o · Après restitution | 5 | **RefTracker** | **5,584** | **5,584** |
| 256 o · Après restitution | 6 | **RefTracker + ID** | **6,211** | **6,211** |
| 256 o · Après restitution | 7 | Jetty | 6,912 | 6,912 |
| 256 o · Après restitution | 8 | Commons Pool | 7,656 | 7,656 |
| 512 o · En cours | 1 | Neuf + GC | 8,589 | 8,589 |
| 512 o · En cours | 2 | Disruptor | 8,652 | 8,652 |
| 512 o · En cours | 3 | synchronized | 8,786 | 8,786 |
| 512 o · En cours | 4 | Netty | 9,026 | 9,026 |
| 512 o · En cours | 5 | **RefTracker** | **9,650** | **9,649 – 9,650** |
| 512 o · En cours | 6 | **RefTracker + ID** | **10,275** | **10,274 – 10,275** |
| 512 o · En cours | 7 | Jetty | 10,345 | 10,344 – 10,345 |
| 512 o · En cours | 8 | Commons Pool | 10,969 | 10,969 |
| 512 o · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 512 o · Après restitution | 2 | Disruptor | 8,590 | 8,590 |
| 512 o · Après restitution | 3 | synchronized | 8,723 | 8,723 |
| 512 o · Après restitution | 4 | Netty | 8,964 | 8,964 |
| 512 o · Après restitution | 5 | **RefTracker** | **9,588** | **9,587 – 9,588** |
| 512 o · Après restitution | 6 | **RefTracker + ID** | **10,213** | **10,212 – 10,213** |
| 512 o · Après restitution | 7 | Jetty | 10,960 | 10,960 |
| 512 o · Après restitution | 8 | Commons Pool | 11,657 | 11,656 – 11,657 |
| 1 Kio · En cours | 1 | Neuf + GC | 16,615 | 16,615 |
| 1 Kio · En cours | 2 | Disruptor | 16,679 | 16,679 |
| 1 Kio · En cours | 3 | synchronized | 16,818 | 16,818 |
| 1 Kio · En cours | 4 | Netty | 17,042 | 17,042 |
| 1 Kio · En cours | 5 | **RefTracker** | **17,650** | **17,650 – 17,651** |
| 1 Kio · En cours | 6 | **RefTracker + ID** | **18,319** | **18,319** |
| 1 Kio · En cours | 7 | Jetty | 18,376 | 18,376 – 18,377 |
| 1 Kio · En cours | 8 | Commons Pool | 18,969 | 18,969 |
| 1 Kio · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 1 Kio · Après restitution | 2 | Disruptor | 16,616 | 16,616 |
| 1 Kio · Après restitution | 3 | synchronized | 16,756 | 16,756 |
| 1 Kio · Après restitution | 4 | Netty | 16,980 | 16,980 |
| 1 Kio · Après restitution | 5 | **RefTracker** | **17,588** | **17,588** |
| 1 Kio · Après restitution | 6 | **RefTracker + ID** | **18,257** | **18,257** |
| 1 Kio · Après restitution | 7 | Jetty | 18,912 | 18,912 |
| 1 Kio · Après restitution | 8 | Commons Pool | 19,656 | 19,656 – 19,657 |
| 4 Kio · En cours | 1 | Neuf + GC | 64,935 | 64,935 – 64,995 |
| 4 Kio · En cours | 2 | Disruptor | 65,082 | 65,033 – 65,129 |
| 4 Kio · En cours | 3 | synchronized | 65,345 | 65,345 – 65,411 |
| 4 Kio · En cours | 4 | Netty | 65,444 | 65,437 – 65,448 |
| 4 Kio · En cours | 5 | **RefTracker** | **66,102** | **66,053 – 66,118** |
| 4 Kio · En cours | 6 | Jetty | 66,870 | 66,870 |
| 4 Kio · En cours | 7 | **RefTracker + ID** | **66,919** | **66,919** |
| 4 Kio · En cours | 8 | Commons Pool | 68,351 | 68,189 – 68,361 |
| 4 Kio · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 4 Kio · Après restitution | 2 | Disruptor | 64,984 | 64,935 – 65,031 |
| 4 Kio · Après restitution | 3 | synchronized | 65,258 | 65,254 – 65,316 |
| 4 Kio · Après restitution | 4 | Netty | 65,353 | 65,346 – 65,360 |
| 4 Kio · Après restitution | 5 | **RefTracker** | **66,019** | **65,970 – 66,031** |
| 4 Kio · Après restitution | 6 | **RefTracker + ID** | **66,844** | **66,844** |
| 4 Kio · Après restitution | 7 | Jetty | 68,534 | 68,518 – 68,534 |
| 4 Kio · Après restitution | 8 | Commons Pool | 69,038 | 68,876 – 69,048 |
| 16 Kio · En cours | 1 | synchronized | 65,149 | 65,133 – 65,151 |
| 16 Kio · En cours | 2 | Disruptor | 65,166 | 65,150 – 65,203 |
| 16 Kio · En cours | 3 | Neuf + GC | 65,188 | 65,133 – 65,203 |
| 16 Kio · En cours | 4 | Netty | 65,193 | 65,193 – 65,255 |
| 16 Kio · En cours | 5 | **RefTracker** | **65,386** | **65,369 – 65,402** |
| 16 Kio · En cours | 6 | Jetty | 65,720 | 65,688 – 65,738 |
| 16 Kio · En cours | 7 | **RefTracker + ID** | **65,734** | **65,678 – 65,756** |
| 16 Kio · En cours | 8 | Commons Pool | 66,055 | 66,048 – 66,082 |
| 16 Kio · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 16 Kio · Après restitution | 2 | synchronized | 65,133 | 65,118 – 65,151 |
| 16 Kio · Après restitution | 3 | Disruptor | 65,151 | 65,135 – 65,188 |
| 16 Kio · Après restitution | 4 | Netty | 65,193 | 65,193 – 65,255 |
| 16 Kio · Après restitution | 5 | **RefTracker** | **65,386** | **65,369 – 65,402** |
| 16 Kio · Après restitution | 6 | **RefTracker + ID** | **65,697** | **65,662 – 65,734** |
| 16 Kio · Après restitution | 7 | Jetty | 66,142 | 66,124 – 66,167 |
| 16 Kio · Après restitution | 8 | Commons Pool | 66,236 | 66,227 – 66,270 |
| 32 Kio · En cours | 1 | synchronized | 66,013 | 65,991 – 66,018 |
| 32 Kio · En cours | 2 | Neuf + GC | 66,029 | 66,028 – 66,029 |
| 32 Kio · En cours | 3 | Disruptor | 66,029 | 66,027 – 66,029 |
| 32 Kio · En cours | 4 | Commons Pool | 66,057 | 65,929 – 66,128 |
| 32 Kio · En cours | 5 | Netty | 66,074 | 66,074 |
| 32 Kio · En cours | 6 | **RefTracker** | **66,122** | **66,109 – 66,140** |
| 32 Kio · En cours | 7 | **RefTracker + ID** | **66,159** | **66,159 – 66,190** |
| 32 Kio · En cours | 8 | Jetty | 66,221 | 66,190 – 66,252 |
| 32 Kio · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 32 Kio · Après restitution | 2 | synchronized | 66,013 | 65,991 – 66,018 |
| 32 Kio · Après restitution | 3 | Disruptor | 66,029 | 66,028 – 66,029 |
| 32 Kio · Après restitution | 4 | Netty | 66,074 | 66,074 |
| 32 Kio · Après restitution | 5 | **RefTracker** | **66,122** | **66,109 – 66,140** |
| 32 Kio · Après restitution | 6 | Commons Pool | 66,151 | 66,024 – 66,222 |
| 32 Kio · Après restitution | 7 | **RefTracker + ID** | **66,151** | **66,151 – 66,183** |
| 32 Kio · Après restitution | 8 | Jetty | 66,187 | 66,164 – 66,195 |
| 64 Kio · En cours | 1 | Neuf + GC | 64,056 | 64,056 |
| 64 Kio · En cours | 2 | Disruptor | 64,061 | 64,061 |
| 64 Kio · En cours | 3 | synchronized | 64,068 | 64,068 |
| 64 Kio · En cours | 4 | Netty | 64,078 | 64,078 |
| 64 Kio · En cours | 5 | **RefTracker** | **64,122** | **64,122 – 64,171** |
| 64 Kio · En cours | 6 | **RefTracker + ID** | **64,252** | **64,252 – 64,253** |
| 64 Kio · En cours | 7 | Jetty | 64,306 | 64,244 – 64,307 |
| 64 Kio · En cours | 8 | Commons Pool | 64,333 | 64,332 – 64,336 |
| 64 Kio · Après restitution | 1 | Neuf + GC | 0,021 | 0,021 |
| 64 Kio · Après restitution | 2 | Disruptor | 64,057 | 64,057 |
| 64 Kio · Après restitution | 3 | synchronized | 64,068 | 64,068 |
| 64 Kio · Après restitution | 4 | Netty | 64,078 | 64,078 |
| 64 Kio · Après restitution | 5 | **RefTracker** | **64,122** | **64,122 – 64,172** |
| 64 Kio · Après restitution | 6 | Jetty | 64,214 | 64,214 |
| 64 Kio · Après restitution | 7 | **RefTracker + ID** | **64,248** | **64,248 – 64,249** |
| 64 Kio · Après restitution | 8 | Commons Pool | 64,381 | 64,379 – 64,383 |

[forks.csv](../benchmarks/results-m4/results-memory/forks.csv)

## RSS du processus selon le pool

Le tas est mesuré par rapport au point de départ de chaque JVM échauffée. Le RSS est absolu. Trois JVM par cas et trois collectes complètes avant chaque relevé.

![RSS du processus selon le pool](charts/m4-stock-rss-fr.svg)

| Scénario | Rang | Mode | RSS en Mio | Étendue observée |
|---|---|---|---|---|
| 64 o · En cours | 1 | synchronized | 50,59 | 50,56 – 50,61 |
| 64 o · En cours | 2 | Neuf + GC | 51,23 | 51,23 – 51,33 |
| 64 o · En cours | 3 | Disruptor | 52,16 | 52,03 – 52,16 |
| 64 o · En cours | 4 | **RefTracker** | **52,44** | **52,22 – 52,44** |
| 64 o · En cours | 5 | **RefTracker + ID** | **54,28** | **54,23 – 54,34** |
| 64 o · En cours | 6 | Netty | 62,39 | 62,38 – 62,77 |
| 64 o · En cours | 7 | Jetty | 62,53 | 62,25 – 62,64 |
| 64 o · En cours | 8 | Commons Pool | 69,67 | 69,59 – 70,17 |
| 64 o · Après restitution | 1 | Neuf + GC | 51,25 | 51,23 – 51,33 |
| 64 o · Après restitution | 2 | Disruptor | 52,22 | 52,17 – 52,28 |
| 64 o · Après restitution | 3 | synchronized | 52,30 | 51,83 – 52,45 |
| 64 o · Après restitution | 4 | **RefTracker** | **54,48** | **54,47 – 54,73** |
| 64 o · Après restitution | 5 | **RefTracker + ID** | **54,70** | **54,67 – 54,88** |
| 64 o · Après restitution | 6 | Netty | 62,72 | 62,66 – 63,11 |
| 64 o · Après restitution | 7 | Commons Pool | 71,61 | 71,45 – 71,73 |
| 64 o · Après restitution | 8 | Jetty | 80,61 | 79,48 – 81,59 |
| 256 o · En cours | 1 | synchronized | 53,42 | 53,34 – 53,50 |
| 256 o · En cours | 2 | Neuf + GC | 53,94 | 53,91 – 53,95 |
| 256 o · En cours | 3 | Disruptor | 54,38 | 54,28 – 54,47 |
| 256 o · En cours | 4 | **RefTracker** | **55,42** | **55,30 – 55,44** |
| 256 o · En cours | 5 | **RefTracker + ID** | **57,52** | **57,36 – 57,59** |
| 256 o · En cours | 6 | Netty | 63,22 | 63,14 – 63,23 |
| 256 o · En cours | 7 | Jetty | 65,12 | 65,06 – 65,19 |
| 256 o · En cours | 8 | Commons Pool | 76,05 | 75,92 – 76,05 |
| 256 o · Après restitution | 1 | Neuf + GC | 53,95 | 53,91 – 53,95 |
| 256 o · Après restitution | 2 | Disruptor | 54,44 | 54,41 – 54,59 |
| 256 o · Après restitution | 3 | synchronized | 55,12 | 55,06 – 55,16 |
| 256 o · Après restitution | 4 | **RefTracker** | **57,67** | **57,59 – 57,69** |
| 256 o · Après restitution | 5 | **RefTracker + ID** | **57,92** | **57,86 – 57,94** |
| 256 o · Après restitution | 6 | Netty | 63,55 | 63,52 – 63,59 |
| 256 o · Après restitution | 7 | Commons Pool | 78,12 | 77,92 – 78,16 |
| 256 o · Après restitution | 8 | Jetty | 87,25 | 87,03 – 87,81 |
| 512 o · En cours | 1 | synchronized | 57,09 | 56,89 – 57,11 |
| 512 o · En cours | 2 | Neuf + GC | 58,00 | 57,92 – 58,03 |
| 512 o · En cours | 3 | Disruptor | 58,58 | 58,50 – 58,58 |
| 512 o · En cours | 4 | **RefTracker** | **59,22** | **58,88 – 60,23** |
| 512 o · En cours | 5 | **RefTracker + ID** | **61,56** | **61,48 – 62,67** |
| 512 o · En cours | 6 | Netty | 68,42 | 68,39 – 68,66 |
| 512 o · En cours | 7 | Jetty | 70,28 | 69,34 – 70,48 |
| 512 o · En cours | 8 | Commons Pool | 84,23 | 84,09 – 84,39 |
| 512 o · Après restitution | 1 | Neuf + GC | 58,03 | 57,92 – 58,05 |
| 512 o · Après restitution | 2 | Disruptor | 58,59 | 58,56 – 58,61 |
| 512 o · Après restitution | 3 | synchronized | 58,64 | 58,52 – 58,70 |
| 512 o · Après restitution | 4 | **RefTracker** | **61,33** | **60,98 – 62,48** |
| 512 o · Après restitution | 5 | **RefTracker + ID** | **61,95** | **61,81 – 62,97** |
| 512 o · Après restitution | 6 | Netty | 68,77 | 68,75 – 69,09 |
| 512 o · Après restitution | 7 | Commons Pool | 86,05 | 86,05 – 86,59 |
| 512 o · Après restitution | 8 | Jetty | 94,11 | 93,50 – 94,95 |
| 1 Kio · En cours | 1 | synchronized | 65,61 | 65,31 – 65,61 |
| 1 Kio · En cours | 2 | Neuf + GC | 66,09 | 66,05 – 66,31 |
| 1 Kio · En cours | 3 | Disruptor | 66,56 | 66,56 – 66,66 |
| 1 Kio · En cours | 4 | **RefTracker** | **68,09** | **67,59 – 68,30** |
| 1 Kio · En cours | 5 | **RefTracker + ID** | **71,03** | **70,98 – 71,08** |
| 1 Kio · En cours | 6 | Netty | 76,48 | 76,45 – 76,77 |
| 1 Kio · En cours | 7 | Jetty | 78,50 | 78,42 – 78,53 |
| 1 Kio · En cours | 8 | Commons Pool | 100,12 | 99,91 – 100,20 |
| 1 Kio · Après restitution | 1 | Neuf + GC | 66,09 | 66,06 – 66,33 |
| 1 Kio · Après restitution | 2 | Disruptor | 66,70 | 66,70 – 66,78 |
| 1 Kio · Après restitution | 3 | synchronized | 67,23 | 66,69 – 67,27 |
| 1 Kio · Après restitution | 4 | **RefTracker** | **70,33** | **69,78 – 70,42** |
| 1 Kio · Après restitution | 5 | **RefTracker + ID** | **71,44** | **71,28 – 71,45** |
| 1 Kio · Après restitution | 6 | Netty | 76,89 | 76,80 – 77,06 |
| 1 Kio · Après restitution | 7 | Commons Pool | 101,81 | 101,58 – 102,28 |
| 1 Kio · Après restitution | 8 | Jetty | 110,16 | 109,39 – 110,20 |
| 4 Kio · En cours | 1 | **RefTracker** | **143,33** | **143,20 – 144,30** |
| 4 Kio · En cours | 2 | synchronized | 143,83 | 143,36 – 143,89 |
| 4 Kio · En cours | 3 | Neuf + GC | 144,02 | 143,94 – 144,09 |
| 4 Kio · En cours | 4 | Disruptor | 144,45 | 142,52 – 144,59 |
| 4 Kio · En cours | 5 | **RefTracker + ID** | **145,58** | **145,55 – 145,75** |
| 4 Kio · En cours | 6 | Netty | 153,05 | 153,02 – 153,06 |
| 4 Kio · En cours | 7 | Jetty | 154,03 | 153,78 – 154,12 |
| 4 Kio · En cours | 8 | Commons Pool | 155,53 | 154,02 – 156,70 |
| 4 Kio · Après restitution | 1 | Neuf + GC | 144,03 | 144,02 – 144,11 |
| 4 Kio · Après restitution | 2 | Disruptor | 144,59 | 143,92 – 145,11 |
| 4 Kio · Après restitution | 3 | synchronized | 146,02 | 145,84 – 146,28 |
| 4 Kio · Après restitution | 4 | **RefTracker** | **146,30** | **146,28 – 147,19** |
| 4 Kio · Après restitution | 5 | **RefTracker + ID** | **147,20** | **147,06 – 147,34** |
| 4 Kio · Après restitution | 6 | Netty | 154,53 | 154,47 – 154,61 |
| 4 Kio · Après restitution | 7 | Commons Pool | 157,25 | 155,48 – 158,94 |
| 4 Kio · Après restitution | 8 | Jetty | 166,33 | 163,39 – 166,67 |
| 16 Kio · En cours | 1 | Neuf + GC | 142,64 | 142,64 – 143,25 |
| 16 Kio · En cours | 2 | **RefTracker** | **143,23** | **143,14 – 143,28** |
| 16 Kio · En cours | 3 | synchronized | 143,38 | 143,36 – 143,48 |
| 16 Kio · En cours | 4 | Disruptor | 143,81 | 143,22 – 143,91 |
| 16 Kio · En cours | 5 | **RefTracker + ID** | **145,17** | **145,00 – 145,31** |
| 16 Kio · En cours | 6 | Commons Pool | 146,23 | 146,19 – 146,61 |
| 16 Kio · En cours | 7 | Netty | 152,72 | 152,64 – 152,78 |
| 16 Kio · En cours | 8 | Jetty | 152,97 | 152,53 – 153,28 |
| 16 Kio · Après restitution | 1 | Neuf + GC | 142,72 | 142,66 – 143,31 |
| 16 Kio · Après restitution | 2 | synchronized | 143,52 | 143,45 – 143,75 |
| 16 Kio · Après restitution | 3 | **RefTracker** | **143,78** | **143,72 – 143,81** |
| 16 Kio · Après restitution | 4 | Disruptor | 143,91 | 143,28 – 143,91 |
| 16 Kio · Après restitution | 5 | **RefTracker + ID** | **145,38** | **145,22 – 146,50** |
| 16 Kio · Après restitution | 6 | Commons Pool | 146,58 | 146,55 – 146,89 |
| 16 Kio · Après restitution | 7 | Netty | 153,09 | 152,98 – 153,16 |
| 16 Kio · Après restitution | 8 | Jetty | 156,73 | 156,00 – 156,83 |
| 32 Kio · En cours | 1 | Neuf + GC | 142,11 | 141,84 – 142,12 |
| 32 Kio · En cours | 2 | Disruptor | 142,59 | 142,55 – 142,66 |
| 32 Kio · En cours | 3 | **RefTracker** | **142,66** | **142,52 – 143,09** |
| 32 Kio · En cours | 4 | synchronized | 143,27 | 143,25 – 144,78 |
| 32 Kio · En cours | 5 | **RefTracker + ID** | **143,52** | **143,36 – 143,67** |
| 32 Kio · En cours | 6 | Commons Pool | 147,94 | 145,30 – 152,48 |
| 32 Kio · En cours | 7 | Jetty | 151,66 | 151,55 – 151,70 |
| 32 Kio · En cours | 8 | Netty | 151,92 | 151,89 – 151,92 |
| 32 Kio · Après restitution | 1 | Neuf + GC | 142,11 | 141,91 – 142,19 |
| 32 Kio · Après restitution | 2 | Disruptor | 142,66 | 142,55 – 142,72 |
| 32 Kio · Après restitution | 3 | **RefTracker** | **143,19** | **143,12 – 143,64** |
| 32 Kio · Après restitution | 4 | synchronized | 143,62 | 143,56 – 145,06 |
| 32 Kio · Après restitution | 5 | **RefTracker + ID** | **143,78** | **143,66 – 144,05** |
| 32 Kio · Après restitution | 6 | Commons Pool | 148,12 | 145,47 – 152,70 |
| 32 Kio · Après restitution | 7 | Netty | 152,28 | 152,28 – 152,30 |
| 32 Kio · Après restitution | 8 | Jetty | 157,45 | 156,44 – 158,30 |
| 64 Kio · En cours | 1 | Neuf + GC | 163,38 | 163,22 – 163,52 |
| 64 Kio · En cours | 2 | synchronized | 163,39 | 163,34 – 163,44 |
| 64 Kio · En cours | 3 | **RefTracker** | **163,72** | **163,69 – 163,92** |
| 64 Kio · En cours | 4 | Disruptor | 163,75 | 163,70 – 163,86 |
| 64 Kio · En cours | 5 | **RefTracker + ID** | **164,39** | **164,38 – 164,64** |
| 64 Kio · En cours | 6 | Commons Pool | 166,23 | 166,11 – 166,83 |
| 64 Kio · En cours | 7 | Jetty | 172,83 | 172,77 – 172,91 |
| 64 Kio · En cours | 8 | Netty | 172,91 | 172,80 – 173,05 |
| 64 Kio · Après restitution | 1 | Neuf + GC | 163,44 | 163,23 – 163,52 |
| 64 Kio · Après restitution | 2 | synchronized | 163,44 | 163,42 – 163,50 |
| 64 Kio · Après restitution | 3 | Disruptor | 163,77 | 163,70 – 163,88 |
| 64 Kio · Après restitution | 4 | **RefTracker** | **163,84** | **163,80 – 163,98** |
| 64 Kio · Après restitution | 5 | **RefTracker + ID** | **164,55** | **164,52 – 164,72** |
| 64 Kio · Après restitution | 6 | Commons Pool | 166,38 | 166,25 – 166,97 |
| 64 Kio · Après restitution | 7 | Netty | 173,06 | 173,00 – 173,17 |
| 64 Kio · Après restitution | 8 | Jetty | 173,45 | 173,36 – 173,58 |

[forks.csv](../benchmarks/results-m4/results-memory/forks.csv)

## Diffusion de texte formaté

Deux lecteurs reçoivent le même enregistrement formaté. La taille compte les caractères ASCII du corps. Quatre JVM par cas, avec un tas G1 de 128 Mio.

![Diffusion de texte formaté](charts/m4-text-fr.svg)

| Scénario | Rang | Mode | Messages/s | Étendue observée | Octets alloués/message | Pauses GC | Temps GC (ms) |
|---|---|---|---|---|---|---|---|
| 32 caractères | 1 | Builder par case | 22 659 003 | 21 455 730 – 23 489 557 | <0,001 | 0 | 0 |
| 32 caractères | 2 | String (+) | 19 699 344 | 18 976 666 – 20 466 483 | 96,001 | 30 | 5,0 |
| 32 caractères | 3 | Builder local → String | 18 035 588 | 14 002 239 – 18 338 733 | 96,001 | 27 | 5,0 |
| 32 caractères | 4 | Builder neuf partagé | 14 692 156 | 14 642 019 – 14 828 505 | 104,001 | 24 | 5,5 |
| 32 caractères | 5 | **RefTracker + builder** | **5 182 342** | **5 060 218 – 6 185 405** | **4,870** | **1** | **0** |
| 1024 caractères | 1 | Builder local → String | 3 506 814 | 3 429 616 – 3 513 499 | 1 088,006 | 59 | 9,5 |
| 1024 caractères | 2 | Builder neuf partagé | 3 444 004 | 3 443 702 – 3 449 379 | 1 096,006 | 59 | 9,0 |
| 1024 caractères | 3 | String (+) | 3 409 342 | 3 399 922 – 3 414 167 | 1 088,006 | 58 | 10,0 |
| 1024 caractères | 4 | Builder par case | 3 247 988 | 3 046 140 – 3 719 647 | 0,006 | 0 | 0 |
| 1024 caractères | 5 | **RefTracker + builder** | **3 184 567** | **2 962 572 – 3 231 386** | **0,375** | **0** | **0** |
| 16384 caractères | 1 | **RefTracker + builder** | **233 270** | **232 223 – 234 377** | **0,108** | **0** | **0** |
| 16384 caractères | 2 | Builder par case | 233 060 | 231 283 – 234 515 | 0,089 | 0 | 0 |
| 16384 caractères | 3 | Builder local → String | 231 212 | 231 086 – 231 523 | 16 448,091 | 60 | 9,0 |
| 16384 caractères | 4 | String (+) | 231 199 | 229 702 – 231 366 | 16 448,091 | 60 | 9,5 |
| 16384 caractères | 5 | Builder neuf partagé | 231 154 | 222 743 – 231 428 | 16 456,091 | 60 | 9,0 |

[text-fanout.csv](../benchmarks/results-m4/results-slow/text-fanout.csv)
