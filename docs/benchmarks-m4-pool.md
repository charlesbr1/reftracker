# Pools, transports and workers on Apple M4

English · [Français](benchmarks-m4-pool.fr.md) · [Full M4 campaign](benchmarks-m4.md) · [Memory guide](footprint.md)

These focused comparisons use 1343 independent JVMs, JMH 1.37 and HotSpot 27.0.1.1+4-22. Each scenario is ordered by its unrounded throughput median. The paired change is calculated within each round, relative to each experiment’s control. The range records the smallest and largest paired changes. Three independent pipelines use nine active application threads and three separate stocks. Close results can change order between rounds.

## Results by workload

- [Stocks for reusable instances](#stocks-for-reusable-instances)
- [Per-slot parity versus ArrayBlockingQueue](#per-slot-parity-versus-arrayblockingqueue)
- [Transport with the same RefTracker stock](#transport-with-the-same-reftracker-stock)
- [A minimal SPSC transport with RefTracker](#a-minimal-spsc-transport-with-reftracker)
- [SPSC ring capacity](#spsc-ring-capacity)
- [Ownership by message or group](#ownership-by-message-or-group)
- [Fixed fan-out with more readers](#fixed-fan-out-with-more-readers)
- [Instance stock size and readers per checkout](#instance-stock-size-and-readers-per-checkout)
- [Concurrent producers on one pool](#concurrent-producers-on-one-pool)
- [Concurrent producers on one ring](#concurrent-producers-on-one-ring)
- [Up to one million instances](#up-to-one-million-instances)
- [Producer checkout helpers](#producer-checkout-helpers)
- [NDJSON telemetry throughput](#ndjson-telemetry-throughput)
- [Live heap of large stocks](#live-heap-of-large-stocks)
- [NDJSON telemetry allocations](#ndjson-telemetry-allocations)
- [Platform and virtual worker throughput](#platform-and-virtual-worker-throughput)
- [Platform and virtual worker allocations](#platform-and-virtual-worker-allocations)

## Stocks for reusable instances

All cases use RefTracker 0.9, Disruptor for transport, a 16-instance stock and payloads without IDs. Each pipeline has one borrower and two workers who can return the last right. JCTools MPSC assumes a single borrower. The bitmaps and per-slot flags also assume a single borrower and choose slots without FIFO ordering. Every stock uses a fixed capacity.

![Stocks for reusable instances](charts/m4-pool-stock-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 pipeline | 1 | Per-slot flags | 1,667,948 | 1,577,411 – 1,757,656 | 0.042 | +61.6 | +57.1 – +79.0 |
| 64 B · 1 pipeline | 2 | JCTools MpscArrayQueue | 1,030,488 | 1,018,667 – 1,101,131 | 0.074 | +3.3 | +0.8 – +5.7 |
| 64 B · 1 pipeline | 3 | Shared bitmap | 1,004,599 | 971,298 – 1,036,138 | 0.072 | 0.0 | -4.3 – +1.4 |
| 64 B · 1 pipeline | 4 | ArrayBlockingQueue | 996,446 | 974,484 – 1,083,187 | 0.544 | 0.0 | 0.0 – 0.0 |
| 64 B · 1 pipeline | 5 | Drained bitmap | 674,179 | 671,766 – 680,097 | 0.103 | -32.5 | -37.2 – -30.8 |
| 64 B · 3 pipelines | 1 | Shared bitmap | 1,997,564 | 1,914,168 – 2,236,764 | 0.088 | +25.6 | +12.3 – +37.7 |
| 64 B · 3 pipelines | 2 | ArrayBlockingQueue | 1,633,500 | 1,520,538 – 1,733,981 | 1.299 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 pipelines | 3 | Per-slot flags | 1,586,843 | 1,498,632 – 1,680,524 | 0.107 | -0.6 | -11.8 – +3.4 |
| 64 B · 3 pipelines | 4 | JCTools MpscArrayQueue | 1,311,923 | 1,251,286 – 1,448,761 | 0.137 | -16.9 | -27.8 – -10.8 |
| 64 B · 3 pipelines | 5 | Drained bitmap | 1,203,192 | 1,104,122 – 1,238,642 | 0.143 | -27.9 | -32.1 – -20.1 |
| 4 KiB · 1 pipeline | 1 | JCTools MpscArrayQueue | 556,139 | 555,782 – 556,990 | 0.135 | +1.2 | -1.2 – +4.5 |
| 4 KiB · 1 pipeline | 2 | Drained bitmap | 556,018 | 553,387 – 574,812 | 0.125 | +0.8 | -1.0 – +8.0 |
| 4 KiB · 1 pipeline | 3 | ArrayBlockingQueue | 549,339 | 532,095 – 563,944 | 0.147 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 pipeline | 4 | Shared bitmap | 545,532 | 537,597 – 546,007 | 0.127 | -1.4 | -3.2 – +2.4 |
| 4 KiB · 1 pipeline | 5 | Per-slot flags | 545,018 | 542,086 – 547,404 | 0.127 | -0.8 | -3.8 – +2.9 |
| 4 KiB · 3 pipelines | 1 | Drained bitmap | 1,231,578 | 1,189,840 – 1,273,285 | 0.138 | +3.4 | +2.2 – +13.1 |
| 4 KiB · 3 pipelines | 2 | JCTools MpscArrayQueue | 1,166,571 | 1,094,233 – 1,297,211 | 0.160 | -1.2 | -5.1 – +12.5 |
| 4 KiB · 3 pipelines | 3 | ArrayBlockingQueue | 1,153,140 | 1,125,954 – 1,240,801 | 1.592 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 pipelines | 4 | Shared bitmap | 1,065,929 | 1,022,303 – 1,149,331 | 0.161 | -9.2 | -14.6 – +2.1 |
| 4 KiB · 3 pipelines | 5 | Per-slot flags | 1,053,093 | 1,039,044 – 1,148,009 | 0.159 | -7.8 | -15.9 – -0.4 |

[Raw JMH data](../benchmarks/results-m4/supplements/stock)

## Per-slot parity versus ArrayBlockingQueue

Both modes use RefTracker 0.9, a 16-instance stock, Disruptor for transport and payloads without IDs. The parity stock has one borrower who remembers which parity it claimed for each slot. The final holder publishes the next parity with one release store to that slot. The borrower scans the slots for a new parity with acquire reads. Slot choice has no FIFO ordering.

![Per-slot parity versus ArrayBlockingQueue](charts/m4-pool-parity-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 pipeline | 1 | ArrayBlockingQueue | 994,356 | 955,471 – 1,257,487 | 0.526 | 0.0 | 0.0 – 0.0 |
| 64 B · 1 pipeline | 2 | Per-slot parity | 801,193 | 677,804 – 924,612 | 0.088 | -27.4 | -32.8 – -6.4 |
| 64 B · 3 pipelines | 1 | ArrayBlockingQueue | 1,663,609 | 1,545,087 – 1,913,185 | 1.324 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 pipelines | 2 | Per-slot parity | 1,232,142 | 1,184,464 – 1,259,695 | 0.138 | -25.8 | -38.1 – -18.5 |
| 4 KiB · 1 pipeline | 1 | ArrayBlockingQueue | 558,275 | 529,880 – 569,063 | 0.355 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 pipeline | 2 | Per-slot parity | 547,373 | 546,915 – 547,459 | 0.125 | -2.0 | -3.8 – +3.3 |
| 4 KiB · 3 pipelines | 1 | ArrayBlockingQueue | 1,235,129 | 1,141,520 – 1,253,095 | 1.566 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 pipelines | 2 | Per-slot parity | 1,150,353 | 1,092,716 – 1,232,276 | 0.147 | -6.9 | -12.8 – +8.0 |

[Raw JMH data](../benchmarks/results-m4/supplements/parity)

## Transport with the same RefTracker stock

Each transport uses the same RefTracker 0.9 stock and the same three application threads per pipeline. The producer assigns a cached text ID and workers transfer owned rights. The first stage admits at most four messages until the relay finishes. Each path uses active waiting. Each batch verifies a delayed read after the original transport position has been reused.

![Transport with the same RefTracker stock](charts/m4-pool-transport-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 pipeline | 1 | Disruptor | 1,887,168 | 1,839,787 – 1,916,057 | 0.312 | +22.9 | +19.5 – +25.2 |
| 64 B · 1 pipeline | 2 | ArrayBlockingQueue | 1,535,631 | 1,529,788 – 1,540,038 | 14.998 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 pipelines | 1 | Disruptor | 3,832,092 | 3,734,691 – 3,915,562 | 1.104 | +36.9 | +24.5 – +46.1 |
| 64 B · 3 pipelines | 2 | ArrayBlockingQueue | 2,798,834 | 2,555,400 – 3,145,442 | 18.513 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 pipeline | 1 | Disruptor | 562,941 | 549,998 – 576,012 | 0.047 | +8.8 | +4.7 – +12.4 |
| 4 KiB · 1 pipeline | 2 | ArrayBlockingQueue | 517,542 | 511,536 – 525,071 | 43.231 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 pipelines | 1 | Disruptor | 970,018 | 890,677 – 1,010,320 | 0.391 | +11.5 | -3.9 – +13.5 |
| 4 KiB · 3 pipelines | 2 | ArrayBlockingQueue | 894,594 | 841,049 – 926,472 | 32.631 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 1 pipeline | 1 | Disruptor | 3,111 | 2,971 – 3,116 | 6.804 | +0.1 | -4.2 – +3.6 |
| 1 MiB · 1 pipeline | 2 | ArrayBlockingQueue | 3,106 | 3,003 – 3,113 | 49.569 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 3 pipelines | 1 | Disruptor | 5,582 | 5,329 – 5,609 | 4.414 | +0.1 | -3.4 – +2.5 |
| 1 MiB · 3 pipelines | 2 | ArrayBlockingQueue | 5,544 | 5,474 – 5,583 | 30.226 | 0.0 | 0.0 – 0.0 |

[Raw JMH data](../benchmarks/results-m4/supplements/transport)

## A minimal SPSC transport with RefTracker

Each transport uses the same RefTracker 0.9 stock and the same three application threads per pipeline. The producer assigns a cached text ID and workers transfer owned rights. The first stage admits at most four messages until the relay finishes. Each path uses active waiting. Each batch verifies a delayed read after the original transport position has been reused. Both SPSC arrays use a JDK Object[] and VarHandle release/acquire with one publisher and one relay. ArrayBlockingQueue, Disruptor and the first SPSC variant report relay progress using an LMAX Sequence. The standalone array keeps each slot occupied until the relay finishes, so that slot’s release and acquire operations enforce the same four-item limit.

![A minimal SPSC transport with RefTracker](charts/m4-pool-minimal-transport-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 pipeline | 1 | Standalone SPSC array | 1,895,300 | 1,866,432 – 1,920,866 | 0.123 | +13.1 | +11.2 – +13.7 |
| 64 B · 1 pipeline | 2 | SPSC array with a shared gate | 1,881,828 | 1,877,816 – 1,901,165 | 0.040 | +11.2 | +11.1 – +15.4 |
| 64 B · 1 pipeline | 3 | Disruptor | 1,847,629 | 1,842,231 – 1,915,364 | 0.212 | +10.7 | +9.0 – +13.1 |
| 64 B · 1 pipeline | 4 | ArrayBlockingQueue | 1,690,341 | 1,646,987 – 1,693,643 | 8.466 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 pipelines | 1 | Standalone SPSC array | 3,902,372 | 3,884,687 – 3,994,885 | 0.940 | +27.5 | +23.3 – +44.3 |
| 64 B · 3 pipelines | 2 | SPSC array with a shared gate | 3,877,310 | 3,806,291 – 3,893,004 | 0.878 | +25.4 | +20.8 – +43.5 |
| 64 B · 3 pipelines | 3 | Disruptor | 3,863,125 | 3,726,371 – 3,912,247 | 1.153 | +24.9 | +19.2 – +43.0 |
| 64 B · 3 pipelines | 4 | ArrayBlockingQueue | 3,094,561 | 2,710,294 – 3,151,847 | 17.716 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 pipeline | 1 | Standalone SPSC array | 572,516 | 570,741 – 573,518 | 0.043 | +12.6 | +10.3 – +13.6 |
| 4 KiB · 1 pipeline | 2 | Disruptor | 563,937 | 550,303 – 578,603 | 0.039 | +10.4 | +8.2 – +13.6 |
| 4 KiB · 1 pipeline | 3 | SPSC array with a shared gate | 560,264 | 559,471 – 572,532 | 0.043 | +10.7 | +9.1 – +11.4 |
| 4 KiB · 1 pipeline | 4 | ArrayBlockingQueue | 508,438 | 502,444 – 519,634 | 39.430 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 pipelines | 1 | Standalone SPSC array | 997,444 | 984,573 – 1,006,737 | 0.372 | +9.4 | +6.8 – +16.4 |
| 4 KiB · 3 pipelines | 2 | SPSC array with a shared gate | 992,614 | 959,664 – 1,029,488 | 0.359 | +9.0 | +3.1 – +19.8 |
| 4 KiB · 3 pipelines | 3 | Disruptor | 984,849 | 903,433 – 1,008,140 | 0.472 | +10.2 | -3.0 – +13.2 |
| 4 KiB · 3 pipelines | 4 | ArrayBlockingQueue | 910,324 | 859,289 – 931,197 | 33.409 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 1 pipeline | 1 | Standalone SPSC array | 3,116 | 3,114 – 3,117 | 6.680 | +0.1 | +0.1 – +0.3 |
| 1 MiB · 1 pipeline | 2 | Disruptor | 3,116 | 3,112 – 3,122 | 6.706 | +0.2 | 0.0 – +0.3 |
| 1 MiB · 1 pipeline | 3 | SPSC array with a shared gate | 3,116 | 3,112 – 3,120 | 6.682 | +0.1 | +0.1 – +0.3 |
| 1 MiB · 1 pipeline | 4 | ArrayBlockingQueue | 3,111 | 3,108 – 3,114 | 46.564 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 3 pipelines | 1 | Disruptor | 5,595 | 5,537 – 5,638 | 4.383 | +0.3 | -1.2 – +1.6 |
| 1 MiB · 3 pipelines | 2 | ArrayBlockingQueue | 5,571 | 5,476 – 5,696 | 35.371 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 3 pipelines | 3 | Standalone SPSC array | 5,563 | 5,519 – 5,602 | 4.387 | -0.1 | -3.1 – +2.3 |
| 1 MiB · 3 pipelines | 4 | SPSC array with a shared gate | 5,539 | 5,338 – 5,546 | 4.394 | -0.5 | -6.3 – +1.1 |

[Raw JMH data](../benchmarks/results-m4/supplements/minimal-transport)

## SPSC ring capacity

One producer, one relay and one asynchronous reader use the same 128-instance pool at every depth. The relay holds its slot until it returns its right. The asynchronous reader still checks the first instance after the producer has made another 64 publications. Each result counts fully completed messages under sustained load, with four slots as the paired control.

![SPSC ring capacity](charts/m4-pool-spsc-capacity-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B | 1 | 4 slots | 2,004,457 | 1,958,906 – 2,031,931 | 0.038 | 0.0 | 0.0 – 0.0 |
| 64 B | 2 | 64 slots | 1,998,646 | 1,937,035 – 2,033,862 | 0.037 | -0.3 | -4.7 – +3.8 |
| 64 B | 3 | 16 slots | 1,990,494 | 1,984,312 – 2,039,420 | 0.028 | -0.3 | -2.1 – +3.1 |
| 64 B | 4 | 8 slots | 1,976,842 | 1,975,601 – 1,979,471 | 0.030 | -1.3 | -2.8 – +0.9 |
| 64 B | 5 | 2 slots | 1,946,999 | 1,922,909 – 1,971,101 | 0.035 | -2.8 | -5.3 – +0.5 |
| 64 B | 6 | 1 slot | 1,792,340 | 1,768,873 – 1,812,019 | 0.023 | -10.9 | -12.2 – -7.5 |
| 4 KiB | 1 | 8 slots | 550,518 | 513,970 – 561,388 | 0.047 | -0.4 | -5.4 – +2.2 |
| 4 KiB | 2 | 4 slots | 545,581 | 543,140 – 563,521 | 0.046 | 0.0 | 0.0 – 0.0 |
| 4 KiB | 3 | 64 slots | 545,453 | 544,735 – 546,696 | 0.046 | +0.1 | -3.3 – +0.4 |
| 4 KiB | 4 | 16 slots | 545,421 | 542,464 – 563,457 | 0.046 | -0.1 | -3.2 – +3.3 |
| 4 KiB | 5 | 2 slots | 544,845 | 544,628 – 563,759 | 0.045 | +0.1 | -3.3 – +3.3 |
| 4 KiB | 6 | 1 slot | 525,939 | 523,044 – 526,757 | 0.048 | -3.6 | -7.2 – -3.0 |

[Raw JMH data](../benchmarks/results-m4/supplements/spsc-capacity)

## Ownership by message or group

Each Disruptor slot carries a group of 64 B messages. Three fixed readers check every byte. The paired control uses Disruptor gating alone, while the other cases also track rights per message or per group. Every mode reuses a group’s backing array together. These comparisons measure accounting costs within each group size. Throughput counts completed messages.

![Ownership by message or group](charts/m4-pool-batch-ownership-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 1 message per group | 1 | Disruptor | 15,229,691 | 14,900,910 – 15,576,379 | 0.005 | 0.0 | 0.0 – 0.0 |
| 1 message per group | 2 | **RefTracker by group** | **8,427,909** | **8,410,580 – 8,563,405** | **0.008** | **-44.3** | **-45.8 – -43.5** |
| 1 message per group | 3 | **RefTracker by message** | **8,413,420** | **8,189,778 – 8,605,902** | **0.008** | **-44.4** | **-47.4 – -43.0** |
| 4 messages per group | 1 | Disruptor | 23,982,123 | 23,818,395 – 24,253,609 | 0.003 | 0.0 | 0.0 – 0.0 |
| 4 messages per group | 2 | **RefTracker by group** | **19,344,734** | **19,274,186 – 19,822,359** | **0.004** | **-19.0** | **-20.4 – -17.7** |
| 4 messages per group | 3 | **RefTracker by message** | **12,484,337** | **12,348,850 – 12,810,556** | **0.006** | **-47.7** | **-48.6 – -47.2** |
| 16 messages per group | 1 | Disruptor | 33,566,374 | 32,724,941 – 41,597,138 | 0.002 | 0.0 | 0.0 – 0.0 |
| 16 messages per group | 2 | **RefTracker by group** | **29,470,140** | **27,271,951 – 29,510,268** | **0.002** | **-14.8** | **-29.1 – -11.4** |
| 16 messages per group | 3 | **RefTracker by message** | **23,805,598** | **23,783,727 – 23,852,084** | **0.003** | **-29.1** | **-42.7 – -27.3** |

[Raw JMH data](../benchmarks/results-m4/supplements/batch-ownership)

## Fixed fan-out with more readers

A single publisher sends sixteen messages per batch through the same Disruptor ring. Every reader scans every payload. The application runs one producer plus 1, 3, 9, 16, 32 or 64 reader threads, with active waiting. Thread counts above ten exercise oversubscription on this M4. Disruptor-native is the paired control. The ring slot becomes reusable after every fixed reader finishes.

![Fixed fan-out with more readers](charts/m4-pool-ring-scale-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 reader | 1 | Disruptor | 16,905,167 | 16,710,232 – 16,943,085 | 0.004 | 0.0 | 0.0 – 0.0 |
| 64 B · 1 reader | 2 | synchronized | 14,813,232 | 14,687,118 – 15,233,825 | 0.005 | -11.9 | -13.3 – -9.7 |
| 64 B · 1 reader | 3 | Netty | 13,197,648 | 13,101,790 – 15,307,872 | 0.005 | -21.5 | -22.4 – -9.7 |
| 64 B · 1 reader | 4 | Fresh + GC | 13,187,015 | 13,097,988 – 13,192,192 | 104.005 | -22.0 | -22.2 – -21.6 |
| 64 B · 1 reader | 5 | **RefTracker** | **12,899,312** | **12,770,662 – 13,185,929** | **0.005** | **-23.7** | **-24.6 – -21.1** |
| 64 B · 1 reader | 6 | Jetty | 5,151,558 | 4,765,764 – 5,171,339 | 0.043 | -69.6 | -71.8 – -69.1 |
| 64 B · 3 readers | 1 | Disruptor | 13,446,999 | 13,209,064 – 13,672,800 | 0.005 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 readers | 2 | Fresh + GC | 10,332,463 | 9,950,339 – 10,541,554 | 104.007 | -23.1 | -25.4 – -22.3 |
| 64 B · 3 readers | 3 | Netty | 5,775,468 | 5,773,368 – 6,793,537 | 0.012 | -57.0 | -57.8 – -48.6 |
| 64 B · 3 readers | 4 | synchronized | 5,595,327 | 5,134,566 – 5,612,645 | 0.013 | -58.3 | -62.4 – -57.7 |
| 64 B · 3 readers | 5 | **RefTracker** | **5,586,468** | **5,514,525 – 5,620,233** | **0.013** | **-58.6** | **-59.1 – -57.7** |
| 64 B · 3 readers | 6 | Jetty | 3,690,082 | 3,571,266 – 4,276,863 | 0.060 | -72.7 | -73.6 – -67.6 |
| 64 B · 9 readers | 1 | Disruptor | 5,085,969 | 4,912,154 – 5,308,327 | 0.014 | 0.0 | 0.0 – 0.0 |
| 64 B · 9 readers | 2 | Fresh + GC | 3,276,755 | 2,615,420 – 3,749,361 | 104.022 | -34.1 | -50.7 – -27.1 |
| 64 B · 9 readers | 3 | **RefTracker** | **2,026,171** | **1,921,098 – 2,071,908** | **0.034** | **-60.1** | **-63.8 – -58.0** |
| 64 B · 9 readers | 4 | Netty | 1,990,715 | 1,818,774 – 2,079,268 | 0.036 | -61.0 | -63.8 – -59.6 |
| 64 B · 9 readers | 5 | Jetty | 1,289,220 | 893,212 – 1,374,047 | 0.177 | -74.1 | -83.2 – -73.3 |
| 64 B · 9 readers | 6 | synchronized | 1,244,591 | 949,674 – 1,375,794 | 0.059 | -75.6 | -81.5 – -72.6 |
| 64 B · 16 readers | 1 | **RefTracker** | **1,604** | **1,548 – 1,712** | **41.661** | **+7.7** | **-1.9 – +15.3** |
| 64 B · 16 readers | 2 | Netty | 1,600 | 1,544 – 1,631 | 42.005 | +3.6 | +0.3 – +15.0 |
| 64 B · 16 readers | 3 | synchronized | 1,594 | 1,565 – 1,676 | 43.611 | +3.3 | -0.3 – +20.1 |
| 64 B · 16 readers | 4 | Jetty | 1,581 | 1,519 – 1,671 | 126.561 | +2.5 | -6.6 – +24.5 |
| 64 B · 16 readers | 5 | Fresh + GC | 1,559 | 1,524 – 1,645 | 146.960 | +0.4 | -5.2 – +22.6 |
| 64 B · 16 readers | 6 | Disruptor | 1,545 | 1,343 – 1,627 | 43.803 | 0.0 | 0.0 – 0.0 |
| 64 B · 32 readers | 1 | Fresh + GC | 570 | 564 – 584 | 233.227 | +13.3 | -5.1 – +20.9 |
| 64 B · 32 readers | 2 | **RefTracker** | **555** | **526 – 587** | **126.066** | **+9.2** | **-9.6 – +20.6** |
| 64 B · 32 readers | 3 | Jetty | 546 | 531 – 639 | 378.719 | +11.8 | -6.8 – +19.2 |
| 64 B · 32 readers | 4 | Netty | 530 | 467 – 600 | 128.466 | +4.2 | -10.6 – +11.8 |
| 64 B · 32 readers | 5 | synchronized | 530 | 483 – 572 | 132.099 | +5.2 | -18.7 – +18.0 |
| 64 B · 32 readers | 6 | Disruptor | 510 | 474 – 594 | 131.656 | 0.0 | 0.0 – 0.0 |
| 64 B · 64 readers | 1 | synchronized | 202 | 173 – 207 | 282.960 | +2.7 | -9.0 – +13.5 |
| 64 B · 64 readers | 2 | Jetty | 200 | 186 – 207 | 1,044.050 | +4.4 | -6.9 – +13.2 |
| 64 B · 64 readers | 3 | Fresh + GC | 199 | 184 – 211 | 432.681 | +1.1 | -2.8 – +15.9 |
| 64 B · 64 readers | 4 | Netty | 199 | 183 – 208 | 313.945 | +5.2 | -8.4 – +11.1 |
| 64 B · 64 readers | 5 | **RefTracker** | **197** | **194 – 218** | **331.163** | **+4.5** | **-2.2 – +15.1** |
| 64 B · 64 readers | 6 | Disruptor | 191 | 182 – 200 | 333.644 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 reader | 1 | Fresh + GC | 606,701 | 606,386 – 608,400 | 4,136.115 | +14.6 | +14.4 – +15.0 |
| 4 KiB · 1 reader | 2 | Netty | 596,590 | 593,698 – 604,823 | 0.118 | +12.9 | +11.9 – +14.1 |
| 4 KiB · 1 reader | 3 | synchronized | 590,690 | 590,443 – 610,350 | 0.118 | +11.7 | +11.4 – +15.1 |
| 4 KiB · 1 reader | 4 | Jetty | 578,879 | 576,781 – 579,490 | 0.376 | +9.2 | +8.8 – +9.8 |
| 4 KiB · 1 reader | 5 | **RefTracker** | **576,276** | **574,878 – 578,030** | **0.122** | **+9.0** | **+8.5 – +9.0** |
| 4 KiB · 1 reader | 6 | Disruptor | 529,932 | 527,572 – 530,409 | 0.133 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 readers | 1 | Fresh + GC | 568,388 | 552,204 – 578,973 | 4,136.122 | +22.8 | +7.2 – +38.3 |
| 4 KiB · 3 readers | 2 | **RefTracker** | **532,827** | **527,670 – 534,552** | **0.133** | **+16.0** | **-1.4 – +30.5** |
| 4 KiB · 3 readers | 3 | Netty | 531,918 | 531,251 – 532,082 | 0.135 | +15.4 | -1.3 – +31.6 |
| 4 KiB · 3 readers | 4 | Jetty | 512,578 | 509,974 – 513,269 | 0.428 | +11.4 | -5.0 – +26.2 |
| 4 KiB · 3 readers | 5 | synchronized | 512,335 | 511,640 – 515,514 | 0.138 | +11.2 | -5.1 – +27.5 |
| 4 KiB · 3 readers | 6 | Disruptor | 460,635 | 404,203 – 538,983 | 0.153 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 9 readers | 1 | Fresh + GC | 293,104 | 226,121 – 312,268 | 4,136.248 | +13.9 | -14.4 – +33.9 |
| 4 KiB · 9 readers | 2 | Netty | 266,737 | 220,505 – 272,553 | 0.261 | +0.2 | -14.7 – +22.0 |
| 4 KiB · 9 readers | 3 | Disruptor | 261,293 | 218,689 – 274,324 | 0.268 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 9 readers | 4 | **RefTracker** | **252,350** | **197,123 – 263,777** | **0.271** | **-2.4** | **-23.7 – +11.1** |
| 4 KiB · 9 readers | 5 | synchronized | 251,514 | 202,697 – 267,915 | 0.286 | -1.4 | -21.6 – +9.8 |
| 4 KiB · 9 readers | 6 | Jetty | 250,718 | 245,240 – 257,409 | 0.858 | -3.5 | -7.2 – +12.1 |
| 4 KiB · 16 readers | 1 | Netty | 1,531 | 1,330 – 1,545 | 46.042 | +2.5 | -12.7 – +5.1 |
| 4 KiB · 16 readers | 2 | **RefTracker** | **1,508** | **1,427 – 1,564** | **46.144** | **+1.0** | **-6.4 – +6.3** |
| 4 KiB · 16 readers | 3 | Disruptor | 1,499 | 1,445 – 1,541 | 48.334 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 16 readers | 4 | Fresh + GC | 1,461 | 1,362 – 1,583 | 4,182.923 | -4.2 | -8.5 – +9.5 |
| 4 KiB · 16 readers | 5 | synchronized | 1,446 | 1,439 – 1,543 | 47.121 | -3.9 | -5.9 – +6.8 |
| 4 KiB · 16 readers | 6 | Jetty | 1,441 | 1,407 – 1,486 | 145.654 | -3.1 | -6.4 – -1.3 |
| 4 KiB · 32 readers | 1 | **RefTracker** | **495** | **472 – 516** | **134.774** | **+1.3** | **-2.6 – +9.5** |
| 4 KiB · 32 readers | 2 | synchronized | 489 | 455 – 494 | 135.463 | +2.3 | -9.6 – +3.7 |
| 4 KiB · 32 readers | 3 | Jetty | 484 | 428 – 538 | 420.600 | -1.0 | -11.8 – +14.0 |
| 4 KiB · 32 readers | 4 | Disruptor | 480 | 472 – 503 | 141.829 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 32 readers | 5 | Fresh + GC | 467 | 399 – 484 | 4,277.562 | -2.4 | -20.7 – +1.6 |
| 4 KiB · 32 readers | 6 | Netty | 455 | 424 – 492 | 135.362 | -6.5 | -12.6 – +3.4 |
| 4 KiB · 64 readers | 1 | synchronized | 198 | 167 – 205 | 335.488 | +14.4 | -21.1 – +24.7 |
| 4 KiB · 64 readers | 2 | Fresh + GC | 195 | 170 – 212 | 4,421.413 | +12.5 | -19.6 – +29.1 |
| 4 KiB · 64 readers | 3 | **RefTracker** | **185** | **156 – 195** | **337.142** | **+8.7** | **-26.5 – +14.8** |
| 4 KiB · 64 readers | 4 | Jetty | 183 | 145 – 213 | 897.662 | -5.4 | -14.9 – +29.4 |
| 4 KiB · 64 readers | 5 | Disruptor | 173 | 164 – 212 | 346.344 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 64 readers | 6 | Netty | 170 | 162 – 173 | 390.628 | -1.8 | -23.6 – +5.6 |

[Raw JMH data](../benchmarks/results-m4/supplements/ring-scale)

## Instance stock size and readers per checkout

These cases use the same RefTracker core, 64-byte payload and one publisher. In single-worker mode, each instance goes to one worker in turn. In shared mode, each worker reads the same instance and returns its own right. The shared case does more work per message. The table counts both completed messages and individual reads. The paired change compares message throughput with the single-worker assignment.

![Instance stock size and readers per checkout](charts/m4-pool-topology-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % | Reads/s |
|---|---|---|---|---|---|---|---|---|
| 1 instance · 1 worker | 1 | One worker per instance | 1,002,145 | 981,307 – 1,066,688 | 81.852 | 0.0 | 0.0 – 0.0 | 1,002,145 |
| 1 instance · 3 workers | 1 | One worker per instance | 946,555 | 545,997 – 1,107,099 | 66.531 | 0.0 | 0.0 – 0.0 | 946,555 |
| 1 instance · 3 workers | 2 | Same instance shared by all workers | 548,922 | 431,528 – 613,571 | 165.684 | -36.7 | -61.0 – -3.8 | 1,646,765 |
| 1 instance · 9 workers | 1 | One worker per instance | 478,092 | 417,189 – 503,381 | 65.837 | 0.0 | 0.0 – 0.0 | 478,092 |
| 1 instance · 9 workers | 2 | Same instance shared by all workers | 74,753 | 58,641 – 110,523 | 352.110 | -85.1 | -85.9 – -75.7 | 672,777 |
| 16 instances · 1 worker | 1 | One worker per instance | 5,386,302 | 5,339,216 – 5,431,055 | 1.054 | 0.0 | 0.0 – 0.0 | 5,386,302 |
| 16 instances · 3 workers | 1 | One worker per instance | 1,669,787 | 1,516,526 – 2,038,809 | 33.142 | 0.0 | 0.0 – 0.0 | 1,669,787 |
| 16 instances · 3 workers | 2 | Same instance shared by all workers | 661,323 | 568,039 – 893,030 | 108.975 | -58.5 | -66.0 – -56.2 | 1,983,968 |
| 16 instances · 9 workers | 1 | One worker per instance | 647,519 | 465,541 – 755,367 | 36.706 | 0.0 | 0.0 – 0.0 | 647,519 |
| 16 instances · 9 workers | 2 | Same instance shared by all workers | 137,884 | 104,055 – 193,192 | 243.794 | -78.7 | -80.2 – -71.2 | 1,240,956 |
| 64 instances · 1 worker | 1 | One worker per instance | 5,312,538 | 5,244,676 – 5,454,321 | 1.006 | 0.0 | 0.0 – 0.0 | 5,312,538 |
| 64 instances · 3 workers | 1 | One worker per instance | 1,910,794 | 1,485,885 – 2,089,641 | 34.659 | 0.0 | 0.0 – 0.0 | 1,910,794 |
| 64 instances · 3 workers | 2 | Same instance shared by all workers | 867,291 | 665,916 – 973,610 | 94.275 | -54.3 | -58.6 – -50.1 | 2,601,874 |
| 64 instances · 9 workers | 1 | One worker per instance | 716,687 | 587,425 – 760,927 | 33.959 | 0.0 | 0.0 – 0.0 | 716,687 |
| 64 instances · 9 workers | 2 | Same instance shared by all workers | 116,828 | 104,805 – 155,420 | 295.425 | -82.7 | -85.4 – -78.0 | 1,051,451 |

[Raw JMH data](../benchmarks/results-m4/supplements/pool-topology)

## Concurrent producers on one pool

Between one and 64 JMH producer threads borrow from the same ArrayBlockingQueue stock. Each fills and checks a 64-byte instance and returns it before starting another checkout. Each producer holds its own instance while it works, without an intermediate transport. The paired control uses one producer.

![Concurrent producers on one pool](charts/m4-pool-multi-producer-en.svg)

| Scenario | Rank | Mode | Checkouts/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 1 instance | 1 | 1 producer | 49,704,930 | 49,381,230 – 49,748,520 | <0.001 | 0.0 | 0.0 – 0.0 |
| 1 instance | 2 | 3 producers | 16,656,462 | 16,314,690 – 17,929,454 | 0.645 | -66.5 | -67.2 – -63.7 |
| 1 instance | 3 | 9 producers | 13,445,110 | 11,560,440 – 13,624,176 | 0.860 | -73.0 | -76.6 – -72.6 |
| 1 instance | 4 | 16 producers | 10,017,245 | 9,399,983 – 10,276,377 | 1.240 | -79.8 | -81.1 – -79.3 |
| 1 instance | 5 | 32 producers | 6,320,569 | 4,899,787 – 6,789,599 | 2.073 | -87.3 | -90.1 – -86.3 |
| 1 instance | 6 | 64 producers | 2,794,067 | 2,105,347 – 3,546,280 | 4.446 | -94.4 | -95.7 – -92.9 |
| 16 instances | 1 | 1 producer | 49,879,690 | 49,794,778 – 49,909,336 | <0.001 | 0.0 | 0.0 – 0.0 |
| 16 instances | 2 | 16 producers | 21,907,841 | 21,296,848 – 23,337,817 | 0.417 | -56.0 | -57.3 – -53.2 |
| 16 instances | 3 | 9 producers | 21,888,134 | 21,626,575 – 21,952,815 | 0.447 | -56.1 | -56.7 – -55.9 |
| 16 instances | 4 | 3 producers | 21,443,044 | 21,116,073 – 21,933,146 | 0.501 | -57.0 | -57.7 – -56.0 |
| 16 instances | 5 | 32 producers | 21,439,895 | 21,274,309 – 23,636,617 | 0.396 | -57.0 | -57.4 – -52.6 |
| 16 instances | 6 | 64 producers | 17,982,828 | 17,532,121 – 18,095,228 | 0.496 | -63.9 | -64.8 – -63.7 |
| 64 instances | 1 | 1 producer | 50,362,073 | 48,109,491 – 50,375,362 | <0.001 | 0.0 | 0.0 – 0.0 |
| 64 instances | 2 | 64 producers | 19,854,893 | 19,119,926 – 20,626,436 | 0.407 | -60.6 | -62.0 – -57.1 |
| 64 instances | 3 | 3 producers | 19,232,323 | 18,905,571 – 19,615,176 | 0.572 | -61.5 | -62.5 – -60.0 |
| 64 instances | 4 | 32 producers | 19,018,799 | 18,498,938 – 19,682,468 | 0.502 | -61.8 | -63.3 – -60.0 |
| 64 instances | 5 | 16 producers | 18,774,571 | 18,173,005 – 18,946,693 | 0.510 | -62.4 | -63.9 – -61.3 |
| 64 instances | 6 | 9 producers | 18,161,546 | 17,946,218 – 19,092,131 | 0.510 | -63.1 | -64.4 – -62.1 |

[Raw JMH data](../benchmarks/results-m4/supplements/multi-producer)

## Concurrent producers on one ring

JMH runs 1, 3, 9, 16, 32 or 64 publishers on one 64-slot Disruptor multi-producer ring. Three fixed readers each scan the full payload. Publishers claim sixteen slots per batch and wait for its readers. The paired control is Disruptor native with the same number of publishers. The one-publisher row also uses the multi-producer ring to keep that comparison consistent.

![Concurrent producers on one ring](charts/m4-pool-ring-producers-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 64 B · 1 producer | 1 | Disruptor | 12,991,593 | 12,662,016 – 13,027,031 | 0.005 | 0.0 | 0.0 – 0.0 |
| 64 B · 1 producer | 2 | Fresh + GC | 10,189,580 | 9,496,222 – 10,258,987 | 104.007 | -21.6 | -27.1 – -19.0 |
| 64 B · 1 producer | 3 | Netty | 5,813,651 | 5,784,409 – 5,828,407 | 0.012 | -55.2 | -55.6 – -54.1 |
| 64 B · 1 producer | 4 | synchronized | 5,741,690 | 5,578,999 – 6,078,497 | 0.012 | -55.8 | -57.2 – -52.0 |
| 64 B · 1 producer | 5 | **RefTracker** | **5,564,725** | **5,547,327 – 5,614,071** | **0.013** | **-57.0** | **-57.2 – -56.2** |
| 64 B · 1 producer | 6 | Jetty | 3,742,767 | 3,651,554 – 3,857,768 | 0.059 | -71.1 | -71.4 – -70.4 |
| 64 B · 3 producers | 1 | Disruptor | 12,923,413 | 11,621,538 – 16,255,093 | 0.006 | 0.0 | 0.0 – 0.0 |
| 64 B · 3 producers | 2 | Fresh + GC | 12,044,050 | 11,894,545 – 12,520,420 | 104.006 | -5.0 | -26.5 – +4.4 |
| 64 B · 3 producers | 3 | synchronized | 5,483,957 | 4,961,575 – 5,678,092 | 0.014 | -58.5 | -65.1 – -55.2 |
| 64 B · 3 producers | 4 | Netty | 5,329,269 | 4,500,163 – 6,174,157 | 0.014 | -55.7 | -72.3 – -53.8 |
| 64 B · 3 producers | 5 | **RefTracker** | **5,122,747** | **4,331,174 – 5,947,910** | **0.015** | **-61.2** | **-69.9 – -50.7** |
| 64 B · 3 producers | 6 | Jetty | 2,894,291 | 2,828,081 – 3,407,862 | 0.077 | -75.9 | -82.5 – -74.6 |
| 64 B · 9 producers | 1 | Disruptor | 4,031,130 | 4,016,576 – 4,078,807 | 0.022 | 0.0 | 0.0 – 0.0 |
| 64 B · 9 producers | 2 | Fresh + GC | 3,941,278 | 3,892,573 – 4,121,036 | 104.022 | -1.9 | -4.6 – +2.0 |
| 64 B · 9 producers | 3 | synchronized | 2,936,570 | 2,844,269 – 3,008,819 | 0.030 | -27.0 | -29.6 – -26.2 |
| 64 B · 9 producers | 4 | **RefTracker** | **2,848,849** | **2,474,088 – 3,378,059** | **0.031** | **-29.3** | **-38.4 – -17.2** |
| 64 B · 9 producers | 5 | Netty | 2,598,866 | 2,434,681 – 3,349,503 | 0.034 | -35.3 | -39.7 – -17.9 |
| 64 B · 9 producers | 6 | Jetty | 1,962,438 | 1,768,761 – 2,218,347 | 0.121 | -51.3 | -56.6 – -44.8 |
| 64 B · 16 producers | 1 | Disruptor | 569,352 | 506,707 – 642,019 | 0.183 | 0.0 | 0.0 – 0.0 |
| 64 B · 16 producers | 2 | synchronized | 521,237 | 362,063 – 553,888 | 0.205 | -10.3 | -39.3 – +8.0 |
| 64 B · 16 producers | 3 | Fresh + GC | 496,540 | 460,495 – 584,889 | 104.238 | -15.4 | -23.7 – +15.4 |
| 64 B · 16 producers | 4 | Netty | 471,336 | 447,184 – 508,287 | 0.239 | -19.2 | -21.4 – -6.5 |
| 64 B · 16 producers | 5 | Jetty | 453,484 | 411,155 – 638,421 | 0.533 | -16.1 | -31.3 – +7.0 |
| 64 B · 16 producers | 6 | **RefTracker** | **425,207** | **318,734 – 593,965** | **0.224** | **-24.9** | **-50.4 – +17.2** |
| 64 B · 32 producers | 1 | Fresh + GC | 6,855 | 5,862 – 7,162 | 109.912 | +11.8 | -4.1 – +42.0 |
| 64 B · 32 producers | 2 | Netty | 6,248 | 5,617 – 6,601 | 9.727 | +6.0 | -2.7 – +14.7 |
| 64 B · 32 producers | 3 | Jetty | 6,076 | 5,795 – 29,436 | 21.610 | +10.4 | -0.9 – +351.3 |
| 64 B · 32 producers | 4 | synchronized | 6,045 | 5,640 – 6,591 | 10.193 | +1.9 | -13.5 – +30.7 |
| 64 B · 32 producers | 5 | Disruptor | 5,934 | 5,044 – 6,523 | 9.492 | 0.0 | 0.0 – 0.0 |
| 64 B · 32 producers | 6 | **RefTracker** | **5,591** | **5,225 – 5,975** | **12.262** | **-5.7** | **-8.4 – +3.6** |
| 64 B · 64 producers | 1 | **RefTracker** | **6,130** | **5,166 – 6,410** | **11.358** | **+14.6** | **-10.5 – +40.4** |
| 64 B · 64 producers | 2 | Fresh + GC | 5,514 | 5,403 – 6,106 | 112.276 | +0.4 | -6.4 – +40.6 |
| 64 B · 64 producers | 3 | Disruptor | 5,501 | 4,341 – 5,771 | 8.776 | 0.0 | 0.0 – 0.0 |
| 64 B · 64 producers | 4 | Netty | 5,497 | 5,132 – 5,852 | 11.233 | +0.5 | -11.1 – +33.2 |
| 64 B · 64 producers | 5 | synchronized | 5,441 | 4,866 – 6,507 | 9.857 | +9.9 | -15.7 – +23.1 |
| 64 B · 64 producers | 6 | Jetty | 4,744 | 4,204 – 5,188 | 22.442 | -11.1 | -27.2 – +12.6 |
| 4 KiB · 1 producer | 1 | Disruptor | 604,269 | 576,223 – 604,846 | 0.116 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 1 producer | 2 | Fresh + GC | 577,212 | 576,291 – 578,190 | 4,136.123 | -4.4 | -4.6 – 0.0 |
| 4 KiB · 1 producer | 3 | **RefTracker** | **545,127** | **544,099 – 545,956** | **0.130** | **-9.8** | **-10.0 – -5.3** |
| 4 KiB · 1 producer | 4 | synchronized | 543,460 | 469,992 – 549,996 | 0.133 | -10.1 | -18.4 – -8.9 |
| 4 KiB · 1 producer | 5 | Netty | 533,901 | 500,983 – 539,139 | 0.138 | -11.7 | -13.1 – -10.7 |
| 4 KiB · 1 producer | 6 | Jetty | 511,322 | 509,695 – 512,009 | 0.429 | -15.3 | -15.4 – -11.5 |
| 4 KiB · 3 producers | 1 | Disruptor | 730,933 | 719,464 – 731,618 | 0.103 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 3 producers | 2 | Fresh + GC | 706,126 | 698,409 – 712,744 | 4,136.107 | -3.1 | -4.5 – -1.6 |
| 4 KiB · 3 producers | 3 | synchronized | 686,936 | 684,678 – 689,090 | 0.109 | -6.1 | -6.3 – -4.2 |
| 4 KiB · 3 producers | 4 | **RefTracker** | **681,882** | **661,979 – 688,808** | **0.109** | **-6.6** | **-9.5 – -4.4** |
| 4 KiB · 3 producers | 5 | Netty | 676,584 | 654,773 – 689,998 | 0.113 | -7.4 | -9.0 – -5.7 |
| 4 KiB · 3 producers | 6 | Jetty | 600,807 | 580,616 – 612,637 | 0.365 | -17.2 | -20.5 – -16.3 |
| 4 KiB · 9 producers | 1 | Disruptor | 735,659 | 703,888 – 800,045 | 0.124 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 9 producers | 2 | Fresh + GC | 713,819 | 705,352 – 752,468 | 4,136.129 | -3.2 | -5.9 – +0.8 |
| 4 KiB · 9 producers | 3 | Netty | 708,418 | 693,949 – 728,120 | 0.124 | -4.7 | -11.4 – +3.4 |
| 4 KiB · 9 producers | 4 | **RefTracker** | **689,034** | **638,015 – 728,666** | **0.128** | **-7.2** | **-16.1 – +0.3** |
| 4 KiB · 9 producers | 5 | synchronized | 681,286 | 663,468 – 716,252 | 0.129 | -8.7 | -10.5 – -3.0 |
| 4 KiB · 9 producers | 6 | Jetty | 615,468 | 591,197 – 652,614 | 0.372 | -17.3 | -18.7 – -13.7 |
| 4 KiB · 16 producers | 1 | Disruptor | 548,399 | 526,321 – 559,525 | 0.202 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 16 producers | 2 | Netty | 540,855 | 477,945 – 577,922 | 0.197 | -2.9 | -11.8 – +9.8 |
| 4 KiB · 16 producers | 3 | Fresh + GC | 540,793 | 523,235 – 592,951 | 4,136.190 | -1.3 | -6.5 – +12.7 |
| 4 KiB · 16 producers | 4 | **RefTracker** | **538,036** | **511,862 – 568,307** | **0.197** | **+0.7** | **-7.7 – +1.6** |
| 4 KiB · 16 producers | 5 | synchronized | 518,722 | 469,982 – 551,617 | 0.207 | -4.5 | -15.3 – +1.8 |
| 4 KiB · 16 producers | 6 | Jetty | 442,101 | 368,568 – 481,990 | 0.618 | -19.7 | -30.0 – -13.0 |
| 4 KiB · 32 producers | 1 | Jetty | 4,747 | 3,856 – 34,588 | 34.043 | +9.8 | -27.0 – +616.8 |
| 4 KiB · 32 producers | 2 | synchronized | 4,718 | 4,511 – 5,234 | 16.203 | +0.1 | -12.6 – +27.1 |
| 4 KiB · 32 producers | 3 | Disruptor | 4,660 | 4,119 – 5,281 | 15.764 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 32 producers | 4 | **RefTracker** | **4,558** | **4,201 – 4,965** | **16.538** | **+1.0** | **-20.5 – +14.0** |
| 4 KiB · 32 producers | 5 | Netty | 4,380 | 3,544 – 5,139 | 17.360 | -1.5 | -32.9 – +14.3 |
| 4 KiB · 32 producers | 6 | Fresh + GC | 4,195 | 4,067 – 4,912 | 4,153.226 | -5.5 | -22.7 – +9.3 |
| 4 KiB · 64 producers | 1 | synchronized | 4,609 | 4,247 – 20,564 | 15.537 | +17.4 | +5.1 – +393.1 |
| 4 KiB · 64 producers | 2 | Netty | 4,234 | 3,890 – 4,800 | 16.229 | +8.0 | -6.7 – +18.7 |
| 4 KiB · 64 producers | 3 | **RefTracker** | **4,154** | **3,695 – 4,524** | **16.185** | **+2.7** | **-8.6 – +15.4** |
| 4 KiB · 64 producers | 4 | Jetty | 4,135 | 4,024 – 4,354 | 27.855 | +4.6 | -2.0 – +7.6 |
| 4 KiB · 64 producers | 5 | Disruptor | 4,074 | 3,752 – 4,170 | 14.888 | 0.0 | 0.0 – 0.0 |
| 4 KiB · 64 producers | 6 | Fresh + GC | 3,900 | 3,685 – 4,582 | 4,152.609 | +0.1 | -11.6 – +11.6 |

[Raw JMH data](../benchmarks/results-m4/supplements/ring-producers)

## Up to one million instances

The benchmark preallocates an ArrayBlockingQueue stock. Each of 1, 9 or 64 JMH producers borrows, fills, verifies and returns one instance at a time. Every payload size limits the stock’s combined payload to at most 64 MiB. The measured G1 heap is 512 MiB. The paired control uses one producer at the same stock size.

![Up to one million instances](charts/m4-pool-large-stock-en.svg)

| Scenario | Rank | Mode | Checkouts/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 16 B · 1,000,000 instances | 1 | 1 producer | 80,964,120 | 80,334,865 – 81,738,198 | 0.002 | 0.0 | 0.0 – 0.0 |
| 16 B · 1,000,000 instances | 2 | 64 producers | 31,422,557 | 26,070,551 – 33,686,436 | 0.229 | -61.4 | -67.5 – -58.4 |
| 16 B · 1,000,000 instances | 3 | 9 producers | 29,597,032 | 28,783,178 – 29,920,477 | 0.300 | -63.5 | -64.4 – -63.0 |
| 64 B · 64 instances | 1 | 1 producer | 44,568,147 | 44,362,306 – 44,834,959 | <0.001 | 0.0 | 0.0 – 0.0 |
| 64 B · 64 instances | 2 | 64 producers | 17,648,762 | 17,088,426 – 18,081,683 | 0.441 | -60.2 | -61.8 – -59.7 |
| 64 B · 64 instances | 3 | 9 producers | 17,583,314 | 16,393,283 – 17,900,445 | 0.606 | -60.4 | -63.4 – -60.0 |
| 64 B · 4,096 instances | 1 | 1 producer | 43,682,439 | 42,938,192 – 43,699,580 | <0.001 | 0.0 | 0.0 – 0.0 |
| 64 B · 4,096 instances | 2 | 9 producers | 17,653,992 | 17,281,849 – 17,805,820 | 0.605 | -59.5 | -59.9 – -59.2 |
| 64 B · 4,096 instances | 3 | 64 producers | 17,052,070 | 16,770,272 – 17,635,154 | 0.532 | -60.6 | -61.6 – -59.6 |
| 64 B · 65,536 instances | 1 | 1 producer | 43,381,859 | 42,888,745 – 43,536,622 | <0.001 | 0.0 | 0.0 – 0.0 |
| 64 B · 65,536 instances | 2 | 9 producers | 16,052,789 | 15,953,231 – 16,180,823 | 0.606 | -62.8 | -63.3 – -62.7 |
| 64 B · 65,536 instances | 3 | 64 producers | 14,036,471 | 13,380,369 – 14,606,828 | 0.666 | -67.5 | -69.3 – -66.3 |
| 64 B · 1,000,000 instances | 1 | 1 producer | 43,122,858 | 42,997,051 – 43,281,337 | 0.003 | 0.0 | 0.0 – 0.0 |
| 64 B · 1,000,000 instances | 2 | 9 producers | 19,289,718 | 18,840,578 – 19,487,888 | 0.536 | -55.2 | -56.3 – -55.0 |
| 64 B · 1,000,000 instances | 3 | 64 producers | 18,964,467 | 18,476,806 – 20,447,526 | 0.518 | -56.1 | -57.2 – -52.4 |
| 4 KiB · 16,384 instances | 1 | 9 producers | 1,776,846 | 1,700,498 – 1,820,987 | 2.475 | +180.2 | +163.5 – +183.1 |
| 4 KiB · 16,384 instances | 2 | 64 producers | 1,688,269 | 1,602,791 – 1,715,001 | 2.998 | +163.7 | +152.1 – +168.0 |
| 4 KiB · 16,384 instances | 3 | 1 producer | 639,487 | 632,380 – 645,269 | 0.036 | 0.0 | 0.0 – 0.0 |
| 64 KiB · 1,024 instances | 1 | 64 producers | 273,972 | 273,660 – 274,400 | 1.257 | +559.7 | +545.8 – +568.8 |
| 64 KiB · 1,024 instances | 2 | 9 producers | 255,122 | 254,670 – 256,458 | 1.031 | +516.0 | +500.4 – +522.3 |
| 64 KiB · 1,024 instances | 3 | 1 producer | 41,489 | 41,001 – 42,488 | 0.515 | 0.0 | 0.0 – 0.0 |
| 1 MiB · 32 instances | 1 | 64 producers | 55,855 | 53,813 – 57,730 | 15.557 | +2064.3 | +1936.9 – +2148.7 |
| 1 MiB · 32 instances | 2 | 9 producers | 16,252 | 16,227 – 16,269 | 2.350 | +528.1 | +515.8 – +535.8 |
| 1 MiB · 32 instances | 3 | 1 producer | 2,588 | 2,552 – 2,642 | 8.217 | 0.0 | 0.0 – 0.0 |

[Raw JMH data](../benchmarks/results-m4/supplements/large-stock)

## Producer checkout helpers

Each JMH producer owns a separate ArrayBlockingQueue and fills, checks and returns one 64-byte object per operation. Each helper has a paired control with the equivalent direct queue calls. Both allocation paths use the same supplier and compare stocked and deliberately empty cases. Bytes allocated per operation include the fallback object.

![Producer checkout helpers](charts/m4-pool-checkout-policy-en.svg)

| Scenario | Rank | Mode | Checkouts/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| takeOrWait · stock available · 1 producer | 1 | Direct queue calls | 50,041,527 | 50,033,814 – 50,057,124 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrWait · stock available · 1 producer | 2 | PoolCheckout | 50,028,326 | 49,680,581 – 50,048,565 | <0.001 | 0.0 | -0.7 – 0.0 |
| takeOrWait · stock available · 3 producers | 1 | PoolCheckout | 140,671,788 | 140,603,210 – 140,730,218 | <0.001 | 0.0 | 0.0 – +6.4 |
| takeOrWait · stock available · 3 producers | 2 | Direct queue calls | 140,586,785 | 132,233,469 – 140,780,039 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrThrow · stock available · 1 producer | 1 | PoolCheckout | 47,172,330 | 46,628,623 – 47,193,664 | <0.001 | 0.0 | -0.1 – +1.4 |
| takeOrThrow · stock available · 1 producer | 2 | Direct queue calls | 47,163,451 | 45,976,749 – 47,244,251 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrThrow · stock available · 3 producers | 1 | Direct queue calls | 136,870,295 | 136,790,523 – 136,948,014 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrThrow · stock available · 3 producers | 2 | PoolCheckout | 136,865,071 | 136,804,198 – 137,078,332 | <0.001 | 0.0 | -0.1 – +0.1 |
| takeOrAllocate · stock available · 1 producer | 1 | Direct queue calls | 47,205,926 | 47,095,063 – 47,222,675 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrAllocate · stock available · 1 producer | 2 | PoolCheckout | 45,811,660 | 45,701,549 – 45,817,816 | <0.001 | -3.0 | -3.2 – -2.7 |
| takeOrAllocate · stock available · 3 producers | 1 | PoolCheckout | 137,384,200 | 134,780,112 – 137,474,692 | <0.001 | +0.2 | -1.9 – +0.6 |
| takeOrAllocate · stock available · 3 producers | 2 | Direct queue calls | 137,046,271 | 136,600,299 – 137,520,486 | <0.001 | 0.0 | 0.0 – 0.0 |
| takeOrAllocate · empty stock · 1 producer | 1 | PoolCheckout | 49,811,513 | 48,710,156 – 49,864,969 | 160.000 | +3.1 | +0.7 – +3.1 |
| takeOrAllocate · empty stock · 1 producer | 2 | Direct queue calls | 48,354,607 | 48,323,923 – 48,384,394 | 160.000 | 0.0 | 0.0 – 0.0 |
| takeOrAllocate · empty stock · 3 producers | 1 | Direct queue calls | 136,254,650 | 135,295,183 – 136,286,953 | 160.000 | 0.0 | 0.0 – 0.0 |
| takeOrAllocate · empty stock · 3 producers | 2 | PoolCheckout | 133,764,560 | 133,487,626 – 134,253,663 | 160.000 | -1.6 | -2.0 – -1.2 |

[Raw JMH data](../benchmarks/results-m4/supplements/checkout-policy)

## NDJSON telemetry throughput

The producer formats ASCII NDJSON readings for refrigerated equipment. One worker routes each reading by device and bay. The other checks timestamps, totals temperatures and fan speeds, and counts alarms. All cases do the same work. The scratch builder publishes one immutable String per message. The per-slot builder is reusable when both fixed readers have finished. The RefTracker pool uses two independent rights to read the same mutable buffer while its content stays fixed.

![NDJSON telemetry throughput](charts/m4-pool-telemetry-throughput-en.svg)

| Scenario | Rank | Mode | Messages/s | Observed range | Allocated B/op | Paired change % | Paired range % |
|---|---|---|---|---|---|---|---|
| 4 KiB | 1 | Builder per slot | 639,932 | 630,906 – 649,207 | 0.032 | +1.7 | +1.0 – +4.0 |
| 4 KiB | 2 | Local builder → String | 626,359 | 624,374 – 630,017 | 4,136.033 | 0.0 | 0.0 – 0.0 |
| 4 KiB | 3 | **RefTracker + builder** | **620,315** | **529,246 – 624,531** | **0.034** | **-1.4** | **-15.2 – 0.0** |
| 16 KiB | 1 | **RefTracker + builder** | **172,634** | **145,204 – 173,068** | **0.121** | **+4.8** | **-10.3 – +5.0** |
| 16 KiB | 2 | Builder per slot | 165,875 | 142,234 – 166,909 | 0.125 | +1.0 | -13.7 – +2.5 |
| 16 KiB | 3 | Local builder → String | 164,620 | 161,794 – 164,993 | 16,424.128 | 0.0 | 0.0 – 0.0 |
| 64 KiB | 1 | Local builder → String | 41,866 | 41,716 – 41,958 | 65,576.497 | 0.0 | 0.0 – 0.0 |
| 64 KiB | 2 | **RefTracker + builder** | **40,611** | **37,356 – 44,144** | **0.513** | **-2.8** | **-11.0 – +5.3** |
| 64 KiB | 3 | Builder per slot | 39,632 | 36,155 – 42,459 | 0.527 | -5.3 | -13.3 – +1.2 |
| 256 KiB | 1 | Builder per slot | 11,087 | 10,669 – 11,145 | 1.863 | +8.0 | +2.8 – +9.7 |
| 256 KiB | 2 | **RefTracker + builder** | **11,042** | **10,699 – 11,088** | **1.966** | **+7.2** | **+3.1 – +9.9** |
| 256 KiB | 3 | Local builder → String | 10,302 | 10,089 – 10,378 | 262,186.021 | 0.0 | 0.0 – 0.0 |

[Raw JMH data](../benchmarks/results-m4/supplements/text-telemetry)

## Live heap of large stocks

This probe uses the same large stock implementation. It takes five heap samples after explicit GCs before allocating the stock and five after. The recorded change is the difference between those medians. Four independent JVMs per case. These numbers describe JVM heap use and include the payloads.

![Live heap of large stocks](charts/m4-pool-large-stock-heap-en.svg)

| Scenario | Rank | Mode | Heap increase (MiB) | Observed range |
|---|---|---|---|---|
| 16 B | 1 | 1,000,000 instances | 110.85 | 110.83 – 110.87 |
| 64 B | 1 | 64 instances | 0.01 | 0.01 |
| 64 B | 2 | 4,096 instances | 0.64 | 0.64 |
| 64 B | 3 | 65,536 instances | 10.25 | 10.25 |
| 64 B | 4 | 1,000,000 instances | 156.61 | 156.61 |
| 4 KiB | 1 | 16,384 instances | 66.33 | 66.22 – 66.38 |
| 64 KiB | 1 | 1,024 instances | 64.10 | 64.10 |
| 1 MiB | 1 | 32 instances | 64.00 | 64.00 |

[summary.csv](../benchmarks/results-m4/supplements/large-stock-heap/summary.csv)

## NDJSON telemetry allocations

The producer formats ASCII NDJSON readings for refrigerated equipment. One worker routes each reading by device and bay. The other checks timestamps, totals temperatures and fan speeds, and counts alarms. All cases do the same work. The scratch builder publishes one immutable String per message. The per-slot builder is reusable when both fixed readers have finished. The RefTracker pool uses two independent rights to read the same mutable buffer while its content stays fixed.

![NDJSON telemetry allocations](charts/m4-pool-telemetry-allocation-en.svg)

| Scenario | Rank | Mode | Allocated B/op | Observed range |
|---|---|---|---|---|
| 4 KiB | 1 | Builder per slot | 0.032 | 0.032 – 0.033 |
| 4 KiB | 2 | **RefTracker + builder** | **0.034** | **0.034 – 0.040** |
| 4 KiB | 3 | Local builder → String | 4,136.033 | 4,136.033 |
| 16 KiB | 1 | **RefTracker + builder** | **0.121** | **0.120 – 0.145** |
| 16 KiB | 2 | Builder per slot | 0.125 | 0.124 – 0.146 |
| 16 KiB | 3 | Local builder → String | 16,424.128 | 16,424.126 – 16,424.130 |
| 64 KiB | 1 | **RefTracker + builder** | **0.513** | **0.472 – 0.553** |
| 64 KiB | 2 | Builder per slot | 0.527 | 0.489 – 0.568 |
| 64 KiB | 3 | Local builder → String | 65,576.497 | 65,576.496 – 65,576.505 |
| 256 KiB | 1 | Builder per slot | 1.863 | 1.847 – 1.949 |
| 256 KiB | 2 | **RefTracker + builder** | **1.966** | **1.871 – 2.032** |
| 256 KiB | 3 | Local builder → String | 262,186.021 | 262,186.000 – 262,186.091 |

[text-telemetry](../benchmarks/results-m4/supplements/text-telemetry)

## Platform and virtual worker throughput

One platform producer dispatches reusable 64 B instances to workers with blocking queues. Workers verify the payload and return their rights. The wait workload adds a simulated 1 ms wait while the worker still owns its instance. Each panel uses the indicated number of stock instances and recipients per publication. Three independent JVMs per cell. The highest worker count is 256 platform threads and 4,096 virtual threads. Task rates are the publication rate times the number of recipients. Every task is checked at drain. Allocation is measured across the JVM. With 4,096 virtual workers and the simulated wait, a stock of 64 instances delivers 41,955 publications/s. Increasing the stock to 4,096 instances raises the rate to 1,145,720 publications/s.

![Platform and virtual worker throughput](charts/m4-pool-virtual-workers-en.svg)

| Scenario | Rank | Mode | Publications/s | Observed range | Worker tasks/s | Allocated B/publication |
|---|---|---|---|---|---|---|
| Checksum · stock 64 · 1 reader | 1 | 1 platform worker | 5,688,526 | 5,376,937 – 5,705,873 | 5,688,526 | 0.2 |
| Checksum · stock 64 · 1 reader | 2 | 1 virtual worker | 5,569,798 | 5,482,123 – 5,638,203 | 5,569,798 | 0.2 |
| Checksum · stock 64 · 1 reader | 3 | 16 virtual workers | 2,564,117 | 2,306,792 – 2,683,578 | 2,564,117 | 25.2 |
| Checksum · stock 64 · 1 reader | 4 | 1,024 virtual workers | 2,124,355 | 1,890,578 – 2,227,224 | 2,124,355 | 63.0 |
| Checksum · stock 64 · 1 reader | 5 | 256 virtual workers | 2,067,346 | 1,973,235 – 2,113,157 | 2,067,346 | 62.9 |
| Checksum · stock 64 · 1 reader | 6 | 64 virtual workers | 1,960,690 | 1,909,339 – 2,035,767 | 1,960,690 | 61.2 |
| Checksum · stock 64 · 1 reader | 7 | 4,096 virtual workers | 1,700,888 | 1,690,871 – 1,711,201 | 1,700,888 | 65.9 |
| Checksum · stock 64 · 1 reader | 8 | 16 platform workers | 754,966 | 751,065 – 757,457 | 754,966 | 32.6 |
| Checksum · stock 64 · 1 reader | 9 | 64 platform workers | 682,530 | 677,436 – 694,618 | 682,530 | 32.1 |
| Checksum · stock 64 · 1 reader | 10 | 256 platform workers | 446,299 | 433,307 – 449,293 | 446,299 | 32.7 |
| Wait 1 ms · stock 64 · 1 reader | 1 | 4,096 virtual workers | 41,955 | 41,855 – 42,007 | 41,955 | 174.9 |
| Wait 1 ms · stock 64 · 1 reader | 2 | 1,024 virtual workers | 41,859 | 41,821 – 42,073 | 41,859 | 170.4 |
| Wait 1 ms · stock 64 · 1 reader | 3 | 64 virtual workers | 41,856 | 41,820 – 41,860 | 41,856 | 167.7 |
| Wait 1 ms · stock 64 · 1 reader | 4 | 256 virtual workers | 41,813 | 41,767 – 41,847 | 41,813 | 169.9 |
| Wait 1 ms · stock 64 · 1 reader | 5 | 64 platform workers | 40,546 | 40,111 – 41,126 | 40,546 | 30.9 |
| Wait 1 ms · stock 64 · 1 reader | 6 | 256 platform workers | 38,744 | 38,236 – 39,272 | 38,744 | 36.2 |
| Wait 1 ms · stock 64 · 1 reader | 7 | 16 platform workers | 10,783 | 10,763 – 10,838 | 10,783 | 9.1 |
| Wait 1 ms · stock 64 · 1 reader | 8 | 16 virtual workers | 10,605 | 10,605 – 10,615 | 10,605 | 111.5 |
| Wait 1 ms · stock 64 · 1 reader | 9 | 1 platform worker | 666 | 665 – 668 | 666 | 97.3 |
| Wait 1 ms · stock 64 · 1 reader | 10 | 1 virtual worker | 656 | 654 – 657 | 656 | 209.7 |
| Checksum · stock 64 · 4 readers | 1 | 16 virtual workers | 2,020,637 | 1,973,788 – 2,033,060 | 8,082,546 | 54.3 |
| Checksum · stock 64 · 4 readers | 2 | 256 virtual workers | 1,079,081 | 1,055,890 – 1,128,924 | 4,316,322 | 228.9 |
| Checksum · stock 64 · 4 readers | 3 | 4,096 virtual workers | 961,520 | 880,072 – 982,598 | 3,846,082 | 234.4 |
| Checksum · stock 64 · 4 readers | 4 | 16 platform workers | 195,791 | 193,766 – 197,482 | 783,166 | 126.2 |
| Checksum · stock 64 · 4 readers | 5 | 256 platform workers | 115,453 | 110,735 – 116,766 | 461,813 | 128.2 |
| Wait 1 ms · stock 4,096 · 1 reader | 1 | 4,096 virtual workers | 1,145,720 | 802,550 – 1,174,401 | 1,145,720 | 194.6 |
| Wait 1 ms · stock 4,096 · 1 reader | 2 | 1,024 virtual workers | 923,585 | 876,093 – 928,935 | 923,585 | 118.5 |
| Wait 1 ms · stock 4,096 · 1 reader | 3 | 256 virtual workers | 187,164 | 186,337 – 187,763 | 187,164 | 119.7 |
| Wait 1 ms · stock 4,096 · 1 reader | 4 | 256 platform workers | 177,243 | 176,639 – 177,618 | 177,243 | 3.6 |

[summary.csv](../benchmarks/results-m4/supplements/virtual-workers/summary.csv)

## Platform and virtual worker allocations

One platform producer dispatches reusable 64 B instances to workers with blocking queues. Workers verify the payload and return their rights. The wait workload adds a simulated 1 ms wait while the worker still owns its instance. Each panel uses the indicated number of stock instances and recipients per publication. Three independent JVMs per cell. The highest worker count is 256 platform threads and 4,096 virtual threads. Task rates are the publication rate times the number of recipients. Every task is checked at drain. Allocation is measured across the JVM.

![Platform and virtual worker allocations](charts/m4-pool-virtual-allocations-en.svg)

| Scenario | Rank | Mode | Allocated B/publication | Observed range |
|---|---|---|---|---|
| Checksum · stock 64 · 1 reader | 1 | 1 virtual worker | 0.2 | 0.2 – 0.3 |
| Checksum · stock 64 · 1 reader | 2 | 1 platform worker | 0.2 | 0.1 – 0.3 |
| Checksum · stock 64 · 1 reader | 3 | 16 virtual workers | 25.2 | 24.5 – 26.1 |
| Checksum · stock 64 · 1 reader | 4 | 64 platform workers | 32.1 | 32.0 – 32.8 |
| Checksum · stock 64 · 1 reader | 5 | 16 platform workers | 32.6 | 32.6 – 32.7 |
| Checksum · stock 64 · 1 reader | 6 | 256 platform workers | 32.7 | 32.5 – 33.0 |
| Checksum · stock 64 · 1 reader | 7 | 64 virtual workers | 61.2 | 61.2 – 61.6 |
| Checksum · stock 64 · 1 reader | 8 | 256 virtual workers | 62.9 | 62.8 – 63.7 |
| Checksum · stock 64 · 1 reader | 9 | 1,024 virtual workers | 63.0 | 62.5 – 64.2 |
| Checksum · stock 64 · 1 reader | 10 | 4,096 virtual workers | 65.9 | 65.9 – 66.5 |
| Wait 1 ms · stock 64 · 1 reader | 1 | 16 platform workers | 9.1 | 8.9 – 9.1 |
| Wait 1 ms · stock 64 · 1 reader | 2 | 64 platform workers | 30.9 | 30.2 – 31.5 |
| Wait 1 ms · stock 64 · 1 reader | 3 | 256 platform workers | 36.2 | 35.8 – 36.3 |
| Wait 1 ms · stock 64 · 1 reader | 4 | 1 platform worker | 97.3 | 97.3 |
| Wait 1 ms · stock 64 · 1 reader | 5 | 16 virtual workers | 111.5 | 111.4 – 111.8 |
| Wait 1 ms · stock 64 · 1 reader | 6 | 64 virtual workers | 167.7 | 167.7 |
| Wait 1 ms · stock 64 · 1 reader | 7 | 256 virtual workers | 169.9 | 169.4 – 171.1 |
| Wait 1 ms · stock 64 · 1 reader | 8 | 1,024 virtual workers | 170.4 | 169.5 – 170.5 |
| Wait 1 ms · stock 64 · 1 reader | 9 | 4,096 virtual workers | 174.9 | 171.8 – 176.1 |
| Wait 1 ms · stock 64 · 1 reader | 10 | 1 virtual worker | 209.7 | 209.7 – 210.3 |
| Checksum · stock 64 · 4 readers | 1 | 16 virtual workers | 54.3 | 52.1 – 59.5 |
| Checksum · stock 64 · 4 readers | 2 | 16 platform workers | 126.2 | 123.2 – 127.3 |
| Checksum · stock 64 · 4 readers | 3 | 256 platform workers | 128.2 | 127.4 – 128.2 |
| Checksum · stock 64 · 4 readers | 4 | 256 virtual workers | 228.9 | 227.8 – 228.9 |
| Checksum · stock 64 · 4 readers | 5 | 4,096 virtual workers | 234.4 | 234.2 – 234.7 |
| Wait 1 ms · stock 4,096 · 1 reader | 1 | 256 platform workers | 3.6 | 3.6 – 3.7 |
| Wait 1 ms · stock 4,096 · 1 reader | 2 | 1,024 virtual workers | 118.5 | 117.2 – 118.9 |
| Wait 1 ms · stock 4,096 · 1 reader | 3 | 256 virtual workers | 119.7 | 119.3 – 119.9 |
| Wait 1 ms · stock 4,096 · 1 reader | 4 | 4,096 virtual workers | 194.6 | 194.5 – 200.1 |

[summary.csv](../benchmarks/results-m4/supplements/virtual-workers/summary.csv)

[Reproduce the stock and transport measurements](../benchmarks/m4_supplements.py) · [Sweep SPSC capacity](../benchmarks/m4_spsc_capacity.py) · [Compare ownership by group](../benchmarks/m4_batch_ownership.py) · [Reproduce NDJSON telemetry](../benchmarks/m4_text_telemetry.py) · [Reproduce platform and virtual worker throughput](../benchmarks/m4_virtual_workers.py) · [Tracker and transport footprint](footprint.md)

With `JAVA_HOME` set, reproduce both SPSC payload sizes from the repository root.

```sh
python3 benchmarks/m4_spsc_capacity.py --payloads 64 4096
```
