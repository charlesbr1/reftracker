# RefTracker

[English](README.md) · Français

RefTracker permet de gérer un **pool d’instances réutilisables** partagées entre plusieurs threads Java. Votre application crée les instances et fournit le pool. À chaque emprunt, un worker peut transmettre son droit à une autre tâche ou en réserver un supplémentaire pour continuer à utiliser l’instance.

**Le recyclage se fait sans intervention du garbage collector.** Dès que le dernier utilisateur rend son droit, RefTracker appelle `release()` et votre code remet la même instance dans le pool. Le prochain emprunt réutilise cet objet déjà alloué. Les autres allocations de l’application peuvent toujours déclencher une collecte dans la JVM.

**Java 21+ · aucune dépendance à l’exécution.** Après initialisation, le transfert direct est *garbage-less*, avec **0 verrou, 0 allocation du tracker par tâche, 0 copie du contenu**. Le compteur est *wait-free* si les primitives atomiques sont bornées. Les propriétés de l’emprunt et du retour au pool dépendent de la file et du callback choisis. Les files de l’exemple prennent un verrou.

[Exécuter l’exemple](#compiler-et-vérifier) · [API](#api) · [Choix du pool](#choisir-selon-lusage) · [Benchmarks](#quand-la-tâche-lente-survit-à-sa-case-dans-lanneau) · [Vérification](docs/verification.md)

## Du pool à deux workers

Dans cet exemple, l’instance est une trame de 4 Kio. Le producteur l’emprunte, la remplit et envoie la même instance à deux workers. Le premier lit l’en-tête, le second calcule une somme de contrôle. Chacun a sa propre file, donc **tous deux reçoivent la trame**. Le producteur peut poursuivre son travail dès la fin de l’envoi. Le pool minimal ci-dessous contient une trame. En préremplir plusieurs pour traiter plusieurs emprunts à la fois.

```java
var pool = new ArrayBlockingQueue<Frame>(1);
pool.add(new Frame(pool));
var left = new ArrayBlockingQueue<Frame>(1);
var right = new ArrayBlockingQueue<Frame>(1);
var readers = List.of(left, right);

var header = start(() -> processOne(left, f -> Byte.toUnsignedInt(f.bytes[0])));
var checksum = start(() -> processOne(right, f -> Arrays.hashCode(f.bytes)));

Frame frame = pool.take();
Arrays.fill(frame.bytes, (byte) 42);
int sent = share(frame, readers);
```

Ici, `start` lance un worker, `share` confie un droit à chaque file qui accepte la trame et `processOne` rend ce droit même si le traitement lève une exception. Ces fonctions appartiennent à l’exemple, qui lance deux threads pour un envoi. Pour des envois répétés, réutiliser les workers et leurs files d’une trame à l’autre. Après `share`, le producteur doit acquérir un nouveau droit avant de réutiliser la trame. Une fois les deux droits rendus, le callback `release()` remet la trame dans le pool. [Exemple complet exécutable](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<Frame> inbox, ToIntFunction<Frame> work)
        throws InterruptedException {
    Frame frame = inbox.take();
    try {
        return work.applyAsInt(frame);
    } finally {
        frame.releaseReference();
    }
}
```

Transmettre un droit demande **zéro mise à jour du compteur**. Un partage réussi avec plusieurs lecteurs demande une seule mise à jour atomique pour tout le lot. Rendre un droit prend au plus trois lectures-modifications-écritures atomiques. Le comptage peut se terminer même si un autre worker s’arrête. Le droit conservé par ce worker empêche toujours la remise au pool.

Avec une instance préallouée et trois lecteurs persistants, le test d’allocation a mesuré **0 octet** sur le producteur et les lecteurs pendant 50 000 publications et 150 000 restitutions après échauffement. Un emprunt réussi par `tryBorrow` crée un handle. [Mesure d’allocation et paramètres de la JVM](docs/verification.md)

## Partager ou transmettre un droit

Pour servir N workers en leur cédant le droit du producteur, réserver N − 1 droits supplémentaires *avant le premier envoi*. Cette fonction rend aussi les droits des envois refusés. La liste des destinataires reste fixe pendant l’envoi.

```java
static int share(Frame frame, List<ArrayBlockingQueue<Frame>> readers) {
    int count = readers.size();
    if (count == 0 || !frame.retainOwnedReferences(count - 1)) {
        frame.releaseReference();
        return 0;
    }
    int sent = 0;
    try {
        for (int i = 0; i < count; i++) {
            if (readers.get(i).offer(frame)) sent++;
        }
        return sent;
    } finally {
        for (int i = sent; i < count; i++) frame.releaseReference();
    }
}
```

Pour relayer la trame d’un worker au suivant, transmettre directement le droit existant. Une fois la trame acceptée, le destinataire doit rendre le droit, même s’il s’exécute bien plus tard. Si l’expéditeur souhaite encore lire après l’envoi, il doit conserver un droit pour lui aussi. À l’arrêt, rendre les droits des trames acceptées puis écartées des files.

```java
static boolean handoff(Frame frame, ArrayBlockingQueue<Frame> inbox) {
    if (inbox.offer(frame)) return true;
    frame.releaseReference();
    return false;
}
```

## Acquisition facultative par id d’emprunt

Un diagnostic qui peut ignorer une ancienne trame met en file la référence Java et l’id mémorisé à la publication. Il ne réserve aucun droit en attendant. `tryUse` exécute le contrôle sur le thread appelant si cet emprunt est encore accessible. Le contrôle peut lire la trame jusqu’à son retour.

```java
static boolean reportChecksum(Frame frame, String captureId, IntConsumer report) {
    return RefTracker.tryUse(frame, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choisir un id distinct de tout ancien emprunt du même objet qu’une demande en attente pourrait encore désigner. Relire l’id sur la trame au réveil du diagnostic désignerait l’emprunt actuel. Pour un traitement obligatoire, transmettre un droit réservé. Le transfert direct ne nécessite **aucun id**.

L’id peut être une `String` ou un `long` primitif. Cet id désigne un emprunt précis de l’instance. Dans la sous-classe, appeler `setCheckoutId(captureId)` une fois, après l’initialisation et avant la publication. Tous les `long` sont utilisables, y compris zéro. `42L` et `"42"` désignent des clés distinctes. La comparaison utilise `==` sur les nombres et `String.equals` sur le texte. Elle n’appelle aucun code fourni par l’application. Conserver la séquence numérique évite le boxing et la conversion décimale. [Mesures sur les id](research/checkout-ids/README.md)

## Fournir son pool

```java
static final class Frame extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<Frame> pool;

    Frame(ArrayBlockingQueue<Frame> pool) { this.pool = pool; }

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

L’application choisit la classe des instances et la taille du pool. Ici, `Frame` hérite directement de `RefTracker`. Dans le benchmark texte, l’instance suivie contient un `StringBuilder`. Créer les instances une fois et dimensionner le pool pour les contenir toutes. À l’emprunt, le producteur possède un droit. Il initialise le contenu et, si la prise par id est utilisée, choisit un nombre ou une chaîne non nulle comme id avant de publier à travers un canal thread-safe. Dans `release()`, effacer les références aux données à abandonner **avant** de remettre l’instance au pool. Un nouvel emprunt peut commencer aussitôt. Des écritures concurrentes dans l’instance nécessitent leur propre synchronisation.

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
static int readHeaderIfLive(Frame frame, long captureId) {
    try (var borrow = RefTracker.tryBorrow(frame, captureId)) {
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

Si l’analyse de la trame 12 traîne, la trame 13 peut déjà revenir à son stock. Dans un anneau, un consommateur qui garde sa séquence en arrière peut finir par bloquer le producteur au prochain tour. S’il avance sa séquence tout en confiant le contenu d’une case à une tâche asynchrone, cette tâche a besoin d’une copie ou d’une garantie de durée de vie indépendante. L’anneau peut transporter une référence vers une trame suivie séparément. Le benchmark mesure précisément le coût de cette association. [Guide Disruptor](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Netty](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) · [Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html)

## Quand la tâche lente survit à sa case dans l’anneau

Le producteur publie dans un anneau Disruptor de quatre cases. Un relais transmet la trame à un lecteur lent et continue de l’utiliser. La première lecture différée de chaque lot a lieu **après le réemploi de sa case dans l’anneau**. Chaque variante vérifie le numéro de séquence et la somme de contrôle de tous les octets. C’est le cas d’usage qui justifie de compter les droits entre threads.

| Charge | Résultat mesuré |
|---|---|
| 64 octets, transmission asynchrone | Les trames neuves arrivent en tête dans les quatre rondes, avec **1,72 M trames/s** contre **0,66 M** pour RefTracker. |
| 1 Mio, transmission asynchrone | **2 388 trames/s** avec RefTracker, **2 408** avec Netty et **2 321** avec des trames neuves. Le classement varie selon la ronde. |
| 1 Mio, après restitution des 16 trames | RefTracker conserve **33,7 Mio** de tas pour réemploi. Avec des trames neuves, la JVM redescend à **1,7 Mio** après collecte. |

Mesures sur MacBook Air M2 (4 cœurs performance et 4 efficacité, 16 Gio), HotSpot 27.0.1.1, G1 avec un tas de 256 Mio. Cette campagne sur douze tailles précède l’ajout des id numériques. Les essais GC ci-dessous utilisent la version actuelle. [Les cinq variantes, l’allocation et la mémoire](docs/async-handoff.fr.md) · [Diffusion fixe avec synchronized, Netty, Jetty et Disruptor](docs/benchmarks.fr.md)

![Débits mesurés de 128 Kio à 1 Mio pour les cinq variantes](docs/charts/slow-large-fr.svg)

<details>
<summary>Débit des trames plus petites (64 octets à 64 Kio)</summary>

![Débit de 64 octets à 1 Kio](docs/charts/slow-small-fr.svg)

![Débit de 4 à 64 Kio](docs/charts/slow-medium-fr.svg)

</details>

## Quand le coût du GC devient visible

Avec des **trames de 512 Kio et un tas G1 de 64 Mio**, le p99 du temps de traitement d’un lot de 16 passe de **5,43 ms** avec des trames neuves à **3,85 ms** avec RefTracker. Le débit médian passe de **4 334 à 4 803 trames/s**. L’écart va dans le même sens dans les quatre rondes appariées. À 1 Kio, les trames neuves arrivent en tête en débit.

Le producteur attend la fin de chaque lot. Ces mesures décrivent le traitement d’un lot lorsque les lecteurs régulent le débit. La latence d’une requête individuelle à débit d’arrivée imposé demanderait un essai distinct. Avec l’en-tête et des régions de 1 Mio, le tableau de 512 Kio franchit aussi le seuil des grands objets de G1. [Mesures JFR par tas et recouvrement avec les pauses](docs/async-handoff.fr.md#quand-g1-suspend-un-lot)

### Quand un Full GC se produit

Sur le **MacBook Air M2 (16 Gio, HotSpot 27.0.1.1)**, chaque JVM a transmis **32 768 trames de 512 Kio** après échauffement. Le producteur, le relais et le lecteur ont effectué le même travail dans les deux variantes. Le tableau donne le débit médian sur quatre JVM et le nombre de Full GC observés par JVM pendant la mesure.

| Collecteur, tas et déclenchement | RefTracker (trames/s) | Trames neuves (trames/s) | Full GC du pool | Full GC du neuf |
|---|---:|---:|---:|---:|
| G1, 64 Mio, 16 appels | 4 664 | 4 530 | 16 | 16 |
| G1, 64 Mio, automatique | 4 759 | 4 320 | 0 | 0 |
| G1, 32 Mio, automatique | 4 587 | 4 267 | 0 | 0 |
| Serial, 32 Mio, automatique | 4 774 | 4 158 | 0 | 409–508 |

**Un Full GC imposé suspend aussi le pool.** Avec G1, un appel à `System.gc()` toutes les 2 048 trames, une fois les droits rendus, a provoqué les 16 Full GC prévus dans chaque JVM. La pause médiane par Full GC était de **1,53 ms avec RefTracker** et **1,48 ms avec des trames neuves**. Les 16 tableaux du pool restent accessibles entre les lots. Avec les appels explicites, le pool a mené en débit dans trois des quatre essais appariés.

**En mode automatique, le choix du collecteur compte.** Sous Serial GC à 32 Mio, sans appel explicite, les Full GC ont occupé **9,0 %** du temps écoulé avec les trames neuves (médiane des quatre JVM). Le pool a terminé avec **14,8 % de débit en plus** et aucune pause GC enregistrée pendant la mesure. Avec G1 au même plafond, les trames neuves ont également terminé sans Full GC. Ce résultat mesure le bénéfice du réemploi sur cette charge et dépend du collecteur. [Protocole et journaux JVM](benchmarks/results-slow/full-gc/) · [Mesures par essai](benchmarks/results-slow/full-gc/trials.csv)

**Quelle part du gain vient du pool ?** Nous avons repris le test Serial GC avec le compteur de Netty et le même pool de 16 instances. Sur six rondes, le débit médian atteint **4 806 trames/s avec RefTracker, 4 823 avec Netty et 4 082 avec des trames neuves**. Chacun des deux pools arrive en tête trois fois. Aucun n’enregistre de pause GC pendant la mesure, tandis que les allocations neuves déclenchent de 509 à 511 Full GC par JVM. Le réemploi présente donc un intérêt sur cette charge. RefTracker permet en plus de vérifier un id d’emprunt, une fonctionnalité que cet essai de transmission directe ne sollicite pas. [Comparaison à trois et mesures brutes](benchmarks/results-slow/full-gc/README.md#same-pool-with-netty)

## Un pool de StringBuilder pour deux lecteurs

Pour des corps de 32 caractères, la concaténation Java atteint **17,47 M messages/s**, contre **4,86 M/s** pour les builders du pool. À 16 384 caractères, réutiliser un builder local et envoyer son `toString()` donne **185 890 messages/s**, contre **184 191** avec les builders du pool. Les deux chemins allouent respectivement **16 448** et **0,13 octet/message**. Réduire l’allocation peut avoir un intérêt même lorsque les débits sont proches. [Cinq variantes et essais de 60 secondes](docs/async-handoff.fr.md#partager-un-enregistrement-texte)

## Compiler et vérifier

Java 21 ou ultérieur. La bibliothèque n’a aucune dépendance d’exécution. Maven produit le JAR. Le JDK seul suffit pour compiler la classe et l’exemple.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

Le script vérifie la Javadoc, l’exemple, la compatibilité binaire d’un ancien client texte et les entrelacements concurrents sur la classe publiée. Définir `JAVA_HOME` vers un JDK complet et installer Python 3.9+.

```sh
sh scripts/check.sh
```

Pour générer la documentation HTML de l’API, exécuter `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Lean vérifie les bornes du compteur, les débordements, l’admission et le recyclage dans des modèles. La correspondance avec le Java et son modèle mémoire reste revue manuellement. [Preuves et vérifications](docs/verification.md)

[Licence MIT](LICENSE)
