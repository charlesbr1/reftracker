# From the compiled tracker to Lean

[Français](#du-tracker-compilé-à-lean)

The verifier recompiles the published Java source and checks properties of the resulting implementation. Its strongest concurrency result addresses a specific race. A thread validates an old checkout id and pauses immediately before adding its right. If the last owner rearms the **same counter cell**, the paused thread's addition must precede the rearm in synchronization order, under the history and client assumptions below.

| Property | What the checker establishes |
| --- | --- |
| Id comparison | The lifted comparison always returns a Boolean. It succeeds exactly for the live typed key, including numeric zero and every other 64-bit pattern. Text equality represents Java UTF-16 content equality. |
| Batch retain | A negative count takes the exception path, zero succeeds without an update, and an admitted positive count credits exactly twice its value to the captured cell's raw word. The proof allows other batches to commit between admission and addition, including across the sign bit. |
| Probe and final return | The probe balances its pin, rechecks the cell and key before crediting, and marks a revival from zero. A successful retirement takes either the read-only sole-holder shortcut or a winning close CAS. After a CAS win, the pin sample selects an in-place rearm or installation of the captured successor. |
| Sole unkeyed return | Replay certifies the complete shortcut path, including its return value, all five guard observations, and the absence of writes or calls. Independent evaluation requires one right, a null text key, a zero numeric word with the numeric-zero marker clear, and zero pins. The raw word already encodes the next initial right. |
| Scoped API | The checked paths include publication of the handle's owner, same-thread access, clearing before release, callback failure, and the release attempt if handle allocation fails. These are local control-flow and operand checks. |
| Progress | The internal call graph has decreasing ranks and forward-only paths. The direct batch retain uses at most **one** atomic read-modify-write (RMW), a return at most **three**, and a lookup at most **five** including optional standby installation. A scoped use has a bound of **eight** for tracking. Plain volatile accesses and application calls are outside these counts. |

[Value and reuse theorems](Refinement.lean) · [Pin history](Pins.lean) · [Method contracts](Contracts.lean) · [Composed operation bounds](Progress.lean)

### What crosses the Java boundary

1. Compile the production source with `javac --release 21 -g:none`. Read the resolved instructions, descriptors, exception tables and field declarations with `javap`.
2. Generate guarded traces for the 26 concrete methods and constructors of `RefTracker`, `Cell` and `Borrow`. Check the class initializer separately for the three VarHandle targets and its reflective failure handler. A new concrete method outside the inventory fails the build.
3. Replay the instruction streams with a second operand-stack interpreter written in Lean. For each method the kernel checks equality of the entire list of symbolic paths, including the selected exceptional edges. A path can contain incompatible observations. Properties proved for every path also hold for any feasible subset.
4. Evaluate the key-comparison and batch-retain traces independently in Lean. For every input exactly one path is feasible, and its result agrees with the emitted value-level function used by the model proofs. Also evaluate the certified sole-return path and characterize exactly the observations that enable it. For concurrent reuse, connect specific branch outcomes, volatile accesses and RMWs to the ordering and pin-accounting theorems. The guarded paths and all Lean inputs are regenerated in a fresh directory on every run.

[Instruction semantics](JvmPaths.lean) · [Disassembly reader](lift.py) · [Independent value interpreter](Values.lean) · [Volatile read semantics](Volatile.lean)

### Scope of the guarantee

The **whole-program refinement under the Java Memory Model is open**. In particular, a proof still has to construct the key, rights, pin and successor histories jointly from *every* legal Java execution. The old-probe theorem assumes a synchronization-order embedding, the observed active key and pin sample, one timeline of pin operations on the same cell, and no reissue of an id that a delayed request can still name. It derives the distinguished probe's contribution at the sample from that timeline. The volatile-read theorem builds the key history from the single field read by that query, using its preceding source write and the absence of an intervening write. [JLS §17.4.7](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.7) A local winning CAS alone does not establish uniqueness of the application's callback across all histories.

For the read-only shortcut, the retiring caller still owns its right during the observations. The distinct-right rule excludes another owner once the volatile count is one. The three key fields are separate observations of that stable checkout. An unkeyed checkout admits no matching checked acquisition. The earlier reuse proof covers admitted probes from older keyed checkouts. A stale probe that pins after the zero-pin observation still has to revalidate the key. The sole-right volatile read observes the preceding write under synchronization-order consistency. Earlier owners publish their effects through the same counter, and the application publishes the ready instance back to the pool after the read. This use of Java synchronization and of the client's safe publication remains outside the instruction replay. The abstract shortcut theorem connects its observed guards to exclusive ownership and the ready raw word. [Shortcut and observation theorems](Values.lean) · [JLS §17.4.5](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.5)

The trusted boundary includes the compiler and disassembler, the extraction of instructions and method inputs, the specified JVM/JDK operations, and the Lean kernel. The replay interpreter formalizes the JVM subset and exception behavior used here. It assumes successful linking and class initialization for calls, well-typed VarHandles, and ordinary execution. Specified callback and allocation failure paths are included. Arbitrary asynchronous VM failure is outside the model. One concrete boundary is a winning retirement followed by a call to the application’s `release()`. The checker exhibits the compiled path on which that invocation fails. Even a conforming JVM may throw `StackOverflowError` before transferring control to the callback body. Completion of the pool return therefore needs a progress assumption about that call. [JLS §15.12.4.5](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.12.4.5)

String values in the model denote equivalence classes of Java code-unit sequences, including sequences with unpaired surrogates.

The client must hold a distinct right for each concurrent retaining caller, return it exactly once, publish the instance safely, and keep its id stable until retirement. The abstract `release()` callback belongs to the client. The progress bound gives algorithmic wait-freedom when the counted primitives and other local steps complete in bounded work for the given input. The JDK supplies atomicity and memory effects, without a worst-case latency bound for a thread, allocation or a user callback. [JVM instructions](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-6.html) · [JMM synchronization order](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.4) · [VarHandle contract](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/invoke/VarHandle.html)

### Reproduce

Use a full JDK 21 or later, Python 3.10+ and Lean 4.8.0. From the repository root:

```sh
export JAVA_HOME=/path/to/jdk
export LEAN=/path/to/lean-4.8.0/bin/lean
sh research/bridge/verify.sh --mutations
```

The mutation check compiles five independently changed Java sources. It requires the generated Lean input to compile, then checks that the intended theorem fails for each change. The changes accept unequal numeric ids, credit three raw units per right, rearm a pinned cell, omit the revival mark, or permit the no-write return with an active numeric-zero key. [Mutation checks](mutations.py)

## Du tracker compilé à Lean

Le scénario central est celui d’un thread qui valide un ancien id puis s’arrête juste avant d’ajouter son droit. Si le dernier propriétaire réarme **la même cellule de compteur**, Lean démontre, sous les hypothèses d’historique précisées ci-dessus, que l’addition associée à l’ancien id précède ce réarmement. La preuve autorise des opérations d’autres threads entre les deux instructions.

À chaque vérification, le Java publié est recompilé. Un interpréteur Lean rejoue le bytecode désassemblé des 26 méthodes concrètes et constructeurs. Pour la comparaison des id et le partage par lots, un second contrôle évalue aussi les opérandes et démontre l’unicité du résultat pour chaque entrée. L’initialiseur statique est contrôlé séparément. Les propriétés portent notamment sur les id texte et numériques, le crédit d’un lot malgré les opérations intercalées, le retour de la dernière référence et les chemins d’exception des emprunts. Pour la gestion des droits, les bornes sont d’une opération atomique de lecture-modification-écriture pour partager un lot, de trois pour restituer un droit et de cinq pour une prise par id, installation éventuelle de la cellule de secours comprise.

Le raccourci de restitution sans écriture fait aussi l’objet d’un contrôle du chemin compilé et d’une évaluation indépendante. Il exige un seul droit, aucun id texte ni numérique (y compris zéro) et un mot de sondes nul. Le mot des droits est déjà prêt pour le prochain emprunt. Le dernier détenteur conserve son droit pendant les lectures de garde. Les trois champs d’id sont observés au cours d’un même emprunt stable. La lecture volatile du compteur observe l’écriture précédente selon l’ordre de synchronisation. La remise au pool par l’application assure la publication vers le prochain emprunteur.

**La certification complète selon le modèle mémoire Java reste ouverte.** Il faut encore démontrer que toute exécution légale produit ensemble les historiques de droits, d’identifiants, de sondes et de cellules utilisés par les théorèmes. La preuve de la prise retardée construit l’historique de l’id à partir du seul champ volatile lu par la requête. Le désassembleur, la lecture de ses sorties et la sémantique choisie pour les opérations du JDK font partie des hypothèses. L’appelant doit publier correctement l’instance, détenir et restituer chaque droit selon le contrat et choisir un id frais tant qu’une demande ancienne peut le citer. Par exemple, après l’élection du dernier retour, la spécification autorise une `StackOverflowError` à l’appel de `release()`, avant l’entrée dans son corps. Le retour effectif de l’instance au pool dépend donc aussi de cet appel. La commande ci-dessus reproduit également les cinq modifications volontairement fautives rejetées par les preuves.
