# Architecture de RefTracker

[English](architecture.md) · Français · [API et exemples](../README.fr.md)

L’application fournit le pool et l’anneau. RefTracker suit les droits sur chaque instance pour que l’application puisse la réutiliser en toute sécurité. Le producteur remplit l’instance, puis publie sa référence Java. Quand le dernier droit est rendu, RefTracker appelle `release()` et l’application peut remettre l’instance dans le pool.

Le parcours interactif démarre en pause. Utilisez **Précédent**, **Suivant**, **Lire** ou le curseur dans les deux parcours. Sur GitHub, utilisez **Download raw file**, puis ouvrez le fichier HTML dans votre navigateur. Il fonctionne hors ligne. [Parcours interactif](architecture-interactive.html)

```mermaid
flowchart LR
  accTitle: Pool et droits d’usage asynchrones
  accDescr: L’application fournit le pool et l’anneau. Le producteur et le relais transmettent une référence et des droits au lecteur lent. RefTracker appelle release à la dernière restitution.
  P[Pool de l’application] -->|emprunter| W[Producteur qui remplit l’instance]
  W -->|publier la référence et le droit| R[Anneau de l’application]
  R -->|transmettre la référence et le droit| D[Relais]
  D -->|transmettre la référence et un droit de plus| S[Lecteur lent]
  D -.->|rendre son droit| T[RefTracker sur l’instance]
  S -.->|rendre son droit| T
  T -->|appeler release après le dernier droit| P
```

L’anneau a un producteur et un consommateur (SPSC). Le relais est le consommateur. Une publication acceptée transfère la référence et un droit. Si le transport refuse la publication, l’émetteur garde ce droit. Le relais vérifie que `retainOwnedReference()` réussit avant de transmettre un droit supplémentaire au lecteur lent. Si l’envoi échoue, le relais rend le droit supplémentaire. Il garde son propre droit jusqu’à la fin de sa lecture, puis le rend avec `releaseReference()`.

## Capacité de l’anneau et du pool

| Structure | Contenu | Capacité dans le benchmark de transport |
|---|---|---:|
| Stock du pool | Références aux instances disponibles | 16 |
| Anneau du producteur vers le relais | Références aux instances publiées que le relais traite encore ou doit traiter | 4 |
| Instance | Charge utile et état de RefTracker | Une charge utile préallouée par instance |

L’application crée une seule `Inbox` pour le canal entre le producteur et le relais. Cette boîte alloue son `Object[]` une fois sur le tas Java. Les workers en aval reçoivent les mêmes instances par leur propre canal. L’exemple principal `WorkerHandoff` utilise des files pour ces canaux. Il ne crée aucun anneau SPSC.

L’exemple SPSC utilise quatre cases pour que plusieurs publications puissent attendre dans un petit tableau. `DEPTH` est une puissance de deux, ce qui permet d’associer chaque numéro de séquence à une case par un masque de bits. Quand l’anneau est plein, la publication attend ou renvoie un refus. L’application choisit la capacité selon le nombre de publications qu’elle veut pouvoir mettre en attente pendant une rafale. Le pool fournit une instance par emprunt en cours, y compris pour les instances que le lecteur lent utilise encore. Deux droits sur A mobilisent une seule instance. L’animation utilise deux cases et deux instances pour rendre visible le réemploi des cases. [Mesures de l’empreinte mémoire](footprint.fr.md)

## Passage de main, réemploi des cases et ordre de restitution

| Terme | Dans l’animation |
|---|---|
| Instance | L’objet Java réutilisable qui contient les données. Il s’appelle A ou B. |
| Référence | Une référence Java vers A ou B. Elle peut circuler entre les threads. |
| Droit | L’autorisation d’utiliser l’instance jusqu’à la restitution. Deux lecteurs de A ont chacun leur droit. |
| Case | Une position réutilisable dans l’anneau qui peut contenir une référence. Le schéma indique **Case 0** et **Case 1**. |
| Séquence | Le numéro d’une publication. `#0` et `#2` sont deux publications distinctes qui utilisent la même case dans cet anneau à deux cases. |

Le badge `A #0` représente la référence vers A issue de la publication `#0`, avec un droit d’usage. Quand il apparaît deux fois, les deux détenteurs utilisent la même instance. Une case marquée **Occupée** reste réservée au relais. Le badge passe au relais dès qu’il reçoit le droit.

<details>
<summary>Séquence animée</summary>

![La référence vers A passe du producteur à l’anneau, puis au relais et au lecteur lent. Le lecteur garde un droit sur A quand la case 0 est réutilisée pour B.](charts/architecture-handoff-fr.gif)

[Ouvrir ou relancer le GIF](charts/architecture-handoff-fr.gif?raw=1)

</details>

