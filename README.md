# RefTracker

English · [Français](README.fr.md)

RefTracker lets several Java tasks share a reusable object and returns it to your pool when the last task finishes. You choose the frame type, the pool and the delivery channel. A *right* is one holder's permission to use one checkout of that object. It can travel with a message. There is no worker registration or per-task ticket.

## 1. Pass a frame to the next worker

Suppose worker A owns a frame and worker B will finish the work. A hands its existing right to B through a thread-safe queue. This takes **zero reference-count updates**. With an accepted delivery the frame stays reserved even if B runs much later.

```java
// A owns one right. This operation consumes it on either outcome.
if (!inboxB.offer(frame)) {
    frame.releaseReference();          // The queue rejected the delivery.
}
// A has finished using the frame.

// B owns the right after taking the frame.
Frame received = inboxB.take();
try {
    decode(received.bytes);
} finally {
    received.releaseReference();
}
```

## 2. Share the same frame with several workers

A owns one right and wants B and C to read the same bytes. Add **one** right if A is finished, or **two** if A will also keep reading. Reserve before publishing to the first queue. This example consumes A's initial right and handles either queue being full.

```java
if (!frame.retainOwnedReference()) {
    frame.releaseReference();
    return;
}
int pending = 2;
try {
    if (inboxB.offer(frame)) pending--;
    if (inboxC.offer(frame)) pending--;
} finally {
    while (pending-- > 0) frame.releaseReference();
}
```

Each successful delivery carries one right. Each reader returns it once after its final access. For N destinations and a sender that is done, `retainOwnedReferences(N - 1)` adds all extra rights in one atomic update (N ≥ 1). Any worker holding a right can do this. When a queue is drained during shutdown, whoever discards an accepted frame must return its right too. The executable example runs a relay, two readers and a one-frame pool. [WorkerHandoff.java](examples/WorkerHandoff.java)

## 3. Inspect a checkout only if it is still live

An optional diagnostic can receive a Java reference and the capture id without reserving the frame. A slow diagnostic then never holds the pool up while it waits in the queue. Once the diagnostic starts, it can acquire a right for the expected checkout and hold it through the read.

```java
boolean inspected = RefTracker.tryUse(frame, captureId, f -> inspect(f.bytes));
```

A retired capture can be skipped. Successful acquisition protects that capture even if its original owner finishes meanwhile. Remember the id at publication. Reading it from the object when the delayed task wakes up would identify the *current* checkout. Use distinct id values while an old request could still arrive. For mandatory work, send a reserved right as in the first two examples.

## Supply the pool

```java
final class Frame extends RefTracker {
    final byte[] bytes = new byte[4096];
    private final ArrayBlockingQueue<Frame> stock;

    Frame(ArrayBlockingQueue<Frame> stock) { this.stock = stock; }

    void prepare(String captureId, byte value) {
        Arrays.fill(bytes, value);
        id = captureId;
    }

    @Override protected void release() { stock.add(this); }
}
```

Create the frames once. On checkout the producer owns one right. Initialize the payload and id before publishing through a thread-safe channel. In `release()`, clear references to previous payloads if needed **before** offering the frame to the pool. Another checkout can start as soon as the pool receives it. Size this example's stock for all its frames. An empty stock needs an application policy such as waiting or declining new work. The tracker governs lifetime. Concurrent writes to the payload still need their own synchronization.

## API

[Java source and Javadoc](src/main/java/reftracker/RefTracker.java)

