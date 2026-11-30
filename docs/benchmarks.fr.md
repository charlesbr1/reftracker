# Mesures

Ces mesures précèdent l’ajout d’un champ de 64 bits par cellule de compteur RefTracker et de l’incrément atomique pour la prise par id.

[English](benchmarks.md) · Français · [API et exemples](../README.fr.md)

Cet essai conserve tous les lecteurs dans l’anneau. Pour une tâche qui lit l’instance après le réemploi de sa case d’origine, voir le [benchmark du relais asynchrone](async-handoff.fr.md).

## Machine et protocole

| | Configuration |
|---|---|
| Ordinateur | MacBook Air (Mac14,2), Apple M2 arm64, 8 cœurs physiques (4 performance, 4 efficacité), 16 Gio de mémoire unifiée |
| Runtime | macOS 27.0.1 (26A434), Oracle HotSpot 27.0.1.1+4-22, G1, `-Xms128m -Xmx128m` |
| Bibliothèques | Disruptor 4.0.0, Netty 4.2.21.Final, Jetty IO 12.0.41, Apache Commons Pool 2.13.1, JMH 1.37 |
| Débit | 4 JVM indépendantes par taille et par mode, soit 192 JVM. Chacune effectue 4 échauffements puis 5 mesures de 350 ms. Un producteur, trois threads lecteurs de plateforme, attente active et lots de 16. |
| Mémoire | 3 JVM indépendantes par taille et par mode, soit 192 JVM. Relevé avant emprunt, quand toutes les instances sont empruntées et après restitution. |

Les campagnes se sont succédé sur le même portable, avec l’ordonnancement normal du système et sans affectation à des cœurs dédiés. Pour chaque taille, l’ordre des modes est inversé entre deux rondes appariées. Les tableaux présentent la médiane des moyennes des JVM. Quatre JVM par mode montrent une partie de la dispersion. Quelques pourcents ne suffisent pas à établir un avantage général. Les fichiers CSV et JMH comprennent aussi les rondes lentes. Les latences extrêmes d’une application demandent une mesure dédiée.

## Débit

Un véritable anneau Disruptor à producteur unique publie seize références ensemble. Trois consommateurs parcourent chacun tous les octets de chaque instance, dans l’ordre. Le producteur attend que les trois aient fini avant le lot suivant. Chaque JVM vérifie la dernière séquence et compare le total calculé par chaque lecteur à une somme indépendante. Le transport est identique pour les six modes.

| Mode | Travail réalisé sur l’anneau |
|---|---|
| Disruptor | Chaque case contient son instance préallouée. La progression des consommateurs commande son réemploi. |
| RefTracker | Le producteur ajoute deux droits en une opération. Les trois lecteurs les rendent individuellement. Aucune prise par id dans cette mesure. |
| synchronized | Mêmes droits, compteur sous un moniteur par objet. La lecture du contenu a lieu hors du moniteur. |
| Netty | Véritables appels à `AbstractReferenceCounted.retain(2)` et à `release()` dans chacun des trois lecteurs. Le dernier retour réarme le compteur. |
| Jetty | À chaque publication, acquisition d’un `RetainableByteBuffer` dans un `ArrayByteBufferPool` sur le tas, deux prises supplémentaires, lecture du tableau et trois retours. Ce mode inclut l’emprunt au stock Jetty. Netty et RefTracker conservent l’instance attachée à la case dans cet essai. |
| GC | Une instance et un `byte[]` neufs par publication. Le producteur transmet bien ce même objet aux trois lecteurs, sans comptage. L’ancienne instance peut être collectée après remplacement. |

Pour cette diffusion fixe, l’anneau suffit. Le compteur mesure le coût d’un droit individuel même si aucune instance ne quitte l’anneau dans le test. Dans une application où un consommateur avance sa séquence et confie du travail ailleurs, le producteur doit emprunter les instances à un stock indépendant avant de les réutiliser. La séquence de la case protège les consommateurs participant au contrôle de progression.

