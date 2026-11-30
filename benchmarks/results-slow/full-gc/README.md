# Full GC benchmark method

A producer fills a 512 KiB payload. The relay shares it with a downstream reader, which checks every byte. Each batch drains its 16 messages. RefTracker reuses the instances. The fresh allocation control creates an instance and payload per message. Both paths share their payload by reference. [Pipeline](../../SlowHandoff.java)

Each JVM warms up for 8,192 messages and processes 32,768 timed messages. The explicit G1 case calls `System.gc()` every 2,048 timed messages, after the readers finish a batch. It includes all 16 requests in elapsed time. Other cases use ordinary collection. G1 and Serial use equal minimum and maximum heap sizes. [Java fixture](../../FullGc.java)

The same-pool control uses Serial GC with a 32 MiB heap. RefTracker and Netty use the same 16-instance stock. The third strategy uses fresh allocation. Each variant checks the same messages with the same relay and reader. The measurements use six independent JVMs per variant. [M4 results](../../../docs/benchmarks-m4.md)

The raw logs include startup and warmup. The driver counts pause completion timestamps in the measured interval `(start_ms, end_ms]`. It reports total pause time, Full GC pause time and the longest Full GC.

```sh
python3 benchmarks/full_gc.py --out build/full-gc
python3 benchmarks/full_gc.py --pool-control --out build/pool-control
```
