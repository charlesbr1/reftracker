# RefTracker

English · [Français](README.fr.md)

RefTracker shares a reusable frame across Java workers. The producer fills it once and the last reader returns it to the pool.

**RefTracker’s direct ownership protocol is designed for garbage-less operation after warmup, with 0 locks, 0 allocations per task and 0 payload copies.** Every reader receives the same object. For a byte frame, they all read the same backing array. A *right* lets a reader use them until it transfers or returns that right. The counter uses `VarHandle` atomics and is wait-free assuming bounded atomic primitives. [Bytecode and allocation checks](docs/verification.md)

These properties cover passing, sharing and returning an already-owned right after initialization. The pool and its callback have their own costs. The example’s `ArrayBlockingQueue` instances acquire a lock. Optional checked acquisition by id can allocate a spare cell, and a successful `tryBorrow` creates a handle.

## From the pool to two workers

One producer takes a reusable frame, fills its 4 KiB payload and sends the same frame to two workers. One reads the header and the other computes a checksum. Each has its own inbox so **both see the frame**. The producer can move on as soon as it has dispatched it. This minimal pool has one frame. Stock it with more frames to allow overlapping checkouts.

```java
var pool = new ArrayBlockingQueue<Frame>(1);
pool.add(new Frame(pool));
var left = new ArrayBlockingQueue<Frame>(1);
var right = new ArrayBlockingQueue<Frame>(1);
var readers = List.of(left, right);

var header = start(() -> processOne(left, f -> Byte.toUnsignedInt(f.bytes[0])));
var checksum = start(() -> processOne(right, f -> Arrays.hashCode(f.bytes)));

Frame frame = pool.take();
Arrays.fill(frame.bytes, (byte) 42);
int sent = share(frame, readers);
```

Here `start` launches a worker, `share` gives each accepting inbox one right, and `processOne` returns that right even if processing throws. These three helpers belong to the example. After calling `share`, the producer must acquire a new right before accessing the frame again. The frame's `release()` callback puts it back in the pool once both workers have returned their rights. [Run the complete example](examples/WorkerHandoff.java)

```java
static int processOne(ArrayBlockingQueue<Frame> inbox, ToIntFunction<Frame> work)
        throws InterruptedException {
    Frame frame = inbox.take();
    try {
        return work.applyAsInt(frame);
    } finally {
        frame.releaseReference();
    }
}
```

**Wait-free reference counting.** Passing an existing right takes zero counter updates. Sharing with additional readers takes one atomic update for the whole batch on success. Returning a right takes at most three atomic read-modify-write operations. Assuming bounded atomic primitives, each call completes its bookkeeping in a bounded number of its own steps, even if another worker stops. A stopped worker still holds its frame. The example's queues can block, particularly `pool.take()` when all frames are in use. [Progress assumptions and verification](docs/verification.md)

**Zero allocation per task is possible.** Preallocate frames and reuse workers and delivery slots. The direct ownership path creates nothing per task. With three persistent readers, we measured **0 bytes allocated** by the producer and readers over 50,000 publications and 150,000 returns after warmup. In a separate benchmark with 1 MiB frames, G1 reported **0 collections** with RefTracker and **58–60** with fresh frames in each fork’s four 300 ms measurement intervals combined. Reuse can reduce GC-related latency variation, while retaining pool memory between bursts. Scheduling, queueing, JVM pauses and application code still affect latency. These runs measured throughput and allocations. They establish no end-to-end latency bound or p99. [Allocation test](research/validation/AllocDirect.java) · [Workload and GC observations](docs/async-handoff.md)

## Sharing and passing a right

To deliver to N workers and give up the producer’s right, reserve N − 1 extra rights *before the first send*. The following helper also returns rights for rejected deliveries. The destination list is fixed during dispatch.

```java
static int share(Frame frame, List<ArrayBlockingQueue<Frame>> readers) {
    int count = readers.size();
    if (count == 0 || !frame.retainOwnedReferences(count - 1)) {
        frame.releaseReference();
        return 0;
    }
    int sent = 0;
    try {
        for (int i = 0; i < count; i++) {
            if (readers.get(i).offer(frame)) sent++;
        }
        return sent;
    } finally {
        for (int i = sent; i < count; i++) frame.releaseReference();
    }
}
```

To pass a frame from one worker to the next, transfer the existing right directly. A successful offer makes the recipient responsible for the return, even if it runs much later. A worker that wants to keep reading after dispatch must retain its own right as well. On shutdown, return the rights for accepted frames discarded from a queue.

```java
static boolean handoff(Frame frame, ArrayBlockingQueue<Frame> inbox) {
    if (inbox.offer(frame)) return true;
    frame.releaseReference();
    return false;
}
```

## Optional acquisition by checkout id

A diagnostic that may skip retired frames can queue the Java reference and the id observed at publication without holding a right while it waits. `tryUse` runs the supplied check synchronously only if it acquires that checkout. The check can safely read the frame until it returns.

