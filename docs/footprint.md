# Pool and worker memory on Apple M4

English · [Français](footprint.fr.md) · [Architecture](architecture.md) · [M4 benchmarks](benchmarks-m4-pool.md)

RefTracker tracks rights to use each instance. The application creates the instances, their payloads and the free-instance stock. It also chooses the transport between threads. Workers receive references to the existing instance. Several workers can read the same array while each holds its own right.

| Component | Provided by | Measured on the M4 |
|---|---|---:|
| `WorkItem`-shaped instance with its tracking cell | Application and **RefTracker** | **80 B** per instance, excluding the data array |
| Free-instance stock, 16 references | JDK `ArrayBlockingQueue` | **208 B** excluding the instances |
| Optional ring core, four references | **RefTracker** SPSC transport measured in the benchmark | **64 B** excluding instances and threads |

## Four-message transport

| Empty transport | Origin | Size |
|---|---|---:|
| Standalone SPSC ring core | RefTracker benchmark, JDK operations | **64 B** |
| `ArrayBlockingQueue` | JDK | 160 B |
| LMAX Disruptor ring with its relay sequence | External comparison library | 928 B |

The ring is a channel alongside the free-instance stock. Its slots contain references to existing pooled instances. The measured SPSC core includes a 32 B cursor object and a 32 B array for four references. The runnable example also manages the relay thread and shutdown state. [SPSC transport example](../examples/SpscWorkerHandoff.java)

With this JVM’s 4 B compressed references and 8 B alignment, the cursor object and array take about **112 B at 16 slots** and **304 B at 64 slots**. Payload memory depends on how many instances the pool allocates. Increasing ring depth can let more of those instances stay in flight.

## Larger pools

The table shows the increase in Java heap after preallocation and garbage collection, including the payloads. Worker threads have their own memory. The benchmark reduces stock size as payloads grow.

| Payload per instance | Instances | Heap increase |
|---|---:|---:|
| 64 B | 64 | 10.4 KiB |
| 64 B | 4,096 | 0.64 MiB |
| 64 B | 65,536 | 10.25 MiB |
| 16 B | 1,000,000 | **110.8 MiB** |
| 64 B | 1,000,000 | **156.6 MiB** |
| 4 KiB | 16,384 | 66.3 MiB |
| 64 KiB | 1,024 | 64.1 MiB |
| 1 MiB | 32 | 64.0 MiB |

The one-million-instance row with 64 B payloads contains **64 million bytes of data**. The heap also contains the Java objects, their arrays, their tracking cells and the stock. [Large-stock chart and measurements](benchmarks-m4-pool.md)

## More workers

With the same pool and payload sizes, workers continue to share the same instances. Each worker in the main example has a JDK inbox with 16 reference slots. An empty inbox takes 208 bytes on this JVM.

| Workers | Empty inboxes |
|---:|---:|
| 2 | 416 B |
| 16 | 3.25 KiB |
| 32 | 6.50 KiB |
| 64 | 13.0 KiB |

This table counts **the queues alone**. Each worker also has a Java thread and a native stack. Java heap and whole-process resident memory are separate measurements. The values on this page use the Mac mini M4 and HotSpot 27.0.1.1. [Main example](../examples/WorkerHandoff.java)

### Memory with platform threads

The benchmark holds the stock at 16 instances of 64 bytes. Each worker waits on an empty queue. Values are differences from the same process before the workers started, across four JVMs. RSS covers the whole process, including resident pages for the stacks and runtime. HotSpot reports a default stack size of 2 MiB per thread. RSS measures the pages that were resident in this idle test.

| Workers | Heap change (KiB) | RSS change (MiB) |
|---|---|---|
| 0 | 1.17 | 0.02 |
| 2 | 20.08 | 0.38 |
| 16 | 27.02 | 1.91 |
| 32 | 34.96 | 3.69 |
| 64 | 50.84 | 7.40 |

![Live Java heap for parked workers](charts/m4-worker-heap-en.svg)

![Resident memory for parked workers](charts/m4-worker-rss-en.svg)

[Raw worker measurements](../benchmarks/results-m4/supplements/worker-memory) · [Heap and RSS measurement runner](../benchmarks/m4_worker_memory.py)

### Idle platform and virtual workers

At 256 workers, RSS rises by **30.16 MiB** with platform threads and **3.03 MiB** with virtual threads. Virtual workers increase live Java heap more. At 4,096 virtual workers, RSS rises by **15.38 MiB**.

Both worker types use the same 16-instance pool of 64 B payloads and wait on individual 16-reference inboxes. Each value is the median of four before-and-after differences. Java’s thread MXBean gives the platform thread count. A zero-worker control captures JVM measurement drift.

| Type | Workers | Heap change (KiB) | RSS change (MiB) | Java platform threads after startup |
|---|---|---|---|---|
| Control | 0 | 9.24 | 0.04 | 6.0 |
| Platform | 1 | 27.58 | 0.31 | 7.0 |
| Virtual | 1 | 44.25 | 1.03 | 8.0 |
| Platform | 16 | 35.02 | 1.92 | 22.0 |
| Virtual | 16 | 90.75 | 1.48 | 11.5 |
| Platform | 64 | 58.84 | 7.55 | 70.0 |
| Virtual | 64 | 228.16 | 2.00 | 14.0 |
| Platform | 256 | 153.98 | 30.16 | 262.0 |
| Virtual | 256 | 764.14 | 3.03 | 16.0 |
| Virtual | 1,024 | 2,939.69 | 6.70 | 17.0 |
| Virtual | 4,096 | 11,086.52 | 15.38 | 17.0 |

![Platform and virtual worker heap](charts/m4-virtual-worker-heap-en.svg)

![Platform and virtual worker RSS](charts/m4-virtual-worker-rss-en.svg)

[Raw data](../benchmarks/results-m4/supplements/virtual-worker-memory) · [Memory runner](../benchmarks/m4_virtual_worker_memory.py) · [Throughput under load](benchmarks-m4-pool.md#platform-and-virtual-worker-throughput)
