# Measurements

These measurements predate the extra 64-bit field per RefTracker counter cell and the additional atomic increment for acquisition by id.

English · [Français](benchmarks.fr.md) · [API and examples](../README.md)

This experiment keeps every reader inside the ring. For a task that reads the instance after its original slot has been reused, see the [asynchronous handoff experiment](async-handoff.md).

## Machine and protocol

| | Configuration |
|---|---|
| Computer | MacBook Air (Mac14,2), Apple M2 arm64, 8 physical CPU cores (4 performance, 4 efficiency), 16 GiB unified memory |
| Runtime | macOS 27.0.1 (26A434), Oracle HotSpot 27.0.1.1+4-22, G1, `-Xms128m -Xmx128m` |
| Libraries | Disruptor 4.0.0, Netty 4.2.21.Final, Jetty IO 12.0.41, Apache Commons Pool 2.13.1, JMH 1.37 |
| Throughput | 4 independent JVMs per payload and mode, 192 JVMs in total. Each fork uses 4 warmups and 5 measurements of 350 ms. One producer and three platform reader threads. Busy-spin wait, single producer, batches of 16. |
| Memory | 3 independent JVMs per payload and mode, 192 JVMs in total. Each process reports before checkout, with all instances checked out, and after all returns. |

The sweeps ran sequentially on one laptop, with normal OS scheduling and no core pinning. At a given size, each pair of throughput rounds reverses the order of the modes. We report the median of fork means. Four forks reveal some run-to-run variation. They cannot establish a universal difference of a few percent. The CSV and JMH files retain all forks, including slow ones. These are throughput and footprint experiments. Application tail latency needs its own measurement.

## Throughput

A single-producer Disruptor ring publishes sixteen references together. Three independent handlers each scan all bytes of every instance, in sequence. The producer waits for all three handlers before the next batch. Each fork checks the final sequence and an independent checksum for each reader. The role of the ring is the same across all six modes.

| Mode | Work inside the ring |
|---|---|
| Disruptor | Each slot owns its preallocated instance. Consumer sequences govern reuse. |
| RefTracker | The producer adds two rights in one operation. All three readers return a right individually. No weak probe runs in this measurement. |
| synchronized | Same ownership transfers with one monitor per object. Payload processing runs outside the monitor. |
| Netty | Real `AbstractReferenceCounted.retain(2)`, three `release()` calls and a final callback that rearms the counter. |
| Jetty | Acquire a heap `RetainableByteBuffer` from an `ArrayByteBufferPool` on every publication, retain twice, read the backing bytes and release three times. This includes stock checkout and return. Netty and RefTracker reuse the instance attached to the slot in this experiment. |
| GC | Allocate a fresh instance and a fresh `byte[]` per publication. The producer publishes that exact instance to all readers, with no reference counter. The previous instance becomes collectible after replacement. |

This fixed fan-out can rely on the ring alone. Adding a reference count times the cost of obtaining independent ownership, even though this particular workload never lets an instance escape the ring. In an application where a handler advances its sequence and passes work elsewhere, the producer must supply separately leased instances from a stock before reusing them. Ring-slot reuse by itself only protects handlers that participate in gating.

**Million completed messages per second**, higher is better. Each number includes all three readers. The reciprocal is amortized throughput per message, not an individual task's latency.

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 9.20 | 4.30 | 2.37 | 1.23 | 0.380 | 0.123 | 0.061 | 0.031 |
| RefTracker | 6.11 | 3.13 | 2.18 | 1.31 | 0.413 | 0.119 | 0.061 | 0.024 |
| synchronized | 4.53 | 2.75 | 1.96 | 1.18 | 0.417 | 0.123 | 0.060 | 0.026 |
| Netty | 5.95 | 2.75 | 2.19 | 1.29 | 0.403 | 0.113 | 0.062 | 0.030 |
| Jetty | 3.29 | 2.21 | 1.62 | 1.14 | 0.397 | 0.111 | 0.052 | 0.029 |
| GC | 9.04 | 5.49 | 2.99 | 1.68 | 0.451 | 0.112 | 0.058 | 0.028 |

![Throughput](charts/throughput-en.svg)

**RefTracker on the ring versus the native ring.** For each payload we compare runs from the same round. A negative value means lower throughput with RefTracker. The range is the smallest and largest observed difference.

| Payload | Paired median difference | Range of differences | Rounds ahead |
|---|---:|---:|---:|
| 64 B | -34.4% | -51.0% … +65.1% | 1/4 |
| 256 B | -26.6% | -45.0% … -22.7% | 0/4 |
| 512 B | -8.0% | -22.2% … -4.6% | 0/4 |
| 1 KiB | +6.3% | +4.1% … +8.9% | 4/4 |
| 4 KiB | +8.5% | -8.5% … +32.0% | 3/4 |
| 16 KiB | -2.5% | -11.8% … -0.6% | 0/4 |
| 32 KiB | -0.5% | -3.6% … +8.0% | 2/4 |
| 64 KiB | -9.2% | -29.8% … +17.2% | 1/4 |

