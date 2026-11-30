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
