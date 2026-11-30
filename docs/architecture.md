# RefTracker architecture

English · [Français](architecture.fr.md) · [API and examples](../README.md)

The application provides the pool and the ring. RefTracker tracks the rights on each instance so that the application can reuse it safely. The producer fills the instance, then publishes its Java reference. When the last right is returned, RefTracker calls `release()` and the application can put the instance back in the pool.

The interactive walkthrough starts paused. Use **Previous**, **Next**, **Play** or the step slider in either sequence. On GitHub, use **Download raw file** and open the saved HTML in your browser. It works offline. [Interactive walkthrough](architecture-interactive.html)

```mermaid
flowchart LR
  accTitle: Pool and asynchronous ownership
  accDescr: The application supplies the pool and ring. The producer and relay pass a reference and rights to the slow reader. RefTracker calls release when the last right is returned.
  P[Application pool] -->|borrow| W[Producer fills instance]
  W -->|publish reference and right| R[Application ring]
  R -->|pass reference and right| D[Relay]
  D -->|pass reference and extra right| S[Slow reader]
  D -.->|return its right| T[RefTracker on the instance]
  S -.->|return its right| T
  T -->|call release after last right| P
```

The ring has one producer and one consumer (SPSC). The relay is the consumer. A successful publication transfers the reference and one right. If the transport rejects the publication, the sender keeps that right. The relay checks that `retainOwnedReference()` succeeds before sending an extra right to the slow reader. If that send fails, the relay returns the extra right. The relay keeps its own right until it finishes reading and returns it with `releaseReference()`.

## Ring and pool capacity

| Structure | Contents | Capacity in the transport benchmark |
|---|---|---:|
| Free-instance stock | References to available instances | 16 |
| Producer-to-relay ring | References to published instances the relay has yet to finish with | 4 |
| Instance | Its payload and RefTracker bookkeeping | One preallocated payload per instance |

The application creates one `Inbox` for this producer-to-relay link. The inbox allocates its `Object[]` once on the Java heap. Downstream workers reuse the same pooled instances through their own input channels. The main `WorkerHandoff` example uses queues for these channels. It creates no SPSC ring.

The SPSC example uses four slots so multiple publications can be pending in a small array. `DEPTH` is a power of two so a bit mask maps each sequence number to a slot. When the ring fills, publication waits or returns a refusal. An application can choose a depth based on how many publications should be able to wait for the relay during a burst. The pool needs one instance per concurrent checkout, including any the slow reader still uses. Two rights on A still use one instance. The walkthrough uses two slots and two instances so slot reuse stays visible. [Memory measurements](footprint.md)

## Handoff, slot reuse and recycling order

| Term | In the walkthrough |
|---|---|
| Instance | The reusable Java object holding the payload, named A or B. |
| Reference | A Java reference to A or B. It can be passed between threads. |
| Right | Permission to use the instance until the holder returns it. Two readers of A each need their own right. |
| Slot | A reusable ring position that can carry one reference. The diagram labels the positions **Slot 0** and **Slot 1**. |
| Sequence | A publication number. `#0` and `#2` are different publications that use the same slot in this two-slot ring. |

The chip `A #0` shows a reference to A from publication `#0`, together with a right to use A. When it appears twice, both holders refer to the same instance. A slot marked **In use** is still reserved for the relay. The chip moves to the relay as soon as it receives the right.

<details>
<summary>Animated walkthrough</summary>

![A’s reference travels from producer to ring to relay to slow reader. The reader keeps a right to A when slot 0 is reused for B.](charts/architecture-handoff-en.gif)

[Open or replay the GIF](charts/architecture-handoff-en.gif?raw=1)

</details>

| Step | What happens | Rights on A | Rights on B |
|---:|---|---:|---:|
| 1 | A and B are in the pool. Both ring slots are free. | 0 | 0 |
| 2 | The producer borrows A and fills it for `#0`. | 1 | 0 |
| 3 | The producer publishes A’s reference and its right in slot 0. | 1 | 0 |
| 4 | The relay receives A’s reference and right. Slot 0 stays reserved. | 1 | 0 |
| 5 | The relay creates an extra right and sends it with A’s reference to the slow reader. | 2 | 0 |
| 6 | The relay returns its own right and frees slot 0. The slow reader keeps its right to A. | 1 | 0 |
| 7 | The producer borrows B and fills it for `#1`. | 1 | 1 |
| 8 | The producer publishes B’s reference and its right in slot 1. | 1 | 1 |
| 9 | The relay receives B’s reference and right. Slot 1 stays reserved during the read. | 1 | 1 |
| 10 | The relay returns B’s last right and frees slot 1. B returns to the pool before A. | 1 | 0 |
| 11 | The producer borrows the same B again and fills it for `#2`. | 1 | 1 |
| 12 | The producer publishes B’s reference and right in slot 0. The slow reader still holds its right to A from `#0`. | 1 | 1 |
| 13 | The slow reader reads A using its reference and right. | 1 | 1 |
| 14 | The slow reader returns A’s last right and A goes back to the pool. | 0 | 1 |

Step 12 reuses slot 0 because the relay already released it in step 6. A stays readable until the slow reader returns its right in step 14. B’s first checkout finishes before A’s even though B was published later. The asynchronous handoff benchmark checks reads after a slot is reused. [M4 benchmark results](benchmarks-m4.md) · [Benchmark protocol](async-handoff.md)

## Optional checkout IDs

A reader that receives a reference and checkout ID can call `acquireReference(expectedId)` to try to obtain its own right. It reads the payload after a successful call and returns the right when finished. The application chooses an ID that distinguishes the checkout from any older one a request may still name. The checkout ID is separate from any ring sequence number.

| ID assigned by the subclass | Matching argument |
|---|---|
| No ID assigned | Checked acquisition is refused |
| `setCheckoutId(0L)` | Primitive `0L` |
| `setCheckoutId("0")` | String `"0"` |

Numeric zero is a valid ID. RefTracker records its presence separately. A matching ID is one of the conditions for acquiring a right while the checkout remains live. [Checkout ID methods](../research/checkout-ids/README.md) · [Correctness checks](verification.md)

<details>
<summary>Animation of a checkout ID changing</summary>

![A returns to the pool after checkout 0L. Once the producer reuses A with ID 7L, the request for 0L is refused and the request for 7L succeeds.](charts/architecture-checkout-id-en.gif)

[Open or replay the GIF](charts/architecture-checkout-id-en.gif?raw=1)

</details>

| Step | Operation on A | Outstanding rights |
|---:|---|---:|
| 1 | A is available in the pool with no ID. | 0 |
| 2 | The producer borrows A and shares its reference with ID `0L`. It keeps its right. | 1 |
| 3 | The reader gets its own right with `acquireReference(0L)`. | 2 |
| 4 | The producer returns its right. The reader can still read A. | 1 |
| 5 | The reader returns the last right. RefTracker clears `0L` and rearms A before it goes back to the pool. | 0 |
| 6 | The producer borrows the same A and shares its reference with the new ID `7L`. | 1 |
| 7 | A delayed request for `0L` is refused. The reader skips the read. | 1 |
| 8 | The reader gets a right with `acquireReference(7L)`. | 2 |
| 9 | The producer returns its right. The reader keeps its right. | 1 |
| 10 | The reader returns the last right. RefTracker clears `7L` and A becomes available again. | 0 |

To regenerate the four GIFs and the standalone HTML with Pillow and the DejaVu fonts bundled with Matplotlib, run `python3 benchmarks/m4_architecture.py` from the repository root.