**Bytes allocated per message**, from the JMH GC profiler. Small fractions include harness allocations amortized over a run. Fresh messages include array and object headers. At 64 B, 104 B per message and ten million messages per second would imply about 992 MiB/s of allocation.

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 0.005 | 0.012 | 0.022 | 0.042 | 0.141 | 0.434 | 0.868 | 1.71 |
| RefTracker | 0.009 | 0.022 | 0.025 | 0.039 | 0.125 | 0.443 | 0.857 | 2.03 |
| synchronized | 0.012 | 0.019 | 0.026 | 0.048 | 0.125 | 0.426 | 0.877 | 2.26 |
| Netty | 0.009 | 0.019 | 0.026 | 0.040 | 0.134 | 0.446 | 0.854 | 1.74 |
| Jetty | 0.041 | 0.062 | 0.079 | 0.117 | 0.333 | 1.41 | 2.59 | 4.70 |
| GC | 104.01 | 296.01 | 552.02 | 1064.03 | 4136.12 | 16424.52 | 32808.92 | 65577.83 |

[All throughput forks](../benchmarks/results-ring/forks.csv) · [Raw JMH output](../benchmarks/results-ring) · [Harness](../benchmarks/RingFanout.java)

## Memory

The payload sizes are usable bytes, exclusive of headers. The experiment keeps 16,384 instances through 4 KiB. At 16, 32 and 64 KiB, it uses 4,096, 2,048 and 1,024 respectively. This keeps at most **64 MiB of live payload** inside the same 128 MiB heap. All modes use the same population at each size.

The memory fixture has no transport or live worker threads. It warms the selected implementation, discards that warm-up stock, then reports a baseline. The parent records the process RSS using `ps` at each checkpoint. Three explicit collections precede each reading. For each JVM we subtract its warmed baseline from its own occupied heap, then take the median across three JVMs. RSS below is absolute. It also includes runtime, code, stacks and resident heap pages retained by the JVM. JVM accounting and region layout introduce noise, especially for tiny differences. Throughput and footprint come from separate campaigns.

RefTracker, the monitor counter and Netty return instances to the same bounded `ArrayBlockingQueue`. The RefTracker + id row makes one successful checked acquisition per instance, then returns that extra right. Its spare cells remain available for later probes. Jetty uses its actual on-heap buffer stock with an exact capacity bucket. Commons Pool uses `GenericObjectPool` with matching maximum total and idle capacity, exclusive loans, JMX disabled. Disruptor counts the preallocated ring and three gating sequences. The GC mode retains neither a stock nor instances after release. Idle counts are checked. These figures include the objects each implementation needs to deliver its own contract.

### Additional live heap with all instances checked out (MiB)

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 1.65 | 4.65 | 8.65 | 16.68 | 64.87 | 65.23 | 66.07 | 64.06 |
| RefTracker | 2.27 | 5.28 | 9.29 | 17.32 | 66.05 | 65.32 | 66.10 | 64.10 |
| RefTracker + id | 2.77 | 5.78 | 9.77 | 17.81 | 66.42 | 65.27 | 66.16 | 64.23 |
| synchronized | 1.78 | 4.78 | 8.79 | 16.82 | 65.18 | 65.07 | 66.02 | 64.07 |
| Netty | 2.02 | 5.03 | 9.03 | 17.04 | 65.23 | 65.32 | 66.08 | 64.08 |
| Jetty | 3.34 | 6.34 | 10.34 | 18.38 | 66.82 | 65.80 | 66.22 | 64.30 |
| Commons Pool | 3.97 | 6.97 | 10.97 | 18.97 | 67.30 | 65.93 | 66.01 | 64.38 |
| GC | 1.58 | 4.58 | 8.59 | 16.62 | 64.78 | 65.27 | 66.07 | 64.06 |

### Additional live heap after all returns (MiB)

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 1.58 | 4.59 | 8.59 | 16.62 | 64.77 | 65.22 | 66.07 | 64.06 |
| RefTracker | 2.21 | 5.21 | 9.23 | 17.26 | 65.95 | 65.32 | 66.10 | 64.10 |
| RefTracker + id | 2.71 | 5.72 | 9.71 | 17.75 | 66.32 | 65.27 | 66.15 | 64.23 |
| synchronized | 1.71 | 4.72 | 8.72 | 16.76 | 65.11 | 65.07 | 66.02 | 64.07 |
| Netty | 1.95 | 4.96 | 8.96 | 16.98 | 65.16 | 65.26 | 66.08 | 64.08 |
| Jetty | 3.91 | 6.91 | 10.96 | 18.91 | 68.59 | 66.22 | 66.18 | 64.23 |
| Commons Pool | 4.66 | 7.66 | 11.66 | 19.66 | 67.99 | 66.12 | 66.05 | 64.43 |
| GC | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 |

