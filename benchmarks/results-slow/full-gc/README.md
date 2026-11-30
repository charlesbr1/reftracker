# Requested and allocation-driven Full GC

The producer fills the 512 KiB array inside each instance and sends the instance to a relay. The relay shares that instance with a slower reader and continues. The reader verifies the sequence and checksums every byte. Each batch drains all 16 messages before the producer starts the next batch. In the `tracked` case the last return puts the instance back into a 16-entry pool. In the `gc` case the producer allocates a fresh object and array for every message. Both paths transfer the original payload without copying it. [Pipeline](../../SlowHandoff.java)

Each JVM warmed up on 8,192 messages and then processed 32,768 timed messages (16 GiB of payload). The initial allocation of the pool happens before warmup. In the explicit G1 case, the producer calls `System.gc()` every 2,048 timed messages, after the readers have finished the batch. All 16 calls count towards elapsed time, including the final call. At this point all pooled instances are still reachable and fresh instances can be reclaimed. The other three cases run the same work without an explicit request. The 64 MiB G1 control isolates the effect of the requests. The two 32 MiB cases compare collectors under the same configured heap limit. [Timed loop](../../FullGc.java)

Four rounds ran sequentially, each case in a fresh JVM. The first strategy alternated between rounds and each collector/heap configuration took a turn running first. Hardware was a MacBook Air (Mac14,2), Apple M2, four performance and four efficiency cores, 16 GiB unified memory, macOS 27.0.1 arm64. Software was HotSpot 27.0.1.1+4-22, Disruptor 4.0.0, three application threads, no core pinning. The driver sets equal minimum and maximum heap sizes and disables concurrent explicit GC.

## Read the results

Throughput is the median of four per-JVM message rates. Full GC counts are the range per JVM during measurement. The CSV also gives the summed duration of all logged GC pauses, the portion spent in Full GC and the longest Full GC per trial. The logs include startup and warmup. To reproduce the CSV counts, select pause completion timestamps in `(start_ms, end_ms]`. The timestamps have millisecond resolution. Concurrent cycles are excluded from pause time. The driver checks that all requested collections appear as `Pause Full (System.gc())` in the measured window. [Trial data](trials.csv) · [Java contract for System.gc()](https://docs.oracle.com/en/java/javase/25/docs/api/java.base/java/lang/System.html#gc())

## Same pool with Netty

To separate reuse from the choice of reference counter, we repeated the automatic Serial GC case at 32 MiB in 18 fresh JVMs on the same machine. Each of the six rounds used a different permutation of RefTracker, Netty and fresh allocation. All variants used the same relay and delayed reader, batch size, warmup and measured work. Both pooled variants used the same queue implementation and stock of 16 instances. Netty 4.2.21.Final used `AbstractReferenceCounted.retain()` and `release()`. The RefTracker adapter assigned a cached text id at checkout. Neither path performed an id lookup.

| Strategy | Median messages/s | Range across six JVMs | Full GCs per measured JVM |
|---|---:|---:|---:|
| RefTracker | 4,806 | 4,651–4,848 | 0 |
| Netty | 4,823 | 4,706–4,845 | 0 |
| Fresh allocation | 4,082 | 3,922–4,146 | 509–511 |

Both pools outperformed fresh allocation in all six rounds and logged zero GC pauses in their measured windows. RefTracker led Netty three times. The paired difference in throughput relative to Netty ranged from −2.56% to +0.81%. The earlier four-round comparison and this six-round control are separate campaigns. [All 18 trials](pool-control/trials.csv) · [GC logs](pool-control/)

## Reproduce

From the repository root, set `JAVA_HOME` to the JDK under test, then run into a new directory.

```sh
python3 benchmarks/full_gc.py --out build/full-gc
python3 benchmarks/full_gc.py --pool-control --out build/pool-control
```

The driver downloads the pinned benchmark dependencies on first use, checks their digests, compiles the sources and writes one compressed GC log per JVM alongside `trials.csv`. [Runner and JVM flags](../../full_gc.py)

A preliminary G1 heap sweep used 64 warmup batches and 256 measured batches, one JVM per cell, without explicit requests. Both strategies completed at each requested heap size from 17 through 20 MiB and at 24, 28 and 32 MiB. At a requested 16 MiB both JVMs logged four Full GCs and terminated with `OutOfMemoryError` before reporting throughput. HotSpot can round requested heap sizes up for alignment. These short runs are recorded separately from the four-round comparison. [Heap sweep, including failures](g1-heap-pilot.csv)
