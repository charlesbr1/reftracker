# Tracker and transport memory on Apple M4

English · [Français](footprint.fr.md) · [Architecture](architecture.md) · [Pool and transport measurements](benchmarks-m4-pool.md)

The transport and free-instance stock both hold Java references. The preallocated instances hold their own payloads. A ring slot adds one reference to an existing instance. When the relay finishes with the slot, the slot can be reused while a downstream reader still holds the instance.

## Empty transport and stock

| Capacity | Structure | Bytes |
|---:|---|---:|
| 4 | Standalone SPSC transport with two local cursors | **64** |
| 4 | `ArrayBlockingQueue` | 160 |
| 4 | SPSC array with the comparison harness’s LMAX relay sequence | 176 |
| 4 | `ArrayBlockingQueue` with the same relay sequence | 288 |
| 4 | Disruptor single-producer ring with the relay sequence | 928 |
| 16 | SPSC array and two cursors, measured layout model | 112 |
| 16 | `ArrayBlockingQueue` stock | **208** |
| 16 | Disruptor single-producer ring with the relay sequence | 1,168 |

The actual standalone four-slot transport is a 32-byte object holding two cursors and a reference to a 32-byte array. This HotSpot configuration uses compressed references, so each array element uses four bytes. The measured 16-slot model uses the same field layout. The stock and transport can have different capacities. With sixteen 1 MiB payloads the arrays inside the instances alone hold 16 MiB of data. The four-slot standalone transport still occupies 64 bytes.

These figures sum the shallow sizes of each unique object reachable from the empty transport. They exclude payloads, worker threads and stacks, class metadata, and whole-process resident memory. The shared relay sequence used by three benchmark rows occupies 128 bytes. The standalone implementation enforces capacity directly through each slot and uses no relay sequence.

The example’s instance layout uses **80 bytes** for the object and its active tracker cell, with the payload array and stock counted separately. The figures use HotSpot 27.0.1.1 with compressed references and eight-byte alignment on the Mac mini M4. The large-stock benchmarks measure live JVM heap for complete pools, including their payloads. [Large-stock benchmarks](benchmarks-m4-pool.md)