```java
static boolean reportChecksum(Frame frame, String captureId, IntConsumer report) {
    return RefTracker.tryUse(frame, captureId, f -> report.accept(Arrays.hashCode(f.bytes)));
}
```

Choose an id distinct from any earlier checkout of the same object that a pending request could name. Reading the id from the frame when the task wakes up would identify the current checkout. For mandatory work, send a reserved right. A direct handoff needs **no id**.

An id can be a `String` or a primitive `long`. In the subclass, call `setCheckoutId(captureId)` once, after filling the frame and before publishing it. Every `long` is valid, including zero. `42L` and `"42"` are distinct keys. Comparison uses primitive equality or `String.equals` and never calls application code. Keeping a numeric sequence in its original form avoids boxing and decimal formatting. [Checkout id benchmarks](research/checkout-ids/README.md)

## Supply the pool

```java
static final class Frame extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<Frame> pool;

    Frame(ArrayBlockingQueue<Frame> pool) { this.pool = pool; }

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

Create the frames once and size this pool for all of them. On checkout the producer owns one right. Initialize the payload and, if checked lookups are needed, set a numeric or non-null text id before publishing through a thread-safe channel. In `release()`, clear any payload references that should be discarded **before** adding the object to the pool. A new checkout can begin immediately. Concurrent writes to payload data require their own synchronization.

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
static int readHeaderIfLive(Frame frame, long captureId) {
    try (var borrow = RefTracker.tryBorrow(frame, captureId)) {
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
| A task can choose new recipients or retain one frame after its pipeline stage ends | RefTracker tracks each object's lifetime independently. Keep a right for each asynchronous user, return frames in any order, and optionally reject stale checkout ids. |

For example, if analysis of frame 12 is slow, frame 13 can go straight back to its own stock as soon as its holders finish. In a gated ring, a consumer that leaves sequence 12 unfinished can eventually hold up the producer at wraparound. If a handler advances its sequence and hands a slot's contents to asynchronous work, it needs a separate ownership arrangement or a copy. A ring can transport a reference to a separately tracked frame. This is also how the benchmark below measures the cost of adding such a lifetime. [Disruptor guide](https://lmax-exchange.github.io/disruptor/user-guide/index.html) · [Netty](https://netty.io/4.2/api/io/netty/util/ReferenceCounted.html) · [Jetty](https://javadoc.jetty.org/jetty-12/org/eclipse/jetty/io/ByteBufferPool.html) · [Commons Pool](https://commons.apache.org/proper/commons-pool/apidocs/org/apache/commons/pool2/impl/GenericObjectPool.html)

## When the slow task outlives its ring slot

A producer publishes frames through a **four-slot Disruptor**. The ring worker delegates a full-frame calculation to a slower thread, reads one byte after the handoff, then moves on. For the first task in every window of 16, the benchmark waits until the producer has reused its original ring slot before allowing the delayed read. All five implementations must still deliver the right sequence and checksum.

![Measured throughput from 64 B to 1 KiB](docs/charts/slow-small-en.svg)

At 64 B, fresh GC-managed frames reach **1.72 million messages/s**, compared with **0.66 million** for RefTracker. Fresh frames finished ahead in all four rounds. For small messages, the pool can cost more than the allocation it saves.

![Measured throughput from 4 to 64 KiB](docs/charts/slow-medium-en.svg)

At **1 MiB per frame**, RefTracker completed **2,388 messages/s**, Netty **2,408**, Disruptor copying into a preallocated buffer **2,402**, Disruptor allocating a new copy **2,346**, and fresh objects shared through GC **2,321**. Each comparison with RefTracker changed direction across the four rounds. Both RefTracker and Netty avoid a full payload copy and a new payload allocation. At its measured throughput, fresh copying duplicates about 2.3 GiB of payload each second. The GC-only handoff also avoids copying, but allocates a new array per publication.

![Completed messages per second for five implementations from 128 KiB to 1 MiB, with differences relative to RefTracker](docs/charts/slow-large-en.svg)

The original twelve-size sweep and its memory readings predate numeric ids. The two experiments below use the current tracker.

**Memory comes down to what stays live.** At 1 MiB with 16 pending tasks, RefTracker and Netty occupied about 34 MiB of Java heap, compared with 42 MiB for either copy strategy. After all returns, RefTracker kept 33.7 MiB ready for reuse and the GC-only case fell to 1.7 MiB. At that same checkpoint their whole-process RSS was about 77 and 119 MiB respectively. Those are two different measurements of the same JVMs.

Measured on a MacBook Air M2 (4 performance + 4 efficiency cores, 16 GiB), macOS arm64, HotSpot 27.0.1.1 and G1. **12 sizes from 64 B to 1 MiB**, four independent throughput forks per size and mode. The tables include the allocation cost and both fresh and preallocated copy baselines. [Results, method and reproduction](docs/async-handoff.md)

For a **fixed fan-out** where all readers finish inside the ring, Disruptor can reuse its own slots directly. The earlier three-reader experiment measured 9.20 M messages/s for the native ring, 6.11 M/s with RefTracker and 9.04 M/s for fresh GC frames at 64 B. [Fixed fan-out benchmark](docs/benchmarks.md)

## When GC costs show up

On the same pipeline, with **512 KiB frames** and a **64 MiB G1 heap**, RefTracker completes **4,803 messages/s** and fresh frames **4,334**. The p99 time to complete a batch of 16 is **3.85 ms** with the pool and **5.43 ms** with fresh frames. The direction holds in all four paired rounds. JFR records a stop-the-world pause during **8,160 of 8,192 batches** with fresh frames and **none** with the pool. Those pauses cover **4.79%** of elapsed time in the allocating mode. Allocation and array initialization also contribute to the fresh path’s cost.

With a **256 MiB** heap the p99s move closer (3.90 and 4.20 ms). At **1 KiB** on the 64 MiB heap, fresh frames still lead in throughput (1.08 vs. 1.02 million messages/s). Heap size, frame size and the in-flight window matter when reproducing the comparison. [Results by payload and heap](docs/async-handoff.md#when-g1-pauses-a-batch)

### When a Full GC occurs

On the **MacBook Air M2 (16 GiB, HotSpot 27.0.1.1)**, each JVM passed **32,768 frames of 512 KiB** after warmup. The producer, relay and reader did the same work in both strategies. Throughput is the median across four JVMs. Full GC counts are per JVM during measurement.

| Collector, heap and trigger | RefTracker (frames/s) | Fresh (frames/s) | Pool Full GCs | Fresh Full GCs |
|---|---:|---:|---:|---:|
| G1, 64 MiB, 16 calls | 4,664 | 4,530 | 16 | 16 |
| G1, 64 MiB, automatic | 4,759 | 4,320 | 0 | 0 |
| G1, 32 MiB, automatic | 4,587 | 4,267 | 0 | 0 |
| Serial, 32 MiB, automatic | 4,774 | 4,158 | 0 | 409–508 |

**A requested Full GC pauses the pool too.** With G1, calling `System.gc()` every 2,048 frames after all rights had been returned produced all 16 Full GCs in each JVM. The median individual Full GC pause was **1.53 ms with RefTracker** and **1.48 ms with fresh frames**. All 16 pooled arrays remain reachable between batches. The pool led in throughput in three of the four paired runs with explicit GC.

**Reuse pays when it prevents collections.** With Serial GC and a 32 MiB heap, allocation-driven Full GCs took **9.0%** of elapsed time with fresh frames (median across four JVMs). The pool sustained **14.8% higher throughput** and logged zero GC pauses during measurement. G1 under the same heap limit also completed with zero Full GCs on fresh frames. The measured gain depends on both the workload and the collector. [Method and JVM logs](benchmarks/results-slow/full-gc/) · [Per-trial measurements](benchmarks/results-slow/full-gc/trials.csv)

## A StringBuilder pool for two readers

A producer formats a text record. One worker reads the symbol, the other checksums the whole text. With a **32-character ASCII body**, Java `+` concatenation reaches **17.47 M messages/s** and allocates **96 bytes/message**. The RefTracker builder pool reaches **4.86 M/s** and allocates **5.74 bytes/message** across the complete path. For this short record, an immutable `String` is simpler to hand off and gives higher throughput.

With a **16,384-character body**, the pool handles **184,191 messages/s** at **0.13 allocated bytes/message**. Reusing a producer-local builder and sending its `toString()` yields **185,890 messages/s** at **16,448 bytes/message**. Throughput is close and the pool avoids creating an immutable copy for every send. With two fixed readers, a builder in each slot reused after both readers finish reaches **187,026 messages/s**. A RefTracker right becomes useful when another worker can keep the text after the slot is released. [Five implementations, three sizes and GC counts](docs/async-handoff.md#sharing-a-formatted-text-record)

Two further **60 s continuous runs** per strategy measured **168 and 171 GiB allocated** by the `toString()` path in a 128 MiB heap. G1 pauses took **0.79% and 0.76%** of elapsed time. No G1 pauses were logged for pooled builders during their two measured minutes. [Sustained loops, throughput and G1 logs](docs/async-handoff.md#one-minute-under-sustained-load)

## Build and verify

Java 21 or later. The library has no runtime dependencies. Build from this checkout with Maven, or compile the single class and example directly.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

The check script compiles the packaged class and example, checks Javadoc, checks binary compatibility with a text-only client, and runs bytecode and concurrency tests on the published class. Set `JAVA_HOME` to a full JDK. Python 3.9+ is also required.

```sh
sh scripts/check.sh
```

For browsable API documentation, run `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

Lean proves properties of the counter, overflow, admission, retirement and reuse in abstract models. The mapping to Java and the Java Memory Model is reviewed manually. [Proofs and verification](docs/verification.md)

[MIT License](LICENSE)
