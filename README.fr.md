# RefTracker

[English](README.md) · Français

RefTracker permet de gérer un **pool d’instances réutilisables** partagées entre plusieurs threads Java. Votre application crée les instances et fournit le pool. À chaque emprunt, un worker peut transmettre son droit à une autre tâche ou en réserver un supplémentaire pour continuer à utiliser l’instance.

**Le recyclage se fait sans intervention du garbage collector.** Dès que le dernier utilisateur rend son droit, RefTracker appelle `release()` et votre code remet la même instance dans le pool. Le prochain emprunt réutilise cet objet déjà alloué. Les autres allocations de l’application peuvent toujours déclencher une collecte dans la JVM.

**Java 21+ · aucune dépendance à l’exécution.** Après initialisation, le transfert direct est *garbage-less*, avec **0 verrou, 0 allocation du tracker par tâche, 0 copie du contenu**. Le compteur est *wait-free* si les primitives atomiques sont bornées. Les propriétés de l’emprunt et du retour au pool dépendent de la file et du callback choisis. Les files de l’exemple prennent un verrou.

[Exécuter l’exemple](#compiler-et-vérifier) · [API](#api) · [Parcours interactif](https://charlesbr1.github.io/reftracker/architecture-interactive.html#fr) · [Architecture](docs/architecture.fr.md) · [Choix du pool](#choisir-selon-lusage) · [Benchmarks sur Mac mini M4](docs/benchmarks-m4.fr.md) · [Vérification](docs/verification.md)

## Performances sur Mac mini M4

| Un producteur, trois lecteurs fixes | RefTracker | Comparaisons mesurées |
|---|---:|---|
| 64 o par message | **5,97 M messages/s** | Disruptor seul 13,43 M/s · instances neuves + GC 11,98 M/s · Netty 6,67 M/s |
| 64 Kio par message | **38,46 k messages/s · 1,35 o alloué/message** | Disruptor seul 38,54 k/s · instances neuves + GC 37,26 k/s et 65 577 o alloués/message |

En transfert asynchrone à **1 Mio**, le lecteur travaille après le réemploi de sa case. RefTracker atteint **3 080 messages/s**, Netty **3 080** et les instances neuves **2 992**. L’allocation mesurée est de **23 o/message** avec RefTracker et de **1 048 639 o/message** avec les instances neuves.

![Débit par charge utile avec un producteur et trois lecteurs fixes](docs/charts/m4-fanout-throughput-fr.svg)

RefTracker sert quand plusieurs workers partagent une charge utile et terminent à des moments différents. Le worker lent garde son droit sur l’instance pendant que le producteur en réutilise d’autres. Dans l’exemple, le `try-with-resources` rend chaque droit même si un calcul échoue. [Tous les résultats M4](docs/benchmarks-m4.fr.md) · [Comparatifs du pool et des transports](docs/benchmarks-m4-pool.fr.md) · [Mémoire](docs/footprint.fr.md)

## Du pool à deux workers

Le producteur préalloue 16 instances de `WorkItem` de 4 Kio chacune. Il remplit et partage 64 messages avec deux workers persistants. L’un lit le premier octet et l’autre calcule une somme de contrôle.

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

`share` réserve un droit par worker et rend les droits des envois refusés. Le `try` du producteur rend son propre droit à la sortie du bloc. Chaque worker utilise aussi un `try` pour rendre son droit même si le traitement lève une exception. Le dernier retour appelle `release()` et remet l’instance au pool. Pour les envois suivants, conserver les mêmes workers et les mêmes files. [Exemple complet exécutable](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<WorkItem> inbox, ToIntFunction<WorkItem> work)
        throws InterruptedException {
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(inbox))) {
        return work.applyAsInt(checkout.get());
    }
}
```

Transmettre un droit demande **zéro mise à jour du compteur**. Un partage réussi avec plusieurs lecteurs demande une seule mise à jour atomique pour tout le lot. Le détenteur du dernier droit peut remettre l’instance au pool sans mise à jour du compteur si l’emprunt n’a pas d’identifiant et qu’aucune sonde ne protège la cellule. Les autres retours demandent au plus trois lectures-modifications-écritures atomiques. Le comptage peut se terminer même si un autre worker s’arrête. Le droit conservé par ce worker empêche toujours la remise au pool.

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

Pour transmettre l’instance d’un worker au suivant, lui céder directement le droit existant. Une fois l’envoi accepté, le destinataire doit rendre le droit, même s’il s’exécute bien plus tard. Si l’expéditeur souhaite encore lire après l’envoi, il doit conserver un droit pour lui aussi. À l’arrêt, rendre les droits des objets acceptés puis retirés des files sans être traités.

```java
static boolean handoff(WorkItem item, ArrayBlockingQueue<WorkItem> inbox) {
    if (inbox.offer(item)) return true;
    item.releaseReference();
    return false;
}
```

## Acquisition facultative par id d’emprunt

Un diagnostic qui peut ignorer un emprunt terminé met en file la référence Java et l’id mémorisé à la publication. Il ne réserve aucun droit en attendant. `tryUse` exécute le contrôle sur le thread appelant si cet emprunt est encore accessible. Le contrôle peut lire l’instance pendant cet appel.

Regrouper le travail sur un même emprunt dans une action `tryUse` mutualise le coût d’acquisition et de restitution. L’action conserve son droit jusqu’à sa fin. Acquérir séparément lorsque chaque tâche doit vérifier que l’emprunt est encore accessible au début de son traitement.

```java
static boolean reportChecksum(WorkItem item, String captureId, IntConsumer report) {
    return RefTracker.tryUse(item, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choisir un id distinct de tout ancien emprunt du même objet qu’une demande en attente pourrait encore désigner. Relire l’id sur l’instance au réveil du diagnostic désignerait l’emprunt actuel. Pour un traitement obligatoire, transmettre un droit réservé. Le transfert direct ne nécessite **aucun id**.

L’id peut être une `String` ou un `long` primitif. Cet id désigne un emprunt précis de l’instance. Dans la sous-classe, appeler `setCheckoutId(captureId)` une fois, après l’initialisation et avant la publication. Tous les `long` sont utilisables, y compris zéro. `42L` et `"42"` désignent des clés distinctes. La comparaison utilise `==` sur les nombres et `String.equals` sur le texte. Elle n’appelle aucun code fourni par l’application. Conserver la séquence numérique évite le boxing et la conversion décimale. [Mesures sur les id](research/checkout-ids/README.md)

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

L’application choisit la classe des instances et la taille du pool. Ici, `WorkItem` hérite directement de `RefTracker`. Dans le benchmark texte, l’instance suivie contient un `StringBuilder`. Créer les instances une fois et dimensionner le pool pour les contenir toutes. À l’emprunt, le producteur possède un droit. Il initialise le contenu et, si la prise par id est utilisée, choisit un nombre ou une chaîne non nulle comme id avant de publier à travers un canal thread-safe. Dans `release()`, effacer les références aux données à abandonner **avant** de remettre l’instance au pool. Un nouvel emprunt peut commencer aussitôt. Des écritures concurrentes dans l’instance nécessitent leur propre synchronisation.

Une file bornée prend en charge les emprunts et les retours dans le désordre. Un stock à tableau fixe peut aussi publier la disponibilité de chaque case, par exemple avec un masque ou un indicateur par case. Les variantes spécialisées mesurées ici réservent l’emprunt à un seul thread et acceptent des retours sur plusieurs threads. [Comparaison des stocks et des transports sur M4](docs/benchmarks-m4-pool.fr.md)

### Choisir quoi faire quand le stock est vide

| Politique | Appel du producteur |
|---|---|
| Attendre une instance, avec interruption possible | `PoolCheckout.takeOrWait(stock)` sur une `BlockingQueue` |
| Lever immédiatement `NoSuchElementException` | `PoolCheckout.takeOrThrow(stock)` |
| Allouer une instance hors du pool | `PoolCheckout.takeOrAllocate(stock, TemporaryInstance::new)` |

`takeOrAllocate` tente un seul emprunt et appelle le fournisseur uniquement si le stock est vide au moment du `poll()`. Le fournisseur peut créer un objet Java ordinaire ou une instance temporaire suivie par RefTracker. Dans ce dernier cas, son `release()` final la laisse hors du pool pour que le GC puisse la collecter. [Exemple exécutable](examples/PoolExhaustion.java) · [Code et Javadoc](src/main/java/reftracker/PoolCheckout.java)

Pour `try-with-resources`, `PoolCheckout.scoped(...)` transfère le droit obtenu par l’une des trois méthodes à un `Borrow`. Le handle rend ce droit quand son thread le ferme.

## API

[Source Java et Javadoc](src/main/java/reftracker/RefTracker.java)

| Membre | Contrat |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Un droit initial. Pour la prise par id, choisir une clé stable avant publication. Le champ protégé `String id` reste disponible pour le code existant. Le dernier retour invalide la clé avant le recyclage. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Conserver son droit pendant tout l’appel. Un succès ajoute un ou n droits. Un refus n’en ajoute aucun. Zéro réussit sans rien changer. Un n négatif lève une exception. Chaque appelant concurrent doit détenir son propre droit. |
| `releaseReference()` | Rendre un droit détenu. Le retour élu appelle `release()` quand cet emprunt n’a plus de détenteur. Pour pouvoir répéter le nettoyage, envelopper le droit une seule fois avec `PoolCheckout.scoped(item)` sur le thread destinataire et fermer ce même handle. |
| `releaseReference(String id)`, `releaseReference(long id)` | Même condition de possession. Si l’id diffère, le détenteur conserve son droit et doit encore le rendre. Seule la surcharge texte accepte null pour un retour inconditionnel. Le nombre zéro doit correspondre. Un deuxième retour pour le même emprunt risque de consommer le droit d’un autre. |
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

### Comptage des références Netty et pools applicatifs

Le `ReferenceCounted` de Netty permet le transfert asynchrone. Une référence retenue peut maintenir une instance en vie après le réemploi de la case qui la transportait. `PooledByteBufAllocator` fournit des buffers réutilisables et `AbstractReferenceCounted` permet de définir des instances avec un callback `deallocate()`. [Guide Netty](https://netty.io/wiki/reference-counted-objects.html) · [API ReferenceCounted](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [API AbstractReferenceCounted](https://netty.io/4.2/api/io/netty/util/AbstractReferenceCounted.html) · [API PooledByteBufAllocator](https://netty.io/4.2/api/io/netty/buffer/PooledByteBufAllocator.html)

Une classe Java définie par l’application peut étendre RefTracker pour gérer les emprunts successifs, sans dépendance à un framework à l’exécution. Le dernier retour réarme le tracker et appelle `release()` pour nettoyer l’instance et la remettre dans le stock de l’application. Avec les identifiants d’emprunt facultatifs, une tâche retardée peut demander un droit en passant l’identifiant `String` ou `long` qu’elle a reçu. Si l’instance a été réempruntée sous un autre identifiant, la prise échoue. Un `Borrow` rend sur son propre thread un droit transféré ou obtenu après vérification via `try-with-resources`. Quand le stock est vide, `PoolCheckout` permet d’attendre, de lever une exception ou d’allouer. [Identifiants d’emprunt](#acquisition-facultative-par-id-demprunt) · [Choix quand le stock est vide](#choisir-quoi-faire-quand-le-stock-est-vide) · [Benchmark Netty et RefTracker](docs/async-handoff.fr.md)

## Partager un message texte entre deux traitements

Le producteur formate un message avec un symbole et un numéro de séquence. Un lecteur choisit la route. L’autre vérifie le contenu. Les deux lisent la même valeur. Avec un corps de **16 384 caractères**, RefTracker atteint **233 270 messages/s** et alloue **0,11 o/message**. Le builder qui publie une `String` immuable atteint **231 212 messages/s** et alloue **16 448 o/message**. Un builder réutilisé par case atteint **233 060 messages/s** avec deux lecteurs fixes.

![Débit des stratégies de diffusion de texte sur M4](docs/charts/m4-text-fr.svg)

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

Lean rejoue les 32 méthodes concrètes et constructeurs. Pour un emprunt observé, il suit les droits transmis entre détenteurs et compte les instructions qui appellent le callback dans le Java compilé. Chaque préfixe modélisé comporte au plus une tentative. Quand tous les retours ont achevé leur chemin, il y en a exactement une si et seulement s’il ne reste plus aucun droit. La preuve suppose le contrat client et une attribution fidèle des actions JVM à cet emprunt. [Preuves et portée](research/bridge/README.md#du-tracker-compilé-à-lean) · [Vérification](docs/verification.md)

[Licence MIT](LICENSE)
