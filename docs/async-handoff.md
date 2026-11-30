# Using an instance after its ring slot is reused

English · [Français](async-handoff.fr.md) · [RefTracker](../README.md)

A decoder running on the ring thread delegates a calculation over the entire byte array to a slower thread. The decoder still reads a field from the payload after sending it and then moves on. The slow thread must see exactly the bytes it was sent, even if the producer has already overwritten the original ring slot. This workload exercises the case for independent ownership. The [fixed fan-out experiment](benchmarks.md) measures a different contract in which every reader stays inside the ring.

## What runs on each thread

1. The producer fills every byte with a sequence-dependent pattern and publishes one instance at a time through a four-slot, single-producer LMAX Disruptor.
2. The ring handler puts a reference to the instance in a separate, bounded inbox. It reads and validates a byte through its own reference *after* the send, then returns its right and advances. In the two copy modes it copies the payload before the send.
3. The slow thread processes the inbox in order. It validates the sequence, checksums every byte against the closed-form expected value and executes a fixed amount of additional CPU work (`Blackhole.consumeCPU(256)`). At the start of each 16-message window it waits until the relay has handled four later messages. The producer has therefore already reused that first ring slot before the delayed read can start. Every fork checks the count of these witnessed wraparounds.
4. The producer waits for all 16 tasks and the relay at the end of the window. Counts include completed work, with equal backpressure in every mode. Measurements model a continuously active CPU reader with a bounded backlog. Sleeping I/O tasks and independently varying delays would be different workloads.

| Mode | What the slow task receives |
|---|---|
| RefTracker | The original array in an independently pooled instance. The relay retains one additional right, sends it, finishes its own access and releases. The last holder returns the instance to a 16-entry stock. |
| Netty | The same independent stock and handoff using a real `AbstractReferenceCounted.retain()` and two `release()` calls. The release callback rearms the counter and returns the instance. |
| Fresh + GC | One new object and array per message. The relay and slow task share the original through ordinary Java references. |
| Disruptor + pooled copy | Four ring-owned source arrays and 16 preallocated destinations. The relay copies all bytes with `System.arraycopy` and hands exclusive ownership of the destination to the slow task. |
| Disruptor + fresh copy | Four ring-owned source arrays. The relay allocates an object and destination array, copies all bytes and lets the GC reclaim the copy. |

Both counting modes use the same `ArrayBlockingQueue` stock. All five modes use the same preallocated task inbox and real ring. No Runnable, Future, task wrapper or checkout-id string is allocated per handoff. The checked acquisition by id is available in RefTracker and is outside this direct handoff path. A relay that gives up all further access can transfer its original right and save the retain. Here the post-send read is part of the workload.

## Completed throughput

Thousands of completed messages per second. Each cell is the median of four fork means. The bars for all twelve sizes show absolute throughput in messages/s. The difference column compares each implementation’s median with RefTracker’s median at the same size.

Comparing variants within each round at 1 MiB, RefTracker’s median paired differences were −0.3% against Netty, −0.6% against the pooled copy, +1.8% against the fresh copy and +2.6% against GC. Each comparison changed direction across the four rounds. The run establishes that sharing eliminates a payload copy. It gives no consistent throughput winner at this size.

| Payload | RefTracker | Netty | Fresh + GC | Pooled copy | Fresh copy |
|---|---:|---:|---:|---:|---:|
| 64 B | 660.15 | 601.73 | 1,721.80 | 705.59 | 792.55 |
| 256 B | 1,501.15 | 1,395.55 | 1,476.26 | 1,439.51 | 1,531.50 |
| 512 B | 1,247.61 | 1,283.76 | 1,380.77 | 1,296.89 | 1,371.58 |
| 1 KiB | 1,017.38 | 988.08 | 1,060.01 | 983.61 | 1,009.72 |
| 4 KiB | 450.03 | 455.73 | 462.60 | 445.77 | 452.13 |
| 16 KiB | 137.92 | 140.21 | 128.23 | 134.67 | 133.23 |
| 32 KiB | 74.03 | 73.14 | 72.19 | 72.36 | 72.39 |
| 64 KiB | 37.55 | 36.43 | 37.02 | 36.95 | 37.48 |
| 128 KiB | 19.00 | 18.62 | 18.69 | 19.10 | 18.70 |
| 256 KiB | 9.47 | 9.56 | 9.37 | 9.63 | 9.44 |
| 512 KiB | 4.81 | 4.83 | 4.54 | 4.59 | 4.64 |
| 1 MiB | 2.39 | 2.41 | 2.32 | 2.40 | 2.35 |

![Measured throughput from 64 B to 1 KiB](charts/slow-small-en.svg)

![Measured throughput from 4 to 64 KiB](charts/slow-medium-en.svg)

