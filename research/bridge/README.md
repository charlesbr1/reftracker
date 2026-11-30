# From the compiled tracker to Lean

[Français](#du-tracker-compilé-à-lean)

The verifier recompiles the published Java source and checks properties of the resulting implementation. Its strongest concurrency result addresses a specific race. A thread validates an old checkout id and pauses immediately before adding its right. If the last owner rearms the **same counter cell**, the paused thread's addition must precede the rearm in synchronization order, under the history and client assumptions below.

| Property | What the checker establishes |
| --- | --- |
| Id comparison | The lifted comparison always returns a Boolean. It succeeds exactly for the live typed key, including numeric zero and every other 64-bit pattern. Text equality represents Java UTF-16 content equality. |
| Batch retain | A negative count takes the exception path, zero succeeds without an update, and an admitted positive count credits exactly twice its value to the captured cell's raw word. The proof allows other batches to commit between admission and addition, including across the sign bit. |
| Probe and final return | On the checked paths the probe balances its pin, rechecks the cell and key before crediting, and marks a revival from zero. Every successful retirement follows a winning close CAS. The pin sample selects either an in-place rearm or installation of the captured successor. |
| Scoped API | The checked paths include publication of the handle's owner, same-thread access, clearing before release, callback failure, and the release attempt if handle allocation fails. These are local control-flow and operand checks. |
| Progress | The internal call graph has decreasing ranks and forward-only paths. The direct batch retain uses at most **one** atomic read-modify-write (RMW), a return at most **three**, and a lookup at most **seven** including the lifetime ticket, optional seal and standby installation. A scoped use has a bound of **ten** for tracking. Plain volatile accesses and application calls are outside these counts. |

[Value and reuse theorems](Refinement.lean) · [Pin history](Pins.lean) · [Method contracts](Contracts.lean) · [Composed operation bounds](Progress.lean)

### A delayed operation on checkout A while checkout B is active

| Case | Reproduction and proof |
| --- | --- |
| Error after the pin | A JDI test injects a preallocated `InternalError` at the first bytecode instruction after the completed increment. The compiled exception table takes it to the decrement. The generated `postPinCleanup` theorem checks one decrement on the captured cell followed by propagation of that same error, assuming cleanup runs to completion. |
| Delayed credit | `credit_before_joint_rearm` proves that an addition validated against A precedes in-place rearming of that physical cell. The key read, key clear and pin sample share a synchronization order. The ticket ledger permits abandoned cleanups. With detachment, the pending addition targets A’s old, closed counter. |
| Delayed close | `pending_origin` tracks the generation captured with a right, including the interval after its owner subtracts the last right and before it tries the zero CAS. `closing_origin` connects both winning CAS sites in the compiled method to that generation under the event bindings. |

The ticket gate admits at most 2⁶² probes over a cell’s lifetime. The preliminary read bounds concurrent increments that can pass the threshold, using at most one prechecked call per live Java thread. The low 63 bits of the pin word therefore have room even if cleanup failures strand pins. The normally completing final ticket seals the cell for replacement. A fourth JDI test pauses a caller after its preliminary read. When another caller takes the last ticket, the delayed increment is rejected. A failure inside cleanup can still strand a pin or a right. The tests seed the final counter values by reflection, then execute the actual Java operations. No run performs 2⁶² acquisitions. [Fault injection](../validation/ExceptionalPins.java) · [Lifetime budget](ProbeBudget.lean) · [Credit proof](Refinement.lean) · [Closing proof](CloseRefinement.lean)

### What crosses the Java boundary

1. Compile the production source with `javac --release 21 -g:none`. Read the resolved instructions, descriptors, exception tables and field declarations with `javap`.
2. Generate guarded traces for the 27 concrete methods and constructors of `RefTracker`, `Cell` and `Borrow`. Check the class initializer separately for the four VarHandle targets and its reflective failure handler. A new concrete method outside the inventory fails the build.
3. Replay the instruction streams with a second operand-stack interpreter written in Lean. For each method the kernel checks equality of the entire list of symbolic paths, including the selected exceptional edges. A path can contain incompatible observations. Properties proved for every path also hold for any feasible subset.
4. Evaluate the key-comparison and batch-retain traces independently in Lean. For every input exactly one path is feasible, and its result agrees with the emitted value-level function used by the model proofs. For concurrent reuse, connect specific branch outcomes, volatile accesses and RMWs to the ordering and pin-accounting theorems. The guarded paths and all Lean inputs are regenerated in a fresh directory on every run.

[Instruction semantics](JvmPaths.lean) · [Disassembly reader](lift.py) · [Independent value interpreter](Values.lean) · [Volatile read semantics](Volatile.lean)

### Scope of the guarantee

The **whole-program refinement under the Java Memory Model is open**. In particular, a proof still has to construct the key, rights, pin and successor histories jointly from *every* legal Java execution. The old-probe theorem assumes a synchronization-order embedding, the observed active key and pin sample, one timeline of pin operations on the same cell, and no reissue of an id that a delayed request can still name. It derives the distinguished probe's contribution at the sample from that timeline. The volatile-read theorem builds the key history from the single field read by that query, using its preceding source write and the absence of an intervening write. [JLS §17.4.7](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.7) A local winning CAS alone does not establish uniqueness of the application's callback across all histories.

The trusted boundary includes the compiler and disassembler, the extraction of instructions and method inputs, the specified JVM/JDK operations, and the Lean kernel. The replay interpreter formalizes the JVM subset and exception behavior used here. It assumes successful linking and class initialization for calls, well-typed VarHandles, and ordinary execution. Specified callback and allocation failure paths are included. The replay covers the specified post-pin injection separately. Arbitrary asynchronous failures at every instruction, including within JDK primitives or during cleanup, remain outside the complete execution model. One concrete boundary is a winning retirement followed by a call to the application’s `release()`. The checker exhibits the compiled path on which that invocation fails. Even a conforming JVM may throw `StackOverflowError` before transferring control to the callback body. Completion of the pool return therefore needs a progress assumption about that call. [JLS §15.12.4.5](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.12.4.5)

String values in the model denote equivalence classes of Java code-unit sequences, including sequences with unpaired surrogates.

The client must hold a distinct right for each concurrent retaining caller, return it exactly once, publish the instance safely, and keep its id stable until retirement. The abstract `release()` callback belongs to the client. The progress bound gives algorithmic wait-freedom when the counted primitives and other local steps complete in bounded work for the given input. The JDK supplies atomicity and memory effects, without a worst-case latency bound for a thread, allocation or a user callback. [JVM instructions](https://docs.oracle.com/javase/specs/jvms/se21/html/jvms-6.html) · [JMM synchronization order](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.4) · [VarHandle contract](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/invoke/VarHandle.html)

### Reproduce

Use a full JDK 21 or later, Python 3.10+ and Lean 4.8.0. From the repository root:

```sh
export JAVA_HOME=/path/to/jdk
export LEAN=/path/to/lean-4.8.0/bin/lean
sh research/bridge/verify.sh --mutations
```

The mutation check compiles five independently changed Java sources. It requires the generated Lean input to compile, then checks that the intended theorem fails for each change. The changes accept unequal numeric ids, credit three raw units per right, rearm a pinned cell, grant an expired probe ticket, or omit the revival mark. [Mutation checks](mutations.py)

## Du tracker compilé à Lean

Le scénario central est celui d’un thread qui valide un ancien id puis s’arrête juste avant d’ajouter son droit. Si le dernier propriétaire réarme **la même cellule de compteur**, Lean démontre, sous les hypothèses d’historique précisées ci-dessus, que l’addition associée à l’ancien id précède ce réarmement. La preuve autorise des opérations d’autres threads entre les deux instructions.

À chaque vérification, le Java publié est recompilé. Un interpréteur Lean rejoue le bytecode désassemblé des 27 méthodes concrètes et constructeurs. Pour la comparaison des id et le partage par lots, un second contrôle évalue aussi les opérandes et démontre l’unicité du résultat pour chaque entrée. L’initialiseur statique est contrôlé séparément. Les propriétés portent notamment sur les id texte et numériques, le crédit d’un lot malgré les opérations intercalées, le retour de la dernière référence et les chemins d’exception des emprunts. Pour la gestion des droits, les bornes sont d’une opération atomique de lecture-modification-écriture pour partager un lot, de trois pour restituer un droit et de sept pour une prise par id, installation éventuelle de la cellule de secours comprise.

**La certification complète selon le modèle mémoire Java reste ouverte.** Il faut encore démontrer que toute exécution légale produit ensemble les historiques de droits, d’identifiants, de sondes et de cellules utilisés par les théorèmes. La preuve de la prise retardée construit l’historique de l’id à partir du seul champ volatile lu par la requête. Le désassembleur, la lecture de ses sorties et la sémantique choisie pour les opérations du JDK font partie des hypothèses. L’appelant doit publier correctement l’instance, détenir et restituer chaque droit selon le contrat et choisir un id frais tant qu’une demande ancienne peut le citer. Par exemple, après l’élection du dernier retour, la spécification autorise une `StackOverflowError` à l’appel de `release()`, avant l’entrée dans son corps. Le retour effectif de l’instance au pool dépend donc aussi de cet appel. La commande ci-dessus reproduit également les cinq modifications volontairement fautives rejetées par les preuves.


Les trois rejouages injectent une erreur après l’incrément, puis retardent respectivement le crédit et la fermeture de A pendant le passage à B. Les deux derniers initialisent les compteurs près de la limite de 2⁶² et interrompent le nettoyage d’une autre sonde. La preuve du crédit ordonne l’addition de A avant tout réarmement sur place de la cellule sous les hypothèses d’historique. Pour la fermeture, Lean conserve la génération du droit pendant toute la restitution, y compris après le décrément à zéro. Le lien avec les deux CAS gagnants suppose que les événements de cette invocation correspondent aux transitions du modèle. [Budget de sondes](ProbeBudget.lean) · [Restitution retardée](CloseRefinement.lean) · [Rejouages Java](../validation/ExceptionalPins.java)
