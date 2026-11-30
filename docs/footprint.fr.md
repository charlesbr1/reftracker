# Mémoire du pool et des workers sur Apple M4

[English](footprint.md) · Français · [Architecture](architecture.fr.md) · [Benchmarks M4](benchmarks-m4-pool.fr.md)

RefTracker suit les droits d’usage de chaque instance. L’application crée les instances, leur charge utile et le stock. Elle choisit aussi le transport entre threads. Un worker reçoit une référence à l’instance existante. Plusieurs workers peuvent lire le même tableau, chacun avec son droit.

| Composant | Fourni par | Mesure sur le M4 |
|---|---|---:|
| Instance de la forme `WorkItem`, avec sa cellule de suivi | Application et **RefTracker** | **80 o** par instance, hors tableau de données |
| Stock des instances libres, 16 références | JDK, `ArrayBlockingQueue` | **208 o** hors instances |
| Cœur de l’anneau optionnel, 4 références | Transport SPSC **RefTracker** mesuré dans le benchmark | **64 o** hors instances et threads |

## Transport de quatre messages

| Transport vide | Origine | Taille |
|---|---|---:|
| Cœur de l’anneau SPSC autonome | Benchmark RefTracker, opérations du JDK | **64 o** |
| `ArrayBlockingQueue` | JDK | 160 o |
| Anneau LMAX Disruptor avec sa séquence de relais | Bibliothèque externe utilisée pour la comparaison | 928 o |

L’anneau est un canal distinct du stock. Ses cases contiennent des références vers les instances du pool. Le cœur SPSC mesuré comprend un objet de 32 o pour les curseurs et un tableau de 32 o pour quatre références. L’exemple exécutable gère aussi le thread du relais et son arrêt. [Exemple de transport SPSC](../examples/SpscWorkerHandoff.java)

Avec les références compressées de 4 o et l’alignement de 8 o de cette JVM, l’objet et le tableau occupent environ **112 o à 16 cases** et **304 o à 64 cases**. La mémoire des données dépend du nombre d’instances allouées par le pool. Un anneau plus profond peut garder davantage de ces instances en circulation.

## Quand le pool grandit

Le tableau donne la hausse du tas Java après préallocation et GC, charges utiles comprises. Les threads de traitement ont leur propre mémoire. Pour les charges plus grosses, on réduit le nombre d’instances.

| Charge utile par instance | Instances | Hausse du tas |
|---|---:|---:|
| 64 o | 64 | 10,4 Kio |
| 64 o | 4 096 | 0,64 Mio |
| 64 o | 65 536 | 10,25 Mio |
| 16 o | 1 000 000 | **110,8 Mio** |
| 64 o | 1 000 000 | **156,6 Mio** |
| 4 Kio | 16 384 | 66,3 Mio |
| 64 Kio | 1 024 | 64,1 Mio |
| 1 Mio | 32 | 64,0 Mio |

La ligne d’un million d’instances de 64 octets comprend **64 millions d’octets de données**. Le tas comprend aussi les objets Java, leurs tableaux, les cellules de suivi et le stock. [Graphique et mesures détaillées des grands pools](benchmarks-m4-pool.fr.md)

## Quand on ajoute des workers

À capacité de pool et taille de charge constantes, les workers continuent de partager les mêmes instances. Dans l’exemple principal, chaque worker a sa propre file JDK de 16 références. Une file vide occupe 208 octets sur cette JVM.

| Workers | Mémoire des files vides |
|---:|---:|
| 2 | 416 o |
| 16 | 3,25 Kio |
| 32 | 6,50 Kio |
| 64 | 13,0 Kio |

Ces nombres concernent **les files seules**. Le coût du thread Java et de sa pile native s’ajoute pour chaque worker. Le tas et la mémoire résidente du processus sont deux indicateurs différents. Les valeurs de cette page utilisent le Mac mini M4 et HotSpot 27.0.1.1. [Exemple complet](../examples/WorkerHandoff.java)

### Mémoire mesurée avec les threads

Le banc garde le même stock de 16 instances de 64 octets. Chaque worker attend dans une file vide. Les valeurs donnent les écarts par rapport au même processus avant le démarrage des workers, sur quatre JVM. Le RSS couvre l’ensemble du processus, dont les pages résidentes des piles et du runtime. HotSpot indique une taille de pile par défaut de 2 Mio par thread. Le RSS mesure les pages effectivement résidentes pendant ce test au repos.

| Workers | Écart de tas (Kio) | Écart de RSS (Mio) |
|---|---|---|
| 0 | 1,17 | 0,02 |
| 2 | 20,08 | 0,38 |
| 16 | 27,02 | 1,91 |
| 32 | 34,96 | 3,69 |
| 64 | 50,84 | 7,40 |

![Tas Java occupé par les workers au repos](charts/m4-worker-heap-fr.svg)

![Mémoire résidente des workers au repos](charts/m4-worker-rss-fr.svg)

[Mesures brutes des workers](../benchmarks/results-m4/supplements/worker-memory) · [Banc de mesure du tas et du RSS](../benchmarks/m4_worker_memory.py)

### Workers natifs et virtuels au repos

À 256 workers, le RSS augmente de **30,16 Mio** avec les threads natifs et de **3,03 Mio** avec les virtuels. Le tas Java occupé augmente davantage avec les virtuels. À 4 096 workers virtuels, la hausse du RSS est de **15,38 Mio**.

Les deux types de thread utilisent le même pool de 16 instances de 64 o et chacun attend dans une file individuelle de 16 références. Chaque valeur est la médiane de quatre différences avant et après le démarrage. Le nombre de threads plateforme est relevé via le MXBean Java. On mesure aussi un témoin sans worker pour situer la dérive de la JVM.

| Type | Workers | Écart de tas (Kio) | Écart de RSS (Mio) | Threads plateforme Java après démarrage |
|---|---|---|---|---|
| Témoin | 0 | 9,24 | 0,04 | 6,0 |
| Natifs | 1 | 27,58 | 0,31 | 7,0 |
| Virtuels | 1 | 44,25 | 1,03 | 8,0 |
| Natifs | 16 | 35,02 | 1,92 | 22,0 |
| Virtuels | 16 | 90,75 | 1,48 | 11,5 |
| Natifs | 64 | 58,84 | 7,55 | 70,0 |
| Virtuels | 64 | 228,16 | 2,00 | 14,0 |
| Natifs | 256 | 153,98 | 30,16 | 262,0 |
| Virtuels | 256 | 764,14 | 3,03 | 16,0 |
| Virtuels | 1 024 | 2 939,69 | 6,70 | 17,0 |
| Virtuels | 4 096 | 11 086,52 | 15,38 | 17,0 |

![Tas des workers natifs et virtuels](charts/m4-virtual-worker-heap-fr.svg)

![RSS des workers natifs et virtuels](charts/m4-virtual-worker-rss-fr.svg)

[Mesures brutes](../benchmarks/results-m4/supplements/virtual-worker-memory) · [Banc mémoire](../benchmarks/m4_virtual_worker_memory.py) · [Débit sous charge](benchmarks-m4-pool.fr.md#débit-des-workers-natifs-et-virtuels)
