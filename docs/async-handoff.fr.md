# Utiliser une instance après le réemploi de sa case dans l’anneau

[English](async-handoff.md) · Français · [RefTracker](../README.fr.md)

Un décodeur sur le thread de l’anneau confie un calcul sur tout le tableau d’octets à un thread plus lent. Après l’envoi, le décodeur consulte encore le contenu puis passe au message suivant. La tâche lente doit retrouver exactement les octets reçus, même si le producteur a déjà écrasé la case d’origine. C’est la situation qui donne un intérêt à un droit indépendant sur l’instance. L’[essai à destinataires fixes](benchmarks.fr.md) mesure un autre usage où tous les lecteurs restent dans l’anneau.

## Le travail des trois threads

1. Le producteur écrit chaque octet selon un motif qui dépend de la séquence. Il publie les instances une à une dans un vrai Disruptor LMAX à quatre cases et producteur unique.
2. Le worker de l’anneau transmet une référence à une file bornée distincte. Il lit et vérifie un octet via sa propre référence *après* l’envoi, puis rend son droit et avance. Dans les variantes à copie, il copie toute la charge utile avant l’envoi.
3. Le thread lent traite les entrées dans l’ordre. Il vérifie la séquence, parcourt tous les octets, compare leur somme à une valeur attendue calculée indépendamment et effectue un travail CPU supplémentaire fixe (`Blackhole.consumeCPU(256)`). Pour le premier message de chaque fenêtre de 16 messages, il attend que le relais ait traité quatre messages suivants. La case initiale a donc déjà été réutilisée avant que la lecture retardée puisse commencer. Chaque JVM vérifie le nombre de ces réutilisations.
4. À la fin de la fenêtre, le producteur attend que les 16 tâches et le relais aient fini. Le débit compte les traitements terminés, avec la même limite de travail en vol pour chaque mode. Ce modèle représente un lecteur CPU actif et un retard borné. Un service d’I/O endormi ou des délais variables correspondraient à une autre charge.

| Mode | Ce que reçoit la tâche lente |
|---|---|
| RefTracker | Le tableau d’origine, dans une instance issue d’un stock distinct de seize entrées. Le relais ajoute un droit, le transmet, finit sa propre lecture et rend son droit. Le dernier détenteur remet l’instance au stock. |
| Netty | Même stock et même relais avec un véritable `AbstractReferenceCounted.retain()` et deux `release()`. Le callback réarme le compteur et remet l’instance au stock. |
| Neuf + GC | Une instance et un tableau neufs par publication. Le relais et la tâche lente partagent l’original à travers des références Java ordinaires. |
| Disruptor + copie réutilisée | Quatre tableaux sources dans l’anneau et seize destinations préallouées. Le relais copie avec `System.arraycopy` et transmet la destination à la tâche lente en usage exclusif. |
| Disruptor + copie neuve | Quatre tableaux sources dans l’anneau. Le relais alloue une instance et un tableau, copie toute la charge utile et laisse le GC récupérer la copie. |

Les deux compteurs emploient le même stock `ArrayBlockingQueue`. Les cinq modes emploient la même file de tâches préallouée et le même anneau. Aucune création de Runnable, Future, enveloppe de tâche ou chaîne d’id par envoi. La prise par id reste disponible dans RefTracker. Le relais utilise ici un droit déjà détenu. S’il arrête d’accéder à l’instance dès l’envoi, il peut transférer son droit initial et économiser l’ajout. L’essai inclut volontairement une lecture après envoi.

## Débit des tâches terminées

Milliers de messages terminés par seconde. Chaque cellule indique la médiane des quatre moyennes par JVM. Les barres des douze tailles indiquent le débit absolu en messages/s. La colonne « Écart » compare la médiane de chaque variante à celle de RefTracker pour la même taille.

Si l’on compare les variantes ronde par ronde à 1 Mio, les écarts médians appariés de RefTracker sont de −0,3 % face à Netty, −0,6 % face à la copie réutilisée, +1,8 % face à la copie neuve et +2,6 % face au GC. Le sens de chacun de ces écarts change selon la ronde. Le partage évite bien une copie entière, sans vainqueur constant en débit à cette taille.

