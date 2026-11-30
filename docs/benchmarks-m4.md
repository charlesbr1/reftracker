# RefTracker benchmarks on Apple M4

English · [Français](benchmarks-m4.fr.md) · [Pools and transports](benchmarks-m4-pool.md)

Mac mini M4 · 4 performance + 6 efficiency cores · 16 GiB · macOS 27.0.1 · HotSpot 27.0.1.1

## Checkout ID lookup

Readers acquire and return rights on the same live checkout. The benchmark-only boxed Long is a reference implementation. Four JVMs per cell.

![Checkout ID lookup](charts/m4-checkout-ids-en.svg)

| Scenario | Rank | Mode | Million pairs/s | Observed range | Allocated B/pair |
|---|---|---|---|---|---|
| 1 reader | 1 | **RefTracker · primitive long** | **139.08** | **138.89 – 139.49** | **<0.001** |
| 1 reader | 2 | **RefTracker · equal String** | **131.54** | **130.99 – 132.35** | **<0.001** |
| 1 reader | 3 | **RefTracker · same String** | **131.41** | **131.01 – 132.59** | **<0.001** |
| 1 reader | 4 | Boxed Long | 124.42 | 121.82 – 124.45 | <0.001 |
| 1 reader | 5 | **RefTracker · formatted String** | **68.81** | **68.57 – 69.14** | **32.000** |
| 3 readers | 1 | Boxed Long | 26.68 | 15.64 – 26.94 | 0.001 |
| 3 readers | 2 | **RefTracker · same String** | **24.24** | **8.61 – 25.19** | **0.001** |
| 3 readers | 3 | **RefTracker · primitive long** | **23.87** | **13.81 – 24.73** | **0.001** |
| 3 readers | 4 | **RefTracker · equal String** | **22.73** | **21.65 – 23.48** | **0.001** |
| 3 readers | 5 | **RefTracker · formatted String** | **17.79** | **14.21 – 21.68** | **32.002** |

[public-api.csv](../benchmarks/results-m4/research/checkout-ids/public-api.csv)

[Measurement manifest](../benchmarks/results-m4/manifest.json)
