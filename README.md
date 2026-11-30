# RefTracker

English · [Français](README.fr.md)

RefTracker helps you manage a **pool of reusable object instances** shared across Java threads. Your application creates the instances and supplies the pool. On each checkout, a worker can transfer its right to another task or retain an extra right and keep using the instance.

**Recycling a pooled instance does not require a garbage collection.** As soon as the last holder returns its right, RefTracker calls `release()` and your code puts the same instance back in the pool. The next checkout reuses that already allocated object. Other allocations in the application can still trigger a JVM collection.

**Java 21+ · no runtime dependencies.** Once initialized, the direct handoff is garbage-less, with **0 locks, 0 tracker allocations per task, 0 payload copies**. Its counter is *wait-free* assuming bounded atomic primitives. Your queue and recycle callback determine how instances are acquired and returned. The example uses locking queues.

[Run the example](#build-and-verify) · [API](#api) · [Animated architecture](docs/architecture.md) · [Choosing a pool](#when-to-use-it) · [Mac mini M4 benchmarks](docs/benchmarks-m4.md) · [Verification](docs/verification.md)

## From the pool to two workers

The producer preallocates 16 `WorkItem` instances with 4 KiB each. It fills and shares 64 messages with two persistent workers. One reads the first byte and the other computes a checksum.

```java
int capacity = 16;
int messages = 64;
// Preallocate the stock once. Each WorkItem holds its own reusable payload.
var pool = new ArrayBlockingQueue<WorkItem>(capacity);
for (int i = 0; i < capacity; i++) pool.add(new WorkItem(pool));

// Start two persistent workers, with one queue of references each.
var left = new ArrayBlockingQueue<WorkItem>(capacity);
var right = new ArrayBlockingQueue<WorkItem>(capacity);
var readers = List.of(left, right);
var header = start(() -> processBatch(left, messages, f -> Byte.toUnsignedInt(f.bytes[0])));
var checksum = start(() -> processBatch(right, messages, f -> Arrays.hashCode(f.bytes)));

long expectedChecksum = 0;
for (int sequence = 0; sequence < messages; sequence++) {
    // Borrow a free instance and fill its payload before publication.
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
        WorkItem item = checkout.get();
        Arrays.fill(item.bytes, (byte) sequence);
        expectedChecksum += Arrays.hashCode(item.bytes);
        // Give each worker a right. Closing the scope returns the producer's right.
        if (share(item, readers) != readers.size()) throw new IllegalStateException("Incomplete delivery");
    }
}
```

`share` reserves a right for each worker and returns rights for refused deliveries. The producer’s `try` returns its own right. Each worker uses a separate `try` so its right is also returned if processing throws. The final return calls `release()` and puts the instance back in the pool. Keep the inboxes and workers alive for repeated deliveries. [Run the complete example](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<WorkItem> inbox, ToIntFunction<WorkItem> work)
        throws InterruptedException {
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(inbox))) {
        return work.applyAsInt(checkout.get());
    }
}
```

Passing a right needs **zero counter updates**. Sharing with more readers takes one atomic update for the batch on success. The sole holder of an instance with no checkout ID and no pending pin can return it without updating the counter. Other returns take at most three atomic read-modify-write operations. The bookkeeping can finish even if another worker stops. That worker’s outstanding right still keeps the instance out of the pool.

The direct handoff allocation check measured **0 bytes** on the producer and three persistent readers across 50,000 publications and 150,000 returns after warmup. The scoped form shown above creates a small handle for each borrowed right. [Allocation check and JVM settings](docs/verification.md)

## Sharing and passing a right

To share with N workers while the producer keeps its own right, reserve N additional rights *before the first send*. Each successful delivery takes one of those new rights. The destination list stays fixed during dispatch.

```java
static int share(WorkItem item, List<ArrayBlockingQueue<WorkItem>> readers) {
    int count = readers.size();
    if (!item.retainOwnedReferences(count)) return 0;
    int sent = 0;
    try {
        for (int i = 0; i < count; i++) {
            if (readers.get(i).offer(item)) sent++;
        }
        return sent;
    } finally {
        for (int i = sent; i < count; i++) item.releaseReference();
    }
}
```

To pass an instance from one worker to the next, transfer the existing right directly. A successful offer makes the recipient responsible for the return, even if it runs much later. A worker that wants to keep reading after dispatch must retain its own right as well. On shutdown, return the rights for accepted items discarded from a queue.

```java
static boolean handoff(WorkItem item, ArrayBlockingQueue<WorkItem> inbox) {
    if (inbox.offer(item)) return true;
    item.releaseReference();
    return false;
}
```

## Optional acquisition by checkout id

A diagnostic that may skip completed checkouts can queue the Java reference and the id observed at publication without holding a right while it waits. `tryUse` runs the supplied check synchronously only if it acquires that checkout. The check can safely read the instance until it returns.

Group work on the same checkout in one `tryUse` action to share the cost of acquisition and return. The action keeps its right until it finishes. Acquire separately when each task must check whether the checkout is still accessible at the start of its work.

```java
static boolean reportChecksum(WorkItem item, String captureId, IntConsumer report) {
    return RefTracker.tryUse(item, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choose an id distinct from any earlier checkout of the same object that a pending request could name. Reading the id from the instance when the task wakes up would identify the current checkout. For mandatory work, send a reserved right. A direct handoff needs **no id**.

An id can be a `String` or a primitive `long`. An id identifies one checkout of the instance. In the subclass, call `setCheckoutId(captureId)` once, after initialization and before publication. Every `long` is valid, including zero. `42L` and `"42"` are distinct keys. Comparison uses primitive equality or `String.equals` and never calls application code. Keeping a numeric sequence in its original form avoids boxing and decimal formatting. [Checkout id benchmarks](research/checkout-ids/README.md)

## Supply the pool

```java
static final class WorkItem extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<WorkItem> pool;

    WorkItem(ArrayBlockingQueue<WorkItem> pool) { this.pool = pool; }

    void prepare(String captureId, byte value) {
        Arrays.fill(bytes, value);
        setCheckoutId(captureId);
    }

    void prepare(long captureId, byte value) {
        Arrays.fill(bytes, value);
        setCheckoutId(captureId);
    }

    @Override protected void release() { pool.add(this); }
}
```

Choose the class and pool size in your application. Here `WorkItem` extends `RefTracker` directly. The text benchmark uses a tracked wrapper that owns a `StringBuilder`. Create the pooled instances once and size the pool for all of them. On checkout the producer owns one right. Initialize the payload and, if checked lookups are needed, set a numeric or non-null text id before publishing through a thread-safe channel. In `release()`, clear any payload references that should be discarded **before** adding the object to the pool. A new checkout can begin immediately. Concurrent writes to payload data require their own synchronization.

A bounded queue supports checkout and out-of-order return. A fixed array can also publish whether each slot is available, using a bitmap or a flag per slot. The specialized stocks measured here use one checkout thread and allow returns on several threads. [M4 stock and transport comparison](docs/benchmarks-m4-pool.md)

### Choose what happens when the stock is empty

| Policy | Producer call |
|---|---|
| Wait for an instance, interruptibly | `PoolCheckout.takeOrWait(stock)` on a `BlockingQueue` |
| Throw `NoSuchElementException` immediately | `PoolCheckout.takeOrThrow(stock)` |
| Use a new instance outside the pool | `PoolCheckout.takeOrAllocate(stock, TemporaryFrame::new)` |

`takeOrAllocate` polls the queue once and calls the supplier only when that poll finds no instance. The supplier can create an ordinary Java object, or a tracked temporary object whose final `release()` leaves it outside the pool so the GC can reclaim it. [Runnable example](examples/PoolExhaustion.java) · [Helper source and Javadoc](src/main/java/reftracker/PoolCheckout.java)

For `try-with-resources`, `PoolCheckout.scoped(...)` transfers the right returned by any of the three methods to a `Borrow` handle. The handle returns that right when closed on its owning thread.

## API

[Java source and Javadoc](src/main/java/reftracker/RefTracker.java)

| Member | Contract |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Start with one right. For checked lookup, set one stable key before publication. The protected `String id` field remains available to existing subclasses. The final return invalidates the key before recycling. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Already own a right and keep it throughout the call. Success adds one or n rights. A refusal adds none. Zero is a successful no-op. Negative n throws. Each concurrent caller needs its own right. |
| `releaseReference()` | Return one owned right exactly once. The thread that returns the last one calls the subclass's `release()`. |
| `releaseReference(String id)`, `releaseReference(long id)` | Same ownership precondition. On a mismatch the holder keeps the right and still owes its return. Only the text overload accepts null for an unconditional return. A numeric zero must match. Duplicate returns for the same checkout can consume someone else's right. |
| `acquireReference(String id)`, `acquireReference(long id)` | Starting from a possibly stale Java reference, try to acquire one right for that checkout. Returns false on mismatch, retirement or admission limit. Null is invalid. |
| `RefTracker.tryUse(item, id, action)` | On success, run the action synchronously and return the right even if it throws. Returns false if acquisition failed. |
| `RefTracker.tryBorrow(item, id)` | Return a thread-confined `Borrow<T>` or null. `get()` requires an open handle on its owner thread. `close()` returns its right and repeated closes are harmless. |
| `protected abstract void release()` | Implement cleanup and publication back to your pool. A callback can immediately start another checkout. |

```java
static int readHeaderIfLive(WorkItem item, long captureId) {
    try (var borrow = RefTracker.tryBorrow(item, captureId)) {
        return borrow == null ? -1 : Byte.toUnsignedInt(borrow.get().bytes[0]);
    }
}
```

The direct handoff and sharing paths allocate no tracker object per task. A successful `tryBorrow` creates a handle. A checked acquisition may allocate an internal spare cell on first use or after a contested retirement. Calls racing to install the spare can allocate several candidates. Task creation, lambdas that capture state, checkout ids and the delivery channel have their own costs.

## When to use it

| Workload | A reasonable starting point |
|---|---|
| Small independent messages on the Java heap | Allocate new objects. There is no explicit ownership bookkeeping. Measure allocation rate and tail latency under your actual load. |
| Ordered fan-out to a known set of processing stages | LMAX Disruptor can preallocate ring entries. Consumer sequences tell the producer when it can reuse a slot. |
| Simple shared object, no stale checkouts | A counter protected by `synchronized` is easy to audit. Netty's `ReferenceCounted` offers `retain(n)` and `release()`. |
| Heap or direct byte buffers with a ready-made stock | Jetty's `ByteBufferPool` supplies retainable buffers and manages the stock for you. |
| Exclusive loans with a factory, limits and idle-object policies | Apache Commons Pool supplies these policies and the borrow/return API. |
| A task can choose new recipients or keep a pooled instance after its pipeline stage ends | RefTracker tracks each checkout independently. Keep one right per asynchronous user. Instances can return in any order. Checked acquisition can reject stale checkout ids. |

For example, if a worker is still processing instance A, instance B can return to the pool as soon as its last reader finishes. In a gated ring, a consumer that leaves sequence 12 unfinished can eventually hold up the producer at wraparound. If a handler advances its sequence and hands a slot's contents to asynchronous work, it needs a separate ownership arrangement or a copy. A ring can transport a reference to a separately tracked instance. This is also how the benchmark below measures the cost of adding such a lifetime. [Disruptor guide](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Netty](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) · [Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html)

## When the slow task outlives its ring slot

A producer publishes into a four-slot Disruptor ring. Each pooled instance holds a byte array. A relay forwards the instance to a slow reader and continues using it. The first delayed read in every batch takes place **after its ring slot has been reused**. Every strategy verifies the sequence and checksums every byte. This tests the reason to count rights across threads.

| Payload and workload | Measured result |
|---|---|
| 64 B, asynchronous handoff | Fresh instances led in all four rounds, **1.72 M messages/s** versus **0.66 M** with RefTracker. |
| 1 MiB, asynchronous handoff | **2,388 messages/s** with RefTracker, **2,408** with Netty and **2,321** with fresh instances. The paired rankings changed across rounds. |
| 1 MiB, all 16 instances returned | RefTracker kept **33.7 MiB** of heap ready for reuse. The JVM allocating new instances fell to **1.7 MiB** after collection. |

Measured on a MacBook Air M2 (4 performance + 4 efficiency cores, 16 GiB), HotSpot 27.0.1.1, G1 with a 256 MiB heap. This twelve-size sweep predates numeric ids. The GC and memory measurements also predate the additional 64-bit probe-ticket field per counter cell. [All five strategies, allocation and memory](docs/async-handoff.md) · [Fixed fan-out with synchronized, Netty, Jetty and Disruptor](docs/benchmarks.md)

![Throughput for 128 KiB to 1 MiB payloads, with measured rates for all five strategies](docs/charts/slow-large-en.svg)

<details>
<summary>Throughput for smaller payloads (64 B to 64 KiB)</summary>

![Throughput from 64 B to 1 KiB](docs/charts/slow-small-en.svg)

![Throughput from 4 to 64 KiB](docs/charts/slow-medium-en.svg)

</details>

## When GC costs show up

With **512 KiB payloads and a 64 MiB G1 heap**, the p99 for completing a batch of 16 fell from **5.43 ms** with fresh instances to **3.85 ms** with RefTracker. Median throughput rose from **4,334 to 4,803 messages/s**. The direction held in all four paired rounds. At 1 KiB the fresh instances led in throughput.

The producer waits for each batch to finish. These measurements describe batch completion under backpressure. Individual request latency under independently paced arrivals needs a separate test. The 512 KiB array plus its header also crosses G1’s large-object threshold with the measured 1 MiB regions. [JFR timings, heap sizes and pause overlap](docs/async-handoff.md#when-g1-pauses-a-batch)

### When a Full GC occurs

On the **MacBook Air M2 (16 GiB, HotSpot 27.0.1.1)**, each JVM passed **32,768 messages of 512 KiB** after warmup. The producer, relay and reader did the same work in both strategies. Throughput is the median across four JVMs. Full GC counts are per JVM during measurement.

| Collector, heap and trigger | RefTracker (messages/s) | Fresh (messages/s) | Pool Full GCs | Fresh Full GCs |
|---|---:|---:|---:|---:|
| G1, 64 MiB, 16 calls | 4,664 | 4,530 | 16 | 16 |
| G1, 64 MiB, automatic | 4,759 | 4,320 | 0 | 0 |
| G1, 32 MiB, automatic | 4,587 | 4,267 | 0 | 0 |
| Serial, 32 MiB, automatic | 4,774 | 4,158 | 0 | 409–508 |

**A requested Full GC pauses the pool too.** With G1, calling `System.gc()` every 2,048 messages after all rights had been returned produced all 16 Full GCs in each JVM. The median individual Full GC pause was **1.53 ms with RefTracker** and **1.48 ms with fresh instances**. All 16 pooled arrays remain reachable between batches. The pool led in throughput in three of the four paired runs with explicit GC.

**With automatic collection, the choice of collector mattered.** With Serial GC and a 32 MiB heap, allocation-driven Full GCs took **9.0%** of elapsed time with fresh instances (median across four JVMs). The pool sustained **14.8% higher throughput** and logged zero GC pauses during measurement. G1 under the same heap limit also completed with zero Full GCs on fresh instances. The measured gain depends on both the workload and the collector. [Method and JVM logs](benchmarks/results-slow/full-gc/) · [Per-trial measurements](benchmarks/results-slow/full-gc/trials.csv)

**How much of the gain comes from pooling?** We repeated the Serial GC test with Netty’s reference counter and the same 16-entry pool. Across six rounds, median throughput was **4,806 messages/s with RefTracker, 4,823 with Netty and 4,082 with fresh instances**. Each pool led the other in three rounds. Both logged zero GC pauses during measurement, while fresh allocations triggered 509–511 Full GCs per JVM. This workload supports choosing reuse for GC pressure. RefTracker’s additional capability is checked acquisition by checkout id, which the timed handoff does not exercise. [Three-way comparison and raw results](benchmarks/results-slow/full-gc/README.md#same-pool-with-netty)

## A StringBuilder pool for two readers

For 32-character bodies, Java string concatenation reached **17.47 M messages/s** versus **4.86 M/s** with pooled builders. For 16,384-character bodies, reusing a producer-local builder and sending its `toString()` sustained **185,890 messages/s** versus **184,191** with pooled builders. The two paths allocated **16,448** and **0.13 bytes/message** respectively. Reducing allocation can matter even when throughput is similar. [Five strategies and the 60-second runs](docs/async-handoff.md#sharing-a-formatted-text-record)

## Build and verify

Java 21 or later. The library has no runtime dependencies. Build from this checkout with Maven, or compile the single class and example directly.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

### Optional four-slot SPSC transport

This example uses a single producer and a single consumer, the relay. Its four-slot array carries references and uses JDK acquire/release operations. An asynchronous reader can keep an instance after the relay has freed the slot. The relay waits actively and drains accepted rights on shutdown after an error. [Runnable example](examples/SpscWorkerHandoff.java) · [Architecture and capacity](docs/architecture.md) · [M4 memory measurements](docs/footprint.md)

Build the Maven JAR, then compile and run the example with Java 21 or later.

```sh
javac --release 21 -cp target/reftracker-0.9.0.jar -d build/spsc-example examples/SpscWorkerHandoff.java
java -ea -cp build/spsc-example:target/reftracker-0.9.0.jar SpscWorkerHandoff
```

### Verification suite

The check script compiles the packaged class and example, checks Javadoc, checks binary compatibility with a text-only client, and runs bytecode and concurrency tests on the published class. Set `JAVA_HOME` to a full JDK. Python 3.9+ is also required.

```sh
sh scripts/check.sh
```

For browsable API documentation, run `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Lean replays all 32 concrete methods and constructors, including the pool adapters. It reconstructs counter, key, probe and cell values together from a finite synchronization trace. It checks the cell targeted by a delayed credit or close and covers the sole-holder shortcut. The same-cell generation proof still requires a faithful mapping of calls and ownership transfers to model steps. [Bytecode proofs and scope](research/bridge/README.md) · [Verification](docs/verification.md)

[MIT License](LICENSE)
