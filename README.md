# RefTracker

English · [Français](README.fr.md)

RefTracker manages the lifetime of **pooled Java instances shared across threads**. A slow task can keep using one instance while others return to the pool and are borrowed again. Your application creates the instances and owns the pool. The final return calls your `release()` method so you can recycle that instance immediately, without waiting for a garbage collection.

A worker can transfer its right to use an instance or reserve additional rights for other workers. Optional checkout IDs let a delayed task verify that the instance is still in the expected checkout.

**Java 21+ · no runtime dependencies.** Direct handoff after initialization uses **0 tracker locks, 0 tracker allocations per task and 0 payload copies**. The application chooses the queue and recycling callback. The example uses locking queues.

[Run the example](#build-and-verify) · [Interactive walkthrough](https://charlesbr1.github.io/reftracker/architecture-interactive.html#en) · [API](#api) · [M4 benchmarks](docs/benchmarks-m4.md) · [Architecture](docs/architecture.md) · [Choosing a pool](#when-to-use-it) · [Verification](docs/verification.md)

## Performance on the Mac mini M4

With a **1 MiB** payload, an asynchronous reader checksums the entire payload after its ring slot has been reused. RefTracker completes **3,080 messages/s** with **23 B allocated/message**. Netty also completes **3,080 messages/s**. With fresh instances, the pipeline completes **2,992 messages/s** and allocates **1,048,639 B/message**. [Asynchronous handoff method and results](docs/async-handoff.md)

With 64 producers borrowing, filling, checking and returning 64 B instances, a shared pool of 64 instances handles **19.9 million checkouts/s**. A pool of one instance handles **2.8 million/s** under the same workload. [Concurrent checkout results](docs/benchmarks-m4-pool.md#concurrent-producers-on-one-pool)

In a separate fixed-reader test, one producer publishes through a Disruptor ring and three readers each scan the whole payload. The figures count messages completed by all three readers. [Fixed-reader method](docs/benchmarks.md)

| One publisher, three fixed readers | RefTracker | Measured comparisons |
|---|---:|---|
| 64 B per message | **5.97 M messages/s** | Disruptor alone 13.43 M/s · fresh instances + GC 11.98 M/s · Netty 6.67 M/s |
| 64 KiB per message | **38.46k messages/s · 1.35 B allocated/message** | Disruptor alone 38.54k/s · fresh instances + GC 37.26k/s and 65,577 B allocated/message |

![Throughput by payload size with one producer and three fixed readers](docs/charts/m4-fanout-throughput-en.svg)

[All M4 results](docs/benchmarks-m4.md) · [Pool and transport comparisons](docs/benchmarks-m4-pool.md) · [Memory](docs/footprint.md)

With 4,096 virtual workers and a 4,096-instance pool, a simulated 1 ms wait workload reaches **1.15 million publications/s**. At 256 idle workers, the increase in resident process memory is **3.03 MiB** with virtual threads and **30.16 MiB** with platform threads. [Throughput](docs/benchmarks-m4-pool.md#platform-and-virtual-worker-throughput) · [Worker memory](docs/footprint.md#idle-platform-and-virtual-workers)

## From the pool to two workers

Two persistent workers process the same 64 messages using a pool of 16 `WorkItem` instances. Each instance holds a reusable 4 KiB payload. The producer fills it once per checkout and sends the same Java reference to both workers. One reads the first byte and the other computes a checksum.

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

for (int sequence = 0; sequence < messages; sequence++) {
    // Borrow a free instance and fill its payload before publication.
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(pool))) {
        WorkItem item = checkout.get();
        Arrays.fill(item.bytes, (byte) sequence);
        // Give each worker a right. Closing the scope returns the producer's right.
        share(item, readers);
    }
}

System.out.printf("Header total %d, checksum total %d%n", header.get(), checksum.get());
```

`share` reserves one right per worker before sending and returns the rights for refused deliveries. The producer returns its own right when its scope closes. Each worker uses `try-with-resources` to return the right for its current instance, even if processing throws. If a calculation throws a `RuntimeException`, the example drains the remaining accepted deliveries before reporting the first exception. [Run the complete example](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<WorkItem> inbox, ToIntFunction<WorkItem> work)
        throws InterruptedException {
    try (var checkout = PoolCheckout.scoped(PoolCheckout.takeOrWait(inbox))) {
        return work.applyAsInt(checkout.get());
    }
}
```

Transferring a right needs **zero counter updates**. A successful share reserves all the additional rights with one atomic update. A sole holder can also return an instance without a counter update when its checkout has no ID and no pending pin. Other returns take at most three atomic read-modify-write operations. The counter is *wait-free* assuming bounded atomic primitives. A paused worker’s right still keeps its instance out of the pool until the worker returns it.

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

`handoff` transfers the sender’s existing right on acceptance and releases it on refusal. The sender needs a separate right to keep reading after a successful handoff. On shutdown, return the rights for accepted deliveries that are removed without processing.

```java
static boolean handoff(WorkItem item, ArrayBlockingQueue<WorkItem> inbox) {
    if (inbox.offer(item)) return true;
    item.releaseReference();
    return false;
}
```

## Optional acquisition by checkout id

A diagnostic that may skip completed checkouts can queue just the reference and the checkout ID captured at publication. When the diagnostic runs, `tryUse` acquires a right for that checkout if it is still live, runs the check on the calling thread and returns the right at the end.

Group work on the same checkout in one `tryUse` action to share the cost of acquisition and return. The action keeps its right until it finishes. Acquire separately when each task must check whether the checkout is still accessible at the start of its work.

```java
static boolean reportChecksum(WorkItem item, String captureId, IntConsumer report) {
    return RefTracker.tryUse(item, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choose a checkout ID distinct from any checkout of the same instance that a pending request could target. The request must carry the ID captured for its own checkout. For work that must run, send a reserved right with the reference. Direct handoff needs **no ID**.

In the subclass, call `setCheckoutId(captureId)` once after initialization and before publication. Use a `String` or a primitive `long`. Every `long` is valid, including zero. `42L` and `"42"` are distinct keys. Lookups use primitive equality or `String.equals`. Keeping a numeric sequence as a `long` avoids boxing and decimal formatting. [Checkout ID benchmarks](research/checkout-ids/README.md)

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

`WorkItem` extends `RefTracker` and owns its payload. Preallocate the instances and choose a stock that can hold them all. Initialize the payload before publishing its reference through a thread-safe channel. In `release()`, clear any payload references that should be discarded **before** returning the instance to the stock, since a new checkout can begin immediately. Synchronize any application writes that happen after publication.

A bounded queue supports checkout and out-of-order return. A fixed array can also publish whether each slot is available, using a bitmap or a flag per slot. The specialized stocks measured here use one checkout thread and allow returns on several threads. [M4 stock and transport comparison](docs/benchmarks-m4-pool.md)

### Choose what happens when the stock is empty

| Policy | Producer call |
|---|---|
| Wait for an instance, interruptibly | `PoolCheckout.takeOrWait(stock)` on a `BlockingQueue` |
| Throw `NoSuchElementException` immediately | `PoolCheckout.takeOrThrow(stock)` |
| Use a new instance outside the pool | `PoolCheckout.takeOrAllocate(stock, TemporaryInstance::new)` |

`takeOrAllocate` polls the queue once and calls the supplier only when that poll finds no instance. The supplier can create an ordinary Java object, or a tracked temporary object whose final `release()` leaves it outside the pool so the GC can reclaim it. [Runnable example](examples/PoolExhaustion.java) · [Helper source and Javadoc](src/main/java/reftracker/PoolCheckout.java)

For `try-with-resources`, `PoolCheckout.scoped(...)` transfers the right returned by any of the three methods to a `Borrow` handle. Close it on its owning thread. If the recycle callback throws, the handle stays closed. The callback may already have returned the instance to the pool. Retrying a raw `releaseReference()` can then spend a right from the next checkout.

## API

[Java source and Javadoc](src/main/java/reftracker/RefTracker.java)

| Member | Contract |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Start with one right. For checked lookup, set one stable key before publication. Subclasses can also assign the protected `String id` field. The final return invalidates the key before recycling. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Already own a right and keep it throughout the call. Success adds one or n rights. A refusal adds none. Zero is a successful no-op. Negative n throws. Each concurrent caller needs its own right. |
| `releaseReference()` | Return one owned right exactly once. The return that ends the checkout invokes `release()`. For cleanup that can run more than once, wrap the right once on the receiving thread with `PoolCheckout.scoped(item)` and close that same handle. |
| `releaseReference(String id)`, `releaseReference(long id)` | Same ownership precondition. On a mismatch the holder keeps the right and still owes its return. Only the text overload accepts null for an unconditional return. A numeric zero must match. Duplicate returns for the same checkout can consume someone else's right. |
| `clone()` (protected) | A subclass implementing `Cloneable` can call `super.clone()`. The copy starts with one independent, unkeyed right. The subclass controls copying its payload and choosing its stock. |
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
| Shared instance with a reference count | A monitor can protect a custom counter. Netty provides `ReferenceCounted` and pooled `ByteBuf` instances. |
| Heap or direct byte buffers with a ready-made stock | Jetty's `ByteBufferPool` supplies retainable buffers and manages the stock. [Jetty API](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) |
| Exclusive loans with a factory, limits and idle-object policies | Apache Commons Pool supplies these policies and the borrow/return API. [Commons Pool API](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html) |
| A task can choose new recipients or keep a pooled instance after its pipeline stage ends | RefTracker tracks each checkout independently. Keep one right per asynchronous user. Instances can return in any order. Checked acquisition can reject stale checkout ids. |

## Using RefTracker with an event ring

Disruptor publishes events in sequence. Its gating sequences protect a slot until the relevant consumers advance. A relay can give a downstream task a Java reference and a RefTracker right to a pooled instance, then advance its sequence when it finishes with the slot. The downstream task keeps using the same instance after the slot carries a new reference. If the worker still holds instance A, instance B can already return to the pool as soon as its last holder finishes. [Disruptor guide](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Animated handoff](docs/architecture.md) · [Asynchronous transfer benchmark](docs/benchmarks-m4.md)

When an application processes and returns a group together, it can track one right per reader for the whole group. In a fixed-reader benchmark with groups of 16 messages of 64 B each, RefTracker reached **29.47 million messages/s** with group tracking and **23.81 million/s** with individual tracking. Disruptor gating alone reached **33.57 million/s**. Holding a group right keeps all its contents in use. [Grouped workload on M4](docs/benchmarks-m4-pool.md#ownership-by-message-or-group)

### Netty reference counting and application-owned pools

Netty’s `ReferenceCounted` supports asynchronous handoff. A retained reference can keep an instance alive after the transport slot is reused. `PooledByteBufAllocator` supplies pooled buffers, and `AbstractReferenceCounted` supports custom instances with a `deallocate()` callback. [Netty ownership guide](https://netty.io/wiki/reference-counted-objects.html) · [ReferenceCounted API](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [AbstractReferenceCounted API](https://netty.io/4.2/api/io/netty/util/AbstractReferenceCounted.html) · [PooledByteBufAllocator API](https://netty.io/4.2/api/io/netty/buffer/PooledByteBufAllocator.html)

An application-defined class can extend RefTracker to manage reusable checkouts without a runtime framework dependency. The last return re-arms the tracker and calls the class’s `release()` for cleanup and return to the application’s stock. With optional checkout IDs, a delayed task can request a right by passing the `String` or `long` ID it received. If the instance has been recycled under a different ID, acquisition fails. A thread-confined `Borrow` returns a transferred or checked right through `try-with-resources`. `PoolCheckout` supplies wait, throw and allocate policies for an empty stock. [Checkout IDs](#optional-acquisition-by-checkout-id) · [Pool policies](#choose-what-happens-when-the-stock-is-empty) · [Netty and RefTracker benchmark](docs/async-handoff.md)

## Sharing a batch of NDJSON telemetry

The producer formats NDJSON batches of refrigeration readings. One worker routes readings by device and bay. The other checks timestamps and aggregates temperatures, fan speeds and alarms. All three strategies perform the same work.

At 256 KiB, RefTracker’s median throughput is **7.2% higher** than publishing an immutable `String`. Measured allocation falls from **262,186** to **1.97 B per batch**.

| Batch size | Rank | Strategy | Messages/s | Allocated bytes/message |
|---|---:|---|---:|---:|
| 64 KiB | 1 | Immutable String from a scratch builder | 41,866 | 65,576.50 |
| 64 KiB | 2 | **RefTracker pool** | 40,611 | 0.51 |
| 64 KiB | 3 | Reusable builder per ring slot | 39,632 | 0.53 |
| 256 KiB | 1 | Reusable builder per ring slot | 11,087 | 1.86 |
| 256 KiB | 2 | **RefTracker pool** | 11,042 | 1.97 |
| 256 KiB | 3 | Immutable String from a scratch builder | 10,302 | 262,186.02 |

![NDJSON telemetry throughput on M4](docs/charts/m4-pool-telemetry-throughput-en.svg)

![NDJSON telemetry allocations on M4](docs/charts/m4-pool-telemetry-allocation-en.svg)

A reusable builder per ring slot serves fixed readers. RefTracker gives each reader a right to the instance, which also supports delayed processing in a separate pipeline. [Protocol and measurements for all four sizes](docs/benchmarks-m4-pool.md)

## Build and verify

Java 21 or later. The library has no runtime dependencies. Build with Maven or compile the library and example with the JDK.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java src/main/java/reftracker/PoolCheckout.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

### Optional four-slot SPSC transport

The application creates one ring on the Java heap for the link from one producer to one consumer, the relay. Its four slots carry references using JDK acquire/release operations. Four is the capacity chosen for this example. An asynchronous reader can keep an instance after the relay has freed the slot. The relay waits actively and drains accepted rights on shutdown after an error. [Runnable example](examples/SpscWorkerHandoff.java) · [Architecture and capacity](docs/architecture.md) · [M4 memory measurements](docs/footprint.md)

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

Lean replays all 33 concrete methods and constructors. For an observed checkout, it follows rights transferred between holders and counts actual callback instructions in the compiled return paths. Every modeled prefix has at most one callback attempt. When all returns finish the verified paths, exactly one attempt occurs if and only if no right remains. A VM error between the winning return and the callback can leave zero attempts. The proof assumes the documented client contract and a faithful assignment of JVM actions to that checkout. [Proofs and scope](research/bridge/README.md) · [Verification](docs/verification.md)

[MIT License](LICENSE)
