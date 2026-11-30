# RefTracker

[English](README.md) · Français

RefTracker partage une trame réutilisable entre workers Java. Le producteur la remplit une fois et le dernier lecteur la rend au pool.

**Le protocole direct de RefTracker est conçu pour être *garbage-less* en régime établi, avec 0 verrou, 0 allocation par tâche et 0 copie du contenu.** Chaque lecteur reçoit la même instance. Pour une trame d’octets, tous lisent le même tableau. Un *droit* l’autorise à les utiliser jusqu’à ce qu’il le transmette ou le rende. Le compteur utilise des opérations atomiques `VarHandle` et reste *wait-free* si ces primitives sont bornées. [Vérification du bytecode et de l’allocation](docs/verification.md)

Ces propriétés couvrent le transfert, le partage et la restitution d’un droit déjà détenu, après initialisation. Le pool et son callback ont leurs propres coûts. Les files `ArrayBlockingQueue` de l’exemple prennent un verrou. La prise facultative par id peut allouer une cellule de secours, et un `tryBorrow` réussi crée un handle.

## Du pool à deux workers

Le producteur prend une trame réutilisable, remplit ses 4 Kio et envoie la même instance à deux workers. Le premier lit l’en-tête, le second calcule une somme de contrôle. Chacun a sa propre file, donc **tous deux reçoivent la trame**. Le producteur peut poursuivre son travail dès la fin de l’envoi. Le pool minimal ci-dessous contient une trame. En préremplir plusieurs pour traiter plusieurs emprunts à la fois.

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

Ici, `start` lance un worker, `share` confie un droit à chaque file qui accepte la trame et `processOne` rend ce droit même si le traitement lève une exception. Ces trois fonctions appartiennent à l’exemple. Après `share`, le producteur doit acquérir un nouveau droit avant de réutiliser la trame. Une fois les deux droits rendus, le callback `release()` remet la trame dans le pool. [Exemple complet exécutable](examples/WorkerHandoff.java)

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

**Comptage de références *wait-free*.** Passer un droit existant ne touche pas au compteur. Partager avec plusieurs lecteurs supplémentaires prend une seule mise à jour atomique pour tout le lot en cas de succès. Rendre un droit prend au plus trois lectures-modifications-écritures atomiques. Si chaque primitive atomique est bornée, chaque appel termine son comptage en un nombre borné de ses propres étapes, même si un autre worker s’arrête. Un worker arrêté conserve toutefois sa trame. Les files de l’exemple peuvent bloquer, notamment `pool.take()` si toutes les trames sont empruntées. [Hypothèses et vérification](docs/verification.md)

**Zéro allocation par tâche est possible.** On peut préallouer les trames et réutiliser les workers et les cases des files. Le transfert direct de droits ne crée rien par tâche. Avec trois lecteurs persistants, nous avons mesuré **0 octet alloué** par le producteur et les lecteurs sur 50 000 publications et 150 000 retours après échauffement. Dans un autre essai sur des trames de 1 Mio, G1 a signalé **0 collecte** avec RefTracker et **58 à 60** avec des trames neuves par JVM, sur les quatre intervalles de mesure de 300 ms réunis. Le recyclage peut réduire les variations de latence liées au GC. En contrepartie, le pool conserve sa mémoire entre deux pointes. L’ordonnancement, les files, les pauses JVM et le traitement influent aussi sur la latence. Ces mesures de débit et d’allocation n’établissent ni délai maximal ni p99 de bout en bout. [Test d’allocation](research/validation/AllocDirect.java) · [Charge et observations du GC](docs/async-handoff.fr.md)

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

L’id peut être une `String` ou un `long` primitif. Dans la sous-classe, appeler `setCheckoutId(captureId)` une fois, après avoir rempli la trame et avant de la publier. Tous les `long` sont utilisables, y compris zéro. `42L` et `"42"` désignent des clés distinctes. La comparaison utilise `==` sur les nombres et `String.equals` sur le texte. Elle n’appelle aucun code fourni par l’application. Conserver la séquence numérique évite le boxing et la conversion décimale. [Mesures sur les id](research/checkout-ids/README.md)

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

Créer les trames une fois et dimensionner ce pool pour les contenir toutes. À l’emprunt, le producteur possède un droit. Il initialise le contenu et, si la prise par id est utilisée, choisit un nombre ou une chaîne non nulle comme id avant de publier à travers un canal thread-safe. Dans `release()`, effacer les références aux données à abandonner **avant** de remettre la trame au pool. Un nouvel emprunt peut commencer aussitôt. Des écritures concurrentes dans la trame nécessitent leur propre synchronisation.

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
| Destinataires choisis en cours de traitement ou trame conservée au-delà d’une étape | RefTracker suit chaque trame indépendamment. On peut transmettre un droit à chaque utilisateur, rendre les trames dans le désordre et vérifier un ancien id. |

