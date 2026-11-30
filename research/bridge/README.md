# From the compiled tracker to Lean

[Français](#du-tracker-compilé-à-lean)

The kernel checks every concrete production method and reconstructs the physical counter, key, probe and cell histories together for a finite synchronization prefix. The logical interpretation of every legal Java client execution is still an open proof obligation.

| Result | What Lean checks |
| --- | --- |
| Shared memory | From one strict total synchronization order, its consistency with program order, the source write of each volatile read and the strong CAS contract, Lean constructs one trace. Every represented action occurs at its rank. Replaying the writes gives a unique heap for every prefix. Physical locations include object identity. Two cells containing the same word remain distinct. [Synchronization](Synchronization.lean) |
| Delayed credit, same cell | Lean decodes the ticket, pin, seal and unpin operations on that cell from the trace itself. For a call that revalidated the old id, the credit precedes an in-place rearm under the call discipline and id freshness contract. A failed cleanup keeps its pin charged to the acquisition that took it. A subsequent call on the same thread has a different identity. [Probe decoder](ProbeDecoder.lean) · [Ticket accounting](ProbeExecution.lean) · [Ordering theorem](Refinement.lean) |
| Delayed credit or close, distinct cell | Every rights addition, decrement, close CAS and rearm in the lifted probe and return methods uses the cell reference saved by the initial load. Under JVM operand and VarHandle receiver semantics, the action leaves the rights word of every distinct successor unchanged, including when the words have equal values. [Captured receiver](CapturedReceiver.lean) |
| Delayed return, same cell | Lean reconstructs the checkout generation from a stream of enabled ownership commands. It stays equal to the generation at the returning call's load through either winning CAS or the sole-holder shortcut. A CAS sets the captured cell's word to one (closed). The shortcut observes zero pins, leaves the word unchanged and transfers the logical initial right to the next generation. The two internal model steps for this shortcut describe one Java decision. [Return commands](ReturnExecution.lean) · [Closing theorem](CloseRefinement.lean) |
| Keys and batches | Independent evaluation relates key comparison to typed content equality, including numeric zero, and batch retain to its signed argument and 64-bit arithmetic. Other admitted batches can update the word between the admission check and the addition. [Operand evaluation](Values.lean) · [Counter proof](Refinement.lean) |
| Scoped ownership and stock checkout | Replay covers thread affinity, cleanup on handle allocation failure, and the release attempt on callback failure. The producer adapters call the specified queue operation. The allocation policy polls once and calls its supplier only on a miss. The scoped adapter passes the existing right to the handle constructor. [Tracker contracts](Contracts.lean) · [Pool contracts](PoolContracts.lean) |
| Tracking work | Including internal calls, a direct batch retain takes at most one atomic read-modify-write, a return at most three, and a checked acquisition at most seven. The unkeyed sole-holder shortcut takes zero. Scoped use by id takes at most ten. Queue operations, callbacks, allocation and string comparisons have their own costs. A blocking checkout can wait for stock. [Operation bounds](Progress.lean) |

### What remains to be proved

The execution input is a finite prefix of synchronization actions with primitive operations already identified by their physical receivers and operands. Atomic VarHandle operations are indivisible in this input. The proof derives the histories of field values from this input. A general interpreter connecting **every** Java thread's invocation stack and branches to these actions is still missing. In particular:

- For credit, the remaining premises identify the instructions of the two invocations, the nested key read and its outcome, the invalidation of that key, the observed pin sample, and the per-call ticket discipline. The synchronization rules supply the cross-thread order. The client supplies safe publication, a stable key and no reuse of a key while an old request may still name it.
- For closing, the command stream must faithfully describe each actor's actual effects, ownership and interval of execution. The proof constructs the generations from those commands. Deriving all enabled commands, and uniqueness of the recycle callback for every compliant execution, remains open.
- A raw right has no owner tag. For example, if A and B each own one right and A returns twice, the second call can recycle the object while B is using it. Both operations obey the Java memory model. Exactly one return per owned right is an API precondition. A proof for compliant clients must account for transfers and callbacks as well as shared memory.

The trusted inputs include the compiler, disassembler, decoding of the JVM subset, JDK operation contracts and Lean kernel. The replay assumes successful linking, type-correct calls and the selected exception semantics. The post-increment fault has its own handler check. A second failure during cleanup can strand a right or pin. An invocation of the recycle callback can fail before entry, for example with a stack overflow. Algorithmic wait-freedom assumes bounded primitive steps and excludes client work and JVM scheduling. [JLS §17.4.7](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4.7) · [VarHandle](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/invoke/VarHandle.html) · [JLS §15.12.4.5](https://docs.oracle.com/javase/specs/jls/se21/html/jls-15.html#jls-15.12.4.5)

### Reproduce

Use a full JDK 21 or later, Python 3.10+ and Lean 4.8.0. Run from the repository root.

```sh
export JAVA_HOME=/path/to/jdk
export LEAN=/path/to/lean-4.8.0/bin/lean
sh research/bridge/verify.sh --mutations
sh scripts/check.sh
```

The verifier compiles all production sources with `--release 21 -g:none`. It checks the emitted class inventory, the four VarHandle bindings, and independently replays the symbolic paths of 32 methods and constructors across four classes. The cell's static initializer is checked separately. Eight Java mutations must compile and fail in their designated Lean declarations, including a late reload of the current cell and a change from polling stock to removing its head. The Java suite injects a fault immediately after the pin increment, interrupts cleanup in delayed credit and close scenarios, and races for the last lifetime ticket. Counter-limit tests seed the counters before running real operations. [Bytecode replay](JvmPaths.lean) · [Mutation tests](mutations.py) · [JDI scenarios](../validation/ExceptionalPins.java)

## Du tracker compilé à Lean

Lean reconstruit un état physique commun à chaque préfixe fini des actions de synchronisation modélisées. Le mot des droits, les trois représentations d’id, les tickets, les sondes et les références vers les cellules proviennent de la même exécution. À chaque lecture, le modèle utilise l’écriture source définie par l’ordre de synchronisation. L’identité de la cellule fait partie de l’adresse. [Historique physique](Synchronization.lean)

- **Crédit retardé.** Sur la même cellule, un crédit qui a validé l’ancien id précède le réarmement sur place, sous les hypothèses d’association aux appels, de discipline des tickets et de fraîcheur de l’id. Le décodeur produit les événements de sonde à partir des lectures et écritures physiques. Une sonde dont le nettoyage échoue reste imputée à son appel. Si la cellule change, le crédit et le CAS de fermeture utilisent la référence sauvegardée par l’appel. Le compteur du successeur reste intact à cette instruction. [Crédit](Refinement.lean) · [Cellule capturée](CapturedReceiver.lean)
- **Fermeture retardée.** À partir de commandes de propriété valides, Lean reconstruit la génération et montre que les deux CAS gagnants et le raccourci du dernier propriétaire sans id concernent l’emprunt capturé. Ce raccourci laisse le compteur physique intact et prépare logiquement le droit initial de l’emprunt suivant. [Fermeture](CloseRefinement.lean)
- **API et progression.** Le contrôle couvre les 32 méthodes concrètes et constructeurs de quatre classes, y compris les politiques de stock de `PoolCheckout`. Le partage par lot coûte au plus une opération atomique de lecture-modification-écriture, le retour trois et la prise par id sept. Un emprunt sur une file vide peut attendre. La JVM, les callbacks et le stock déterminent la latence de bout en bout. [Adaptateurs du pool](PoolContracts.lean) · [Bornes](Progress.lean)

**La preuve universelle pour tout client conforme reste ouverte.** Il manque l’interprétation de l’ensemble des appels Java qui dérive leurs commandes de propriété, leur association exacte aux instructions et l’unicité du callback. Le contrat exige une publication sûre, un id stable et distinct tant qu’une requête peut encore le citer, et une restitution par droit. Si A et B détiennent chacun un droit, deux restitutions par A peuvent recycler l’instance pendant que B l’utilise. Le modèle mémoire Java autorise cette séquence. Les scénarios JDI vérifient des interruptions précises, dont une faute injectée juste après l’incrément. Une défaillance durant le nettoyage peut laisser une sonde en place. Les commandes ci-dessus reproduisent les preuves, les huit mutations et les essais Java.
