# Checkout ids

English · [Français](#identifiants-demprunt)

The public API accepts a `String` or a primitive `long` for checked acquisition. Each lookup uses the original typed id, so no decimal conversion, boxing or application-defined comparison is necessary. Passing or sharing an already-owned instance needs no id.

## Cost of a successful lookup

Each JMH reader acquires and returns a right on the same live checkout. An initial right stays held throughout the trial. The id represents an 18-digit number. The string and primitive cases all call the public tracker. The boxed comparison uses a benchmark-only copy of the earlier string-only implementation specialized for `Long`. The test excludes key publication, final recycling, stale lookups, queues and application work.

| Query representation | 1 reader, M pairs/s | 3 readers, total M pairs/s | Allocated B/pair, 1 reader |
|---|---:|---:|---:|
| Existing string, same reference | 59.8 | 14.8 | <0.01 |
| Existing equal string, separate backing array | 58.1 | 15.2 | <0.01 |
| Format the number for each call | 40.4 | 12.6 | 32.0 |
| Primitive `long` | 60.2 | 15.3 | <0.01 |
| Boxed `Long` (experimental baseline) | 60.0 | 15.2 | <0.01 |

MacBook Air M2, 4 performance and 4 efficiency cores, 16 GiB, macOS arm64, HotSpot 27.0.1.1, G1 with a 128 MiB fixed heap, JMH 1.37. Median of four fork means per cell, three 250 ms warmups and four 300 ms measurements per fork. Decimal formatting also allocated about 32 B/pair at three readers. Profiling includes amortized harness activity. The lookup-side temporary box had no measurable per-call allocation here. The stored box was created at setup. [All 40 current forks](public-api.csv) · [Original prototype measurements](forks.csv) · [Benchmark](CheckoutIds.java)

## Key equality and reuse

The overloads use the same pin, validation and return protocol. Numeric equality is a primitive comparison. Text equality uses the final JDK class `String`. An arbitrary user-supplied `equals` could block or reenter the tracker during validation. The API keeps that critical region free of user code.

The public implementation adds a primitive `long` and a boolean to each tracker. A separate presence bit for the value zero lets idle instances reject every key and allows every signed 64-bit value. Retirement invalidates the key before rearming or handing the object back. A query that passes the first id check rechecks the same volatile field under its pin before adding a right. Keep checkout keys distinct on an instance as long as delayed requests might still arrive, including across counter wraparound. [Verification](../../docs/verification.md)

## Identifiants d’emprunt

L’API accepte une `String` ou un `long` primitif. Une clé numérique utilise une égalité primitive, sans boxing ni conversion en texte. Une clé textuelle est comparée par `String.equals`. L’application ne peut pas fournir de comparateur. Aucun id n’est nécessaire pour transmettre un droit déjà détenu.

Le tableau donne le débit agrégé des paires prise/restitution sur le même emprunt. Chaque cellule est la médiane de quatre JVM. Les variantes texte et primitive utilisent la classe publiée. La variante `Long` sert de témoin expérimental. La création de l’emprunt et son recyclage final sont en dehors de la mesure. Convertir le nombre décimal à chaque prise alloue ici environ 32 octets. La bibliothèque accepte tous les `long`, y compris zéro et les deux bornes signées. Elle invalide la clé avant de recycler l’instance.

## Reproduce / Reproduire

From the repository root, with `JAVA_HOME` set to a full JDK and a fresh output path:

```sh
python3 research/checkout-ids/measure.py --deps build/deps --out build/checkout-ids.csv
```