Si l’analyse de la trame 12 traîne, la trame 13 peut déjà revenir à son stock. Dans un anneau, un consommateur qui garde sa séquence en arrière peut finir par bloquer le producteur au prochain tour. S’il avance sa séquence tout en confiant le contenu d’une case à une tâche asynchrone, cette tâche a besoin d’une copie ou d’une garantie de durée de vie indépendante. L’anneau peut transporter une référence vers une trame suivie séparément. Le benchmark mesure précisément le coût de cette association. [Guide Disruptor](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Netty](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) · [Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html)

## Quand la tâche lente survit à sa case dans l’anneau

Le producteur publie dans un **Disruptor à quatre cases**. Le worker de l’anneau confie un calcul sur la trame à un thread plus lent, lit encore un octet après l’envoi et passe à la suite. Pour la première tâche de chaque fenêtre de 16, le banc attend que le producteur ait réutilisé sa case avant d’autoriser la lecture retardée. Les cinq variantes doivent retrouver la bonne séquence et la bonne somme des octets.

![Débit mesuré de 64 octets à 1 Kio](docs/charts/slow-small-fr.svg)

À 64 octets, les trames neuves avec GC atteignent **1,72 million de messages/s**, contre **0,66 million** avec RefTracker. Elles sont devant dans chacune des quatre rondes. À ces tailles, un pool peut coûter plus cher que l’allocation qu’il évite.

![Débit mesuré de 4 à 64 Kio](docs/charts/slow-medium-fr.svg)

À **1 Mio par trame**, RefTracker termine **2 388 messages/s**, Netty **2 408**, Disruptor copiant vers un tampon préalloué **2 402**, Disruptor allouant une copie neuve **2 346**, et les objets neufs partagés via le GC **2 321**. À cette taille, le sens de chaque écart avec RefTracker a changé selon la ronde. RefTracker et Netty évitent tous deux de copier la trame entière et d’allouer un autre tableau. Au débit mesuré, la copie neuve duplique environ 2,3 Gio de données par seconde. Le témoin GC évite lui aussi la copie, mais alloue un tableau neuf à chaque publication.

![Débit en messages par seconde pour cinq variantes, de 128 Kio à 1 Mio, et écart relatif à RefTracker](docs/charts/slow-large-fr.svg)

Le balayage initial des douze tailles et les relevés mémoire correspondants précèdent les id numériques. Les deux essais ci-dessous utilisent le tracker actuel.

**Pour la mémoire, la différence vient des tableaux qui restent vivants.** À 1 Mio avec 16 tâches en attente, RefTracker et Netty occupent environ 34 Mio de tas Java, contre 42 Mio pour les deux variantes à copie. Après restitution, RefTracker conserve 33,7 Mio pour réemploi et le témoin GC redescend à 1,7 Mio. Au même instant, leurs processus occupent environ 77 et 119 Mio de RAM résidente respectivement. Ce sont deux mesures différentes sur les mêmes JVM.

Mesures sur MacBook Air M2 (4 cœurs performance + 4 efficacité, 16 Gio), macOS arm64, HotSpot 27.0.1.1 et G1. **12 tailles de 64 octets à 1 Mio**, quatre JVM de débit indépendantes par taille et par mode. Les tableaux précisent le coût d’allocation et distinguent la copie neuve de la copie préallouée. [Résultats, protocole et reproduction](docs/async-handoff.fr.md)

Pour une **diffusion fixe** où les lecteurs finissent dans l’anneau, Disruptor peut réutiliser directement ses cases. L’essai antérieur à trois lecteurs mesurait, à 64 octets, 9,20 M messages/s pour l’anneau seul, 6,11 M/s avec RefTracker et 9,04 M/s pour les trames neuves confiées au GC. [Benchmark à destinataires fixes](docs/benchmarks.fr.md)

## Quand le coût du GC devient visible

Sur le même pipeline, avec des trames de **512 Kio** et un **tas G1 de 64 Mio**, RefTracker termine **4 803 messages/s** contre **4 334** avec des trames neuves. Le p99 du temps nécessaire pour terminer un lot de 16 est de **3,85 ms** avec le pool et **5,43 ms** avec les trames neuves. L’écart va dans le même sens dans les quatre rondes. JFR observe une pause globale pendant **8 160 des 8 192 lots** avec des trames neuves, contre **aucun lot** avec le pool. Ces pauses occupent **4,79 %** du temps écoulé de la variante neuve. L’allocation et l’initialisation des tableaux contribuent aussi au coût du chemin neuf.

