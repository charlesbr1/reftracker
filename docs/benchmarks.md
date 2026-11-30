# Benchmark methods

English · [Français](benchmarks.fr.md) · [Mac mini M4 results](benchmarks-m4.md)

## Fixed readers

A producer fills the entire payload and shares it with three readers using a Disruptor. Every reader checks every byte. Each batch waits for all three readers to finish. The comparable modes use a per-slot Disruptor payload, RefTracker, a Java monitor, Netty, Jetty or fresh allocation. The suite reports completed messages per second and allocated bytes per message. [Java fixture](../benchmarks/RingFanout.java) · [Results](benchmarks-m4.md#fixed-fan-out-throughput)

## Stock memory

The JVM first warms the selected implementation. The runner then measures live heap and whole-process RSS before stock construction, while the payloads are in use, and after their return. Every snapshot follows three explicit garbage collections. The active and idle heap values subtract the same JVM’s warmed heap. RSS is the observed whole-process value. [Java fixture](../benchmarks/HeapFootprint.java) · [Results](benchmarks-m4.md)

## Other workloads

[Asynchronous handoff and garbage collection](async-handoff.md) · [Concurrent producers, readers and transports](benchmarks-m4-pool.md) · [Reproduce the M4 campaign](benchmarks-m4.md#reproduce)
