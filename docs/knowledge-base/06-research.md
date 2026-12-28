# 06 — Research notes and reference list

First pass, 2026-11-15. The full literature review comes in week 2.

**Status key.** *Checked*: bibliographic details confirmed by a web search on the date above. *[TO VERIFY]*: recalled or seen only in a search snippet; confirm against the source before citing in the thesis. Read in full: [1], [2]. Skimmed for specific facts: [3], [14]–[17]. For the rest, no claim here goes beyond titles, abstracts and search summaries.

## 1. The arm itself

- **OSRI [1]** is the only source for the serial protocol and unit equations (see [02](02-hardware-5250-arm.md)).
- **Kinematics of this exact arm [2]** (read in full, 2026-11-15). Al-Tameemi and Hadi give the Denavit-Hartenberg table: base height d1 = 380 mm, upper arm a2 = 380 mm, forearm a3 = 230 mm, gripper d5 = 150 mm. Their worked example (joint angles 45°, 30°, 30°, 45°) gives the tool at (416.5, 416.5, 808.0) mm, and they measured (415, 415, 804) mm on the physical arm, about 0.5 % error. Their inverse kinematics is geometric: base from atan2, then step back along the gripper to the wrist and solve the two-link triangle, with the tool's pitch as an input. `labvolt5250/kinematics.py` follows the same method and reproduces their example in its tests.
- **Dynamics and control of the same arm [14]** (same authors, 2015) repeats the same DH table and adds link masses for a dynamic model (link 2: 1.515 kg, 0.38 m; link 3: 0.94 kg, 0.23 m) and PD versus fuzzy control in simulation.
- **Fuzzy control of the 5250 [15]** (Al-Jazaeri and Al-Faiz, 2018) contains joint ranges and motor details, but the English is too garbled to trust. It appears to say elbow 0–155°, shoulder 0–240°, wrist roll one full turn, wrist pitch 0–155° [TO VERIFY on the arm].
- **A vision system on the same arm [16]** (Abdulmajeed and Hajr, 2015) uses a Kinect depth camera to locate an object and a target, then moves the 5250 between them through Lab-Volt's `LV5250SDK.dll`. It is the closest prior work on this arm: camera-guided, but it tracks objects, not a human hand, and is not real-time following.
- **Not the 5250:** two 2020 papers by Abaas, Khleif and Abbood [3], [17] analyse a "5 DOF robotic arm" with RoboCIM, but never name the model, and their link lengths (105, 105, 100 mm) are those of a much smaller arm. Cite them as related method only.
- **Open inconsistency in OSRI:** its worked example says 64995 counts "signifies 89.9 degrees", but none of its five equations gives 89.9° for 64995 (they give 97.5°, 110.4° or 123.8°). So the unit equations need one check on the real arm: command a known angle and measure it.

> **Denavit-Hartenberg (DH) parameters:** a standard way to describe a robot arm with four numbers per joint, from which the tool position can be computed.

## 2. Hand tracking

- **MediaPipe Hands [4]** uses two models: a palm detector, then a landmark model that predicts the hand skeleton from a single RGB camera, in real time on mobile GPUs.
- Correction (2026-11-16, after reading the paper in full): its depth output is relative to the wrist and was learned from synthetic images, so it is not a distance to the camera. The paper does **not** mention triangulating across views; an earlier note here said it did. Accuracy and failure cases are covered in [07](07-vision-research.md).

## 3. Two-camera 3D reconstruction

- **Camera calibration:** Zhang's method [5] finds a camera's lens parameters from several views of a flat pattern. It's what OpenCV's `calibrateCamera` implements.
- **Fiducial markers:** ArUco markers [6] are the basis of the ChArUco board the June prototype uses to locate both cameras in one shared frame.
- **Triangulation:** given the same point seen by two calibrated cameras, compute its 3D position. Standard references are Hartley & Sturm [7] and Hartley & Zisserman [8] [TO VERIFY].
- **Closest related work found:** a Cal Poly master's thesis by D. G. Featherson [9] uses two synchronised RGB cameras, stereo triangulation of MediaPipe landmarks, and inverse kinematics to drive a Quanser QArm. Read it in full for method and accuracy figures; it is the nearest comparison for the thesis.
- Other recent vision teleoperation systems use a depth camera (Intel RealSense) instead of two RGB cameras [TO VERIFY individual papers].

## 4. Filtering

- **1€ (One-Euro) filter [10]:** a low-pass filter whose cutoff rises with speed. It smooths strongly when the hand is slow (less jitter) and lightly when it is fast (less lag). It has two parameters. The authors' tuning order: set beta to 0, lower the minimum cutoff until slow-speed jitter is gone, then raise beta until fast-motion lag is acceptable.
- Kalman filter [11] is the classical alternative [TO VERIFY]. It needs a motion model and noise estimates, which is more to tune.

> **Low-pass filter:** lets slow changes through and suppresses fast ones, so it removes shake. The cost is lag.