![Completed messages per second for five implementations from 128 KiB to 1 MiB, with differences relative to RefTracker](charts/slow-large-en.svg)

## Allocation per message

Bytes per completed message from the JMH GC profiler. The two allocating modes create one object and its array each time. The pooled modes keep their payload arrays. Fixed measurement overhead amortizes over fewer messages for large payloads. For example, a small nonzero value for a pooled mode does not imply that a new payload array was created.

| Payload | RefTracker | Netty | Fresh + GC | Pooled copy | Fresh copy |
|---|---:|---:|---:|---:|---:|
| 64 B | 0.5 | 0.4 | 104.0 | 0.7 | 104.1 |
| 256 B | 1.0 | 1.0 | 296.0 | 1.0 | 296.0 |
| 512 B | 0.3 | 0.3 | 552.1 | 1.3 | 552.1 |
| 1 KiB | 1.0 | 1.2 | 1,064.1 | 0.3 | 1,064.1 |
| 4 KiB | 1.0 | 1.2 | 4,136.1 | 0.2 | 4,136.2 |
| 16 KiB | 0.5 | 0.5 | 16,424.5 | 0.7 | 16,424.5 |
| 32 KiB | 0.9 | 1.0 | 32,809.0 | 1.0 | 32,809.0 |
| 64 KiB | 1.9 | 1.9 | 65,577.9 | 1.9 | 65,577.9 |
| 128 KiB | 3.8 | 3.7 | 131,115.8 | 3.6 | 131,115.8 |
| 256 KiB | 7.4 | 7.5 | 262,191.5 | 7.3 | 262,191.4 |
| 512 KiB | 14.6 | 14.6 | 524,343.6 | 15.3 | 524,343.3 |
| 1 MiB | 29.4 | 29.0 | 1,048,645.9 | 29.0 | 1,048,645.4 |

For 1 MiB payloads, the JMH GC profiler reported **0 collections** for RefTracker in each of four forks. With fresh instances it reported **58, 58, 59 and 60 collections**, with **27, 23, 26 and 24 ms** of aggregate collector time respectively. Each fork contributed four 300 ms measurement intervals after warmup. These counters give neither the CPU cost of all collector activity nor the latency of individual messages. [Raw GC observations](../benchmarks/results-slow/jmh.jsonl.gz)

## When G1 pauses a batch

