# Méthodes des benchmarks

[English](benchmarks.md) · Français · [Résultats sur Mac mini M4](benchmarks-m4.fr.md)

## Diffusion à des lecteurs fixes

Un producteur remplit toute la charge utile et la partage avec trois lecteurs via un Disruptor. Chaque lecteur vérifie tous les octets. Le lot se termine quand les trois lecteurs ont fini. Les variantes comparées utilisent un objet par case Disruptor, RefTracker, un moniteur Java, Netty, Jetty ou des allocations neuves. Le banc mesure les messages terminés par seconde et les octets alloués par message. [Banc Java](../benchmarks/RingFanout.java) · [Résultats](benchmarks-m4.fr.md)

## Mémoire du stock

La JVM échauffe la variante sélectionnée. Le banc relève ensuite le tas occupé et le RSS du processus avant la construction du stock, pendant l’utilisation des instances et après leur restitution. Trois collectes explicites précèdent chaque relevé. Le tas de départ de la même JVM est soustrait des valeurs en charge et au repos. Le RSS est celui du processus entier. [Banc Java](../benchmarks/HeapFootprint.java) · [Résultats](benchmarks-m4.fr.md)

## Autres charges de travail

[Transfert asynchrone et garbage collection](async-handoff.fr.md) · [Producteurs, lecteurs et transports concurrents](benchmarks-m4-pool.fr.md) · [Reproduire la campagne M4](benchmarks-m4.fr.md#reproduire)
