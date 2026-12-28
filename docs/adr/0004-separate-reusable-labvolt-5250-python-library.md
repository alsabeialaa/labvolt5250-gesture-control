---
status: accepted
date: 2026-11-10
---

# A separate, reusable Python library for the 5250

Everything about talking to the arm (connection, configuration, calibration/hard home, torque and free, e-stop release, stop, basic joint moves, reading position, and unit conversion) becomes a standalone, downloadable Python library. Future students can then drive the 5250 without this project's vision or UI code. The application depends on the library; the library never depends on the application. This continues the OSRI work (Elsharif, Drawil & Osman, CIT2017), which published a Matlab library. This project is the first Python port.

## Consequences

- The library needs its own tests, which run against a simulated serial port with no hardware.
- Publishing is approved. On 2026-11-15 Dr. Drawil agreed that everything in this project may be published, since the arm is a legacy teaching system rather than a new product. The licence is still to be chosen.