## 5. Visual servoing (for the literature review)

- The standard tutorials are Hutchinson, Hager & Corke [12] and Chaumette & Hutchinson [13].
- This project is not classical visual servoing: the camera watches the operator, not the robot, and nothing visually closes the loop on the arm's position. The accurate term is **vision-based teleoperation**. The review should say so and explain the difference.

> **Visual servoing:** controlling a robot using camera images of the robot or its target as feedback.

## References

1. M. Elsharif, N. Drawil, and M. Osman, "Open Source Interfacing for LabVolt 5250 Robotic Arm," *1st Conference of Industrial Technology (CIT2017)*, 2017. *(In the repo as `OSRI.pdf`.)*
2. W. I. M. Al-Tameemi and W. M. H. Hadi, "Kinematics Analysis of 5250 Lab-Volt 5-DoF Robot Arm," *Engineering and Technology Journal*, vol. 32, part A, no. 9, pp. 2196–2204, 2014. *Checked against the PDF.*
3. T. F. Abaas, A. A. Khleif, and M. Q. Abbood, "Kinematics Analysis of 5 DOF Robotic Arm," *Engineering and Technology Journal*, vol. 38, part A, no. 3, pp. 412–422, 2020. *Checked against the PDF.*
4. F. Zhang, V. Bazarevsky, et al., "MediaPipe Hands: On-device Real-time Hand Tracking," arXiv:2006.10214, 2020 (CVPR Workshop on Computer Vision for Augmented and Virtual Reality). *Checked.* **[TO VERIFY: full author list]**
5. Z. Zhang, "A flexible new technique for camera calibration," *IEEE Transactions on Pattern Analysis and Machine Intelligence*, vol. 22, no. 11, pp. 1330–1334, 2000. doi:10.1109/34.888718. *Checked.*
6. S. Garrido-Jurado, R. Muñoz-Salinas, F. J. Madrid-Cuevas, and M. J. Marín-Jiménez, "Automatic generation and detection of highly reliable fiducial markers under occlusion," *Pattern Recognition*, vol. 47, no. 6, pp. 2280–2292, 2014. doi:10.1016/j.patcog.2014.01.005. *Checked.*
7. R. I. Hartley and P. Sturm, "Triangulation," *Computer Vision and Image Understanding*, 1997. **[TO VERIFY: volume, pages]**
8. R. Hartley and A. Zisserman, *Multiple View Geometry in Computer Vision*, 2nd ed., Cambridge University Press. **[TO VERIFY: year]**
9. D. G. Featherson, "Real Time Markerless 3D Hand Tracking for Intuitive Robotic Arm Control," master's thesis, California Polytechnic State University. https://digitalcommons.calpoly.edu/theses/3200/ **[TO VERIFY: exact title and year]**
10. G. Casiez, N. Roussel, and D. Vogel, "1€ Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems," *Proc. CHI '12*, pp. 2527–2530, 2012. doi:10.1145/2207676.2208639. *Checked.*
11. R. E. Kalman, "A New Approach to Linear Filtering and Prediction Problems," *Journal of Basic Engineering*, 1960. **[TO VERIFY]**
12. S. Hutchinson, G. D. Hager, and P. I. Corke, "A tutorial on visual servo control," *IEEE Transactions on Robotics and Automation*, vol. 12, no. 5, pp. 651–670, 1996. doi:10.1109/70.538972. *Checked.*
13. F. Chaumette and S. Hutchinson, "Visual servo control, Part I: Basic approaches," *IEEE Robotics & Automation Magazine*, vol. 13, no. 4, pp. 82–90, 2006. doi:10.1109/MRA.2006.250573. *Checked.*
14. W. I. Mahdi and W. M. H. Hadi, "Modeling and Control of 5250 Lab-Volt 5 DoF Robot Manipulator," *Iraqi Journal of Computers, Communications, Control and Systems Engineering*, vol. 15, no. 2, 2015. *Checked against the PDF.* **[TO VERIFY: page range]**
15. A. A. Al-Jazaeri and M. Z. Al-Faiz, "The Optimum Design of Interval Type-2 Fuzzy Controller for 5 DOF Robotic Manipulator," *Iraqi Journal of Information and Communications Technology*, vol. 1, no. 1, 2018. *Checked against the PDF.* **[TO VERIFY: page range]**
16. W. R. Abdulmajeed and A. A. Hajr, "Controlling Articulated Robot System using 3D Kinect Visionary Sensor," *International Journal of Scientific & Engineering Research*, vol. 6, no. 8, pp. 477 ff., 2015. *Checked against the PDF.* **[TO VERIFY: last page]**
17. T. F. Abaas, A. A. Khleif, and M. Q. Abbood, "Inverse Kinematics Analysis and Simulation of a 5 DOF Robotic Arm using MATLAB," *Al-Khwarizmi Engineering Journal*, vol. 16, no. 1, pp. 1–10, 2020. doi:10.22153/kej.2020.12.001. *Checked against the PDF.*
