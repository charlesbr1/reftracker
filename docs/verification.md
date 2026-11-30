# Verification / Vérification

### English

`sh scripts/check.sh` verifies the public source on a full JDK 21+. It compiles a text-only client against the frozen API, then runs that binary against the current tracker. The internal cell and scoped handle class files also match the historical versions byte for byte when compiled without debug information. It validates the public Javadoc and checks every Java snippet in both READMEs against the example it compiles and runs. The example exercises partial delivery, reader failure, and a frame held out of the pool until the second reader returns. The JDI fixtures then suspend real threads in the public class at counter updates and across reuse of a physical cell.

The Java runs cover safe publication, stale ids across 100 checkouts, simultaneous ownership, the last callback, reentrant reuse, bulk admission, signed counter boundaries and allocation failure. The allocation probe measures all four participating threads with escape analysis disabled. During validation of the numeric overload, one JDK 21 run reported 176 extra bytes on one reader over the full 50,000-message sample. Standalone reruns on JDK 21 and 27 measured zero on every participating thread. These are thread-wide counters. The isolated allocation was not attributed to a particular instruction. Synthetic boundary fixtures exercise states that would require billions of real threads. Those population sizes were verified algebraically.

Lean 4.8 proves invariants of abstract models for 64-bit rights, pins, delayed admissions, zero revival, detachment and in-place rearming. Two bounded searches covered 12,343 states and 41,045 transitions. All five intentionally faulty variants produced counterexamples. Relating those events to Java volatile and VarHandle operations remains a manual argument. The contract assumes one return per right, safe publication and distinct ids for overlapping requests.

For checkout keys, the producer chooses one representation once per checkout. A query reads one volatile field determined by its own argument: the text, the nonzero number, or the zero-presence bit. Retirement invalidates the active field before sampling pins or rearming. Both checks in the common acquisition routine use the same predicate. Lean proves that this encoding accepts exactly the live typed key for every 64-bit value. JDI pauses both types of lookup before pinning, after pinning and after validation across 100 mixed-type reuses. The Java-to-model correspondence is reviewed manually. [Key representation theorem](../research/ordre/CheckoutKey.lean) · [Java boundary tests](../research/validation/NumericCheckout.java)

### Français

`sh scripts/check.sh` vérifie la classe publique avec un JDK complet 21+. Il compile un ancien client texte contre l’API historique, puis exécute ce binaire avec la classe actuelle. Sans informations de débogage, les binaires de la cellule interne et du handle restent identiques aux versions historiques. Il contrôle la Javadoc et compare chaque extrait Java des deux README à l’exemple qu’il compile et exécute. Cet exemple couvre un envoi partiel, un lecteur qui lève une exception et une trame maintenue hors du pool jusqu’au second retour. Les sondes JDI suspendent de vrais threads pendant des mises à jour du compteur et à travers le réemploi d’une cellule physique.

Les essais Java couvrent la publication, les anciens id à travers 100 emprunts, les utilisateurs simultanés, le dernier retour, la réentrée, l’admission de lots, la frontière du signe et l’échec d’une allocation. La mesure d’allocation porte sur les quatre threads participants, analyse d’échappement désactivée. Lors de la validation de la surcharge numérique, un essai JDK 21 a relevé 176 octets supplémentaires sur un lecteur pour les 50 000 messages. Les essais isolés sur JDK 21 et 27 ont mesuré zéro sur tous les threads participants. Ces compteurs couvrent le thread entier et ne permettent pas d’attribuer cette allocation ponctuelle à une instruction précise. Les frontières qui exigeraient des milliards de threads sont testées par injection d’états numériques et étudiées algébriquement.

Lean 4.8 démontre des invariants de modèles abstraits pour les compteurs sur 64 bits, les acquisitions différées, la réactivation du zéro, le détachement et le réarmement sur place. Deux explorations bornées ont parcouru 12 343 états et 41 045 transitions. Les cinq versions volontairement incorrectes ont produit un contre-exemple. La correspondance avec les opérations volatiles et VarHandle du Java reste argumentée manuellement. Le contrat exige une restitution par droit, une publication sûre et des id distincts tant que deux demandes peuvent se recouvrir.

Le producteur choisit une seule représentation par emprunt. La clé demandée détermine le seul champ volatile lu par chaque comparaison (texte, nombre non nul ou indicateur de présence de zéro). Le dernier retour invalide le champ actif avant d’examiner le compteur de sondes ou de réarmer la cellule. Les deux contrôles de la prise utilisent le même prédicat. Lean démontre que l’encodage accepte exactement la clé typée vivante pour toutes les valeurs sur 64 bits. Les tests JDI suspendent les prises texte et numériques avant la protection, après la protection et après la validation, puis font alterner les types au fil de 100 réemplois. La correspondance entre Java et le modèle est revue manuellement. [Théorème sur les clés](../research/ordre/CheckoutKey.lean) · [Tests des cas limites](../research/validation/NumericCheckout.java)

### Reproduce / Reproduire

```sh
export LEAN=/absolute/path/to/lean
sh research/preuve/verification.sh
sh research/validation/verifier-modeles.sh
sh research/ordre/verifier.sh
```

[Rights and overflow](../research/preuve/Hypotheses.txt) · [Java and model coverage](../research/validation/Lire.txt) · [Retirement and reuse](../research/ordre/Lire.txt) · [Java Memory Model](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4)
