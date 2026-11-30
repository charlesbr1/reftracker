# RefTracker

English · [Français](README.fr.md)

RefTracker helps you manage a **pool of reusable object instances** shared across Java threads. Your application creates the instances and supplies the pool. On each checkout, a worker can transfer its right to another task or retain an extra right and keep using the instance.

**Recycling a pooled instance does not require a garbage collection.** As soon as the last holder returns its right, RefTracker calls `release()` and your code puts the same instance back in the pool. The next checkout reuses that already allocated object. Other allocations in the application can still trigger a JVM collection.

**Java 21+ · no runtime dependencies.** Once initialized, the direct handoff is garbage-less, with **0 locks, 0 tracker allocations per task, 0 payload copies**. Its counter is *wait-free* assuming bounded atomic primitives. Your queue and recycle callback determine how instances are acquired and returned. The example uses locking queues.

[Run the example](#build-and-verify) · [API](#api) · [Interactive walkthrough](https://charlesbr1.github.io/reftracker/architecture-interactive.html#en) · [Architecture](docs/architecture.md) · [Choosing a pool](#when-to-use-it) · [Mac mini M4 benchmarks](docs/benchmarks-m4.md) · [Verification](docs/verification.md)

## Performance on the Mac mini M4

| One publisher, three fixed readers | RefTracker | Measured comparisons |
|---|---:|---|
| 64 B per message | **5.97 M messages/s** | Disruptor alone 13.43 M/s · fresh instances + GC 11.98 M/s · Netty 6.67 M/s |
| 64 KiB per message | **38.46k messages/s · 1.35 B allocated/message** | Disruptor alone 38.54k/s · fresh instances + GC 37.26k/s and 65,577 B allocated/message |

With a **1 MiB** asynchronous transfer, the reader works after its ring slot has been reused. RefTracker completes **3,080 messages/s**, Netty completes **3,080**, and fresh instances complete **2,992**. Measured allocation is **23 B/message** with RefTracker and **1,048,639 B/message** with fresh instances.

![Throughput by payload size with one producer and three fixed readers](docs/charts/m4-fanout-throughput-en.svg)

Choose RefTracker when workers share a payload and return it at different times. A slow worker keeps its right to the same instance while the producer reuses other instances. The code sample below uses `try-with-resources` so each worker returns its right even when a calculation fails. [All M4 results](docs/benchmarks-m4.md) · [Pool and transport comparisons](docs/benchmarks-m4-pool.md) · [Memory](docs/footprint.md)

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
| Use a new instance outside the pool | `PoolCheckout.takeOrAllocate(stock, TemporaryInstance::new)` |

`takeOrAllocate` polls the queue once and calls the supplier only when that poll finds no instance. The supplier can create an ordinary Java object, or a tracked temporary object whose final `release()` leaves it outside the pool so the GC can reclaim it. [Runnable example](examples/PoolExhaustion.java) · [Helper source and Javadoc](src/main/java/reftracker/PoolCheckout.java)

For `try-with-resources`, `PoolCheckout.scoped(...)` transfers the right returned by any of the three methods to a `Borrow` handle. The handle returns that right when closed on its owning thread.

## API

[Java source and Javadoc](src/main/java/reftracker/RefTracker.java)

| Member | Contract |
|---|---|
| `protected RefTracker()`, `setCheckoutId(String)`, `setCheckoutId(long)` | Start with one right. For checked lookup, set one stable key before publication. The protected `String id` field remains available to existing subclasses. The final return invalidates the key before recycling. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Already own a right and keep it throughout the call. Success adds one or n rights. A refusal adds none. Zero is a successful no-op. Negative n throws. Each concurrent caller needs its own right. |
| `releaseReference()` | Return one owned right. The elected return invokes `release()` when the checkout has no remaining holder. For repeatable cleanup, wrap the right once with `PoolCheckout.scoped(item)` on the receiving thread and close that same handle. |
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
| Shared instance with a reference count | A monitor can protect a custom counter. Netty provides `ReferenceCounted` and pooled `ByteBuf` instances. |
| Heap or direct byte buffers with a ready-made stock | Jetty's `ByteBufferPool` supplies retainable buffers and manages the stock. [Jetty API](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) |
| Exclusive loans with a factory, limits and idle-object policies | Apache Commons Pool supplies these policies and the borrow/return API. [Commons Pool API](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html) |
| A task can choose new recipients or keep a pooled instance after its pipeline stage ends | RefTracker tracks each checkout independently. Keep one right per asynchronous user. Instances can return in any order. Checked acquisition can reject stale checkout ids. |

## Using RefTracker with an event ring

Disruptor publishes events in sequence. Its gating sequences protect a slot until the relevant consumers advance. A relay can give a downstream task a Java reference and a RefTracker right to a pooled instance, then advance its sequence when it finishes with the slot. The downstream task keeps using the same instance after the slot carries a new reference. If the worker still holds instance A, instance B can already return to the pool as soon as its last holder finishes. [Disruptor guide](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Animated handoff](docs/architecture.md) · [Asynchronous transfer benchmark](docs/benchmarks-m4.md)

### Netty reference counting and application-owned pools

Netty’s `ReferenceCounted` supports asynchronous handoff. A retained reference can keep an instance alive after the transport slot is reused. `PooledByteBufAllocator` supplies pooled buffers, and `AbstractReferenceCounted` supports custom instances with a `deallocate()` callback. [Netty ownership guide](https://netty.io/wiki/reference-counted-objects.html) · [ReferenceCounted API](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [AbstractReferenceCounted API](https://netty.io/4.2/api/io/netty/util/AbstractReferenceCounted.html) · [PooledByteBufAllocator API](https://netty.io/4.2/api/io/netty/buffer/PooledByteBufAllocator.html)

An application-defined class can extend RefTracker to manage reusable checkouts without a runtime framework dependency. The last return re-arms the tracker and calls the class’s `release()` for cleanup and return to the application’s stock. With optional checkout IDs, a delayed task can request a right by passing the `String` or `long` ID it received. If the instance has been recycled under a different ID, acquisition fails. A thread-confined `Borrow` returns a transferred or checked right through `try-with-resources`. `PoolCheckout` supplies wait, throw and allocate policies for an empty stock. [Checkout IDs](#optional-acquisition-by-checkout-id) · [Pool policies](#choose-what-happens-when-the-stock-is-empty) · [Netty and RefTracker benchmark](docs/async-handoff.md)

## Sharing formatted text between readers

The producer formats a message with a symbol and sequence number. One reader chooses its route. The other checks its contents. Both read the same value. With a **16,384-character** body, RefTracker delivers **233,270 messages/s** with **0.11 B allocated/message**. A scratch builder publishing an immutable `String` delivers **231,212 messages/s** with **16,448 B allocated/message**. A reusable builder per ring slot delivers **233,060 messages/s** with two fixed readers.

![M4 throughput for the text sharing strategies](docs/charts/m4-text-en.svg)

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

Lean replays all 32 concrete methods and constructors. For an observed checkout, it follows rights transferred between holders and counts actual callback instructions in the compiled return paths. Every modeled prefix has at most one callback attempt. After all returns complete, exactly one attempt occurs if and only if no right remains. The proof assumes the documented client contract and a faithful assignment of JVM actions to that checkout. [Proofs and scope](research/bridge/README.md) · [Verification](docs/verification.md)

[MIT License](LICENSE)