![Idle heap footprint](charts/memory-en.svg)

For 16,384 instances with 64 B payloads, the returned payload alone is 1 MiB. RefTracker keeps about 2.21 MiB including its instances and stock. Warming the checked-id path raises this to 2.71 MiB, about 32 extra bytes per instance on this JVM. A plain monitor keeps about 1.71 MiB. With fresh instances, live heap returns close to baseline after collection. A pool trades retained capacity between bursts for avoiding repeated allocations.

### Whole-process RSS with all instances checked out (MiB)

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 52.09 | 54.47 | 58.66 | 66.59 | 144.03 | 144.31 | 143.22 | 163.73 |
| RefTracker | 51.75 | 54.73 | 59.86 | 67.84 | 144.91 | 147.33 | 142.72 | 163.78 |
| RefTracker + id | 53.08 | 56.14 | 61.09 | 69.78 | 144.92 | 147.89 | 143.05 | 164.41 |
| synchronized | 50.61 | 53.41 | 56.98 | 65.56 | 143.55 | 147.77 | 143.30 | 163.42 |
| Netty | 62.56 | 63.38 | 68.72 | 76.78 | 152.53 | 152.81 | 152.02 | 172.98 |
| Jetty | 62.55 | 65.25 | 69.31 | 78.50 | 154.12 | 155.05 | 151.58 | 172.86 |
| Commons Pool | 69.86 | 76.03 | 84.53 | 100.05 | 177.23 | 146.81 | 151.72 | 166.17 |
| GC | 51.34 | 53.98 | 58.11 | 66.25 | 143.34 | 142.92 | 142.62 | 163.28 |

### Whole-process RSS after all returns (MiB)

| Mode | 64 B | 256 B | 512 B | 1 KiB | 4 KiB | 16 KiB | 32 KiB | 64 KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Disruptor | 52.12 | 54.50 | 58.66 | 66.62 | 144.17 | 144.33 | 143.22 | 163.73 |
| RefTracker | 53.48 | 56.53 | 61.83 | 69.94 | 147.50 | 147.69 | 143.03 | 163.84 |
| RefTracker + id | 53.48 | 56.50 | 61.38 | 70.14 | 146.52 | 148.28 | 143.36 | 164.47 |
| synchronized | 52.38 | 55.11 | 58.73 | 67.17 | 146.31 | 147.83 | 143.48 | 163.48 |
| Netty | 62.83 | 63.72 | 69.17 | 77.16 | 154.25 | 153.22 | 152.34 | 173.16 |
| Jetty | 81.14 | 86.16 | 95.58 | 110.66 | 172.02 | 158.61 | 158.05 | 173.52 |
| Commons Pool | 72.22 | 78.06 | 86.23 | 102.00 | 178.69 | 146.95 | 152.28 | 166.31 |
| GC | 51.44 | 53.98 | 58.11 | 66.25 | 143.36 | 142.98 | 142.70 | 163.30 |

After processing 16,384 fresh instances carrying 4 KiB each, the GC process retained about 143 MiB of RSS after all returns even though its live heap was back near baseline. Returning memory to the allocator and returning resident pages to the operating system happen on different schedules.

![Whole-process resident memory](charts/rss-en.svg)

[All memory samples](../benchmarks/results-memory/forks.csv) · [Memory fixture](../benchmarks/HeapFootprint.java)

## A second transport and the 2017 implementation

An earlier harness uses its own pool of 16 instances and publication channel with the same one-producer, three-reader workload. Across six JVMs per cell, the released RefTracker implementation reached 6.65 M messages/s at 64 B and 0.406 M/s at 4 KiB. Netty direct reached 7.67 and 0.434. Fresh GC-managed instances reached 11.65 and 0.434. The 2017 implementation failed all twelve concurrent runs due to a missing return to stock. Serializing its returns externally yielded valid cycles at 5.37 and 0.396 M/s. This evidence uses different transport and synchronization from the new ring experiment. Compare variants within a campaign. [Protocol](../research/bench/Protocole.txt) · [Forks](../research/bench/mesures/forks.csv) · [Original failure replay](../research/original-jdi/rejouer.py)

## Reproduce

Set `JAVA_HOME` to a full JDK. The drivers fetch and verify the pinned Maven artifacts. Use a new output directory for each run. The RSS observer requires macOS or Linux.

```sh
python3 benchmarks/ring.py --out build/my-ring
python3 benchmarks/memory.py --out build/my-memory
python3 research/bench/mesurer.py --deps build/deps --resultdir build/my-direct
python3 research/identifiant/mesurer-id.py --deps build/deps --out build/my-ids
```

To regenerate the published SVGs and tables from the committed results, install Matplotlib 3.11.2 in a Python virtual environment and run `python benchmarks/report.py`. [Validation of correctness](verification.md)
