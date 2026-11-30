# Une trame qui survit à sa case dans l’anneau

[English](async-handoff.md) · Français · [RefTracker](../README.fr.md)

Un décodeur sur le thread de l’anneau confie un calcul sur la trame entière à un thread plus lent. Après l’envoi, le décodeur consulte encore le contenu puis passe à la trame suivante. La tâche lente doit retrouver exactement les octets reçus, même si le producteur a déjà écrasé la case d’origine. C’est la situation qui donne un intérêt à un droit indépendant sur la trame. L’[essai à destinataires fixes](benchmarks.fr.md) mesure un autre usage où tous les lecteurs restent dans l’anneau.

## Le travail des trois threads

1. Le producteur écrit chaque octet selon un motif qui dépend de la séquence. Il publie les trames une à une dans un vrai Disruptor LMAX à quatre cases et producteur unique.
2. Le worker de l’anneau transmet une référence à une file bornée distincte. Il lit et vérifie un octet via sa propre référence *après* l’envoi, puis rend son droit et avance. Dans les variantes à copie, il copie toute la charge utile avant l’envoi.
3. Le thread lent traite les entrées dans l’ordre. Il vérifie la séquence, parcourt tous les octets, compare leur somme à une valeur attendue calculée indépendamment et effectue un travail CPU supplémentaire fixe (`Blackhole.consumeCPU(256)`). Pour la première trame de chaque fenêtre de 16 messages, il attend que le relais ait traité quatre messages suivants. La case initiale a donc déjà été réutilisée avant que la lecture retardée puisse commencer. Chaque JVM vérifie le nombre de ces réutilisations.
4. À la fin de la fenêtre, le producteur attend que les 16 tâches et le relais aient fini. Le débit compte les traitements terminés, avec la même limite de travail en vol pour chaque mode. Ce modèle représente un lecteur CPU actif et un retard borné. Un service d’I/O endormi ou des délais variables correspondraient à une autre charge.

| Mode | Ce que reçoit la tâche lente |
|---|---|
| RefTracker | Le tableau d’origine, dans une trame issue d’un stock distinct de seize entrées. Le relais ajoute un droit, le transmet, finit sa propre lecture et rend son droit. Le dernier détenteur remet la trame au stock. |
| Netty | Même stock et même relais avec un véritable `AbstractReferenceCounted.retain()` et deux `release()`. Le callback réarme le compteur et remet la trame au stock. |
| Neuf + GC | Une trame et un tableau neufs par publication. Le relais et la tâche lente partagent l’original à travers des références Java ordinaires. |
| Disruptor + copie réutilisée | Quatre tableaux sources dans l’anneau et seize destinations préallouées. Le relais copie avec `System.arraycopy` et transmet la destination à la tâche lente en usage exclusif. |
| Disruptor + copie neuve | Quatre tableaux sources dans l’anneau. Le relais alloue une trame et un tableau, copie toute la charge utile et laisse le GC récupérer la copie. |

Les deux compteurs emploient le même stock `ArrayBlockingQueue`. Les cinq modes emploient la même file de tâches préallouée et le même anneau. Aucune création de Runnable, Future, enveloppe de tâche ou chaîne d’id par envoi. La prise par id reste disponible dans RefTracker. Le relais utilise ici un droit déjà détenu. S’il arrête d’accéder à la trame dès l’envoi, il peut transférer son droit initial et économiser l’ajout. L’essai inclut volontairement une lecture après envoi.

## Débit des tâches terminées

Milliers de messages terminés par seconde. Chaque cellule indique la médiane des quatre moyennes par JVM. Les barres des grandes trames indiquent le débit absolu en messages/s. La colonne « Écart » compare la médiane de chaque variante à celle de RefTracker pour la même taille.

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

![Débit pour douze tailles de trame](charts/slow-throughput-fr.svg)

![Débit en messages par seconde pour cinq variantes, de 128 Kio à 1 Mio, et écart relatif à RefTracker](charts/slow-large-fr.svg)

## Octets alloués par message

Octets par traitement terminé, mesurés par le profileur GC de JMH. Les deux variantes qui allouent créent une trame et son tableau à chaque message. Les modes à stock conservent leurs tableaux. Avec de grandes trames, les allocations fixes de la mesure se répartissent sur moins de messages. Une faible valeur non nulle ne signifie donc pas qu’un tableau de données est créé.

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

À 1 Mio, le profileur GC de JMH a relevé **0 collecte** avec RefTracker dans chacune des quatre JVM. Avec des trames neuves, il a relevé **58, 58, 59 et 60 collectes**, pour respectivement **27, 23, 26 et 24 ms** de temps de collecte cumulé. Chaque JVM a fourni quatre intervalles de mesure de 300 ms après échauffement. Ces compteurs ne mesurent ni toute la consommation CPU du GC ni la latence individuelle des messages. [Observations brutes du GC](../benchmarks/results-slow/jmh.jsonl.gz)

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
# Short run for the four largest sizes
python3 benchmarks/slow.py throughput --sizes 131072 262144 524288 1048576 --rounds 1 --out build/large-smoke
```

[Benchmark Java](../benchmarks/SlowHandoff.java) · [Débits de toutes les JVM](../benchmarks/results-slow/forks.csv) · [Observations JMH brutes (gzip)](../benchmarks/results-slow/jmh.jsonl.gz) · [Génération des graphiques](../benchmarks/slow_report.py)
