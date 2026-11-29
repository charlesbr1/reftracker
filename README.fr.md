# RefTracker

[English](README.md) · Français

RefTracker permet à plusieurs tâches Java de travailler sur le même objet réutilisable. L’objet revient dans ton pool quand la dernière tâche a fini. Un *droit* donne à son détenteur la permission d’utiliser l’objet pendant cet emprunt. Il peut voyager avec un message. Tu choisis la classe, le stock et le canal de transmission. Aucun worker à inscrire, aucun ticket à créer par tâche.

## 1. Passer la main à un autre worker

A détient une trame et B doit poursuivre le travail. A transfère son droit existant à travers une file thread-safe. **Zéro modification du compteur.** Dès que la file accepte la trame, celle-ci reste réservée à B, même s’il démarre longtemps après.

```java
// A owns one right. This operation consumes it on either outcome.
if (!inboxB.offer(frame)) {
    frame.releaseReference();
}
// A has finished using the frame.

Frame received = inboxB.take();
try {
    decode(received.bytes);
} finally {
    received.releaseReference();
}
```

## 2. Partager la trame entre plusieurs workers

A possède un droit et veut que B et C lisent les mêmes octets. Il ajoute **un** droit s’il passe la main, **deux** s’il continue à lire lui aussi. Il les réserve avant le premier envoi. Voici le cas où A a fini, y compris si une file est pleine.

```java
if (!frame.retainOwnedReference()) {
    frame.releaseReference();
    return;
}
int pending = 2;
try {
    if (inboxB.offer(frame)) pending--;
    if (inboxC.offer(frame)) pending--;
} finally {
    while (pending-- > 0) frame.releaseReference();
}
```

Chaque insertion réussie confie un droit à son destinataire. Chaque lecteur le rend après son dernier accès. Pour N destinataires et un expéditeur qui a fini, `retainOwnedReferences(N - 1)` ajoute tous les droits supplémentaires en une opération atomique (N ≥ 1). N’importe quel worker détenteur peut le faire. Si une file est vidée à l’arrêt, celui qui écarte les trames acceptées rend leurs droits. L’exemple exécutable utilise un relais, deux lecteurs et un stock d’une seule trame. [WorkerHandoff.java](examples/WorkerHandoff.java)

## 3. Examiner une capture si elle est encore disponible

Un diagnostic facultatif peut recevoir la référence Java et l’id de capture sans réserver la trame. Son retard dans la file ne bloque alors aucun recyclage. Au moment de lire, il tente de prendre un droit sur cette capture.

```java
boolean inspected = RefTracker.tryUse(frame, captureId, f -> inspect(f.bytes));
```

Le diagnostic peut laisser passer une ancienne capture. En cas de succès, il garde le droit pendant toute la lecture, même si le producteur finit entre-temps. Mémorise l’id à la publication. Le relire sur l’objet au réveil du diagnostic désignerait l’emprunt *actuel*. Choisis des id distincts tant qu’une ancienne demande peut encore arriver. Pour un calcul obligatoire, transmets un droit déjà réservé comme dans les deux premiers exemples.

## Fournir son propre pool

```java
final class Frame extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<Frame> stock;

    Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

    void prepare(String captureId, byte value) {
        Arrays.fill(bytes, value);
        id = captureId;
    }

    @Override protected void release() { stock.add(this); }
}
```

Crée les trames une fois. À l’emprunt, le producteur possède un droit. Il initialise le contenu et l’id, puis publie la trame à travers un canal thread-safe. Dans `release()`, efface si nécessaire les références aux données précédentes **avant** de remettre la trame dans le stock. Un autre emprunt peut démarrer dès sa remise. Le stock d’exemple doit pouvoir accueillir toutes ses trames. Quand il est vide, c’est à l’application de choisir entre attendre et refuser du travail. Le comptage protège la durée d’utilisation. Des écritures concurrentes dans la trame nécessitent leur propre synchronisation.

## API

[Source Java et Javadoc](src/main/java/reftracker/RefTracker.java)