| Member | Contract |
|---|---|
| `protected RefTracker()`, `protected volatile String id` | Start with one right. The subclass assigns a non-null checkout id before publication. The tracker clears it before recycling. |
| `retainOwnedReference()`, `retainOwnedReferences(int n)` | Already own a right and keep it throughout the call. Success adds one or n rights. A refusal adds none. Zero is a successful no-op. Negative n throws. Each concurrent caller needs its own right. |
| `releaseReference()` | Return one owned right exactly once. The thread that returns the last one calls the subclass's `release()`. |
| `releaseReference(String id)` | Same ownership precondition. A mismatched id leaves the count unchanged. Null means unconditional return. Duplicate returns for the same checkout can consume someone else's right. |
| `acquireReference(String id)` | Starting from a possibly stale Java reference, try to acquire one right for that checkout. Returns false on mismatch, retirement or admission limit. Null is invalid. |
| `RefTracker.tryUse(item, id, action)` | On success, run the action synchronously and return the right even if it throws. Returns false if acquisition failed. |
| `RefTracker.tryBorrow(item, id)` | Return a thread-confined `Borrow<T>` or null. `get()` requires an open handle on its owner thread. `close()` returns its right and repeated closes are harmless. |
| `protected abstract void release()` | Implement cleanup and publication back to your pool. A callback can immediately start another checkout. |

```java
try (var borrow = RefTracker.tryBorrow(frame, captureId)) {
    if (borrow != null) inspect(borrow.get().bytes);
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

![Completed asynchronous tasks per second](docs/charts/slow-throughput-en.svg)

At **1 MiB per frame**, RefTracker completed **2,388 messages/s**, Netty **2,408**, Disruptor copying into a preallocated buffer **2,402**, Disruptor allocating a new copy **2,346**, and fresh objects shared through GC **2,321**. Each comparison with RefTracker changed direction across the four rounds. Both RefTracker and Netty avoid a full payload copy and a new payload allocation. At its measured throughput, fresh copying duplicates about 2.3 GiB of payload each second. The GC-only handoff also avoids copying, but allocates a new array per publication.

![Large-frame throughput differences and observed ranges](docs/charts/slow-large-en.svg)

**Memory comes down to what stays live.** At 1 MiB with 16 pending tasks, RefTracker and Netty occupied about 34 MiB of Java heap, compared with 42 MiB for either copy strategy. After all returns, RefTracker kept 33.7 MiB ready for reuse and the GC-only case fell to 1.7 MiB. At that same checkpoint their whole-process RSS was about 77 and 119 MiB respectively. Those are two different measurements of the same JVMs.

Measured on a MacBook Air M2 (4 performance + 4 efficiency cores, 16 GiB), macOS arm64, HotSpot 27.0.1.1 and G1. **12 sizes from 64 B to 1 MiB**, four independent throughput forks per size and mode. The tables include the allocation cost and both fresh and preallocated copy baselines. [Results, method and reproduction](docs/async-handoff.md)

For a **fixed fan-out** where all readers finish inside the ring, Disruptor can reuse its own slots directly. The earlier three-reader experiment measured 9.20 M messages/s for the native ring, 6.11 M/s with RefTracker and 9.04 M/s for fresh GC frames at 64 B. [Fixed fan-out benchmark](docs/benchmarks.md)

## Build and verify

Java 21 or later. The library has no runtime dependencies. Build from this checkout with Maven, or compile the single class and example directly.

```sh
mvn package
javac --release 21 -d build/example src/main/java/reftracker/RefTracker.java examples/WorkerHandoff.java
java -ea -cp build/example WorkerHandoff
```

The check script compiles the packaged class and example, checks Javadoc, compares the compiled implementation with the benchmark input, and runs bytecode and concurrency tests on the published class. Set `JAVA_HOME` to a full JDK. Python 3.9+ is also required.

```sh
sh scripts/check.sh
```

For browsable API documentation, run `javadoc -quiet -d build/javadoc -sourcepath src/main/java reftracker`.

The protocol has a bounded number of its own atomic steps, assuming bounded atomic primitives (wait-free in that model). An owned bulk retain uses one read-modify-write. A return uses at most three. End-to-end timing also includes the JVM, id comparison, any allocation, your callback and pool. Lean proves properties of the counter, overflow, admission, retirement and reuse in abstract models. The mapping to Java and the Java Memory Model is reviewed manually. On JDK 21 and 27, a separate test measured zero allocated bytes over 50,000 publications and 150,000 direct returns after warmup. [Proofs and verification](docs/verification.md)

[MIT License](LICENSE)
