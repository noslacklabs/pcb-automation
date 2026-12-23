# Routing bench

2026-12-23 07:51. pcb-automation 0.4.0, KiCad 10.0.3, Copper 1.1.0, Freerouting freerouting.jar.

## usb_led (18 parts)

| Engine | Gate | Router min | Finish min | Open after router | DRC errors | Open | Parity | Vias | Track m | Locked copper | Tracks on planes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| copper | pass | 0.3 | 0.1 | 19 | 0 | 0 | 0 | 38 | 0.23 | 13 -> 13 | 0 |
| freerouting | pass | 0.6 | 0.1 | 0 | 0 | 0 | 0 | 34 | 0.33 | 13 -> 13 | 0 |
| freerouting+copper (same session) | pass | 0.0 | 0.1 | 0 | 0 | 0 | 0 | 34 | 0.33 | 13 -> 13 | 0 |

## ic-tester (436 parts)

| Engine | Gate | Router min | Finish min | Open after router | DRC errors | Open | Parity | Vias | Track m | Locked copper | Tracks on planes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| copper | **fail** | 16.2 | 13.9 | 102 | 0 | 99 | 0 | 1781 | 22.48 | 479 -> 479 | 0 |
| freerouting | pass | 55.4 | 1.3 | 1 | 0 | 0 | 0 | 1535 | 28.05 | 479 -> 479 | 0 |
| freerouting+copper (same session) | pass | 0.8 | 0.6 | 0 | 0 | 0 | 0 | 1535 | 28.05 | 479 -> 479 | 0 |

"Open after router" counts what the router(s) left before the finish (ground pads are left to the pours); the columns after it are KiCad's DRC with schematic parity on the finished board.

The times were taken on a loaded machine (12 threads, 31 GB): another ic-tester build and test runs ran beside the bench.
Vias, track and open connections do not depend on that, except that Copper's router stops at its time budget
(600 s for the ic-tester board) and may get further on an idle machine.