**Millions de messages terminés par seconde**. Un résultat comprend le travail des trois lecteurs. L’inverse du débit donne un coût amorti par message. La latence individuelle est une autre mesure.

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 9,20 | 4,30 | 2,37 | 1,23 | 0,380 | 0,123 | 0,061 | 0,031 |
| RefTracker | 6,11 | 3,13 | 2,18 | 1,31 | 0,413 | 0,119 | 0,061 | 0,024 |
| synchronized | 4,53 | 2,75 | 1,96 | 1,18 | 0,417 | 0,123 | 0,060 | 0,026 |
| Netty | 5,95 | 2,75 | 2,19 | 1,29 | 0,403 | 0,113 | 0,062 | 0,030 |
| Jetty | 3,29 | 2,21 | 1,62 | 1,14 | 0,397 | 0,111 | 0,052 | 0,029 |
| GC | 9,04 | 5,49 | 2,99 | 1,68 | 0,451 | 0,112 | 0,058 | 0,028 |

![Débit](charts/throughput-fr.svg)

**RefTracker sur l’anneau face à l’anneau natif.** Pour chaque taille, les JVM de la même ronde sont appariées. Une valeur négative indique un débit inférieur avec RefTracker. L’étendue va du plus petit au plus grand écart observé.

| Charge | Écart médian apparié | Étendue des écarts | Rondes devant |
|---|---:|---:|---:|
| 64 o | -34,4% | -51,0% … +65,1% | 1/4 |
| 256 o | -26,6% | -45,0% … -22,7% | 0/4 |
| 512 o | -8,0% | -22,2% … -4,6% | 0/4 |
| 1 Kio | +6,3% | +4,1% … +8,9% | 4/4 |
| 4 Kio | +8,5% | -8,5% … +32,0% | 3/4 |
| 16 Kio | -2,5% | -11,8% … -0,6% | 0/4 |
| 32 Kio | -0,5% | -3,6% … +8,0% | 2/4 |
| 64 Kio | -9,2% | -29,8% … +17,2% | 1/4 |

**Octets alloués par message**, d’après le profileur GC de JMH. Les fractions d’octet comprennent les allocations du harnais amorties sur la mesure. Le message neuf inclut les en-têtes du tableau et de l’objet. À 64 octets, 104 octets alloués dix millions de fois par seconde correspondraient à environ 992 Mio/s.

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 0,005 | 0,012 | 0,022 | 0,042 | 0,141 | 0,434 | 0,868 | 1,71 |
| RefTracker | 0,009 | 0,022 | 0,025 | 0,039 | 0,125 | 0,443 | 0,857 | 2,03 |
| synchronized | 0,012 | 0,019 | 0,026 | 0,048 | 0,125 | 0,426 | 0,877 | 2,26 |
| Netty | 0,009 | 0,019 | 0,026 | 0,040 | 0,134 | 0,446 | 0,854 | 1,74 |
| Jetty | 0,041 | 0,062 | 0,079 | 0,117 | 0,333 | 1,41 | 2,59 | 4,70 |
| GC | 104,01 | 296,01 | 552,02 | 1064,03 | 4136,12 | 16424,52 | 32808,92 | 65577,83 |

[Toutes les JVM de débit](../benchmarks/results-ring/forks.csv) · [Données JMH](../benchmarks/results-ring) · [Harnais](../benchmarks/RingFanout.java)

## Mémoire

Les tailles désignent les octets utiles hors en-têtes. Nous conservons 16 384 instances jusqu’à 4 Kio. Pour 16, 32 et 64 Kio, nous en conservons respectivement 4 096, 2 048 et 1 024. La charge utile vivante est donc plafonnée à **64 Mio** dans le même tas de 128 Mio. À taille donnée, toutes les variantes ont la même population.

L’essai mémoire s’exécute sans transport ni threads lecteurs. Il échauffe le mode, écarte le stock d’échauffement puis relève le niveau initial. Le processus parent lit la RAM résidente avec `ps`. Trois collectes explicites précèdent chaque relevé. Dans chaque JVM, nous soustrayons du tas occupé sa propre valeur initiale échauffée, avant de prendre la médiane des trois JVM. Le RSS ci-dessous est absolu. Il comprend aussi le runtime, le code, les piles et les pages du tas restées résidentes. La comptabilité de la JVM et la disposition des régions introduisent du bruit, surtout sur les petits écarts. Le débit et la mémoire sont mesurés séparément.