| Membre | Contrat |
|---|---|
| `protected RefTracker()`, `protected volatile String id` | Un droit initial. La sous-classe attribue un id d’emprunt non nul avant publication. Le tracker l’efface avant le recyclage. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Conserver son droit pendant tout l’appel. Un succès ajoute un ou n droits. Un refus n’en ajoute aucun. Zéro réussit sans rien changer. Un n négatif lève une exception. Chaque appelant concurrent doit détenir son propre droit. |
| `releaseReference()` | Rendre exactement une fois un droit détenu. Le thread qui rend le dernier exécute `release()`. |
| `releaseReference(String id)` | Même condition de possession. Un autre id laisse le compte inchangé. Null signifie une restitution inconditionnelle. Un deuxième retour pour le même emprunt risque de consommer le droit d’un autre. |
| `acquireReference(String id)` | Tenter de prendre un droit pour cet emprunt depuis une référence Java potentiellement périmée. Renvoie false si l’id diffère, si l’emprunt se termine ou si la limite d’admission est atteinte. Null est invalide. |
| `RefTracker.tryUse(item, id, action)` | En cas de succès, exécuter l’action sur le thread appelant et rendre le droit, même si l’action lève une exception. Renvoie false si la prise échoue. |
| `RefTracker.tryBorrow(item, id)` | Fournir un `Borrow<T>` local au thread, ou null. `get()` exige un emprunt ouvert sur son thread. `close()` le rend une fois, même après plusieurs appels. |
| `protected abstract void release()` | Implémenter le nettoyage et le retour au pool. Le callback peut déclencher immédiatement un nouvel emprunt. |

```java
try (var borrow = RefTracker.tryBorrow(frame, captureId)) {
    if (borrow != null) inspect(borrow.get().bytes);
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

![Débit des tâches asynchrones terminées](docs/charts/slow-throughput-fr.svg)

À **1 Mio par trame**, RefTracker termine **2 388 messages/s**, Netty **2 408**, Disruptor copiant vers un tampon préalloué **2 402**, Disruptor allouant une copie neuve **2 346**, et les objets neufs partagés via le GC **2 321**. À cette taille, le sens de chaque écart avec RefTracker a changé selon la ronde. RefTracker et Netty évitent tous deux de copier la trame entière et d’allouer un autre tableau. Au débit mesuré, la copie neuve duplique environ 2,3 Gio de données par seconde. Le témoin GC évite lui aussi la copie, mais alloue un tableau neuf à chaque publication.

![Écarts mesurés sur les grandes trames et dispersion par ronde](docs/charts/slow-large-fr.svg)

**Pour la mémoire, la différence vient des tableaux qui restent vivants.** À 1 Mio avec 16 tâches en attente, RefTracker et Netty occupent environ 34 Mio de tas Java, contre 42 Mio pour les deux variantes à copie. Après restitution, RefTracker conserve 33,7 Mio pour réemploi et le témoin GC redescend à 1,7 Mio. Au même instant, leurs processus occupent environ 77 et 119 Mio de RAM résidente respectivement. Ce sont deux mesures différentes sur les mêmes JVM.

Mesures sur MacBook Air M2 (4 cœurs performance + 4 efficacité, 16 Gio), macOS arm64, HotSpot 27.0.1.1 et G1. **12 tailles de 64 octets à 1 Mio**, quatre JVM de débit indépendantes par taille et par mode. Les tableaux précisent le coût d’allocation et distinguent la copie neuve de la copie préallouée. [Résultats, protocole et reproduction](docs/async-handoff.fr.md)

Pour une **diffusion fixe** où les lecteurs finissent dans l’anneau, Disruptor peut réutiliser directement ses cases. L’essai antérieur à trois lecteurs mesurait, à 64 octets, 9,20 M messages/s pour l’anneau seul, 6,11 M/s avec RefTracker et 9,04 M/s pour les trames neuves confiées au GC. [Benchmark à destinataires fixes](docs/benchmarks.fr.md)

## Compiler et vérifier

Java 21 ou ultérieur. La bibliothèque n’a aucune dépendance d’exécution. Maven produit le JAR. Le JDK seul suffit pour compiler la classe et l’exemple.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

Le script vérifie la Javadoc, l’exemple, l’équivalence du bytecode avec la version mesurée et les entrelacements concurrents sur la classe publiée. Définir `JAVA_HOME` vers un JDK complet et installer Python 3.9+.

```sh
sh scripts/check.sh
```

Pour générer la documentation HTML de l’API, exécuter `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Le nombre d’étapes atomiques propres au protocole est borné si chaque primitive atomique est bornée (protocole *wait-free* dans ce modèle). Un ajout de plusieurs droits utilise une seule lecture-modification-écriture. Une restitution en utilise au plus trois. Le délai réel dépend aussi de la JVM, de la comparaison des id, des allocations éventuelles, du callback et du pool. Lean vérifie les bornes du compteur, les débordements, l’admission et le recyclage dans des modèles. La correspondance avec le Java et son modèle mémoire reste revue manuellement. Sur JDK 21 et 27, une mesure séparée a observé zéro octet alloué pour 50 000 publications et 150 000 restitutions directes après échauffement. [Preuves et vérifications](docs/verification.md)

[Licence MIT](LICENSE)
