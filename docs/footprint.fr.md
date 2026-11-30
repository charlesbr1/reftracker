# Mémoire du tracker et des transports sur Apple M4

[English](footprint.md) · Français · [Architecture](architecture.fr.md) · [Mesures du pool et des transports](benchmarks-m4-pool.fr.md)

Le transport et le stock des instances libres contiennent des références Java. Chaque instance préallouée contient sa propre charge utile. Une case de l’anneau ajoute une référence vers une instance existante. Après le traitement du relais, la case peut resservir pendant qu’un lecteur en aval utilise encore l’instance.

## Transport vide et stock

| Capacité | Structure | Octets |
|---:|---|---:|
| 4 | Transport SPSC autonome avec deux curseurs locaux | **64** |
| 4 | `ArrayBlockingQueue` | 160 |
| 4 | Tableau SPSC avec la séquence de relais LMAX du banc | 176 |
| 4 | `ArrayBlockingQueue` avec la même séquence de relais | 288 |
| 4 | Anneau Disruptor à un producteur avec la séquence de relais | 928 |
| 16 | Tableau SPSC et deux curseurs, modèle de disposition mesuré | 112 |
| 16 | Stock `ArrayBlockingQueue` | **208** |
| 16 | Anneau Disruptor à un producteur avec la séquence de relais | 1 168 |

Le transport autonome à quatre cases est un objet de 32 octets contenant ses deux curseurs et la référence à un tableau de 32 octets. HotSpot utilise ici des références compressées, à quatre octets par élément de tableau. Le modèle à seize cases mesure la même disposition de champs. Le stock et le transport peuvent avoir des capacités différentes. Si chaque instance contient un tableau de 1 Mio, seize instances représentent 16 Mio de données. Le transport autonome à quatre cases occupe toujours 64 octets.

Le relevé additionne la taille intrinsèque de chaque objet distinct accessible depuis le transport vide. Il exclut les charges utiles, les threads et leurs piles, les métadonnées des classes et la mémoire résidente du processus. La séquence de relais partagée dans trois variantes du banc fait 128 octets. Le tableau autonome borne le nombre de messages via ses cases et se passe de cette séquence.

Une instance de la forme utilisée dans l’exemple occupe **80 octets**, cellule de suivi active comprise. Le tableau contenant la charge utile et le stock se comptent à part. La mesure utilise HotSpot 27.0.1.1, des références compressées et un alignement de huit octets sur le Mac mini M4. Les essais de grande capacité mesurent le tas occupé par le pool complet, charges utiles comprises. [Essais des grands pools](benchmarks-m4-pool.fr.md)
