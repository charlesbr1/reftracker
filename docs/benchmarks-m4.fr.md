# Benchmarks RefTracker sur Apple M4

[English](benchmarks-m4.md) · Français · [Pools et transports](benchmarks-m4-pool.fr.md)

Mac mini M4 · 4 cœurs performance + 6 efficacité · 16 Gio · macOS 27.0.1 · HotSpot 27.0.1.1

## Recherche par identifiant d’emprunt

Les lecteurs prennent et rendent des droits sur le même emprunt vivant. Le Long encapsulé sert de témoin propre au banc. Quatre JVM par cas.

![Recherche par identifiant d’emprunt](charts/m4-checkout-ids-fr.svg)

| Scénario | Rang | Mode | Millions de couples/s | Étendue observée | Octets alloués/couple |
|---|---|---|---|---|---|
| 1 lecteur | 1 | **RefTracker · long primitif** | **139,08** | **138,89 – 139,49** | **<0,001** |
| 1 lecteur | 2 | **RefTracker · String égale** | **131,54** | **130,99 – 132,35** | **<0,001** |
| 1 lecteur | 3 | **RefTracker · même String** | **131,41** | **131,01 – 132,59** | **<0,001** |
| 1 lecteur | 4 | Long encapsulé | 124,42 | 121,82 – 124,45 | <0,001 |
| 1 lecteur | 5 | **RefTracker · String formatée** | **68,81** | **68,57 – 69,14** | **32,000** |
| 3 lecteurs | 1 | Long encapsulé | 26,68 | 15,64 – 26,94 | 0,001 |
| 3 lecteurs | 2 | **RefTracker · même String** | **24,24** | **8,61 – 25,19** | **0,001** |
| 3 lecteurs | 3 | **RefTracker · long primitif** | **23,87** | **13,81 – 24,73** | **0,001** |
| 3 lecteurs | 4 | **RefTracker · String égale** | **22,73** | **21,65 – 23,48** | **0,001** |
| 3 lecteurs | 5 | **RefTracker · String formatée** | **17,79** | **14,21 – 21,68** | **32,002** |

[public-api.csv](../benchmarks/results-m4/research/checkout-ids/public-api.csv)

[Manifeste des mesures](../benchmarks/results-m4/manifest.json)
