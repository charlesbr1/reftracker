# Verification / Vérification

### English

`sh scripts/check.sh` verifies the public source on a full JDK 21+. It compiles the historical benchmark input into the same package, strips debug information during compilation and compares all three class files byte for byte. It validates the public Javadoc and checks every Java snippet in both READMEs against the example it compiles and runs. The example exercises partial delivery, reader failure, and a frame held out of the pool until the second reader returns. The JDI fixtures then suspend real threads in the public class at counter updates and across reuse of a physical cell.

The Java runs cover safe publication, stale ids across 100 checkouts, simultaneous ownership, the last callback, reentrant reuse, bulk admission, signed counter boundaries and allocation failure. The allocation probe measures all four participating threads with escape analysis disabled. Synthetic boundary fixtures exercise states that would require billions of real threads. Those population sizes were verified algebraically.

Lean 4.8 proves invariants of abstract models for 64-bit rights, pins, delayed admissions, zero revival, detachment and in-place rearming. Two bounded searches covered 12,343 states and 41,045 transitions. All five intentionally faulty variants produced counterexamples. Relating those events to Java volatile and VarHandle operations remains a manual argument. The contract assumes one return per right, safe publication and distinct ids for overlapping requests.

### Français

`sh scripts/check.sh` vérifie la classe publique avec un JDK complet 21+. Il recompile la source historique dans le même package, sans informations de débogage, puis compare les trois fichiers de classe octet par octet. Il contrôle la Javadoc et compare chaque extrait Java des deux README à l’exemple qu’il compile et exécute. Cet exemple couvre un envoi partiel, un lecteur qui lève une exception et une trame maintenue hors du pool jusqu’au second retour. Les sondes JDI suspendent de vrais threads pendant des mises à jour du compteur et à travers le réemploi d’une cellule physique.

Les essais Java couvrent la publication, les anciens id à travers 100 emprunts, les utilisateurs simultanés, le dernier retour, la réentrée, l’admission de lots, la frontière du signe et l’échec d’une allocation. La mesure d’allocation porte sur les quatre threads participants, analyse d’échappement désactivée. Les frontières qui exigeraient des milliards de threads sont testées par injection d’états numériques et étudiées algébriquement.

Lean 4.8 démontre des invariants de modèles abstraits pour les compteurs sur 64 bits, les acquisitions différées, la réactivation du zéro, le détachement et le réarmement sur place. Deux explorations bornées ont parcouru 12 343 états et 41 045 transitions. Les cinq versions volontairement incorrectes ont produit un contre-exemple. La correspondance avec les opérations volatiles et VarHandle du Java reste argumentée manuellement. Le contrat exige une restitution par droit, une publication sûre et des id distincts tant que deux demandes peuvent se recouvrir.

### Reproduce / Reproduire

```sh
export LEAN=/absolute/path/to/lean
sh research/preuve/verification.sh
sh research/validation/verifier-modeles.sh
sh research/ordre/verifier.sh
```

[Rights and overflow](../research/preuve/Hypotheses.txt) · [Java and model coverage](../research/validation/Lire.txt) · [Retirement and reuse](../research/ordre/Lire.txt) · [Java Memory Model](https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html#jls-17.4)
