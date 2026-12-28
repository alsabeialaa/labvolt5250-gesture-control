---
status: accepted
date: 2026-11-15
---

# Following drives the wrist, not just base, shoulder and elbow

The inverse kinematics solves the wrist pitch as well as base, shoulder and elbow, so the tool's angle can be held or follow the hand. This is needed to hold a marker against a whiteboard. The original code fixed the wrist at 0 for simplicity. That only positions the tool tip and leaves its angle to chance, and it falls short of the proposal's promise of IK "for the 5-DOF arm". Gripper rotate (roll) is also part of the joint set. Whether it follows the hand's roll or stays fixed is decided separately.
