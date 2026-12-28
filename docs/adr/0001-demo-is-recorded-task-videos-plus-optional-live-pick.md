---
status: accepted
date: 2026-11-10
revised: 2026-11-15
---

# Demo is recorded task videos plus an optional live pick

The core deliverable is real-time following: the arm mirrors the operator's hand with low latency and low jitter. The defence shows this through pre-recorded videos of following tasks:
- **writing** on a whiteboard with a thick black marker held by the arm (must-have);
- **pick-and-place** of an object (stretch).

If it's reliable on the day, there's also a **live pick**. Recording the tasks takes the risk out of the live demo and gives test evidence.

**Revision 2026-11-15:** pouring water was dropped and replaced by pick-and-place. Liquid near the motors, belts and controller is a hardware risk, and pouring needed the most precise orientation control of any task.

## Consequences

- Writing needs the marker's angle to be controlled, so the wrist joint is driven ([ADR-0005](0005-full-5-dof-following-including-wrist.md)).
- "Low jitter" is a measured, reported quantity (see Metrics in `CONTEXT.md`).