RefTracker, le moniteur et Netty rendent leurs instances au même type de `ArrayBlockingQueue` bornée. Le mode RefTracker + id réussit une prise par id sur chaque instance puis rend ce droit supplémentaire. Les cellules de secours restent disponibles. Jetty utilise son véritable stock de buffers sur le tas, avec une classe de taille exacte. Apache Commons Pool utilise `GenericObjectPool` pour des emprunts exclusifs, avec capacités totale et inactive identiques et JMX désactivé. Disruptor inclut l’anneau préalloué et trois séquences de contrôle. Le témoin GC ne conserve ni stock ni instance après restitution. Le nombre d’objets disponibles est vérifié. Chaque mesure inclut les structures nécessaires au contrat de la solution concernée.

### Tas vivant supplémentaire quand toutes les instances sont empruntées (Mio)

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 1,65 | 4,65 | 8,65 | 16,68 | 64,87 | 65,23 | 66,07 | 64,06 |
| RefTracker | 2,27 | 5,28 | 9,29 | 17,32 | 66,05 | 65,32 | 66,10 | 64,10 |
| RefTracker + id | 2,77 | 5,78 | 9,77 | 17,81 | 66,42 | 65,27 | 66,16 | 64,23 |
| synchronized | 1,78 | 4,78 | 8,79 | 16,82 | 65,18 | 65,07 | 66,02 | 64,07 |
| Netty | 2,02 | 5,03 | 9,03 | 17,04 | 65,23 | 65,32 | 66,08 | 64,08 |
| Jetty | 3,34 | 6,34 | 10,34 | 18,38 | 66,82 | 65,80 | 66,22 | 64,30 |
| Commons Pool | 3,97 | 6,97 | 10,97 | 18,97 | 67,30 | 65,93 | 66,01 | 64,38 |
| GC | 1,58 | 4,58 | 8,59 | 16,62 | 64,78 | 65,27 | 66,07 | 64,06 |

### Tas vivant supplémentaire après restitution (Mio)

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 1,58 | 4,59 | 8,59 | 16,62 | 64,77 | 65,22 | 66,07 | 64,06 |
| RefTracker | 2,21 | 5,21 | 9,23 | 17,26 | 65,95 | 65,32 | 66,10 | 64,10 |
| RefTracker + id | 2,71 | 5,72 | 9,71 | 17,75 | 66,32 | 65,27 | 66,15 | 64,23 |
| synchronized | 1,71 | 4,72 | 8,72 | 16,76 | 65,11 | 65,07 | 66,02 | 64,07 |
| Netty | 1,95 | 4,96 | 8,96 | 16,98 | 65,16 | 65,26 | 66,08 | 64,08 |
| Jetty | 3,91 | 6,91 | 10,96 | 18,91 | 68,59 | 66,22 | 66,18 | 64,23 |
| Commons Pool | 4,66 | 7,66 | 11,66 | 19,66 | 67,99 | 66,12 | 66,05 | 64,43 |
| GC | 0,02 | 0,02 | 0,02 | 0,02 | 0,02 | 0,02 | 0,02 | 0,02 |

![Tas après restitution](charts/memory-fr.svg)

Pour 16 384 instances de 64 octets, les données seules représentent 1 Mio. RefTracker conserve environ 2,21 Mio, objets et stock compris. Après utilisation de la prise par id sur chaque instance, il conserve 2,71 Mio, soit près de 32 octets supplémentaires par instance sur cette JVM. Le compteur sous moniteur conserve environ 1,71 Mio. Les instances neuves confiées au GC ramènent le tas près de son niveau initial. Un pool conserve ainsi sa capacité entre deux pointes en échange de moins d’allocations pendant la charge.