| Charge utile | RefTracker | Netty | Neuf + GC | Copie réutilisée | Copie neuve |
|---|---:|---:|---:|---:|---:|
| 64 o | 660,15 | 601,73 | 1 721,80 | 705,59 | 792,55 |
| 256 o | 1 501,15 | 1 395,55 | 1 476,26 | 1 439,51 | 1 531,50 |
| 512 o | 1 247,61 | 1 283,76 | 1 380,77 | 1 296,89 | 1 371,58 |
| 1 Kio | 1 017,38 | 988,08 | 1 060,01 | 983,61 | 1 009,72 |
| 4 Kio | 450,03 | 455,73 | 462,60 | 445,77 | 452,13 |
| 16 Kio | 137,92 | 140,21 | 128,23 | 134,67 | 133,23 |
| 32 Kio | 74,03 | 73,14 | 72,19 | 72,36 | 72,39 |
| 64 Kio | 37,55 | 36,43 | 37,02 | 36,95 | 37,48 |
| 128 Kio | 19,00 | 18,62 | 18,69 | 19,10 | 18,70 |
| 256 Kio | 9,47 | 9,56 | 9,37 | 9,63 | 9,44 |
| 512 Kio | 4,81 | 4,83 | 4,54 | 4,59 | 4,64 |
| 1 Mio | 2,39 | 2,41 | 2,32 | 2,40 | 2,35 |

![Débit mesuré de 64 octets à 1 Kio](charts/slow-small-fr.svg)

![Débit mesuré de 4 à 64 Kio](charts/slow-medium-fr.svg)

![Débit en messages par seconde pour cinq variantes, de 128 Kio à 1 Mio, et écart relatif à RefTracker](charts/slow-large-fr.svg)

## Octets alloués par message

Octets par traitement terminé, mesurés par le profileur GC de JMH. Les deux variantes qui allouent créent une instance et son tableau à chaque message. Les modes à stock conservent leurs tableaux. Avec de grands tableaux, les allocations fixes de la mesure se répartissent sur moins de messages. Une faible valeur non nulle ne signifie donc pas qu’un tableau de données est créé.

| Charge utile | RefTracker | Netty | Neuf + GC | Copie réutilisée | Copie neuve |
|---|---:|---:|---:|---:|---:|
| 64 o | 0,5 | 0,4 | 104,0 | 0,7 | 104,1 |
| 256 o | 1,0 | 1,0 | 296,0 | 1,0 | 296,0 |
| 512 o | 0,3 | 0,3 | 552,1 | 1,3 | 552,1 |
| 1 Kio | 1,0 | 1,2 | 1 064,1 | 0,3 | 1 064,1 |
| 4 Kio | 1,0 | 1,2 | 4 136,1 | 0,2 | 4 136,2 |
| 16 Kio | 0,5 | 0,5 | 16 424,5 | 0,7 | 16 424,5 |
| 32 Kio | 0,9 | 1,0 | 32 809,0 | 1,0 | 32 809,0 |
| 64 Kio | 1,9 | 1,9 | 65 577,9 | 1,9 | 65 577,9 |
| 128 Kio | 3,8 | 3,7 | 131 115,8 | 3,6 | 131 115,8 |
| 256 Kio | 7,4 | 7,5 | 262 191,5 | 7,3 | 262 191,4 |
| 512 Kio | 14,6 | 14,6 | 524 343,6 | 15,3 | 524 343,3 |
| 1 Mio | 29,4 | 29,0 | 1 048 645,9 | 29,0 | 1 048 645,4 |

À 1 Mio, le profileur GC de JMH a relevé **0 collecte** avec RefTracker dans chacune des quatre JVM. Avec des instances neuves, il a relevé **58, 58, 59 et 60 collectes**, pour respectivement **27, 23, 26 et 24 ms** de temps de collecte cumulé. Chaque JVM a fourni quatre intervalles de mesure de 300 ms après échauffement. Ces compteurs ne mesurent ni toute la consommation CPU du GC ni la latence individuelle des messages. [Observations brutes du GC](../benchmarks/results-slow/jmh.jsonl.gz)

## Quand G1 suspend un lot

