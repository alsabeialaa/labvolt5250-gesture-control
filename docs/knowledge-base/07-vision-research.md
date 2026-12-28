# 07 — Vision research: two-camera 3D hand position for teleoperation

Research pass of 2026-11-15/16 for the computer-vision side of the thesis. Referencing is Harvard (author-date); the reference list at the end is alphabetical.

**How to read this file.** Every source has a *read-level*:

- **full text** — the PDF or page text was opened and the relevant passages read (not necessarily every page).
- **abstract only** — only the abstract or repository landing page was read.
- **snippet only** — seen only in a search-result summary; nothing here should be cited in the thesis until the source itself is read.
- **metadata only** — bibliographic fields confirmed (Crossref record or another paper's reference list) but the content was not read.

Anything not confirmed on a retrieved page is marked **[TO VERIFY: ...]**. Web search ran out of quota part-way through, so some topics (filter comparisons, ChArUco accuracy papers, epipolar-geometry textbooks) are thinner than planned; the gaps are listed in section 9.

**Terms used below.**

> **Triangulation:** computing a point's 3D position from where it appears in two or more calibrated camera images.
> **Intrinsics:** a camera's internal numbers (focal length, image centre, lens distortion). **Extrinsics:** where the camera is and which way it points in the shared frame.
> **Reprojection error:** project the computed 3D point back into each image and measure, in pixels, how far it lands from the detected point; small means the cameras and the point agree.
> **Epipolar line:** for a point seen in camera A, the line in camera B's image on which the same point must lie; a detection far from that line signals a bad match, bad calibration, or a timing offset.
> **Parallax angle:** the angle between the two cameras' viewing rays at the point; near 90° is best for depth, very small angles make depth unstable.
> **Latency:** delay between the hand moving and the arm moving. **Jitter:** shake in the output while the hand is still.
> **RMSE:** root-mean-square error, a single number summarising typical error size.

---

## 1. What this means for our design

1. **Never use MediaPipe's own z value as depth; triangulate the 2D landmarks.** The MediaPipe paper says its landmark model outputs "2.5D" landmarks whose depth is relative to the wrist and was learned only from synthetic images (Zhang et al., 2020). A validation against an OptiTrack motion-capture system found that RGB-only MediaPipe misjudges depth enough to "squeeze" fine finger motion, with single-finger-tapping range errors averaging about 3.5 cm versus about 0.1 cm when a depth camera was added (Amprimo et al., 2024). TrackStudio makes the same choice we do: MediaPipe for 2D, triangulation for 3D (Dimitrov et al., 2025).
2. **Keep `cv2.triangulatePoints` (a linear method) as the default; an "optimal" method is not needed.** Lee and Civera (2019) report, citing Hartley and Sturm (1997), that for metric (Euclidean) reconstruction the midpoint and linear least-squares methods gave better 3D accuracy than the reprojection-optimal methods, even though their 2D errors were larger. Our front + overhead layout gives a large parallax angle, which is the easy case. Log the reprojection error per frame and reject frames where it is large. [TO VERIFY: that `cv2.triangulatePoints` implements the DLT/linear method — the OpenCV calib3d page could not be read in this pass.]
3. **Expect centimetre-level, not millimetre-level, absolute accuracy.** Reported figures for comparable webcam setups: average hand triangulation error under 13.6 mm (Dimitrov et al., 2025); 2–4 px reprojection error and ±30 mm baseline accuracy for a three-webcam system (Hessler and Persson, 2026); 36.4 mm mean position error after inverse kinematics on a low-cost arm (Chiche et al., 2026). The thesis should state accuracy targets in this range and measure them.
4. **Camera timing is a real error source and must be measured.** Two free-running 30 fps webcams can be up to half a frame apart, i.e. 16.7 ms (Meyer et al., 2025). Own arithmetic, not from a source: at a hand speed of 0.5 m/s that is about 8 mm of hand travel between the two images. Vo, Sheikh and Narasimhan (2022) give a worked example where naive frame-pairing produces up to 40 cm error for a fast subject. So: timestamp every frame on arrival, pair frames by nearest timestamp, discard pairs further apart than a threshold, and report the measured offset.
5. **Software timestamp pairing is the accepted low-cost approach.** A three-webcam system using timestamp matching reached about 13.3 ms average offset with no observed drift, and its authors say USB hardware and operating-system scheduling were the limit (Hessler and Persson, 2026). Interpolating one camera's 2D point to the other's timestamp is the next step up; it reduced 3D error from about 1.75 mm to 1.45 mm in a ten-camera, 180 fps system (Ohshima, 2026).
6. **Calibrate with ChArUco corners, not bare marker corners, and report reprojection error.** The OpenCV documentation recommends ChArUco corners because they are more accurate than ArUco marker corners and tolerate partial views (OpenCV, n.d.-a; OpenCV, n.d.-b). The Lund webcam system used a plain chequerboard and names ChArUco as the improvement it would make next (Hessler and Persson, 2026).
7. **Known MediaPipe failure modes to design around:** loss of tracking in fast hand motion and unreliable pose under self-occlusion (Qin et al., 2023); motion blur below 60 fps (Amprimo et al., 2024); success collapsing from 86.7 % to 9.3 % when hands are occluded in cluttered scenes (Chiche et al., 2026). The control loop needs a "hold last good target" behaviour when either camera loses the hand. Two views reduce self-occlusion, which is the reason AnyTeleop gives for supporting multiple cameras.
8. **Two cameras are a defensible choice.** A Journal of Biomechanics paper's title states that two cameras can match four for simple finger movements (Mulla et al., 2025) [metadata + snippet only — read before citing].
9. **Report latency the way the field does, and expect roughly 100–200 ms.** A recent survey table of humanoid teleoperation systems, estimated by optical flow on videos, lists end-to-end latencies mostly between about 180 and 450 ms and calls about 200 ms typical (Xiong et al., 2026). Their method — film operator and robot together, compare the two motion signals, find the time shift — is cheap enough for this thesis. The closest prior work reports a step-response time constant of about 1.1 ± 0.1 s (Featherson, 2025), which is another measure worth copying.
10. **Smoothing: the One-Euro filter is a reasonable default; state the trade-off with numbers.** Simple exponential smoothing cut jerk by 57–68 % in one MediaPipe-to-arm pipeline (Chiche et al., 2026). No head-to-head One-Euro versus Kalman study on hand teleoperation was found in this pass, so the thesis could contribute a small comparison of its own (section 7).

---

## 2. Building a 3D point from two calibrated cameras

- **Hartley and Sturm (1997), "Triangulation"** — *metadata only (bibliographic details taken from the reference list of Lee and Civera, 2019, and a search listing; paper not read).* The standard reference for two-view triangulation methods: linear, midpoint and the "optimal" method that minimises reprojection error. Needed in the thesis as the primary citation for the method. Paywalled.
- **Hartley and Zisserman (2003), *Multiple View Geometry in Computer Vision*, 2nd ed.** — *metadata only (as cited by Lee and Civera, 2019).* The standard textbook for epipolar geometry, the camera model and triangulation. [TO VERIFY: year printed in the copy used — Lee and Civera give 2003; some printings say 2004.] Use it for the background chapter's equations.
- **Lee and Civera (2019), "Triangulation: Why Optimize?"** — *full text.* Classifies two-view methods into midpoint, linear least-squares and optimal, and tests them on over a million synthetic cases across four camera layouts. It reports that minimising reprojection error is not the same as minimising 3D error and proposes a modified midpoint method that does best at small parallax angles. For this project it justifies using a simple linear or midpoint method and gives a clear vocabulary (2D error, 3D error, parallax error) for the evaluation chapter.
- **Iskakov et al. (2019), "Learnable Triangulation of Human Pose"** — *abstract and introduction read.* Shows that plain algebraic triangulation of 2D keypoints improves when each camera's detection is weighted by a confidence value. With only two cameras we cannot outvote a bad view, but the idea still applies: use MediaPipe's confidence to decide whether to trust a frame pair at all.

**Gap:** no dedicated epipolar-geometry tutorial was retrieved; Hartley and Zisserman covers it.

## 3. Camera calibration in practice

- **Zhang (2000)** — *already verified in `06-research.md`; not re-read.* The flat-pattern calibration method behind OpenCV's `calibrateCamera`; cite for intrinsics and lens distortion.
- **Garrido-Jurado et al. (2014)** — *already verified in `06-research.md`; not re-read.* The ArUco marker paper; cite as the basis of the ChArUco board.
- **OpenCV (n.d.-a), "Calibration with ArUco and ChArUco"** — *full text of the tutorial page.* States that marker-based calibration tolerates occlusion and partial views, unlike a plain chessboard, and that using ChArUco corners is "highly recommended" over marker corners for accuracy. This is the official justification for the board the prototype uses.
- **OpenCV (n.d.-b), "Detection of ChArUco Boards"** — *full text of the tutorial page.* Explains why: ArUco corner positions are not very accurate even after sub-pixel refinement, while chessboard corners can be refined well; a ChArUco board uses the markers to identify the chessboard corners, giving both. Use this when explaining the board in the method chapter.
- **Hessler and Persson (2026)** — *full text of the summary PDF (see section 5).* A practical data point for what webcam calibration achieves: 2–4 px reprojection error with a chequerboard, two-stage calibration (distortion first, then the shared frame).

**Gaps:** no peer-reviewed ChArUco-versus-chessboard accuracy study was confirmed. A search summary mentioned a 2026 *Sensors* paper on ChArUco pose accuracy versus viewing angle and distance (doi:10.3390/s26041310) [snippet only — TO VERIFY: authors, title]. Stereo calibration (`cv2.stereoCalibrate`) documentation was not retrieved.

## 4. Multi-view 3D hand and body pose from 2D keypoint detectors

- **Zhang et al. (2020), "MediaPipe Hands"** — *full text.* Two-stage pipeline: palm detector, then a landmark model returning 21 landmarks as x, y and *relative* depth. The depth is relative to the wrist and learned only from synthetic renders. So the wrist landmark's own z carries no distance-to-camera information, which is exactly why this project triangulates. A text search of the paper found no mention of triangulation, so the "authors suggest triangulating" note in `06-research.md` is **not** supported by this paper and should be removed.
- **Amprimo et al. (2024)** — *full text (arXiv version).* Validates MediaPipe Hands, and a depth-camera-enhanced variant, against a six-camera OptiTrack system at 120 fps with ten healthy adults, 60–100 cm from the camera. For whole-hand open/close, trajectories correlate above 0.97 with the reference. For finger tapping, RGB-only MediaPipe shows large errors (mean range-of-motion error about 3.5 cm) that the authors attribute to wrong depth estimation; accuracy also degrades with distance. Best single source for "MediaPipe is good in 2D and timing, weak in depth".
- **Dimitrov et al. (2025), "TrackStudio"** — *abstract and method passages read.* A toolkit combining MediaPipe 2D detection with Anipose-style triangulation, tested on 76 participants with low-cost webcams or high-resolution cameras. Reports average hand triangulation error below 13.6 mm and frame-to-frame correlation above 0.98, and says explicitly that MediaPipe's standalone 3D output has depth limitations. Note that "triangulation error" here measures consistency between views, not accuracy against a ground truth.
- **Maggioni et al. (2025)** — *metadata confirmed; content from search snippet only.* Per the search summary: four webcams, MediaPipe plus triangulation, compared with a marker-based system on 15 participants; average joint-angle RMSE 10.9° for the MediaPipe setup versus 14.7° for a Leap Motion Controller. Open access; read before citing the numbers.
- **Mulla et al. (2025)** — *metadata confirmed; content from search snippet only.* Compares triangulating hand keypoints from four webcams against all two- and three-camera subsets; the title's conclusion is that two can be as good as four for simple finger movements, with good camera placement. Directly supports the two-camera design. Paywalled.
- **Pagnon, Domalain and Reveret (2022), "Pose2Sim ... Part 2: Accuracy"** — *metadata confirmed; content from search snippet only.* Whole-body, OpenPose-based triangulation compared with marker-based capture; per the search summary, mean joint-angle errors of about 3–4° for one participant. Useful as the body-pose counterpart and for the authors' reported review of typical triangulated keypoint errors of tens of millimetres [TO VERIFY in the paper].
- **Huang and Karthik (2026), "THETA"** — *abstract and introduction read.* Three 640×480 webcams at 120° intervals drive a low-cost robot hand, but the "triangulation" is a neural network classifying joint angles from the three views, not geometric triangulation. Cite as a contrast: multi-webcam, low-cost, but no metric 3D position.

**Not found:** a study measuring *wrist* 3D position error of two-camera MediaPipe triangulation against motion capture. That absence is itself worth stating in the thesis, since this project measures it.

## 5. Unsynchronised cameras

> **Hardware synchronisation:** a trigger signal makes all cameras expose at the same instant. Ordinary webcams do not support it.

- **Meyer et al. (2025), "RocSync"** — *abstract, introduction and related-work sections read.* Surveys synchronisation options (hardware trigger, timecode, audio clap, light flash, visual features) and proposes an LED clock visible to all cameras, reaching 1.34 ms RMSE against hardware sync. Key general statement: without hardware sync the shutters run independently, so the leftover error is bounded by half a frame period — 16.7 ms at 30 fps. Gives the thesis its theoretical bound and a taxonomy of methods.
- **Vo, Sheikh and Narasimhan (2022)** — *abstract, introduction and results passages read (arXiv version).* States that the triangulation constraint is invalid for moving points seen by unsynchronised cameras, and gives the worked example behind the 40 cm figure (subject at 10 m/s, 30 Hz cameras, 1 m baseline, 4 m away). In their evaluation, triangulating with frame-level alignment gave the worst trajectories; estimating a sub-frame offset fixed it. Their solution is offline and far heavier than we need, but it is the authoritative citation for *why* timing matters.
- **Ohshima (2026)** — *full text (via PubMed Central).* Ten unsynchronised cameras at 180 fps; linearly interpolating image points to a common time reduced mean 3D error from about 1.75 mm to 1.45 mm (significant with ten cameras, not with three or five). Shows that linear interpolation in time is a simple and effective compensation, and that with few cameras the gain may be too small to detect. Single-author, single-setup study.
- **Hessler and Persson (2026)** — *full text of the summary PDF in the repository (it is a short project summary, not the full report).* Three webcams, timestamp-based frame matching, ArUco markers triangulated in 3D. Reports about 13.3 ms average offset between cameras, within a 20 ms target, no drift observed, and identifies USB and operating-system scheduling as the limit; real-time and post-processing sync gave similar results. The closest match to our hardware situation. [TO VERIFY: the full report (LU-CS/HBG-EX 2026-03) for method details.]

## 6. Vision-based teleoperation with markerless hand tracking

| Source | Sensors watching the operator | Robot | What they measure |
|---|---|---|---|
| Featherson (2025) | Two synchronised RGB webcams | Quanser QArm (4 joints) | Idle stability, path tracking, step response, gripper success |
| Handa et al. (2019) | Four Intel RealSense D415 depth cameras | KUKA iiwa7 arm + Allegro hand | Task speed and reliability, two operators |
| Qin et al. (2023) | One or more RGB or RGB-D cameras | Several arms and hands | Task success rate; per-module timing |
| Cheng et al. (2024) | Apple Vision Pro headset | Unitree H1, Fourier GR-1 humanoids | Task success of learned policies |
| Chiche et al. (2026) | One head-worn RealSense D400 (RGB-D) | SO-ARM101 (5 joints + gripper) | Success rate, IK position error, jerk |
| Huang and Karthik (2026) | Three webcams | DexHand robot hand | Classification accuracy of joint angles |

- **Featherson (2025)** — see section 8; the closest prior work.
- **Handa et al. (2019), "DexPilot"** — *abstract and system sections read.* The landmark markerless system: four extrinsically calibrated depth cameras fused into a point cloud of the bare hand, tracked and retargeted to a 23-actuator arm-hand. Retargeted hand angles are sent at 30 Hz; the arm controller runs at 200 Hz. Evaluated by task completion time and reliability, not by position accuracy or latency numbers. Shows what the high-cost end looks like; ours is the two-webcam end. [TO VERIFY: published at ICRA 2020 — seen only in a search summary of the NVIDIA page.]
- **Qin et al. (2023), "AnyTeleop"** — *abstract, system and discussion sections read.* Uses MediaPipe for finger keypoints from RGB or RGB-D, single or multiple cameras, and deliberately avoids extrinsic calibration; it notes that absolute hand position from RGB alone is "not so accurate" while frame-to-frame relative motion is more robust. Hand detection is designed for at most 25 Hz. Named failure modes: tracking loss in fast motion, unreliable pose in self-occlusion. Supports two design choices here: calibrated triangulation for absolute position, and relative (offset-from-start) mapping as a fallback.
- **Cheng et al. (2024), "Open-TeleVision"** — *abstract and system section read.* A headset streams hand, head and wrist poses; the whole loop runs at 60 Hz, and the robot streams stereo video back to the operator. It is not camera-based markerless tracking in our sense (the headset does the tracking), so cite it as the VR-headset alternative and for its loop-rate figure.
- **Chiche et al. (2026)** — *abstract, introduction and pipeline sections read.* MediaPipe Hands plus depth from a head-worn RGB-D camera, damped-least-squares inverse kinematics, 5-joint low-cost arm. Important caveat: the pipeline is **offline** trajectory generation, not real-time control. Reports 86.7 % ± 4.2 % pick-and-place success, 36.4 mm mean IK position error, 57–68 % jerk reduction from exponential smoothing, and a drop to 9.3 % success in cluttered real scenes because of hand occlusion. Closest to our arm class and metric set.
- **Huang and Karthik (2026)** — see section 4.

**Seen in search only, not in the reference list** (read before using): an Illinois ECE student stereo-camera teleoperation report claiming under 200 ms latency; a single-webcam swarm-control paper reporting about 87 ms estimated end-to-end latency.

## 7. Smoothing, and how latency and jitter are measured

- **Casiez, Roussel and Vogel (2012), "1€ Filter"** — *already verified in `06-research.md`; in this pass, search snippet of the paper only.* Per that snippet, the paper compares against other filters and reports less lag for the same jitter reduction, and notes that an exponential low-pass lags less than a long moving average. That is the comparison evidence available so far.
- **Chiche et al. (2026)** — *read as above.* Gives a concrete way to report smoothing benefit: jerk (rate of change of acceleration) before and after filtering, plus a parameter sweep. Their filter is an exponential moving average, the simplest low-pass.
- **Xiong et al. (2026), "ExtremControl"** — *abstract and introduction read.* Introduces estimating end-to-end latency from an ordinary video of operator and robot using optical flow (per-pixel image motion) and aligning the two motion signals; applies it to published videos of ten systems (roughly 180 ms to over 700 ms) and reports 54 ms for its own. Says about 200 ms is typical and near human reaction time. Gives this thesis both a measurement method and comparison numbers. Humanoids, not small arms, so treat the numbers as context.
- **Featherson (2025)** — *abstract only.* Reports responsiveness as a first-order step-response time constant (about 1.1 ± 0.1 s) and idle stability as percent error (below 5 %). Both are easy to reproduce on the 5250 for a like-for-like comparison.

**Gaps:** no paper directly comparing One-Euro, Kalman and moving-average filters for hand tracking or teleoperation was confirmed. Search summaries mentioned (a) a LaViola paper tuning double-exponential-smoothing and Kalman filters by grid search, (b) a 2022 Collabora/Monado engineering blog saying One-Euro added too much latency for XR hand tracking, and (c) two 2025–2026 arXiv papers on motion-to-motion latency measurement for vehicle teleoperation (arXiv:2511.22467, arXiv:2602.17381). All three are **snippet only** with unconfirmed authors and are not in the reference list.

**Suggested measurement plan drawn from the above** (a proposal, not a finding): jitter = standard deviation of the triangulated wrist point with the hand resting on a fixed support; latency = time shift maximising correlation between hand and gripper motion in a side-on video, plus internal timestamps per pipeline stage; filter comparison = same recorded hand trajectory replayed through no filter, moving average, One-Euro and a constant-velocity Kalman filter, reporting jitter and lag for each.

## 8. The Featherson thesis (closest prior work)

**Featherson (2025)** — *abstract only (repository landing page). The PDF sits behind a browser check on the repository and could not be downloaded by script; it is free to download in a browser.*

- Exact title: "Real Time Markerless 3D Hand Tracking for Intuitive Robotic Arm Control". Author: Dylan G. Featherson. Degree: MS in Mechanical Engineering, California Polytechnic State University, San Luis Obispo. Date of award: December 2025. Advisor: Behnam Ghalamchi.
- Method per abstract: two synchronised RGB cameras, checkerboard stereo calibration, MediaPipe hand tracking, stereo triangulation, coordinate transformation and inverse kinematics, in Python, driving the end-effector of a four-joint Quanser QArm. The user's starting hand position is the neutral reference and later motion is applied as relative displacement in the robot workspace.
- Reported numbers per abstract: pipeline at about 200 Hz; idle percent error below 5 %; gesture-based gripper activation succeeding in over 95 % of trials; step-response time constant about 1.1 ± 0.1 s. Two camera sets compared: Logitech C270 HD (720p, 30 fps) and OBSBot Tiny 2 (1080p, 60 fps).
- Open questions to answer from the full text: how the cameras were "synchronised"; how a 200 Hz pipeline relates to 30/60 fps cameras; absolute position accuracy in mm; how latency was measured; which filter, if any, was used.
- How this project differs (from what is known so far): ChArUco board instead of checkerboard; front + overhead layout instead of a stereo pair [TO VERIFY his camera layout]; a five-joint Lab-Volt 5250 over serial; One-Euro filtering; explicit treatment of camera time offset.

## 9. What this pass did not manage

- Web search quota ran out after the first rounds; topics 2 (calibration papers), 6 (filter comparisons) and epipolar-geometry basics need a second pass.
- Not retrieved: OpenCV `calib3d` reference (triangulatePoints, stereoCalibrate); MediaPipe Hand Landmarker guide (world landmarks); Anipose and OpenCap papers; Kanatani et al. (2008) and Lindstrom (2010) on triangulation (both seen only in Lee and Civera's reference list).
- Blocked downloads: Featherson thesis (browser check); MDPI pages returned HTTP 403 to scripted access.

---

## References

Tags: **[downloaded: papers/…]**, **[open access, not downloaded]**, **[paywalled: user to download]**; then the read-level.

Amprimo, G., Masi, G., Pettiti, G., Olmo, G., Priano, L. and Ferraris, C. (2024) 'Hand tracking for clinical applications: validation of the Google MediaPipe Hand (GMH) and the depth-enhanced GMH-D frameworks', *Biomedical Signal Processing and Control*, 96, 106508. doi:10.1016/j.bspc.2024.106508. Preprint: arXiv:2308.01088. [downloaded: papers/2023-amprimo-mediapipe-hand-validation.pdf (arXiv preprint)] — full text. [TO VERIFY: that journal and preprint numbers agree before quoting figures.]

Casiez, G., Roussel, N. and Vogel, D. (2012) '1€ Filter: a simple speed-based low-pass filter for noisy input in interactive systems', in *Proceedings of the SIGCHI Conference on Human Factors in Computing Systems (CHI '12)*, pp. 2527–2530. doi:10.1145/2207676.2208639. [open access, not downloaded — an author copy was listed in search results at cristal.univ-lille.fr/~casiez/1euro] — snippet only in this pass.

Cheng, X., Li, J., Yang, S., Yang, G. and Wang, X. (2024) 'Open-TeleVision: teleoperation with immersive active visual feedback', arXiv:2407.01512. Available at: https://arxiv.org/abs/2407.01512. [downloaded: papers/2024-cheng-open-television.pdf] — abstract and system section. [TO VERIFY: peer-reviewed venue, if any.]

Chiche, H., Jamme, A., Martinez, T.R. and Gomes, G. (2026) 'Vision-based hand shadowing for robotic manipulation via inverse kinematics', *IEEE Access*, 14, pp. 78319–78330. doi:10.1109/ACCESS.2026.3693196. Preprint: arXiv:2603.11383. [downloaded: papers/2026-chiche-hand-shadowing-ik.pdf (arXiv version)] — abstract, introduction, pipeline sections.

Dimitrov, H., Pavalkyte, V., Dominijanni, G. and Makin, T.R. (2025) 'TrackStudio: an integrated toolkit for markerless tracking', arXiv:2511.07624. Available at: https://arxiv.org/abs/2511.07624. [downloaded: papers/2025-dimitrov-trackstudio.pdf] — abstract and method passages.

Featherson, D.G. (2025) *Real time markerless 3D hand tracking for intuitive robotic arm control*. MS thesis. California Polytechnic State University, San Luis Obispo. Available at: https://digitalcommons.calpoly.edu/theses/3200/. [open access, not downloaded — scripted download blocked by a browser check; user to download in a browser] — abstract only.

Garrido-Jurado, S., Muñoz-Salinas, R., Madrid-Cuevas, F.J. and Marín-Jiménez, M.J. (2014) 'Automatic generation and detection of highly reliable fiducial markers under occlusion', *Pattern Recognition*, 47(6), pp. 2280–2292. doi:10.1016/j.patcog.2014.01.005. [paywalled: user to download] — verified in `06-research.md`; not read in this pass.

Handa, A., Van Wyk, K., Yang, W., Liang, J., Chao, Y.-W., Wan, Q., Birchfield, S., Ratliff, N. and Fox, D. (2019) 'DexPilot: vision based teleoperation of dexterous robotic hand-arm system', arXiv:1910.03135. Available at: https://arxiv.org/abs/1910.03135. [downloaded: papers/2019-handa-dexpilot.pdf] — abstract and system sections. [TO VERIFY: ICRA 2020 publication details and pages.]

Hartley, R.I. and Sturm, P. (1997) 'Triangulation', *Computer Vision and Image Understanding*, 68(2), pp. 146–157. [paywalled: user to download] — metadata only (from Lee and Civera's reference list and a search listing). [TO VERIFY: DOI.]

Hartley, R. and Zisserman, A. (2003) *Multiple view geometry in computer vision*. 2nd edn. Cambridge: Cambridge University Press. [paywalled: user to download / library] — metadata only (as cited by Lee and Civera, 2019). [TO VERIFY: year (2003 or 2004) and ISBN from the copy used.]

Hessler, O. and Persson, E. (2026) *Low-cost webcam-based motion capture system*. Bachelor's degree project, report LU-CS/HBG-EX 2026-03. Department of Computer Science, Lund University. Available at: https://lup.lub.lu.se/student-papers/record/9236101. [downloaded: papers/2026-hessler-webcam-motion-capture-thesis.pdf — this file is the short project summary] — full text of the summary. [TO VERIFY: whether a longer full report is available on the record page.]

Huang, A. and Karthik, A. (2026) 'THETA: triangulated hand-state estimation for teleoperation and automation in robotic hand control', arXiv:2601.07768 (arXiv comments: 11th International Conference on Engineering and Emerging Technologies (ICEET) 2025). Available at: https://arxiv.org/abs/2601.07768. [downloaded: papers/2026-huang-theta-triangulated-hand.pdf] — abstract and introduction.

Iskakov, K., Burkov, E., Lempitsky, V. and Malkov, Y. (2019) 'Learnable triangulation of human pose', arXiv:1905.05754. Available at: https://arxiv.org/abs/1905.05754. [downloaded: papers/2019-iskakov-learnable-triangulation.pdf] — abstract and introduction. [TO VERIFY: conference publication details.]

Lee, S.H. and Civera, J. (2019) 'Triangulation: why optimize?', in *British Machine Vision Conference (BMVC)*. arXiv:1907.11917. Available at: https://arxiv.org/abs/1907.11917. [downloaded: papers/2019-lee-triangulation-why-optimize.pdf] — full text. [TO VERIFY: proceedings page numbers.]

Maggioni, V., Azevedo-Coste, C., Durand, S. and Bailly, F. (2025) 'Optimisation and comparison of markerless and marker-based motion capture methods for hand and finger movement', *Sensors*, 25(4), 1079. doi:10.3390/s25041079. [open access, not downloaded — publisher refused scripted access] — metadata confirmed (Crossref); content snippet only.

Meyer, J., Giraud, F., Wüthrich, J., Pollefeys, M., Fürnstahl, P. and Calvet, L. (2025) 'RocSync: millisecond-accurate temporal synchronization for heterogeneous camera systems', arXiv:2511.14948. Available at: https://arxiv.org/abs/2511.14948. [downloaded: papers/2025-meyer-rocsync.pdf] — abstract, introduction, related work.

Mulla, D.M., Majoni, N., Tilley, P.M. and Keir, P.J. (2025) 'Two cameras can be as good as four for markerless hand tracking during simple finger movements', *Journal of Biomechanics*, 181, 112534. doi:10.1016/j.jbiomech.2025.112534. [paywalled: user to download] — metadata confirmed (Crossref); content snippet only.

Ohshima, Y. (2026) 'Wand-based calibration accuracy for unsynchronized multicamera systems without timestamps', *Sensors*, 26(3), 777. doi:10.3390/s26030777. Available at: https://pmc.ncbi.nlm.nih.gov/articles/PMC12899118/. [open access, not downloaded] — full text (web page).

OpenCV (n.d.-a) *Calibration with ArUco and ChArUco*. OpenCV 4.x documentation. Available at: https://docs.opencv.org/4.x/da/d13/tutorial_aruco_calibration.html (Accessed: 16 November 2026). [open access, not downloaded (HTML)] — full text.

OpenCV (n.d.-b) *Detection of ChArUco Boards*. OpenCV 4.x documentation. Available at: https://docs.opencv.org/4.x/df/d4a/tutorial_charuco_detection.html (Accessed: 16 November 2026). [open access, not downloaded (HTML)] — full text.

Pagnon, D., Domalain, M. and Reveret, L. (2022) 'Pose2Sim: an end-to-end workflow for 3D markerless sports kinematics—Part 2: accuracy', *Sensors*, 22(7), 2712. doi:10.3390/s22072712. [open access, not downloaded] — metadata confirmed (Crossref); content snippet only.

Qin, Y., Yang, W., Huang, B., Van Wyk, K., Su, H., Wang, X., Chao, Y.-W. and Fox, D. (2023) 'AnyTeleop: a general vision-based dexterous robot arm-hand teleoperation system', in *Robotics: Science and Systems (RSS) 2023*. arXiv:2307.04577. Available at: https://arxiv.org/abs/2307.04577. [downloaded: papers/2023-qin-anyteleop.pdf] — abstract, system and discussion sections.

Vo, M., Sheikh, Y. and Narasimhan, S.G. (2022) 'Spatiotemporal bundle adjustment for dynamic 3D human reconstruction in the wild', *IEEE Transactions on Pattern Analysis and Machine Intelligence*, 44(2), pp. 1066–1080. doi:10.1109/TPAMI.2020.3012429. Preprint: arXiv:2007.12806. [downloaded: papers/2020-vo-spatiotemporal-bundle-adjustment.pdf (arXiv version)] — abstract, introduction, results passages.

Xiong, Z., Fang, L., Huang, J., Zhang, H., Gan, C. and Yamazaki, K. (2026) 'ExtremControl: low-latency humanoid teleoperation with scaled velocity feedforward', arXiv:2602.11321. Available at: https://arxiv.org/abs/2602.11321. [downloaded: papers/2026-xiong-extremcontrol.pdf] — abstract and introduction. [TO VERIFY: author order after the first author — the PDF's title block did not extract in a clear order; earlier versions carried a different subtitle.]

Zhang, F., Bazarevsky, V., Vakunov, A., Tkachenka, A., Sung, G., Chang, C.-L. and Grundmann, M. (2020) 'MediaPipe Hands: on-device real-time hand tracking', arXiv:2006.10214. Available at: https://arxiv.org/abs/2006.10214. [downloaded: papers/2020-zhang-mediapipe-hands.pdf] — full text. (This settles the "full author list" item in `06-research.md`.)

Zhang, Z. (2000) 'A flexible new technique for camera calibration', *IEEE Transactions on Pattern Analysis and Machine Intelligence*, 22(11), pp. 1330–1334. doi:10.1109/34.888718. [paywalled: user to download] — verified in `06-research.md`; not read in this pass.

---

## Please download these

Most valuable first. Items 1–3 are free but need a browser; the rest need the university's access.

1. **Featherson (2025)** — https://digitalcommons.calpoly.edu/theses/3200/ (click Download). The nearest comparison for the whole thesis; only its abstract has been read. Save as `papers/2025-featherson-markerless-hand-tracking-thesis.pdf`.
2. **Maggioni et al. (2025)**, *Sensors* 25(4), 1079 — https://doi.org/10.3390/s25041079 (open access). Four-webcam MediaPipe triangulation against marker-based capture.
3. **Ohshima (2026)**, *Sensors* 26(3), 777 — https://doi.org/10.3390/s26030777 (open access). Time-offset compensation by interpolation.
4. **Mulla et al. (2025)**, *Journal of Biomechanics* 181, 112534 — https://doi.org/10.1016/j.jbiomech.2025.112534. Evidence that two cameras are enough.
5. **Hartley and Sturm (1997)**, "Triangulation", *CVIU* 68(2), 146–157. The primary citation for the triangulation method.
6. **Hartley and Zisserman**, *Multiple View Geometry in Computer Vision*, 2nd ed. — library copy; chapters on the camera model, epipolar geometry and triangulation.
7. **Casiez, Roussel and Vogel (2012)** — https://doi.org/10.1145/2207676.2208639 (an author copy may be free at the Lille page above). For the filter-comparison section.
8. **Amprimo et al. (2024)**, journal version — https://doi.org/10.1016/j.bspc.2024.106508. Only needed to confirm the preprint's numbers match.
9. **Zhang (2000)** and **Garrido-Jurado et al. (2014)** — the calibration and ArUco primaries, if not already in the six papers downloaded earlier.
10. **Pagnon, Domalain and Reveret (2022)**, *Sensors* 22(7), 2712 — https://doi.org/10.3390/s22072712 (open access). Body-pose counterpart; lowest priority.
