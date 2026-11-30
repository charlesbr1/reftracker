# RefTracker

[English](README.md) · Français

RefTracker permet de gérer un **pool d’instances réutilisables** partagées entre plusieurs threads Java. Votre application crée les instances et fournit le pool. À chaque emprunt, un worker peut transmettre son droit à une autre tâche ou en réserver un supplémentaire pour continuer à utiliser l’instance.

**Le recyclage se fait sans intervention du garbage collector.** Dès que le dernier utilisateur rend son droit, RefTracker appelle `release()` et votre code remet la même instance dans le pool. Le prochain emprunt réutilise cet objet déjà alloué. Les autres allocations de l’application peuvent toujours déclencher une collecte dans la JVM.

**Java 21+ · aucune dépendance à l’exécution.** Après initialisation, le transfert direct est *garbage-less*, avec **0 verrou, 0 allocation du tracker par tâche, 0 copie du contenu**. Le compteur est *wait-free* si les primitives atomiques sont bornées. Les propriétés de l’emprunt et du retour au pool dépendent de la file et du callback choisis. Les files de l’exemple prennent un verrou.

[Exécuter l’exemple](#compiler-et-vérifier) · [API](#api) · [Architecture animée](docs/architecture.fr.md) · [Choix du pool](#choisir-selon-lusage) · [Benchmarks sur Mac mini M4](docs/benchmarks-m4.fr.md) · [Vérification](docs/verification.md)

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

long expectedChecksum = 0;
for (int sequence = 0; sequence < messages; sequence++) {
    // Borrow a free instance and fill its payload before publication.
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
        WorkItem item = checkout.get();
        Arrays.fill(item.bytes, (byte) sequence);
        expectedChecksum += Arrays.hashCode(item.bytes);
        // Give each worker a right. Closing the scope returns the producer's right.
        if (share(item, readers) != readers.size()) throw new IllegalStateException("Incomplete delivery");
    }
}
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
| Allouer une instance hors du pool | `PoolCheckout.takeOrAllocate(stock, TemporaryFrame::new)` |

`takeOrAllocate` tente un seul emprunt et appelle le fournisseur uniquement si le stock est vide au moment du `poll()`. Le fournisseur peut créer un objet Java ordinaire ou une instance temporaire suivie par RefTracker. Dans ce dernier cas, son `release()` final la laisse hors du pool pour que le GC puisse la collecter. [Exemple exécutable](examples/PoolExhaustion.java) · [Code et Javadoc](src/main/java/reftracker/PoolCheckout.java)

Pour `try-with-resources`, `PoolCheckout.scoped(...)` transfère le droit obtenu par l’une des trois méthodes à un `Borrow`. Le handle rend ce droit quand son thread le ferme.

## API

[Source Java et Javadoc](src/main/java/reftracker/RefTracker.java)

| Membre | Contrat |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Un droit initial. Pour la prise par id, choisir une clé stable avant publication. Le champ protégé `String id` reste disponible pour le code existant. Le dernier retour invalide la clé avant le recyclage. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Conserver son droit pendant tout l’appel. Un succès ajoute un ou n droits. Un refus n’en ajoute aucun. Zéro réussit sans rien changer. Un n négatif lève une exception. Chaque appelant concurrent doit détenir son propre droit. |
| `releaseReference()` | Rendre exactement une fois un droit détenu. Le thread qui rend le dernier exécute `release()`. |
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
| Objet partagé simple, aucun ancien emprunt à vérifier | Un compteur sous `synchronized` se relit facilement. Netty fournit `retain(n)` et `release()`. |
| Buffers d’octets avec un stock prêt à l’emploi | Le `ByteBufferPool` de Jetty gère des buffers partageables dans le tas ou en mémoire directe. |
| Emprunts exclusifs avec fabrique, limites et gestion des objets inactifs | Apache Commons Pool fournit ces politiques et le couple emprunt/retour. |
| Destinataires choisis en cours de traitement ou instance conservée au-delà d’une étape | RefTracker suit chaque emprunt indépendamment. Chaque utilisateur asynchrone reçoit un droit. Les instances peuvent revenir dans un ordre différent de celui des emprunts. La prise par id permet de rejeter une ancienne demande. |