| Étape | Ce qui se passe | Droits sur A | Droits sur B |
|---:|---|---:|---:|
| 1 | A et B sont dans le pool. Les deux cases sont libres. | 0 | 0 |
| 2 | Le producteur emprunte A et la remplit pour `#0`. | 1 | 0 |
| 3 | Le producteur publie la référence vers A et transmet son droit via la case 0. | 1 | 0 |
| 4 | Le relais reçoit la référence vers A et le droit. La case 0 reste occupée. | 1 | 0 |
| 5 | Le relais crée un droit supplémentaire et le transmet au lecteur lent avec la référence vers A. | 2 | 0 |
| 6 | Le relais rend son propre droit et libère la case 0. Le lecteur lent garde son droit sur A. | 1 | 0 |
| 7 | Le producteur emprunte B et la remplit pour `#1`. | 1 | 1 |
| 8 | Le producteur publie la référence vers B et transmet son droit via la case 1. | 1 | 1 |
| 9 | Le relais reçoit la référence vers B et le droit. La case 1 reste occupée pendant la lecture. | 1 | 1 |
| 10 | Le relais rend le dernier droit sur B et libère la case 1. B revient au pool avant A. | 1 | 0 |
| 11 | Le producteur réemprunte la même instance B et la remplit pour `#2`. | 1 | 1 |
| 12 | Le producteur publie la référence vers B et transmet son droit via la case 0. Le lecteur lent garde son droit sur A de `#0`. | 1 | 1 |
| 13 | Le lecteur lent lit A avec sa référence et son droit. | 1 | 1 |
| 14 | Le lecteur lent rend le dernier droit sur A, qui retourne au pool. | 0 | 1 |

L’étape 12 réutilise la case 0, déjà libérée par le relais à l’étape 6. A reste lisible jusqu’à ce que le lecteur lent rende son droit à l’étape 14. Le premier emprunt de B se termine avant celui de A, même si B a été publiée plus tard. Le benchmark de transfert asynchrone vérifie la lecture après le réemploi d’une case. [Résultats sur le M4](benchmarks-m4.fr.md) · [Protocole du benchmark](async-handoff.fr.md)

## Identifiants d’emprunt facultatifs

Un lecteur qui reçoit une référence et un identifiant d’emprunt peut appeler `acquireReference(expectedId)` pour demander son propre droit. Il lit les données après un appel réussi et rend son droit à la fin. L’application choisit un identifiant distinct de tout emprunt antérieur qu’une demande pourrait encore viser. Cet identifiant est indépendant de tout numéro de séquence de l’anneau.

| Identifiant affecté par la sous-classe | Argument correspondant |
|---|---|
| Aucun identifiant affecté | Acquisition vérifiée refusée |
| `setCheckoutId(0L)` | `0L` primitif |
| `setCheckoutId("0")` | Chaîne `"0"` |

Le zéro numérique est un identifiant valide. RefTracker mémorise séparément sa présence. La correspondance de l’identifiant fait partie des conditions pour obtenir un droit pendant que l’emprunt est encore actif. [Méthodes liées aux identifiants](../research/checkout-ids/README.md) · [Vérifications](verification.md)

<details>
<summary>Animation d’un changement d’identifiant d’emprunt</summary>

![A retourne au pool après l’emprunt 0L. Quand le producteur réemprunte A avec l’identifiant 7L, la demande pour 0L est refusée et celle pour 7L aboutit.](charts/architecture-checkout-id-fr.gif)

[Ouvrir ou relancer le GIF](charts/architecture-checkout-id-fr.gif?raw=1)

</details>

| Étape | Opération sur A | Droits en cours |
|---:|---|---:|
| 1 | A est disponible dans le pool sans identifiant. | 0 |
| 2 | Le producteur emprunte A et partage sa référence avec l’identifiant `0L`. Il garde son droit. | 1 |
| 3 | Le lecteur obtient son propre droit avec `acquireReference(0L)`. | 2 |
| 4 | Le producteur rend son droit. Le lecteur peut encore lire A. | 1 |
| 5 | Le lecteur rend le dernier droit. RefTracker efface `0L` et réarme A avant son retour au pool. | 0 |
| 6 | Le producteur réemprunte la même instance A et partage sa référence avec le nouvel identifiant `7L`. | 1 |
| 7 | Une demande retardée pour `0L` est refusée. Le lecteur renonce à la lecture. | 1 |
| 8 | Le lecteur obtient un droit avec `acquireReference(7L)`. | 2 |
| 9 | Le producteur rend son droit. Le lecteur garde son droit. | 1 |
| 10 | Le lecteur rend le dernier droit. RefTracker efface `7L` et A redevient disponible. | 0 |

Pour régénérer les quatre GIF et le fichier HTML autonome avec Pillow et les polices DejaVu fournies par Matplotlib, exécuter `python3 benchmarks/m4_architecture.py` depuis la racine du dépôt.
