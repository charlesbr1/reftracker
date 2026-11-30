# Checkout ids

English · [Français](#identifiants-demprunt)

The released tracker accepts a `String` for optional checked acquisition. Passing or sharing an **owned** frame requires no key comparison and can leave `id` null. Changing the key type targets applications that look up a checkout from a potentially stale reference.

## Cost of a successful lookup

Each JMH reader repeatedly acquires and returns a right on **the same live checkout**. One initial right stays held throughout each trial. This isolates the successful lookup and return. It excludes checkout creation, stale lookups, queues and application work. The checked id is an 18-digit decimal number. Measurements compare the published class with two benchmark-only copies generated from that source. They change how the id is stored, validated and cleared. The counter operations are identical.

| Query representation | 1 reader, M pairs/s | 3 readers, total M pairs/s | Allocated B/pair, 1 reader |
|---|---:|---:|---:|
| Existing string, same reference | 59.8 | 14.8 | <0.01 |
| Existing equal string, separate backing array | 60.5 | 15.1 | <0.01 |
| Format the number for each call | 40.4 | 14.0 | 32.0 |
| Primitive `long` prototype | 60.1 | 15.2 | <0.01 |
| Autoboxed `Long` prototype | 59.8 | 14.7 | <0.01 |

MacBook Air M2, 4 performance and 4 efficiency cores, 16 GiB, macOS arm64, HotSpot 27.0.1.1, G1 with a 128 MiB fixed heap, JMH 1.37. Medians of four independent forks per cell, three 250 ms warmups and four 300 ms measurements per fork. At three readers, formatting also allocated 32 B/pair and the other cases measured <0.01 B/pair. The profiler includes amortized harness activity. The query-side temporary box had no measurable per-call allocation here. The stored key was boxed once at setup. A box that escapes may incur an allocation. [All 40 forks](forks.csv) · [Benchmark](CheckoutIds.java)

## Would a generic key work?

Java 21 type arguments are reference types. A generic API could accept `Long` or an application key. Comparing arbitrary keys by value inside the tracker's pinned region would invoke user code, which could block or reenter. The current progress and pin-count arguments assume that region never calls user code. Comparing opaque tokens by identity would avoid that problem, but every caller must then carry the exact same token object. [Java generics restrictions](https://docs.oracle.com/javase/tutorial/java/generics/restrictions.html) · [Boxing conversion](https://docs.oracle.com/javase/specs/jls/se21/html/jls-5.html#jls-5.1.7)

For an application with a native numeric sequence, a primitive specialization can compare full 64-bit values without formatting or boxing. This experiment reserves zero for a retired checkout, clears it before reuse and preserves validation on both sides of pin acquisition. A production API would also need to verify retirement races and require that an id never wrap or repeat on the same frame while a stale request could still name it. Truncating or hashing a text key can introduce collisions. The primitive and boxed versions here are performance prototypes. The published tracker and its Java verification use `String`.

## Identifiants d’emprunt

L’API publiée utilise un `String` pour une prise facultative par id. Le passage ou le partage d’un droit déjà détenu ne compare aucun id. Le champ peut rester nul dans cet usage.

Le tableau mesure les paires prise/restitution sur le même emprunt vivant. Chaque valeur est la médiane de quatre JVM. Un droit initial empêche le recyclage pendant l’essai. Avec un lecteur, la chaîne existante, le `long` primitif et le `Long` atteignent environ 60 millions de paires/s. Convertir le nombre à chaque appel ramène le débit à 40,4 millions et alloue 32 octets par paire. Avec trois lecteurs sur le même compteur, les débits agrégés vont de 14,0 à 15,2 millions/s. Le `Long` temporaire passé en argument n’a entraîné aucune allocation par appel discernable ici. Un objet conservé ailleurs peut coûter une allocation.

Une API générique est possible. En Java 21, `Long` est un type générique utilisable, et `long` est un primitif. Une clé arbitraire dont on appellerait `equals` dans la section protégée par le compteur de sondes pourrait bloquer ou rentrer à nouveau dans le tracker. Cela invaliderait des hypothèses de progression et de comptage. Un jeton opaque comparé par identité exige de conserver la même instance de clé. Pour une séquence déjà numérique, une spécialisation primitive permet de comparer directement les 64 bits. Elle doit distinguer une trame retirée (ici, la valeur zéro), maintenir les deux vérifications de l’id et exclure sa réutilisation, même après débordement, tant qu’une ancienne demande pourrait revenir. Un hachage de chaîne peut créer des collisions. Les variantes numériques servent uniquement à la mesure.

## Reproduce / Reproduire

From the repository root, with `JAVA_HOME` set to a full JDK and a fresh output path:

```sh
python3 research/checkout-ids/measure.py --deps build/deps --out build/checkout-ids.csv
```