Si un worker traite encore l’instance A, l’instance B peut déjà revenir au pool dès que son dernier lecteur a terminé. Dans un anneau, un consommateur qui garde sa séquence en arrière peut finir par bloquer le producteur au prochain tour. S’il avance sa séquence tout en confiant le contenu d’une case à une tâche asynchrone, cette tâche a besoin d’une copie ou d’une garantie de durée de vie indépendante. L’anneau peut transporter une référence vers une instance dont RefTracker suit les droits. Le benchmark mesure précisément le coût de cette association. [Guide Disruptor](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Netty](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) · [Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html)

## Quand la tâche lente survit à sa case dans l’anneau

Le producteur publie dans un anneau Disruptor de quatre cases. Chaque instance contient un tableau d’octets. Un relais transmet l’instance à un lecteur lent et continue de l’utiliser. La première lecture différée de chaque lot a lieu **après le réemploi de sa case dans l’anneau**. Chaque variante vérifie le numéro de séquence et la somme de contrôle de tous les octets. C’est le cas d’usage qui justifie de compter les droits entre threads.

| Charge | Résultat mesuré |
|---|---|
| 64 octets, transmission asynchrone | Les instances neuves arrivent en tête dans les quatre rondes, avec **1,72 M messages/s** contre **0,66 M** pour RefTracker. |
| 1 Mio, transmission asynchrone | **2 388 messages/s** avec RefTracker, **2 408** avec Netty et **2 321** avec des instances neuves. Le classement varie selon la ronde. |
| 1 Mio, après restitution des 16 instances | RefTracker conserve **33,7 Mio** de tas pour réemploi. Avec des instances neuves, la JVM redescend à **1,7 Mio** après collecte. |

Mesures sur MacBook Air M2 (4 cœurs performance et 4 efficacité, 16 Gio), HotSpot 27.0.1.1, G1 avec un tas de 256 Mio. Cette campagne sur douze tailles précède l’ajout des id numériques. Les essais GC et mémoire précèdent aussi l’ajout du compteur de sondes sur 64 bits par cellule. [Les cinq variantes, l’allocation et la mémoire](docs/async-handoff.fr.md) · [Diffusion fixe avec synchronized, Netty, Jetty et Disruptor](docs/benchmarks.fr.md)

![Débits mesurés de 128 Kio à 1 Mio pour les cinq variantes](docs/charts/slow-large-fr.svg)

<details>
<summary>Débit des petites charges utiles (64 octets à 64 Kio)</summary>

![Débit de 64 octets à 1 Kio](docs/charts/slow-small-fr.svg)

![Débit de 4 à 64 Kio](docs/charts/slow-medium-fr.svg)

</details>

## Quand le coût du GC devient visible

Avec des **tableaux de 512 Kio et un tas G1 de 64 Mio**, le p99 du temps de traitement d’un lot de 16 passe de **5,43 ms** avec des instances neuves à **3,85 ms** avec RefTracker. Le débit médian passe de **4 334 à 4 803 messages/s**. L’écart va dans le même sens dans les quatre rondes appariées. À 1 Kio, les instances neuves arrivent en tête en débit.

