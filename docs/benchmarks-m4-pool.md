# RefTracker 0.9.0 pools and transports on M4

English · [Français](benchmarks-m4-pool.fr.md) · [M4 campaign](benchmarks-m4.md) · [Memory](footprint.md)

## Final return on the corrected core

| Scenario | Rank | Version | M operations/s | Median paired change |
| --- | --- | --- | --- | --- |
| Sole return without an ID | 1 | **RefTracker 0.9.0** | 521.218 | 123.7 % |
| Sole return without an ID | 2 | b1730fe | 232.931 | 0.0 % |
| Sole return with a text ID | 1 | **RefTracker 0.9.0** | 246.866 | 6.6 % |
| Sole return with a text ID | 2 | b1730fe | 227.988 | 0.0 % |
| 64 B · one pipeline | 1 | b1730fe | 1.785 | 0.0 % |
| 64 B · one pipeline | 2 | **RefTracker 0.9.0** | 1.283 | -28.7 % |
| 64 B · three pipelines | 1 | **RefTracker 0.9.0** | 1.729 | 21.6 % |
| 64 B · three pipelines | 2 | b1730fe | 1.399 | 0.0 % |
| 64 B · nine fixed readers | 1 | b1730fe | 2.246 | 0.0 % |
| 64 B · nine fixed readers | 2 | **RefTracker 0.9.0** | 2.195 | -2.3 % |

## Up to one million instances

Heap figures are medians of four 512 MiB G1 JVMs measured after explicit garbage collections.

| Payload (B) | Instances | Rank | Producers | Checkouts/s | Heap (MiB) |
| --- | --- | --- | --- | --- | --- |
| 16 | 1,000,000 | 1 | 1 | 80,964,120 | 110.85 |
| 16 | 1,000,000 | 2 | 64 | 31,422,557 | 110.85 |
| 16 | 1,000,000 | 3 | 9 | 29,597,032 | 110.85 |
| 64 | 64 | 1 | 1 | 44,568,147 | 0.01 |
| 64 | 64 | 2 | 64 | 17,648,762 | 0.01 |
| 64 | 64 | 3 | 9 | 17,583,314 | 0.01 |
| 64 | 4,096 | 1 | 1 | 43,682,439 | 0.64 |
| 64 | 4,096 | 2 | 9 | 17,653,992 | 0.64 |
| 64 | 4,096 | 3 | 64 | 17,052,070 | 0.64 |
| 64 | 65,536 | 1 | 1 | 43,381,859 | 10.25 |
| 64 | 65,536 | 2 | 9 | 16,052,789 | 10.25 |
| 64 | 65,536 | 3 | 64 | 14,036,471 | 10.25 |
| 64 | 1,000,000 | 1 | 1 | 43,122,858 | 156.61 |
| 64 | 1,000,000 | 2 | 9 | 19,289,718 | 156.61 |
| 64 | 1,000,000 | 3 | 64 | 18,964,467 | 156.61 |
| 4,096 | 16,384 | 1 | 9 | 1,776,846 | 66.33 |
| 4,096 | 16,384 | 2 | 64 | 1,688,269 | 66.33 |
| 4,096 | 16,384 | 3 | 1 | 639,487 | 66.33 |
| 65,536 | 1,024 | 1 | 64 | 273,972 | 64.10 |
| 65,536 | 1,024 | 2 | 9 | 255,122 | 64.10 |
| 65,536 | 1,024 | 3 | 1 | 41,489 | 64.10 |
| 1,048,576 | 32 | 1 | 64 | 55,855 | 64.00 |
| 1,048,576 | 32 | 2 | 9 | 16,252 | 64.00 |
| 1,048,576 | 32 | 3 | 1 | 2,588 | 64.00 |

## Producer checkout policies

| Method | Stock | Producers | Rank | Call | M operations/s | Bytes/operation |
| --- | --- | --- | --- | --- | --- | --- |
| `takeOrWait` | available | 1 | 1 | Direct call | 50.04 | 0.000 |
| `takeOrWait` | available | 1 | 2 | PoolCheckout | 50.03 | 0.000 |
| `takeOrWait` | available | 3 | 1 | PoolCheckout | 140.67 | 0.000 |
| `takeOrWait` | available | 3 | 2 | Direct call | 140.59 | 0.000 |
| `takeOrThrow` | available | 1 | 1 | PoolCheckout | 47.17 | 0.000 |
| `takeOrThrow` | available | 1 | 2 | Direct call | 47.16 | 0.000 |
| `takeOrThrow` | available | 3 | 1 | Direct call | 136.87 | 0.000 |
| `takeOrThrow` | available | 3 | 2 | PoolCheckout | 136.87 | 0.000 |
| `takeOrAllocate` | available | 1 | 1 | Direct call | 47.21 | 0.000 |
| `takeOrAllocate` | available | 1 | 2 | PoolCheckout | 45.81 | 0.000 |
| `takeOrAllocate` | empty | 1 | 1 | PoolCheckout | 49.81 | 160.000 |
| `takeOrAllocate` | empty | 1 | 2 | Direct call | 48.35 | 160.000 |
| `takeOrAllocate` | available | 3 | 1 | PoolCheckout | 137.38 | 0.000 |
| `takeOrAllocate` | available | 3 | 2 | Direct call | 137.05 | 0.000 |
| `takeOrAllocate` | empty | 3 | 1 | Direct call | 136.25 | 160.000 |
| `takeOrAllocate` | empty | 3 | 2 | PoolCheckout | 133.76 | 160.000 |

[Raw data and protocols](../benchmarks/results-m4/supplements)
