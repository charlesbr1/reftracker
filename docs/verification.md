# Verification

English · [Français](#français) · [API and examples](../README.md)

## What the Java tests check

- **Shared access.** Two workers receive the same Java instance and the same payload array. The instance stays in use until the last worker returns its right. The tests cover partial delivery and a reader that throws.
- **Safe reuse.** A request for a stale checkout ID is refused even when the same instance is available under another ID. The tests exercise text and numeric IDs, including zero, through 100 reuses. Another test performs 80,000 valid lookups on four platform and four virtual threads.
- **Scoped returns.** Closing a `Borrow` twice leaves other holders’ rights intact. The tests cover reuse, reentrant callbacks, and a callback that throws. JDI also interrupts the close between the two field clears. The handle rejects `get()`. A second close preserves another reader’s right on A, or the first right on B if the callback has already published B and thrown.
- **Allocation.** After warmup, a direct handoff test checks for exactly zero allocated bytes over 50,000 publications and 150,000 returns across its producer and three readers. Another test checks 50,000 numeric lookup and return pairs on one live checkout. Both run with escape analysis disabled. These tests use synchronous C2 compilation. The throughput benchmarks use tiered compilation.

The Java suite also checks Javadoc, both README snippet sets, public binary linkage, signed counter limits and allocation failure. JDI suspends threads at selected bytecode instructions to exercise interleavings against the compiled class. [Java tests](../research/validation)

## What Lean verifies

The Lean model derives a shared heap from the recorded synchronization actions. For a checkout attributed to that trace, it tracks transfers and returns. When those calls complete and all rights are returned, exactly one invocation dispatches the recycle callback. Each dispatch is tied to the winning instruction of the same invocation. An injected VM error after the election and before the callback terminates the caller with zero callback attempts. A throw from inside the callback counts as one attempt.

With a lookup paused after loading the counter cell, the Java tests recycle A and publish B on the same cell. The old A lookup fails. A lookup for B succeeds and delays B’s callback until its right is returned. Cloning a tracker through a `Cloneable` subclass also gives the copy its own counter and clears its key.

The bridge checks the compiled library and tests that deliberate bytecode changes invalidate the corresponding checks. The theorems state the ownership and execution assumptions, including the conditions for attributing an observed call to a checkout. [Theorems, assumptions and reproduction](../research/bridge/README.md)

## Run the checks

With `JAVA_HOME` pointing to a full JDK 21 or later, run `sh scripts/check.sh` from the repository root. The GitHub workflow also builds the JAR, runs the Lean bridge with mutations, and checks the bounded models. [GitHub workflow](../.github/workflows/java.yml)

## Français

[English](#verification) · Français · [API et exemples](../README.fr.md)

### Ce que testent les essais Java

- **Partage.** Deux workers reçoivent la même instance Java et le même tableau de données. L’instance reste en cours d’utilisation jusqu’au retour du dernier droit. Les tests couvrent les envois partiels et l’exception d’un lecteur.
- **Réemploi.** Une demande portant sur un identifiant périmé est refusée même si la même instance est utilisée sous un autre identifiant. Les tests couvrent les identifiants texte et numériques, y compris zéro, sur 100 réemplois. Un autre essai réalise 80 000 prises valides avec quatre threads natifs et quatre threads virtuels.
- **Restitution par scope.** Fermer deux fois le même `Borrow` préserve les droits des autres détenteurs. Les tests couvrent le réemploi, un callback réentrant et un callback qui lève une exception. JDI interrompt aussi la fermeture entre les deux effacements de champs. Le handle refuse ensuite `get()`. Une deuxième fermeture préserve le droit d’un autre lecteur sur A, ou le premier droit de B si le callback a déjà publié B puis levé une exception.
- **Allocations.** Après échauffement, un transfert direct exige exactement zéro octet alloué pendant 50 000 publications et 150 000 retours, sur un producteur et trois lecteurs. Un autre essai couvre 50 000 paires de prise par identifiant numérique et restitution sur un emprunt actif. Ces essais désactivent l’analyse d’échappement et utilisent la compilation C2 synchrone. Les benchmarks de débit utilisent la compilation par niveaux.

La suite Java vérifie aussi la Javadoc, les extraits des deux README, la liaison binaire de l’API, les limites des compteurs signés et l’échec d’allocation. Les tests JDI suspendent des threads sur des instructions choisies pour reproduire des entrelacements réels dans la classe compilée. [Tests Java](../research/validation)

### Ce que vérifie Lean

Le modèle Lean reconstruit un tas partagé à partir des actions de synchronisation observées. Pour un emprunt que la trace permet d’identifier, il suit les transferts et les restitutions. Une fois les appels terminés et tous les droits rendus, un seul appel déclenche le callback de recyclage. Chaque déclenchement correspond à l’instruction gagnante du même appel. Une erreur de la JVM injectée après l’élection et avant le callback termine l’appel avec zéro tentative. Si le callback lui-même lève une exception, la tentative est comptée.

Les essais Java suspendent une prise après le chargement de la cellule, recyclent A et publient B sur la même cellule. L’ancienne demande pour A échoue. Celle pour B réussit et retarde la restitution de B jusqu’au retour de ce droit. Un clone obtenu via une sous-classe `Cloneable` reçoit aussi un compteur indépendant, sans identifiant.

Le pont vérifie la bibliothèque compilée. Des modifications délibérées du bytecode doivent faire échouer les contrôles correspondants. Les théorèmes précisent les hypothèses sur les droits et l’exécution, dont les conditions pour rattacher un appel observé à un emprunt. [Théorèmes, hypothèses et reproduction](../research/bridge/README.md#du-tracker-compilé-à-lean)

### Lancer les vérifications

Avec `JAVA_HOME` pointant vers un JDK complet 21 ou ultérieur, exécuter `sh scripts/check.sh` depuis la racine du dépôt. Le workflow GitHub construit aussi le JAR, exécute le pont Lean avec les mutations et vérifie les modèles bornés. [Workflow GitHub](../.github/workflows/java.yml)
