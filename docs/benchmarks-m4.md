# RefTracker benchmarks on Apple M4

English · [Français](benchmarks-m4.fr.md) · [Pool and transport comparisons](benchmarks-m4-pool.md)

Mac mini M4 · 4 performance + 6 efficiency cores · 16 GiB · macOS 27.0.1 · HotSpot 27.0.1.1

Measured source `f4f68ceb97d05daf86ae6c632f372ba1276e6566`. These completed measurements use the integrated source. The remaining M4 campaign is running.

## Checked acquisition and return

| Threads | Mode | M operations/s | Observed range | Allocated bytes/operation |
| --- | --- | --- | --- | --- |
| 1 | `primitiveLong` | 139.08 | 138.89 – 139.49 | 0.000 |
| 1 | `equalString` | 131.54 | 130.99 – 132.35 | 0.000 |
| 1 | `sameString` | 131.41 | 131.01 – 132.59 | 0.000 |
| 1 | `boxedLong` | 124.42 | 121.82 – 124.45 | 0.000 |
| 1 | `decimalString` | 68.81 | 68.57 – 69.14 | 32.000 |
| 3 | `boxedLong` | 26.68 | 15.64 – 26.94 | 0.001 |
| 3 | `sameString` | 24.24 | 8.61 – 25.19 | 0.001 |
| 3 | `primitiveLong` | 23.87 | 13.81 – 24.73 | 0.001 |
| 3 | `equalString` | 22.73 | 21.65 – 23.48 | 0.001 |
| 3 | `decimalString` | 17.79 | 14.21 – 21.68 | 32.002 |

[Raw data](../benchmarks/results-m4/research/checkout-ids/public-api.csv) · [Historical M2 campaign](benchmarks.md)