Le producteur attend la fin de chaque lot. Ces mesures décrivent le traitement d’un lot lorsque les lecteurs régulent le débit. La latence d’une requête individuelle à débit d’arrivée imposé demanderait un essai distinct. Avec l’en-tête et des régions de 1 Mio, le tableau de 512 Kio franchit aussi le seuil des grands objets de G1. [Mesures JFR par tas et recouvrement avec les pauses](docs/async-handoff.fr.md#quand-g1-suspend-un-lot)

### Quand un Full GC se produit

Sur le **MacBook Air M2 (16 Gio, HotSpot 27.0.1.1)**, chaque JVM a transmis **32 768 messages de 512 Kio** après échauffement. Le producteur, le relais et le lecteur ont effectué le même travail dans les deux variantes. Le tableau donne le débit médian sur quatre JVM et le nombre de Full GC observés par JVM pendant la mesure.

| Collecteur, tas et déclenchement | RefTracker (messages/s) | Instances neuves (messages/s) | Full GC du pool | Full GC du neuf |
|---|---:|---:|---:|---:|
| G1, 64 Mio, 16 appels | 4 664 | 4 530 | 16 | 16 |
| G1, 64 Mio, automatique | 4 759 | 4 320 | 0 | 0 |
| G1, 32 Mio, automatique | 4 587 | 4 267 | 0 | 0 |
| Serial, 32 Mio, automatique | 4 774 | 4 158 | 0 | 409–508 |

**Un Full GC imposé suspend aussi le pool.** Avec G1, un appel à `System.gc()` tous les 2 048 messages, une fois les droits rendus, a provoqué les 16 Full GC prévus dans chaque JVM. La pause médiane par Full GC était de **1,53 ms avec RefTracker** et **1,48 ms avec des instances neuves**. Les 16 tableaux du pool restent accessibles entre les lots. Avec les appels explicites, le pool a mené en débit dans trois des quatre essais appariés.

**En mode automatique, le choix du collecteur compte.** Sous Serial GC à 32 Mio, sans appel explicite, les Full GC ont occupé **9,0 %** du temps écoulé avec les instances neuves (médiane des quatre JVM). Le pool a terminé avec **14,8 % de débit en plus** et aucune pause GC enregistrée pendant la mesure. Avec G1 au même plafond, les instances neuves ont également terminé sans Full GC. Ce résultat mesure le bénéfice du réemploi sur cette charge et dépend du collecteur. [Protocole et journaux JVM](benchmarks/results-slow/full-gc/) · [Mesures par essai](benchmarks/results-slow/full-gc/trials.csv)

**Quelle part du gain vient du pool ?** Nous avons repris le test Serial GC avec le compteur de Netty et le même pool de 16 instances. Sur six rondes, le débit médian atteint **4 806 messages/s avec RefTracker, 4 823 avec Netty et 4 082 avec des instances neuves**. Chacun des deux pools arrive en tête trois fois. Aucun n’enregistre de pause GC pendant la mesure, tandis que les allocations neuves déclenchent de 509 à 511 Full GC par JVM. Le réemploi présente donc un intérêt sur cette charge. RefTracker permet en plus de vérifier un id d’emprunt, une fonctionnalité que cet essai de transmission directe ne sollicite pas. [Comparaison à trois et mesures brutes](benchmarks/results-slow/full-gc/README.md#same-pool-with-netty)

## Un pool de StringBuilder pour deux lecteurs

Pour des corps de 32 caractères, la concaténation Java atteint **17,47 M messages/s**, contre **4,86 M/s** pour les builders du pool. À 16 384 caractères, réutiliser un builder local et envoyer son `toString()` donne **185 890 messages/s**, contre **184 191** avec les builders du pool. Les deux chemins allouent respectivement **16 448** et **0,13 octet/message**. Réduire l’allocation peut avoir un intérêt même lorsque les débits sont proches. [Cinq variantes et essais de 60 secondes](docs/async-handoff.fr.md#partager-un-enregistrement-texte)

## Compiler et vérifier

Java 21 ou ultérieur. La bibliothèque n’a aucune dépendance d’exécution. Maven produit le JAR. Le JDK seul suffit pour compiler la classe et l’exemple.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

### Transport SPSC facultatif à quatre cases

Cet exemple utilise un producteur et un consommateur, le relais. Son tableau de quatre cases transporte des références avec les opérations acquire/release du JDK. Un lecteur asynchrone peut conserver une instance après la libération de la case par le relais. Le relais attend activement et rend les droits déjà acceptés si une erreur interrompt le traitement. [Exemple exécutable](examples/SpscWorkerHandoff.java) · [Architecture et capacité](docs/architecture.fr.md) · [Mémoire mesurée sur le M4](docs/footprint.fr.md)

Construire le JAR Maven, puis compiler et lancer l’exemple avec Java 21 ou plus récent.

```sh
javac --release 21 -cp target/reftracker-0.9.0.jar -d build/spsc-example examples/SpscWorkerHandoff.java
java -ea -cp build/spsc-example:target/reftracker-0.9.0.jar SpscWorkerHandoff
```

### Suite de vérification

Le script vérifie la Javadoc, l’exemple, la compatibilité binaire d’un ancien client texte et les entrelacements concurrents sur la classe publiée. Définir `JAVA_HOME` vers un JDK complet et installer Python 3.9+.

```sh
sh scripts/check.sh
```

Pour générer la documentation HTML de l’API, exécuter `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Lean rejoue les 32 méthodes concrètes et constructeurs, adaptateurs du pool compris. Il reconstruit ensemble les valeurs des compteurs, des id, des sondes et des cellules à partir d’une trace finie de synchronisation. Il vérifie la cellule ciblée par un crédit ou un retour retardé et couvre le raccourci du dernier propriétaire. Pour une même cellule, la preuve de génération suppose encore une correspondance fidèle entre les appels, les transferts de droits et les étapes du modèle. [Preuves sur le bytecode et portée](research/bridge/README.md#du-tracker-compilé-à-lean) · [Vérification](docs/verification.md)

[Licence MIT](LICENSE)
