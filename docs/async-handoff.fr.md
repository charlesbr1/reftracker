# Transfert asynchrone

[English](async-handoff.md) · Français · [Résultats sur Mac mini M4](benchmarks-m4.fr.md)

Le producteur remplit chaque octet avec une valeur qui dépend de la séquence et publie une référence dans un Disruptor à quatre cases. Le relais confie une somme de contrôle à un lecteur en aval et lit encore une partie de la charge utile lui-même. Le lecteur vérifie toute la charge utile après le réemploi de la case. Les 16 messages d’un lot sont terminés avant le suivant.

| Stratégie | Objet utilisé par le lecteur en aval |
|---|---|
| **RefTracker** | La même instance et son tableau, avec un droit supplémentaire |
| Netty | La même instance et son tableau, avec le compteur Netty |
| Neuf + GC | La même instance et le même tableau nouvellement alloués |
| Copie neuve | Un tableau séparé alloué pour le message |
| Copie réutilisée | Un tableau séparé préalloué |

Toutes les variantes utilisent le même anneau et la même file préallouée côté lecteur. Dans les deux modes à comptage, le relais retient un droit pour le lecteur en aval et rend le sien après son dernier accès. Le dernier retour recycle l’instance dans un stock `ArrayBlockingQueue`. La variante Netty utilise `AbstractReferenceCounted` avec un callback de recyclage applicatif et le même type de stock que RefTracker. L’essai vérifie que les deux bibliothèques peuvent conserver une instance en cours d’utilisation après le réemploi de sa case. [Banc Java](../benchmarks/SlowHandoff.java)

Le banc mesure le débit, les allocations, le tas occupé et la mémoire résidente sur des JVM indépendantes. Des essais séparés mesurent le débit soutenu et les pauses de collecte. [Résultats et données brutes](benchmarks-m4.fr.md) · [Méthode Full GC](../benchmarks/results-slow/full-gc/README.md)
