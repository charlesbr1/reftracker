# RefTracker guide for coding agents

RefTracker is a Java 21+ library for sharing and safely reusing pooled instances across threads. The library has no runtime dependencies. An application supplies the instances, the stock and the transport between threads.

## Ownership contract

- `RefTracker` tracks the rights to use one instance. The final return rearms the tracker and calls the application’s `release()` callback. The callback can clean the instance and put it back into stock.
- A sender can transfer an existing right or reserve extra rights before sharing. A failed publication leaves its right with the sender. Return each owned right once.
- The application controls payload access. Fill the instance before publishing it and use read-only access while it is shared, unless the application provides its own synchronization.
- A checkout ID identifies one loan of an instance. Choose an ID distinct from any loan that a pending request could still name. A checked acquisition validates the ID before granting a right.
- Use `PoolCheckout.scoped` or `tryBorrow` for `try-with-resources`. Keep a `Borrow` on its owning Java thread. To hand off work, send the instance and an owned right.

## Repository map

- `src/main/java/reftracker` contains the library. `examples/WorkerHandoff.java` shows a producer sharing one instance with two workers.
- `scripts/check.sh` builds the examples, checks the README snippets, and runs Java concurrency checks. `docs/verification.md` explains what Java and Lean verify.
- `benchmarks/m4_campaign.py` and `benchmarks/m4_supplements.py` collect benchmark data. The M4 reports link the raw data, workload definitions, machine and JVM.
- `README.md` and `README.fr.md` are the English and French entry points. Keep runnable snippets and related explanations aligned in both.

## Common checks

```sh
mvn package
python3 -B scripts/check-readme.py
sh scripts/check.sh
```

Set `JAVA_HOME` to a full JDK before running the Java check script. Use the current CI commands for the Lean checks when changing the ownership protocol. For performance changes, compare the same workload, JVM settings and machine, and regenerate figures from the measured data.
