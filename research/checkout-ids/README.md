# Checkout IDs

English · [Français](#identifiants-demprunt)

The public API accepts a `String` or a primitive `long` for checked acquisition. A numeric lookup compares the primitive value directly. Passing or sharing an already-owned instance needs no ID.

## Cost of a successful lookup

Each JMH reader acquires and returns a right on the same live checkout. The fixture publishes the ID before timing and keeps an initial right until teardown. The ID represents an 18-digit number. The public API measurements cover a reused string, an equal string with separate backing storage, a decimal string formatted at each call, and a primitive `long`.

The Mac mini M4 results report aggregate pairs per second and allocated bytes per pair with one or three readers. Each case uses four independent JVMs, a fixed 128 MiB G1 heap, three 250 ms warmups and four 300 ms measurements per fork. Reported allocation includes amortized JMH activity. [M4 results and raw data](../../docs/benchmarks-m4.md#checkout-id-lookup) · [JMH fixture](CheckoutIds.java)

## Key equality and reuse

The overloads use the same pin, validation and return protocol. Numeric equality is a primitive comparison. Text equality uses the final JDK class `String`. An arbitrary user-supplied `equals` could block or reenter the tracker during validation. The API keeps that critical region free of user code.

The tracker stores a primitive `long` and a separate presence bit for zero. This lets idle instances reject every key and admits every signed 64-bit value. Retirement invalidates the key before rearming or handing the object back. A query that passes the first ID check rechecks the same volatile field under its pin before adding a right. Keep checkout keys distinct on an instance as long as delayed requests might still arrive, including across counter wraparound. [Verification](../../docs/verification.md)

## Identifiants d’emprunt

L’API accepte une `String` ou un `long` primitif. Une prise par identifiant numérique compare directement la valeur primitive. Une prise par identifiant texte utilise `String.equals`. Un droit déjà détenu se transmet directement.

Chaque lecteur JMH prend et rend un droit sur le même emprunt. Le banc publie l’identifiant avant la mesure et conserve le droit initial jusqu’à la fin de l’essai. Les cas étudiés dans l’API publique utilisent une chaîne réutilisée, une chaîne de contenu égal avec son propre stockage, une conversion décimale à chaque appel ou un `long` primitif.

Les résultats sur Mac mini M4 donnent le débit total des paires prise et restitution ainsi que les octets alloués par paire, avec un ou trois lecteurs. Chaque cas utilise quatre JVM indépendantes, un tas G1 fixe de 128 Mio, trois échauffements de 250 ms et quatre mesures de 300 ms par JVM. L’allocation mesurée inclut l’activité amortie de JMH. [Résultats M4 et données brutes](../../docs/benchmarks-m4.fr.md#recherche-par-identifiant-demprunt) · [Banc JMH](CheckoutIds.java)

Le tracker accepte tous les `long` signés. Un indicateur distinct représente la présence de zéro pour qu’une instance inactive refuse toute clé. La restitution finale invalide la clé avant le réemploi. Une demande dont le premier contrôle réussit relit le même champ volatile sous la protection de sa sonde avant de prendre un droit. Choisir des clés distinctes tant qu’une demande retardée peut encore viser un emprunt. [Vérification](../../docs/verification.md)
