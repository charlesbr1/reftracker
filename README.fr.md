# RefTracker

[English](README.md) · Français

RefTracker gère la durée d’utilisation d’**instances Java partagées entre threads**. Une tâche lente peut continuer à utiliser une instance pendant que d’autres reviennent au pool et sont réempruntées. L’application crée les instances et fournit le pool. Le dernier retour appelle `release()` pour remettre l’instance en circulation sans attendre une collecte de la JVM.

Un worker peut transmettre son droit d’utiliser une instance ou en réserver d’autres pour la partager. Avec un identifiant d’emprunt facultatif, une tâche retardée peut vérifier que l’instance correspond toujours à l’emprunt attendu.

**Java 21+ · aucune dépendance à l’exécution.** Après initialisation, un transfert direct implique **0 verrou dans le tracker, 0 allocation du tracker par tâche et 0 copie du contenu**. L’application choisit la file et le callback de recyclage. Les files de l’exemple prennent un verrou.

[Exécuter l’exemple](#compiler-et-vérifier) · [Parcours interactif](https://charlesbr1.github.io/reftracker/architecture-interactive.html#fr) · [API](#api) · [Benchmarks M4](docs/benchmarks-m4.fr.md) · [Architecture](docs/architecture.fr.md) · [Choix du pool](#choisir-selon-lusage) · [Vérification](docs/verification.md)

## Performances sur Mac mini M4

En transfert asynchrone à **1 Mio**, le lecteur calcule la somme de contrôle de tous les octets après le réemploi de la case. RefTracker termine **3 080 messages/s** avec **23 o alloués par message**. Netty termine aussi **3 080 messages/s**. Avec des instances neuves, le pipeline termine **2 992 messages/s** et alloue **1 048 639 o par message**. [Méthode et résultats du transfert asynchrone](docs/async-handoff.fr.md)

Avec 64 producteurs qui empruntent, remplissent, vérifient et rendent des instances de 64 o, un pool partagé de 64 instances atteint **19,9 millions d’emprunts/s**. Un pool d’une seule instance atteint **2,8 millions/s** sous la même charge. [Emprunts concurrents sur un même pool](docs/benchmarks-m4-pool.fr.md#producteurs-concurrents-sur-un-seul-pool)

Dans un essai distinct à lecteurs fixes, un producteur publie dans un anneau Disruptor et chacun des trois lecteurs parcourt toute la charge utile. Le débit compte les messages traités par les trois lecteurs. [Méthode de diffusion fixe](docs/benchmarks.fr.md)

| Un producteur, trois lecteurs fixes | RefTracker | Comparaisons mesurées |
|---|---:|---|
| 64 o par message | **5,97 M messages/s** | Disruptor seul 13,43 M/s · instances neuves + GC 11,98 M/s · Netty 6,67 M/s |
| 64 Kio par message | **38,46 k messages/s · 1,35 o alloué/message** | Disruptor seul 38,54 k/s · instances neuves + GC 37,26 k/s et 65 577 o alloués/message |

![Débit par charge utile avec un producteur et trois lecteurs fixes](docs/charts/m4-fanout-throughput-fr.svg)

[Tous les résultats M4](docs/benchmarks-m4.fr.md) · [Comparatifs du pool et des transports](docs/benchmarks-m4-pool.fr.md) · [Mémoire](docs/footprint.fr.md)

Avec 4 096 workers virtuels et un pool de 4 096 instances, un traitement avec une attente simulée de 1 ms atteint **1,15 million de publications/s**. À 256 workers au repos, la mémoire résidente augmente de **3,03 Mio** avec les threads virtuels et de **30,16 Mio** avec les threads natifs. [Débit](docs/benchmarks-m4-pool.fr.md#débit-des-workers-natifs-et-virtuels) · [Mémoire des workers](docs/footprint.fr.md#workers-natifs-et-virtuels-au-repos)

## Du pool à deux workers

Deux workers traitent chacun les mêmes 64 messages à partir d’un pool de 16 instances `WorkItem`. Chaque instance contient une charge utile réutilisable de 4 Kio. Le producteur la remplit une fois par emprunt et transmet la même référence Java aux deux workers. L’un lit le premier octet et l’autre calcule une somme de contrôle.

```java
int capacity = 16;
int messages = 64;
// Preallocate the stock once. Each WorkItem holds its own reusable payload.
var pool = new ArrayBlockingQueue<WorkItem>(capacity);
for (int i = 0; i < capacity; i++) pool.add(new WorkItem(pool));

// Start two persistent workers, with one queue of references each.
var left = new ArrayBlockingQueue<WorkItem>(capacity);
var right = new ArrayBlockingQueue<WorkItem>(capacity);
var readers = List.of(left, right);
var header = start(() -> processBatch(left, messages, f -> Byte.toUnsignedInt(f.bytes[0])));
var checksum = start(() -> processBatch(right, messages, f -> Arrays.hashCode(f.bytes)));

for (int sequence = 0; sequence < messages; sequence++) {
    // Borrow a free instance and fill its payload before publication.
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
        WorkItem item = checkout.get();
        Arrays.fill(item.bytes, (byte) sequence);
        // Give each worker a right. Closing the scope returns the producer's right.
        share(item, readers);
    }
}

System.out.printf("Header total %d, checksum total %d%n", header.get(), checksum.get());
```

`share` réserve un droit par worker avant l’envoi et rend les droits des envois refusés. Le producteur rend son propre droit à la sortie du bloc. Chaque worker utilise `try-with-resources` pour rendre son droit sur l’instance en cours, même si le traitement lève une exception. Si un calcul lève une `RuntimeException`, l’exemple rend les droits des autres envois acceptés avant de propager la première exception. [Exemple complet exécutable](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<WorkItem> inbox, ToIntFunction<WorkItem> work)
        throws InterruptedException {
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(inbox))) {
        return work.applyAsInt(checkout.get());
    }
}
```

Transmettre un droit demande **zéro mise à jour du compteur**. Un partage réussi réserve tous les droits supplémentaires en une seule opération atomique. Le seul détenteur peut aussi rendre une instance sans mise à jour du compteur si l’emprunt n’a pas d’identifiant et qu’aucune sonde ne protège la cellule. Les autres retours demandent au plus trois opérations atomiques de lecture, modification et écriture. Le compteur est *wait-free* si les primitives atomiques sont bornées. Une instance reste hors du pool tant qu’un worker en pause détient son droit.

Le test de transfert direct a mesuré **0 octet** sur le producteur et trois lecteurs persistants pendant 50 000 publications et 150 000 restitutions après échauffement. La forme `try-with-resources` ci-dessus crée un petit handle pour chaque droit emprunté. [Mesure d’allocation et paramètres de la JVM](docs/verification.md)

## Partager ou transmettre un droit

Pour partager avec N workers tout en gardant le droit du producteur, réserver N droits supplémentaires *avant le premier envoi*. Chaque envoi accepté prend un de ces nouveaux droits. La liste des destinataires reste fixe pendant l’envoi.

```java
static int share(WorkItem item, List<ArrayBlockingQueue<WorkItem>> readers) {
    int count = readers.size();
    if (!item.retainOwnedReferences(count)) return 0;
    int sent = 0;
    try {
        for (int i = 0; i < count; i++) {
            if (readers.get(i).offer(item)) sent++;
        }
        return sent;
    } finally {
        for (int i = sent; i < count; i++) item.releaseReference();
    }
}
```

`handoff` transmet le droit de l’expéditeur si l’envoi est accepté et le rend si l’envoi est refusé. L’expéditeur doit conserver un droit distinct pour continuer à lire après un transfert réussi. À l’arrêt, rendre les droits des envois acceptés qui sont retirés de la file sans traitement.

```java
static boolean handoff(WorkItem item, ArrayBlockingQueue<WorkItem> inbox) {
    if (inbox.offer(item)) return true;
    item.releaseReference();
    return false;
}
```

## Acquisition facultative par id d’emprunt

Un diagnostic qui peut ignorer un emprunt terminé met en file la référence Java et l’identifiant mémorisé à la publication. Si l’emprunt est encore accessible, `tryUse` prend un droit, exécute le contrôle sur le thread appelant et rend le droit à la fin.

Regrouper le travail sur un même emprunt dans une action `tryUse` mutualise le coût d’acquisition et de restitution. L’action conserve son droit jusqu’à sa fin. Acquérir séparément lorsque chaque tâche doit vérifier que l’emprunt est encore accessible au début de son traitement.

```java
static boolean reportChecksum(WorkItem item, String captureId, IntConsumer report) {
    return RefTracker.tryUse(item, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choisir un identifiant distinct de tout emprunt de la même instance qu’une demande en attente pourrait encore viser. La demande doit porter l’identifiant mémorisé pour son propre emprunt. Pour un traitement obligatoire, transmettre un droit réservé avec la référence. Le transfert direct se fait **sans identifiant**.

Dans la sous-classe, appeler `setCheckoutId(captureId)` une fois après l’initialisation et avant la publication. L’identifiant est une `String` ou un `long` primitif. Tous les `long` sont utilisables, y compris zéro. `42L` et `"42"` désignent des clés distinctes. La comparaison utilise `==` sur les nombres et `String.equals` sur le texte. Conserver une séquence numérique en `long` évite le boxing et la conversion décimale. [Mesures sur les identifiants d’emprunt](research/checkout-ids/README.md)

## Fournir son pool

```java
static final class WorkItem extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<WorkItem> pool;

    WorkItem(ArrayBlockingQueue<WorkItem> pool) { this.pool = pool; }

    void prepare(String captureId, byte value) {
        Arrays.fill(bytes, value);
        setCheckoutId(captureId);
    }

    void prepare(long captureId, byte value) {
        Arrays.fill(bytes, value);
        setCheckoutId(captureId);
    }

    @Override protected void release() { pool.add(this); }
}
```

`WorkItem` étend `RefTracker` et possède sa propre charge utile. Préallouer les instances et choisir un stock qui peut les contenir toutes. Initialiser la charge utile avant de publier sa référence sur un canal thread-safe. Dans `release()`, effacer les références à supprimer **avant** de rendre l’instance au stock, car un nouvel emprunt peut commencer aussitôt. Synchroniser les écritures de l’application après publication.

Une file bornée prend en charge les emprunts et les retours dans le désordre. Un stock à tableau fixe peut aussi publier la disponibilité de chaque case, par exemple avec un masque ou un indicateur par case. Les variantes spécialisées mesurées ici réservent l’emprunt à un seul thread et acceptent des retours sur plusieurs threads. [Comparaison des stocks et des transports sur M4](docs/benchmarks-m4-pool.fr.md)

### Choisir quoi faire quand le stock est vide

| Politique | Appel du producteur |
|---|---|
| Attendre une instance, avec interruption possible | `PoolCheckout.takeOrWait(stock)` sur une `BlockingQueue` |
| Lever immédiatement `NoSuchElementException` | `PoolCheckout.takeOrThrow(stock)` |
| Allouer une instance hors du pool | `PoolCheckout.takeOrAllocate(stock, TemporaryInstance::new)` |

`takeOrAllocate` tente un seul emprunt et appelle le fournisseur uniquement si le stock est vide au moment du `poll()`. Le fournisseur peut créer un objet Java ordinaire ou une instance temporaire suivie par RefTracker. Dans ce dernier cas, son `release()` final la laisse hors du pool pour que le GC puisse la collecter. [Exemple exécutable](examples/PoolExhaustion.java) · [Code et Javadoc](src/main/java/reftracker/PoolCheckout.java)

Pour `try-with-resources`, `PoolCheckout.scoped(...)` transfère le droit obtenu par l’une des trois méthodes à un `Borrow`. Fermez-le sur le thread qui l’a obtenu. Si le callback de recyclage lève une exception, le handle reste fermé. Le callback peut déjà avoir remis l’instance dans le pool. Réessayer ensuite un `releaseReference()` brut peut consommer un droit de l’emprunt suivant.

## API

[Source Java et Javadoc](src/main/java/reftracker/RefTracker.java)

| Membre | Contrat |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Un droit initial. Pour la prise par identifiant, choisir une clé stable avant publication. La sous-classe peut aussi renseigner le champ protégé `String id`. Le dernier retour invalide la clé avant le recyclage. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Conserver son droit pendant tout l’appel. Un succès ajoute un ou n droits. Un refus n’en ajoute aucun. Zéro réussit sans rien changer. Un n négatif lève une exception. Chaque appelant concurrent doit détenir son propre droit. |
| `releaseReference()` | Rendre exactement une fois un droit détenu. Le retour qui termine l’emprunt appelle `release()`. Pour un nettoyage qui peut s’exécuter plusieurs fois, envelopper le droit une seule fois sur le thread destinataire avec `PoolCheckout.scoped(item)` et fermer ce même handle. |
| `releaseReference(String id)`, `releaseReference(long id)` | Même condition de possession. Si l’id diffère, le détenteur conserve son droit et doit encore le rendre. Seule la surcharge texte accepte null pour un retour inconditionnel. Le nombre zéro doit correspondre. Un deuxième retour pour le même emprunt risque de consommer le droit d’un autre. |
| `clone()` (protégé) | Une sous-classe `Cloneable` peut appeler `super.clone()`. La copie commence avec un droit indépendant et sans identifiant. La sous-classe choisit comment copier ses données et dans quel stock la remettre. |
| `acquireReference(String id)`, `acquireReference(long id)` | Tenter de prendre un droit pour cet emprunt depuis une référence Java potentiellement périmée. Renvoie false si l’id diffère, si l’emprunt se termine ou si la limite d’admission est atteinte. Null est invalide. |
| `RefTracker.tryUse(item, id, action)` | En cas de succès, exécuter l’action sur le thread appelant et rendre le droit, même si l’action lève une exception. Renvoie false si la prise échoue. |
| `RefTracker.tryBorrow(item, id)` | Fournir un `Borrow<T>` local au thread, ou null. `get()` exige un emprunt ouvert sur son thread. `close()` le rend une fois, même après plusieurs appels. |
| `protected abstract void release()` | Implémenter le nettoyage et le retour au pool. Le callback peut déclencher immédiatement un nouvel emprunt. |

```java
static int readHeaderIfLive(WorkItem item, long captureId) {
    try (var borrow = RefTracker.tryBorrow(item, captureId)) {
        return borrow == null ? -1 : Byte.toUnsignedInt(borrow.get().bytes[0]);
    }
}
```

Le relais et le partage directs ne créent aucun objet de suivi par tâche. Un `tryBorrow` réussi crée un handle. Une acquisition par id peut allouer une cellule interne lors de la première sonde, puis après une restitution en concurrence. Plusieurs sondes simultanées peuvent allouer des cellules candidates. Les tâches, les lambdas capturantes, les identifiants et le canal ont leurs propres coûts.

## Choisir selon l’usage

| Besoin | Solution à considérer |
|---|---|
| Petits messages indépendants dans le tas Java | Allouer un objet neuf. Le GC évite de gérer les droits. Mesurer le débit d’allocation et les latences longues sur la charge réelle. |
| Diffusion ordonnée à des consommateurs connus | LMAX Disruptor préalloue les cases d’un anneau. Les séquences des consommateurs indiquent quand une case peut servir à nouveau. |
| Instance partagée avec comptage de références | Un moniteur peut protéger un compteur applicatif. Netty fournit `ReferenceCounted` et des `ByteBuf` réutilisables. |
| Buffers d’octets avec un stock prêt à l’emploi | Le `ByteBufferPool` de Jetty gère des buffers partageables dans le tas ou en mémoire directe. [API Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) |
| Emprunts exclusifs avec fabrique, limites et gestion des objets inactifs | Apache Commons Pool fournit ces politiques et le couple emprunt/retour. [API Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html) |
| Destinataires choisis en cours de traitement ou instance conservée au-delà d’une étape | RefTracker suit chaque emprunt indépendamment. Chaque utilisateur asynchrone reçoit un droit. Les instances peuvent revenir dans un ordre différent de celui des emprunts. La prise par id permet de rejeter une ancienne demande. |

## Utiliser RefTracker avec un anneau

Disruptor publie les événements dans l’ordre. Les séquences de contrôle protègent une case jusqu’à ce que les consommateurs concernés l’aient dépassée. Un relais peut transmettre à une tâche en aval une référence Java et un droit RefTracker sur une instance du pool, puis avancer sa séquence après avoir fini avec la case. La tâche continue à utiliser la même instance quand la case transporte une autre référence. Si un worker utilise encore l’instance A, B peut revenir au pool dès que son dernier détenteur a terminé. [Guide Disruptor](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Transfert animé](docs/architecture.fr.md) · [Benchmark du transfert asynchrone](docs/benchmarks-m4.fr.md)

Quand l’application traite et rend un groupe entier, chaque lecteur peut détenir un seul droit pour le groupe. Avec des groupes de 16 messages de 64 o et des lecteurs fixes, RefTracker atteint **29,47 millions de messages/s** en suivant les groupes et **23,81 millions/s** en suivant chaque message. Disruptor seul atteint **33,57 millions/s**. Tant qu’un lecteur garde un droit sur un groupe, tout son contenu reste en cours d’utilisation. [Mesures par groupe sur le M4](docs/benchmarks-m4-pool.fr.md#droits-par-message-ou-par-groupe)

### Comptage des références Netty et pools applicatifs

Le `ReferenceCounted` de Netty permet le transfert asynchrone. Une référence retenue peut maintenir une instance en vie après le réemploi de la case qui la transportait. `PooledByteBufAllocator` fournit des buffers réutilisables et `AbstractReferenceCounted` permet de définir des instances avec un callback `deallocate()`. [Guide Netty](https://netty.io/wiki/reference-counted-objects.html) · [API ReferenceCounted](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [API AbstractReferenceCounted](https://netty.io/4.2/api/io/netty/util/AbstractReferenceCounted.html) · [API PooledByteBufAllocator](https://netty.io/4.2/api/io/netty/buffer/PooledByteBufAllocator.html)

Une classe Java définie par l’application peut étendre RefTracker pour gérer les emprunts successifs, sans dépendance à un framework à l’exécution. Le dernier retour réarme le tracker et appelle `release()` pour nettoyer l’instance et la remettre dans le stock de l’application. Avec les identifiants d’emprunt facultatifs, une tâche retardée peut demander un droit en passant l’identifiant `String` ou `long` qu’elle a reçu. Si l’instance a été réempruntée sous un autre identifiant, la prise échoue. Un `Borrow` rend sur son propre thread un droit transféré ou obtenu après vérification via `try-with-resources`. Quand le stock est vide, `PoolCheckout` permet d’attendre, de lever une exception ou d’allouer. [Identifiants d’emprunt](#acquisition-facultative-par-id-demprunt) · [Choix quand le stock est vide](#choisir-quoi-faire-quand-le-stock-est-vide) · [Benchmark Netty et RefTracker](docs/async-handoff.fr.md)

## Partager un lot de télémétrie NDJSON

Le producteur assemble des lots NDJSON de relevés frigorifiques. Un worker répartit les relevés par appareil et par baie. L’autre vérifie les horodatages et agrège températures, vitesses des ventilateurs et alertes. Tous traitent les mêmes champs dans les trois variantes.

À 256 Kio, le débit médian de RefTracker est **7,2 % plus élevé** qu’avec une `String` immuable. L’allocation mesurée passe de **262 186** à **1,97 o par lot**.

| Taille du lot | Rang | Stratégie | Messages/s | Octets alloués/message |
|---|---:|---|---:|---:|
| 64 Kio | 1 | String immuable créée par un builder local | 41 866 | 65 576,50 |
| 64 Kio | 2 | **Pool RefTracker** | 40 611 | 0,51 |
| 64 Kio | 3 | Builder réutilisé par case | 39 632 | 0,53 |
| 256 Kio | 1 | Builder réutilisé par case | 11 087 | 1,86 |
| 256 Kio | 2 | **Pool RefTracker** | 11 042 | 1,97 |
| 256 Kio | 3 | String immuable créée par un builder local | 10 302 | 262 186,02 |

![Débit des lots NDJSON sur M4](docs/charts/m4-pool-telemetry-throughput-fr.svg)

![Allocations des lots NDJSON sur M4](docs/charts/m4-pool-telemetry-allocation-fr.svg)

Le builder réutilisé par case convient aux lecteurs fixes. RefTracker donne à chaque lecteur un droit sur l’instance, ce qui permet aussi un traitement décalé dans un autre pipeline. [Protocole et résultats pour les quatre tailles](docs/benchmarks-m4-pool.fr.md)

## Compiler et vérifier

Java 21 ou ultérieur. La bibliothèque n’a aucune dépendance d’exécution. Maven produit le JAR. Le JDK seul suffit pour compiler la classe et l’exemple.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java src/main/java/reftracker/PoolCheckout.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

### Transport SPSC facultatif à quatre cases

L’application alloue un anneau sur le tas Java pour le canal entre un producteur et un consommateur, le relais. Ses quatre cases transportent des références avec les opérations acquire/release du JDK. Quatre est la capacité choisie pour cet exemple. Un lecteur asynchrone peut conserver une instance après la libération de la case par le relais. Le relais attend activement et rend les droits déjà acceptés si une erreur interrompt le traitement. [Exemple exécutable](examples/SpscWorkerHandoff.java) · [Architecture et capacité](docs/architecture.fr.md) · [Mémoire mesurée sur le M4](docs/footprint.fr.md)

Construire le JAR Maven, puis compiler et lancer l’exemple avec Java 21 ou plus récent.

```sh
javac --release 21 -cp target/reftracker-0.9.0.jar -d build/spsc-example examples/SpscWorkerHandoff.java
java -ea -cp build/spsc-example:target/reftracker-0.9.0.jar SpscWorkerHandoff
```

### Suite de vérification

Le script vérifie la Javadoc, les exemples et les entrelacements concurrents sur la classe publiée. Définir `JAVA_HOME` vers un JDK complet et installer Python 3.9+.

```sh
sh scripts/check.sh
```

Pour générer la documentation HTML de l’API, exécuter `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Lean rejoue les 33 méthodes concrètes et constructeurs. Pour un emprunt observé, il suit les droits transmis entre détenteurs et compte les instructions qui appellent le callback dans le Java compilé. Chaque préfixe modélisé comporte au plus une tentative. Quand tous les retours achèvent les chemins vérifiés, il y en a exactement une si et seulement s’il ne reste plus aucun droit. Une erreur de la JVM entre le retour gagnant et le callback peut laisser zéro tentative. La preuve suppose le contrat client et une attribution fidèle des actions JVM à cet emprunt. [Preuves et portée](research/bridge/README.md#du-tracker-compilé-à-lean) · [Vérification](docs/verification.md)

[Licence MIT](LICENSE)
