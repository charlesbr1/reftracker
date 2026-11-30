# Asynchronous handoff

English · [Français](async-handoff.fr.md) · [Mac mini M4 results](benchmarks-m4.md)

The producer fills each byte with a sequence-dependent value and publishes a reference through a four-slot Disruptor. The relay delegates a checksum to a downstream reader and still reads part of the payload itself. The downstream reader verifies the full payload after the original ring slot is reused. Each batch drains 16 messages before the next begins.

| Strategy | What the downstream reader uses |
|---|---|
| **RefTracker** | The same instance and array, under an additional right |
| Netty | The same instance and array, with the Netty reference count |
| Fresh + GC | The same freshly allocated instance and array |
| Fresh copy | A separate newly allocated array |
| Pooled copy | A separate preallocated array |

All modes use the same ring and preallocated reader inbox. In both reference-counted modes the relay retains a right for the downstream reader and returns its own after its last access. The final return recycles the instance into an `ArrayBlockingQueue` stock. The Netty fixture uses `AbstractReferenceCounted` with a custom recycling callback and the same stock design as the RefTracker fixture. This exercises both libraries’ ability to keep an instance live beyond the lifetime of a ring slot. [Java fixture](../benchmarks/SlowHandoff.java)

The fixture measures throughput, allocation, live heap and resident memory across independent JVM runs. Separate workloads record sustained throughput and GC pauses. [Results and raw data](benchmarks-m4.md) · [Full GC method](../benchmarks/results-slow/full-gc/README.md)