This follow-up uses the current tracker and the same producer, relay, delayed reader, payload checks and 16-message windows. A custom Java Flight Recorder event spans each window from before the first instance is borrowed or allocated until all 16 have completed. The two modes use the same G1 heap. Every window has an index and shares a clock with the top-level `jdk.GCPhasePause` events. No explicit collection runs. Each fork warms up for 1.5 s, then records 32,768 windows at 1 KiB or 2,048 at 512 KiB. Four paired rounds reverse the order of the two modes. The cases cover both a small payload and one near G1’s large-object threshold, with 64 MiB and 256 MiB heaps. Both heap configurations selected 1 MiB regions. With its header, a fresh 512 KiB byte array exceeds half a region and enters G1’s humongous allocation path. [G1 heap layout and large objects](https://docs.oracle.com/en/java/javase/25/gctuning/garbage-first-g1-garbage-collector1.html)

| Payload | Heap | Mode | Messages/s | Batch p99 (ms) | Batches with a pause | Elapsed time in pauses¹ |
|---|---:|---|---:|---:|---:|---:|
| 1 KiB | 64 MiB | RefTracker | 1,022,750 | 0.029 | 0.00 % | 0.00 % |
| 1 KiB | 64 MiB | Fresh + GC | 1,082,081 | 0.029 | 0.04 % | 0.49 % |
| 1 KiB | 256 MiB | RefTracker | 990,501 | 0.031 | 0.00 % | 0.00 % |
| 1 KiB | 256 MiB | Fresh + GC | 1,081,800 | 0.028 | 0.01 % | 0.72 % |
| 512 KiB | 64 MiB | RefTracker | 4,803 | 3.853 | 0.00 % | 0.00 % |
| 512 KiB | 64 MiB | Fresh + GC | 4,334 | 5.429 | 99.61 % | 4.79 % |
| 512 KiB | 256 MiB | RefTracker | 4,830 | 3.897 | 0.00 % | 0.00 % |
| 512 KiB | 256 MiB | Fresh + GC | 4,590 | 4.200 | 15.39 % | 1.95 % |

¹ Throughput and batch p99 are medians of the four fork statistics. The two pause percentages aggregate all four forks. Elapsed time in pauses counts only the overlap of recorded stop-the-world pauses with measured windows, divided by total elapsed time. Batch p99 includes queueing and work for 16 messages at a time. This closed-loop experiment adds backpressure between batches. An individual message or an independently paced source has a different latency distribution. The comparison includes allocation, initialization, pool access and reference counting, so the entire throughput difference cannot be attributed to stop-the-world pauses. [Per-fork statistics](../benchmarks/results-slow/gc-windows.csv) · [All window timings and overlap (gzip)](../benchmarks/results-slow/gc-windows.csv.gz) · [JFR harness](../benchmarks/GcWindows.java)

## Sharing a formatted text record

A producer formats `sym=MSFT|seq=123|body=…`, varying the symbol and decimal sequence. The body is an existing ASCII string. One worker reads the routing field, the other checksums the entire record against an independently computed value. The producer can publish up to 16 records and waits for both workers at the end of the batch. All variants format and deliver the same content. The body sizes exclude the record header.

- **RefTracker + builder** uses a pool of 16 pre-sized builders. Each reader owns a right. The last reader returns the builder to the stock.
- **Local builder → String** reuses one producer-local builder and sends its immutable `toString()` snapshot to both readers.
- **String (+)** concatenates the fields in one Java expression with a runtime sequence number.
- **Fresh shared builder** allocates one pre-sized builder per record and shares it read-only, avoiding an immutable snapshot.
- **Builder per slot** reuses the 16 builders under the fixed batch barrier. Knowing exactly when both readers finish makes a reference count unnecessary here.

| Body (characters) | Formatting and sharing | Messages/s | Allocated B/message | G1 collections per fork² |
|---:|---|---:|---:|---:|
| 32 | RefTracker + builder | 4,862,373 | 5.74 | 1 |
| 32 | Local builder → String | 15,757,013 | 96.00 | 22–26 |
| 32 | String (+) | 17,471,008 | 96.00 | 24–28 |
| 32 | Fresh shared builder | 13,670,071 | 104.00 | 16–27 |
| 32 | Builder per slot | 18,186,609 | 0.00 | 0 |
| 1,024 | RefTracker + builder | 2,189,055 | 0.53 | 0 |
| 1,024 | Local builder → String | 2,690,465 | 1,088.01 | 44–47 |
| 1,024 | String (+) | 2,684,696 | 1,088.01 | 41–47 |
| 1,024 | Fresh shared builder | 2,713,262 | 1,096.01 | 44–46 |
| 1,024 | Builder per slot | 2,826,803 | 0.01 | 0 |
| 16,384 | RefTracker + builder | 184,191 | 0.13 | 0 |
| 16,384 | Local builder → String | 185,890 | 16,448.11 | 47–48 |
| 16,384 | String (+) | 180,152 | 16,448.12 | 45–48 |
| 16,384 | Fresh shared builder | 184,391 | 16,456.11 | 47–48 |
| 16,384 | Builder per slot | 187,026 | 0.11 | 0 |

² Each cell has four independent JMH forks on the same M2 and HotSpot 27.0.1.1, with a fixed 128 MiB G1 heap. Each fork runs three 250 ms warmups and four 300 ms measurement intervals. The table gives median throughput and allocation across forks, and the range of collection counts in the measurement intervals. The profiler includes amortized harness activity. Identical output does not imply identical JDK formatting and copying costs. [All 60 forks](../benchmarks/results-slow/text-fanout.csv) · [Text benchmark](../benchmarks/TextFanout.java)

The mutable modes use exclusive construction, safe publication and read-only access by the workers. The next producer cannot reset a builder until the readers have finished. A receiver that requires a `String`, or retains text without participating in the ownership protocol, needs an immutable snapshot. RefTracker is useful when readers can hand work onward or finish independently of a fixed transport slot.

## One minute under sustained load

The earlier JMH sweep measures 1.2 s per JVM. This already captures 47–48 collections on large text records produced by `toString()`. The separate JFR measurements of 512 KiB payloads last 6.77–7.76 s per JVM. To check sustained behavior, this experiment reuses the two pipelines, keeps their workers running and repeats 16-message batches as fast as the readers complete them. Each fork warms up for 8 s, then runs **60 s continuously**. Six 10 s intervals preserve the throughput history. Two fresh JVMs per strategy reverse the execution order between rounds A and B. Same M2, JDK and G1. Fixed heaps of 64 MiB for 512 KiB payloads and 128 MiB for text records with 16,384-character ASCII bodies.

| Measured path | Messages/s (A / B) | Allocation (MiB/s) | G1 pauses (A / B) | Time paused | Full GC |
|---|---:|---:|---:|---:|---:|
| Instances · RefTracker | 4,652 / 4,771 | <0.001 | 0 / 0 | 0.00 % | 0 |
| Fresh instances | 4,503 / 4,437 | 2,235.103 | 14,262 / 13,948 | 3.65 % | 0 |
| Text · RefTracker | 186,187 / 184,473 | 0.025 | 0 / 0 | 0.00 % | 0 |
| Local builder → String | 182,821 / 185,520 | 2,888.909 | 2,330 / 2,364 | 0.77 % | 0 |

With fresh instances, the JVM allocates **130–132 GiB per minute** in a 64 MiB heap. G1 reports at most **14 MiB** occupied after the measured pauses. For text snapshots, the corresponding high is **1 MiB** in the 128 MiB heap, at log precision. The text path stays close to pooled throughput despite more than two thousand short pauses per minute. The collector reclaimed temporary objects at the rate this workload produced them.

Throughput A and B counts completed messages in each minute. Allocation rate is the JVM-wide estimate from `ThreadMXBean`. Unified G1 logs give the count and duration of pauses ending inside the measured intervals, with millisecond timestamp resolution. The pause percentage covers the combined 120 s and excludes concurrent collector work. No collection is forced. The producer waits for each batch to finish, so arrival rate adapts to the pipeline. This measures sustained allocation pressure at the tested concurrency. It does not locate the maximum offered load G1 can handle. [All 48 intervals](../benchmarks/results-slow/sustained/intervals.csv) · [G1 logs](../benchmarks/results-slow/sustained) · [Timed loop](../benchmarks/SustainedGc.java)

The Full GC experiment uses the same pipeline to compare explicit requests with allocation-driven collections. A separate Serial GC control runs the same stock with Netty reference counting. [Full GC methods and logs](../benchmarks/results-slow/full-gc/)

## When memory affects the choice

At **1 MiB**, with **16 tasks deliberately held** and all relay rights already returned, the JVM reported about **34 MiB** of occupied heap for RefTracker and Netty, and about **42 MiB** for either copy strategy. The four ring-owned source arrays explain the extra live payload in the copy modes. Once everything drained, the GC-only case fell to **1.7 MiB** of occupied heap, while RefTracker kept **33.7 MiB** for reuse. G1 chose 1 MiB regions here. A 1 MiB byte array plus its header occupies two regions, which explains why sixteen such arrays can account for roughly 32 MiB of heap occupancy. [G1 and humongous objects](https://docs.oracle.com/en/java/javase/25/gctuning/garbage-first-g1-garbage-collector1.html)

OS resident memory behaved differently. At that drained checkpoint the median process RSS was about **77 MiB** for RefTracker and **119 MiB** for freshly allocated instances, even though the latter had less live heap. RSS includes runtime, code, thread stacks and resident pages the JVM can reuse. These are warmed snapshots under a fixed heap, not peaks or process size limits. The focused sample shows when the pool retains capacity or copying requires two working sets. [1 MiB heap and RSS observations](../benchmarks/results-slow/memory-1m.csv)

## Machine and reproduction

MacBook Air (Mac14,2), Apple M2, 8 CPU cores (4 performance and 4 efficiency), 16 GiB unified memory, macOS 27.0.1 arm64. HotSpot 27.0.1.1, G1, `-Xms256m -Xmx256m`, Disruptor 4.0.0, Netty 4.2.21.Final, JMH 1.37. Three application threads, no core pinning. All 12 payload sizes are binary units and exclude object headers.

The throughput run used 240 sequential JVMs, three 250 ms warmups and four 300 ms measurements per fork. Modes run in opposite order in paired rounds at each size. JMH creates a fresh fork for each cell. The separate memory campaign used three JVMs for each size and mode (180 processes). Each warmed up for 12 windows, held 16 tasks, then drained them. There were three explicit full collections before each heap reading, and the parent sampled process RSS with `ps` at that same checkpoint. Forced collections and RSS sampling took place outside the throughput runs.

```sh
export JAVA_HOME=/path/to/a/full/jdk
python3 benchmarks/slow.py throughput --out build/slow-run
python3 benchmarks/slow.py memory --out build/slow-memory
python3 benchmarks/gc_windows.py --out build/gc-windows
python3 benchmarks/text_fanout.py --out build/text-fanout.csv
python3 benchmarks/sustained_gc.py --out build/sustained
python3 benchmarks/full_gc.py --out build/full-gc
python3 benchmarks/full_gc.py --pool-control --out build/pool-control
# A short run for the four largest payload sizes
python3 benchmarks/slow.py throughput --sizes 131072 262144 524288 1048576 --rounds 1 --out build/large-smoke
```

[Java benchmark](../benchmarks/SlowHandoff.java) · [All throughput forks](../benchmarks/results-slow/forks.csv) · [Raw JMH observations (gzip)](../benchmarks/results-slow/jmh.jsonl.gz) · [Chart generator](../benchmarks/slow_report.py)
