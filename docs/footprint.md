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
