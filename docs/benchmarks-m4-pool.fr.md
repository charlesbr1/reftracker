# Pools et transports de RefTracker 0.9.0 sur M4

[English](benchmarks-m4-pool.md) · Français · [Campagne M4](benchmarks-m4.fr.md) · [Mémoire](footprint.fr.md)

## Dernier retour sur le cœur corrigé

| Scénario | Rang | Version | M opérations/s | Écart médian apparié |
| --- | --- | --- | --- | --- |
| Retour unique sans identifiant | 1 | **RefTracker 0.9.0** | 521,218 | 123,7 % |
| Retour unique sans identifiant | 2 | b1730fe | 232,931 | 0,0 % |
| Retour unique avec un identifiant texte | 1 | **RefTracker 0.9.0** | 246,866 | 6,6 % |
| Retour unique avec un identifiant texte | 2 | b1730fe | 227,988 | 0,0 % |
| 64 o · un pipeline | 1 | b1730fe | 1,785 | 0,0 % |
| 64 o · un pipeline | 2 | **RefTracker 0.9.0** | 1,283 | -28,7 % |
| 64 o · trois pipelines | 1 | **RefTracker 0.9.0** | 1,729 | 21,6 % |
| 64 o · trois pipelines | 2 | b1730fe | 1,399 | 0,0 % |
| 64 o · neuf lecteurs fixes | 1 | b1730fe | 2,246 | 0,0 % |
| 64 o · neuf lecteurs fixes | 2 | **RefTracker 0.9.0** | 2,195 | -2,3 % |

## Jusqu’à un million d’instances

Chaque valeur du tas est la médiane de quatre JVM G1 à 512 Mio après GC explicites.

| Charge (o) | Instances | Rang | Producteurs | Emprunts/s | Tas (Mio) |
| --- | --- | --- | --- | --- | --- |
| 16 | 1 000 000 | 1 | 1 | 80 964 120 | 110,85 |
| 16 | 1 000 000 | 2 | 64 | 31 422 557 | 110,85 |
| 16 | 1 000 000 | 3 | 9 | 29 597 032 | 110,85 |
| 64 | 64 | 1 | 1 | 44 568 147 | 0,01 |
| 64 | 64 | 2 | 64 | 17 648 762 | 0,01 |
| 64 | 64 | 3 | 9 | 17 583 314 | 0,01 |
| 64 | 4 096 | 1 | 1 | 43 682 439 | 0,64 |
| 64 | 4 096 | 2 | 9 | 17 653 992 | 0,64 |
| 64 | 4 096 | 3 | 64 | 17 052 070 | 0,64 |
| 64 | 65 536 | 1 | 1 | 43 381 859 | 10,25 |
| 64 | 65 536 | 2 | 9 | 16 052 789 | 10,25 |
| 64 | 65 536 | 3 | 64 | 14 036 471 | 10,25 |
| 64 | 1 000 000 | 1 | 1 | 43 122 858 | 156,61 |
| 64 | 1 000 000 | 2 | 9 | 19 289 718 | 156,61 |
| 64 | 1 000 000 | 3 | 64 | 18 964 467 | 156,61 |
| 4 096 | 16 384 | 1 | 9 | 1 776 846 | 66,33 |
| 4 096 | 16 384 | 2 | 64 | 1 688 269 | 66,33 |
| 4 096 | 16 384 | 3 | 1 | 639 487 | 66,33 |
| 65 536 | 1 024 | 1 | 64 | 273 972 | 64,10 |
| 65 536 | 1 024 | 2 | 9 | 255 122 | 64,10 |
| 65 536 | 1 024 | 3 | 1 | 41 489 | 64,10 |
| 1 048 576 | 32 | 1 | 64 | 55 855 | 64,00 |
| 1 048 576 | 32 | 2 | 9 | 16 252 | 64,00 |
| 1 048 576 | 32 | 3 | 1 | 2 588 | 64,00 |

## Politiques d’emprunt côté producteur

| Méthode | Stock | Producteurs | Rang | Appel | M opérations/s | Octets/opération |
| --- | --- | --- | --- | --- | --- | --- |
| `takeOrWait` | disponible | 1 | 1 | Appel direct | 50,04 | 0,000 |
| `takeOrWait` | disponible | 1 | 2 | PoolCheckout | 50,03 | 0,000 |
| `takeOrWait` | disponible | 3 | 1 | PoolCheckout | 140,67 | 0,000 |
| `takeOrWait` | disponible | 3 | 2 | Appel direct | 140,59 | 0,000 |
| `takeOrThrow` | disponible | 1 | 1 | PoolCheckout | 47,17 | 0,000 |
| `takeOrThrow` | disponible | 1 | 2 | Appel direct | 47,16 | 0,000 |
| `takeOrThrow` | disponible | 3 | 1 | Appel direct | 136,87 | 0,000 |
| `takeOrThrow` | disponible | 3 | 2 | PoolCheckout | 136,87 | 0,000 |
| `takeOrAllocate` | disponible | 1 | 1 | Appel direct | 47,21 | 0,000 |
| `takeOrAllocate` | disponible | 1 | 2 | PoolCheckout | 45,81 | 0,000 |
| `takeOrAllocate` | vide | 1 | 1 | PoolCheckout | 49,81 | 160,000 |
| `takeOrAllocate` | vide | 1 | 2 | Appel direct | 48,35 | 160,000 |
| `takeOrAllocate` | disponible | 3 | 1 | PoolCheckout | 137,38 | 0,000 |
| `takeOrAllocate` | disponible | 3 | 2 | Appel direct | 137,05 | 0,000 |
| `takeOrAllocate` | vide | 3 | 1 | Appel direct | 136,25 | 160,000 |
| `takeOrAllocate` | vide | 3 | 2 | PoolCheckout | 133,76 | 160,000 |

[Données brutes et protocoles](../benchmarks/results-m4/supplements)