Cet essai utilise la version actuelle du tracker avec le même producteur, le même relais, le même lecteur retardé, les mêmes contrôles et les mêmes lots de 16 messages. Un événement Java Flight Recorder couvre chaque lot depuis l’instant précédant le premier emprunt ou la première allocation jusqu’à la fin des 16 traitements. Les deux variantes ont la même taille de tas G1. Chaque lot porte un index et utilise la même horloge que les événements de pause globale `jdk.GCPhasePause`. Aucune collecte forcée. Chaque JVM s’échauffe pendant 1,5 s, puis mesure 32 768 lots à 1 Kio ou 2 048 lots à 512 Kio. Quatre rondes appariées alternent l’ordre des deux variantes. On teste une petite charge utile et une charge proche du seuil des gros objets de G1, avec des tas de 64 et 256 Mio. Dans les deux configurations, G1 choisit des régions de 1 Mio. Avec son en-tête, un tableau de 512 Kio dépasse la moitié d’une région et suit le chemin d’allocation des gros objets de G1. [Régions et gros objets dans G1](https://docs.oracle.com/en/java/javase/25/gctuning/garbage-first-g1-garbage-collector1.html)

| Charge utile | Tas | Mode | Messages/s | p99 du lot (ms) | Lots avec pause | Temps écoulé en pause¹ |
|---|---:|---|---:|---:|---:|---:|
| 1 Kio | 64 Mio | RefTracker | 1 022 750 | 0,029 | 0,00 % | 0,00 % |
| 1 Kio | 64 Mio | Neuf + GC | 1 082 081 | 0,029 | 0,04 % | 0,49 % |
| 1 Kio | 256 Mio | RefTracker | 990 501 | 0,031 | 0,00 % | 0,00 % |
| 1 Kio | 256 Mio | Neuf + GC | 1 081 800 | 0,028 | 0,01 % | 0,72 % |
| 512 Kio | 64 Mio | RefTracker | 4 803 | 3,853 | 0,00 % | 0,00 % |
| 512 Kio | 64 Mio | Neuf + GC | 4 334 | 5,429 | 99,61 % | 4,79 % |
| 512 Kio | 256 Mio | RefTracker | 4 830 | 3,897 | 0,00 % | 0,00 % |
| 512 Kio | 256 Mio | Neuf + GC | 4 590 | 4,200 | 15,39 % | 1,95 % |

¹ Le débit et le p99 par lot sont les médianes des quatre statistiques par JVM. Les deux pourcentages de pauses agrègent les quatre JVM. Le temps en pause additionne la partie des pauses globales qui recoupe les lots mesurés et la rapporte à la durée totale. Le p99 comprend l’attente et le traitement de 16 messages. Le producteur attend la fin du lot avant de relancer le suivant. Un message isolé ou une source à cadence imposée aurait une autre distribution de latence. L’écart de débit inclut aussi l’allocation, l’initialisation, l’accès au pool et le comptage des droits. [Statistiques par JVM](../benchmarks/results-slow/gc-windows.csv) · [Durées et recouvrements de tous les lots (gzip)](../benchmarks/results-slow/gc-windows.csv.gz) · [Banc JFR](../benchmarks/GcWindows.java)

## Partager un enregistrement texte

Un producteur assemble `sym=MSFT|seq=123|body=…` en faisant varier le symbole et le numéro de séquence. Le corps est une chaîne ASCII existante. Un worker lit le champ de routage, l’autre calcule la somme de contrôle du texte entier et vérifie une valeur obtenue indépendamment. Le producteur peut publier 16 enregistrements, puis attend les deux lecteurs. Les cinq variantes construisent et transmettent le même contenu. La taille annoncée exclut l’en-tête.

- **RefTracker + builder** emprunte un des 16 builders prédimensionnés. Chaque lecteur a un droit et le dernier retour remet le builder au stock.
- **Builder local → String** réutilise un seul builder côté producteur et transmet aux deux lecteurs sa copie immuable créée par `toString()`.
- **String (+)** concatène les champs en une seule expression Java, avec un numéro de séquence calculé à l’exécution.
- **Builder neuf partagé** alloue un builder prédimensionné par enregistrement et le partage en lecture seule, sans copie en chaîne.
- **Builder par case** réutilise les 16 builders dès que la barrière de fin de lot confirme que les deux lecteurs ont terminé. Dans cette topologie fixe, le comptage des droits est facultatif.

| Corps (caractères) | Construction et partage | Messages/s | Octets alloués/message | Collectes G1 par JVM² |
|---:|---|---:|---:|---:|
| 32 | RefTracker + builder | 4 862 373 | 5,74 | 1 |
| 32 | Builder local → String | 15 757 013 | 96,00 | 22–26 |
| 32 | String (+) | 17 471 008 | 96,00 | 24–28 |
| 32 | Builder neuf partagé | 13 670 071 | 104,00 | 16–27 |
| 32 | Builder par case | 18 186 609 | 0,00 | 0 |
| 1 024 | RefTracker + builder | 2 189 055 | 0,53 | 0 |
| 1 024 | Builder local → String | 2 690 465 | 1 088,01 | 44–47 |
| 1 024 | String (+) | 2 684 696 | 1 088,01 | 41–47 |
| 1 024 | Builder neuf partagé | 2 713 262 | 1 096,01 | 44–46 |
| 1 024 | Builder par case | 2 826 803 | 0,01 | 0 |
| 16 384 | RefTracker + builder | 184 191 | 0,13 | 0 |
| 16 384 | Builder local → String | 185 890 | 16 448,11 | 47–48 |
| 16 384 | String (+) | 180 152 | 16 448,12 | 45–48 |
| 16 384 | Builder neuf partagé | 184 391 | 16 456,11 | 47–48 |
| 16 384 | Builder par case | 187 026 | 0,11 | 0 |

² Quatre JVM JMH indépendantes par cellule, sur le même M2 et HotSpot 27.0.1.1, avec un tas G1 fixe de 128 Mio. Chaque JVM exécute trois échauffements de 250 ms puis quatre mesures de 300 ms. Le tableau donne le débit et l’allocation médians entre JVM, ainsi que l’étendue du nombre de collectes sur les intervalles mesurés. Le profilage inclut un coût fixe du harnais amorti. Les coûts de formatage et de copie du JDK varient selon la construction choisie. [Les 60 essais](../benchmarks/results-slow/text-fanout.csv) · [Banc texte](../benchmarks/TextFanout.java)

Pour les variantes mutables, seul le producteur écrit avant la publication via le canal synchronisé. Les deux workers se limitent ensuite à la lecture. Le producteur suivant attend leur dernière lecture avant d’effacer le builder. Si le destinataire exige une `String` ou conserve le texte sans détenir de droit, il faut une copie immuable. RefTracker présente un intérêt lorsque les lecteurs peuvent déléguer leur travail ou terminer indépendamment de la case de transport.

## Une minute de charge continue

Le balayage JMH précédent mesure 1,2 s par JVM. Cela suffit déjà pour observer 47 à 48 collectes sur les grands messages texte produits par `toString()`. L’essai JFR des tableaux de 512 Kio mesure entre 6,77 et 7,76 s par JVM. Pour examiner la tenue dans le temps, cet essai supplémentaire reprend les deux pipelines, conserve leurs workers et répète les lots de 16 aussi vite que leurs lecteurs les terminent. Chaque JVM s’échauffe 8 s puis tourne **60 s sans interruption**. Six relevés de 10 s donnent l’évolution du débit. Deux JVM par variante, dans un ordre inversé entre les rondes A et B. Même M2, même JDK et même G1. Le tas reste fixé à 64 Mio pour les tableaux de 512 Kio et à 128 Mio pour les corps texte de 16 384 caractères ASCII.

| Chemin mesuré | Messages/s (A / B) | Allocation (Mio/s) | Pauses G1 (A / B) | Temps en pause | Full GC |
|---|---:|---:|---:|---:|---:|
| Instances · RefTracker | 4 652 / 4 771 | <0,001 | 0 / 0 | 0,00 % | 0 |
| Instances neuves | 4 503 / 4 437 | 2 235,103 | 14 262 / 13 948 | 3,65 % | 0 |
| Texte · RefTracker | 186 187 / 184 473 | 0,025 | 0 / 0 | 0,00 % | 0 |
| Builder local → String | 182 821 / 185 520 | 2 888,909 | 2 330 / 2 364 | 0,77 % | 0 |

Avec des instances neuves, la JVM alloue **130 à 132 Gio par minute** dans un tas de 64 Mio. Après les pauses mesurées, G1 indique au plus **14 Mio** occupés. Pour les snapshots texte, il indique au plus **1 Mio** dans le tas de 128 Mio, à la précision du journal. Le chemin texte conserve un débit proche de celui du pool malgré plus de deux mille pauses courtes par minute. Ces observations montrent que les objets temporaires sont récupérés au rythme de cette charge.

Les débits A et B comptent les messages entièrement traités pendant chaque minute. Le débit d’allocation est une estimation pour l’ensemble de la JVM (`ThreadMXBean`). Le journal unifié de G1 donne le nombre et la durée des pauses terminées pendant les intervalles mesurés, avec une horloge à la milliseconde. Le pourcentage de pause utilise les 120 s cumulées. Il exclut le travail concurrent du GC. Aucune collecte n’est forcée. La soumission attend la fin de chaque lot, donc le débit d’arrivée s’adapte au pipeline. L’essai mesure la pression d’allocation soutenue à cette concurrence, sans déterminer le débit d’arrivée maximal que G1 pourrait supporter. [48 intervalles de mesure](../benchmarks/results-slow/sustained/intervals.csv) · [Journaux G1](../benchmarks/results-slow/sustained) · [Boucle mesurée](../benchmarks/SustainedGc.java)

L’essai Full GC reprend ce pipeline pour comparer les demandes explicites aux collectes déclenchées par les allocations. Un essai témoin sous Serial GC reprend le même pool avec le compteur Netty. [Protocole Full GC et journaux JVM](../benchmarks/results-slow/full-gc/)

## Quand la mémoire change le choix

À **1 Mio**, avec **16 tâches retenues** et tous les droits du relais déjà rendus, la JVM indique environ **34 Mio** de tas occupé pour RefTracker et Netty, et **42 Mio** pour les deux stratégies de copie. Les quatre tableaux sources de l’anneau expliquent la charge utile vivante supplémentaire de la copie. Après vidage complet, le témoin GC revient à **1,7 Mio** de tas occupé, tandis que RefTracker garde **33,7 Mio** pour réemploi. G1 utilise ici des régions de 1 Mio. Un tableau de 1 Mio avec son en-tête occupe deux régions, ce qui explique que seize tableaux puissent représenter environ 32 Mio dans la comptabilité du tas. [G1 et les grands objets](https://docs.oracle.com/en/java/javase/25/gctuning/garbage-first-g1-garbage-collector1.html)

La mémoire résidente racontait autre chose. Au même point de repos, le RSS médian du processus était d’environ **77 Mio** pour RefTracker et **119 Mio** pour les objets neufs confiés au GC, malgré le tas vivant plus faible de ce dernier. Le RSS comprend le runtime, le code, les piles et les pages résidentes que la JVM peut réutiliser. Ce sont des instantanés après échauffement et à tas fixe. La mesure du pic nécessiterait une autre campagne. L’échantillon publié illustre les deux choix qui changent la mémoire : conserver le stock entre deux pointes et garder ensemble les tableaux source et destination. [Relevés du tas et du RSS à 1 Mio](../benchmarks/results-slow/memory-1m.csv)

## Machine et reproduction

MacBook Air (Mac14,2), Apple M2, 8 cœurs CPU (4 performance et 4 efficacité), 16 Gio de mémoire unifiée, macOS 27.0.1 arm64. HotSpot 27.0.1.1, G1, `-Xms256m -Xmx256m`, Disruptor 4.0.0, Netty 4.2.21.Final, JMH 1.37. Trois threads applicatifs, sans affectation forcée à des cœurs. Les tailles désignent les octets utiles hors en-têtes.

La campagne de débit compte 240 JVM lancées successivement. Chaque JVM fait trois échauffements de 250 ms puis quatre mesures de 300 ms. L’ordre des modes est inversé entre rondes appariées pour chaque taille. La campagne mémoire indépendante compte trois JVM par taille et par mode, soit 180 processus. Chacun échauffe le pipeline sur 12 fenêtres, retient 16 tâches puis les laisse finir. Chaque relevé du tas suit trois collectes complètes explicites. Le processus parent relève le RSS avec `ps` au même point d’arrêt. Les collectes forcées et les relevés RSS se font hors des essais de débit.

```sh
export JAVA_HOME=/chemin/vers/un/jdk/complet
python3 benchmarks/slow.py throughput --out build/slow-run
python3 benchmarks/slow.py memory --out build/slow-memory
python3 benchmarks/gc_windows.py --out build/gc-windows
python3 benchmarks/text_fanout.py --out build/text-fanout.csv
python3 benchmarks/sustained_gc.py --out build/sustained
python3 benchmarks/full_gc.py --out build/full-gc
python3 benchmarks/full_gc.py --pool-control --out build/pool-control
# Essai court sur les quatre plus grandes tailles
python3 benchmarks/slow.py throughput --sizes 131072 262144 524288 1048576 --rounds 1 --out build/large-smoke
```

[Benchmark Java](../benchmarks/SlowHandoff.java) · [Débits de toutes les JVM](../benchmarks/results-slow/forks.csv) · [Observations JMH brutes (gzip)](../benchmarks/results-slow/jmh.jsonl.gz) · [Génération des graphiques](../benchmarks/slow_report.py)
