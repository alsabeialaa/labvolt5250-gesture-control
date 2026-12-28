# Gesture-controlled Lab-Volt 5250 arm

A camera-based system in which a robot arm follows an operator's hand in real time. This file is the project glossary. Decisions live in `docs/adr/`.

## Hardware

**Arm**:
The Lab-Volt Servo Robot, Model 5250: a 5-axis articulated arm with a servo gripper.
_Avoid_: robot (ambiguous with the whole system), LabVolt (the brand, not the device)

**RACU**:
The Robot Arm Control Unit, the controller box that receives serial commands and runs each joint's servo loop.
_Avoid_: controller (ambiguous with the hand-held terminal), robot controller

**Hand-held terminal**:
The physical keypad and LCD unit that plugs into the RACU for manual control.
_Avoid_: teach pendant, physical controller

**Joint**:
One of base, shoulder, elbow, wrist pitch, gripper rotate, gripper.
_Avoid_: axis, servo, motor (a motor drives a joint)

**RACU counts**:
The integer joint positions the RACU uses on the wire, converted to and from degrees by OSRI's per-joint equations.
_Avoid_: encoder values, ticks, RACU units

**Hard home**:
The calibration routine in which every joint drives to its limit switch so that the RACU counts match physical positions. It's required at the start of every session.
_Avoid_: calibration (used for cameras), homing, smart home

## Sensing

**Operator**:
The person whose hand the arm follows.
_Avoid_: user (also means a UI user)

**Front camera**:
The camera facing the operator, the laptop's built-in webcam. It gives left/right and up/down.

**Overhead camera**:
The camera above the operator's head, looking down. It gives the hand's distance from the front camera.
_Avoid_: top camera, depth camera (it is not a depth sensor)

**Single-camera mode / Dual-camera mode**:
Operating with only the front camera (depth estimated), or with both cameras (depth measured).

**Camera calibration**:
Finding a camera's lens parameters and its pixel-to-millimetre relation.
_Avoid_: calibration on its own (say "hard home" for the arm)

**Hand target**:
The hand position, and later its orientation, after conversion into the arm's coordinate frame, in millimetres.

## Behaviour

**Following**:
The arm continuously moving to track the hand target in real time. This is the project's core capability.
_Avoid_: tracking (that's what the cameras do), mirroring, teleoperation

**Task demo**:
A recorded following session that does a real job: *writing* on a whiteboard with a marker, or *pick-and-place* of an object.

## Metrics

**Latency**:
The time from a camera frame being captured to the RACU acknowledging the resulting command, in milliseconds.
_Avoid_: delay, lag (lag is reserved for following lag)

**Following lag**:
How far, in time, the arm's motion trails the hand's motion over a recorded stroke.

**Jitter**:
The spread (standard deviation, in mm) of the hand target while the operator's hand is held still.
_Avoid_: noise, shaking

**Accuracy**:
The mean distance, in mm, between where the tool tip should be and where it actually is, measured at marked test points.
_Avoid_: error (too general)

**Repeatability**:
The spread, in mm, of the tool tip's position when the arm is sent to the same point many times.
_Avoid_: precision (ambiguous with the classification metric)

**Gripper F1**:
The F1 score of open/close detection, scored afterwards against hand-labelled video frames. It's the only classification metric in the project.