Avec un tas de **256 Mio**, les p99 se rapprochent (3,90 et 4,20 ms). À **1 Kio** avec le tas de 64 Mio, le neuf garde l’avantage en débit (1,08 contre 1,02 million de messages/s). Le tas, la taille de trame et le nombre de messages en vol comptent pour reproduire ces résultats. [Mesures par taille et par tas](docs/async-handoff.fr.md#quand-g1-suspend-un-lot)

### Quand un Full GC se produit

Sur le **MacBook Air M2 (16 Gio, HotSpot 27.0.1.1)**, chaque JVM a transmis **32 768 trames de 512 Kio** après échauffement. Le producteur, le relais et le lecteur ont effectué le même travail dans les deux variantes. Le tableau donne le débit médian sur quatre JVM et le nombre de Full GC observés par JVM pendant la mesure.

| Collecteur, tas et déclenchement | RefTracker (trames/s) | Trames neuves (trames/s) | Full GC du pool | Full GC du neuf |
|---|---:|---:|---:|---:|
| G1, 64 Mio, 16 appels | 4 664 | 4 530 | 16 | 16 |
| G1, 64 Mio, automatique | 4 759 | 4 320 | 0 | 0 |
| G1, 32 Mio, automatique | 4 587 | 4 267 | 0 | 0 |
| Serial, 32 Mio, automatique | 4 774 | 4 158 | 0 | 409–508 |

**Un Full GC imposé suspend aussi le pool.** Avec G1, un appel à `System.gc()` toutes les 2 048 trames, une fois les droits rendus, a provoqué les 16 Full GC prévus dans chaque JVM. La pause médiane par Full GC était de **1,53 ms avec RefTracker** et **1,48 ms avec des trames neuves**. Les 16 tableaux du pool restent accessibles entre les lots. Avec les appels explicites, le pool a mené en débit dans trois des quatre essais appariés.

**Le gain vient des collectes que le recyclage permet d’éviter.** Sous Serial GC à 32 Mio, sans appel explicite, les Full GC ont occupé **9,0 %** du temps écoulé avec les trames neuves (médiane des quatre JVM). Le pool a terminé avec **14,8 % de débit en plus** et aucune pause GC enregistrée pendant la mesure. Avec G1 au même plafond, les trames neuves ont également terminé sans Full GC. Ce résultat mesure le bénéfice du réemploi sur cette charge et dépend du collecteur. [Protocole et journaux JVM](benchmarks/results-slow/full-gc/) · [Mesures par essai](benchmarks/results-slow/full-gc/trials.csv)

## Un pool de StringBuilder pour deux lecteurs

Un producteur formate un enregistrement texte. Un worker lit le symbole, l’autre calcule la somme de contrôle du texte entier. Avec un corps de **32 caractères ASCII**, la concaténation Java `+` atteint **17,47 M messages/s** et alloue **96 octets/message**. Le pool de builders avec RefTracker atteint **4,86 M/s** et alloue **5,74 octets/message** sur le chemin complet. Pour ce petit message, conserver la simplicité d’une `String` immuable donne aussi un meilleur débit.

Avec un corps de **16 384 caractères**, le pool traite **184 191 messages/s** pour **0,13 octet alloué/message**. Un builder local réutilisé dont on envoie le `toString()` atteint **185 890 messages/s** pour **16 448 octets/message**. Les débits sont proches et le pool évite de créer une copie immuable par envoi. Dans cette topologie à deux lecteurs fixes, un builder par case, réutilisé après leur passage, atteint **187 026 messages/s**. Le droit RefTracker devient intéressant si un autre worker peut conserver le texte après la libération de la case. [Les cinq variantes, les trois tailles et les collectes](docs/async-handoff.fr.md#partager-un-enregistrement-texte)

Deux essais supplémentaires de **60 s continues** par variante donnent **168 et 171 Gio alloués** par le chemin `toString()` dans un tas de 128 Mio. G1 y passe **0,79 % et 0,76 %** du temps en pause. Aucune pause G1 enregistrée pour les builders du pool pendant leurs deux minutes de mesure. [Boucles longues, débits et journaux G1](docs/async-handoff.fr.md#une-minute-de-charge-continue)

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