### RSS du processus, toutes les instances empruntées (Mio)

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 52,09 | 54,47 | 58,66 | 66,59 | 144,03 | 144,31 | 143,22 | 163,73 |
| RefTracker | 51,75 | 54,73 | 59,86 | 67,84 | 144,91 | 147,33 | 142,72 | 163,78 |
| RefTracker + id | 53,08 | 56,14 | 61,09 | 69,78 | 144,92 | 147,89 | 143,05 | 164,41 |
| synchronized | 50,61 | 53,41 | 56,98 | 65,56 | 143,55 | 147,77 | 143,30 | 163,42 |
| Netty | 62,56 | 63,38 | 68,72 | 76,78 | 152,53 | 152,81 | 152,02 | 172,98 |
| Jetty | 62,55 | 65,25 | 69,31 | 78,50 | 154,12 | 155,05 | 151,58 | 172,86 |
| Commons Pool | 69,86 | 76,03 | 84,53 | 100,05 | 177,23 | 146,81 | 151,72 | 166,17 |
| GC | 51,34 | 53,98 | 58,11 | 66,25 | 143,34 | 142,92 | 142,62 | 163,28 |

### RSS du processus après restitution (Mio)

| Solution | 64 o | 256 o | 512 o | 1 Kio | 4 Kio | 16 Kio | 32 Kio | 64 Kio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 52,12 | 54,50 | 58,66 | 66,62 | 144,17 | 144,33 | 143,22 | 163,73 |
| RefTracker | 53,48 | 56,53 | 61,83 | 69,94 | 147,50 | 147,69 | 143,03 | 163,84 |
| RefTracker + id | 53,48 | 56,50 | 61,38 | 70,14 | 146,52 | 148,28 | 143,36 | 164,47 |
| synchronized | 52,38 | 55,11 | 58,73 | 67,17 | 146,31 | 147,83 | 143,48 | 163,48 |
| Netty | 62,83 | 63,72 | 69,17 | 77,16 | 154,25 | 153,22 | 152,34 | 173,16 |
| Jetty | 81,14 | 86,16 | 95,58 | 110,66 | 172,02 | 158,61 | 158,05 | 173,52 |
| Commons Pool | 72,22 | 78,06 | 86,23 | 102,00 | 178,69 | 146,95 | 152,28 | 166,31 |
| GC | 51,44 | 53,98 | 58,11 | 66,25 | 143,36 | 142,98 | 142,70 | 163,30 |

Avec 16 384 instances neuves de 4 Kio, le RSS du processus GC restait proche de 143 Mio après restitution, alors que le tas vivant était revenu près du niveau initial. La libération des objets et la restitution des pages résidentes au système suivent des rythmes différents.

![RAM résidente du processus](charts/rss-fr.svg)

[Relevés mémoire bruts](../benchmarks/results-memory/forks.csv) · [Harnais mémoire](../benchmarks/HeapFootprint.java)

## Autre canal de transmission et original de 2017

Une campagne antérieure utilise son propre stock de seize instances et son canal de diffusion avec un producteur et trois lecteurs. Sur six JVM par configuration, le RefTracker publié a atteint 6,65 M messages/s à 64 octets et 0,406 M/s à 4 Kio. Netty direct a atteint 7,67 et 0,434. L’objet neuf confié au GC a atteint 11,65 et 0,434. L’original de 2017 perdait une instance du stock dans les douze JVM concurrentes. Un moniteur externe autour des restitutions permettait de terminer des cycles valides à 5,37 et 0,396 M/s. Le canal et la synchronisation diffèrent de l’essai sur anneau. Comparer les variantes au sein d’une même campagne. [Protocole](../research/bench/Protocole.txt) · [Mesures](../research/bench/mesures/forks.csv) · [Rejeu du défaut de 2017](../research/original-jdi/rejouer.py)

## Reproduire

Définir `JAVA_HOME` vers un JDK complet. Les pilotes téléchargent les dépendances Maven avec versions et empreintes vérifiées. Choisir un nouveau répertoire de sortie par exécution. Le relevé RSS fonctionne sous macOS ou Linux.

```sh
python3 benchmarks/ring.py --out build/my-ring
python3 benchmarks/memory.py --out build/my-memory
python3 research/bench/mesurer.py --deps build/deps --resultdir build/my-direct
python3 research/identifiant/mesurer-id.py --deps build/deps --out build/my-ids
```

Pour régénérer les SVG et les tableaux publiés, installer Matplotlib 3.11.2 dans un environnement virtuel Python puis lancer `python benchmarks/report.py`. [Validation de la correction](verification.md)
