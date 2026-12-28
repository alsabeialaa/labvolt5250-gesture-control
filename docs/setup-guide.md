# Setup guide: a new Windows laptop, from nothing to a following arm

Every fact here comes from this repository (settings.py, requirements.txt, the lab notebook, docs/runbook.md, docs/lab-checklist.md, thesis Appendix C). Anything not confirmed is marked **[TO VERIFY]**. Run every command in PowerShell, from the project folder unless it says otherwise.

**Safety, always:** nobody and nothing within **750 mm** of the arm's base while the controller is on. Emergency-stop button within reach. Safety glasses on, long hair tied back, no loose sleeves or jewellery. Never plug or unplug a cable while the controller is on (user guide pp. 2-3, 5-1).

## 1. Python 3.11

The code was run with **Python 3.11.9** (requirements.txt, checked 2026-11-15). Newer versions have not been tried with MediaPipe 0.10.21. Install Python 3.11 from python.org, then check:

```powershell
py -3.11 --version
```

## 2. Get the code and install it

```powershell
git clone https://github.com/alsabeialaa/labvolt5250-gesture-control.git
cd labvolt5250-gesture-arm
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` in that window first, or skip activation and type `.\.venv\Scripts\python` instead of `python` in every command.

requirements.txt pins pyserial 3.5, numpy 1.26.4, mediapipe 0.10.21 and opencv-contrib-python 4.11.0.86. Do **not** also install `opencv-python` (both provide `cv2`). Check that the right MediaPipe is the one in use (another Python on the laptop once loaded 0.10.32, which lacks `mp.solutions`):

```powershell
python -c "import mediapipe; print(mediapipe.__version__)"
```

It must print `0.10.21`. Do not move the project folder after making `.venv`; if you must, delete `.venv` and make it again.

**The library on its own:** pyproject.toml makes `labvolt5250` an installable package (only dependency: pyserial). `pip install -e .` works but is not needed to run this project, because the scripts import it from the project folder. Use `pip install .` only to use the library in another project.

## 3. Node (only to build the web pages)

Skip this step if `webapp/ui/dist/index.html` exists (the public copy ships the built site). Without it, `serve.py` serves the older classic page, which has no Setup wizard. To get the React site, install Node (this laptop used v24.11.1; Vite 8, which needs Node 20.19 or newer, or 22.12 or newer) and build once:

```powershell
npm --prefix webapp/ui install
npm --prefix webapp/ui run build
```

## 4. Check the install (no hardware)

```powershell
python -m unittest discover -s tests
```

All tests should pass. They open no serial port and no camera.

## 5. The USB-to-serial adapter (Prolific PL2303)

1. Controller **off**. Connect the adapter's serial end to the RACU's rear Serial Port; plug the USB end into the laptop.
2. Open Device Manager (`devmgmt.msc`) and expand **Ports (COM & LPT)**. You want **Prolific USB-to-Serial Comm Port (COMn)**. Note `n`.
3. The chip needs the **older Prolific driver 3.3.11.152**. Driver 3.9.6 lists it as "PL2303HXA PHASED OUT SINCE 2012" and refuses to open it. Fix: right-click the port, **Update driver**, **Browse my computer**, **Let me pick from a list**, choose 3.3.11.152.
4. If 3.3.11.152 is not in that list, install the community tool **PL2303 Legacy Driver Updater** (https://github.com/johnstevenson/pl2303-legacy, for genuine Prolific HXA/XA and TA/TB chips on Windows 10/11): with the adapter plugged in, it tells Windows to use the older driver for that adapter. The repository holds its installer, `PL2303LegacyUpdaterSetup-1.1.0 (1).exe`, signed "Open Source Developer, John Stevenson" (not Prolific). [TO VERIFY with the project author: whether this tool is how 3.3.11.152 got onto the lab laptop.]
5. The COM number depends on the USB port (COM5 on the laptop's own port, COM6 through the hub in this lab). Put it in `settings.py` as `PORT = 'COM6'`. Serial settings are fixed by the library (9600 baud, 8N1).

## 6. Power on the controller (RACU)

1. With the controller off, check the motor drive, motor feedback, emergency-stop and serial cables.
2. Clear the area to 750 mm. Switch on. The **MOTORS** switch must be Enabled (red "Disabled" LED off); the emergency-stop button out.
3. **After every power cycle, set the hand-held terminal to remote host control**, or the RACU answers nothing. [TO VERIFY: the exact keys on the terminal. The user guide (34175-E0, Section 3, pp. 3-1 to 3-10) does not list it: its Main menu has only 1 Point Manager, 2 Task Manager, 3 File Manager, 4 Motion Control, 5 Configuration, 9 Shutdown, and the Config menu only Grip, CH 1, CH 2, Key Click, Shift Lock.] Leave the terminal on its main menu; a jog or Teach menu gives `>BUSY`.
4. Hard home (the whole arm moves, 34 to 44 s) at the start of every session and after every restart. Afterwards every joint reads about 0 except the shoulder at 105.

**Emergency stop:** press the button. To recover: remove the cause, release the button with its key, on the terminal press Esc, Clear Error, Enter, then clear the stop in the software. If the controller still answers `>ESTOP`, switch it off, wait 10 s, switch it on (only a power cycle cleared it on 15 Nov). Set remote host control again and hard home again. If even a power cycle does not clear it, call the lab technician (23 Nov).

## 7. Cameras

- This lab: **Fantech Luminous C30 = index 2** (front, faces the operator); **Logitech = index 0** (overhead); index 1 is the laptop's own camera, unused. Indices change when cameras move to other ports or are plugged in another order. Find them by covering one camera at a time in the preview, then set `FRONT_CAMERA` and `OVERHEAD_CAMERA` in `settings.py` (or, for the web app only, start it with `--front N --overhead N`, which overrides them for that run):

```powershell
python tools/camera_preview.py --camera 0
```

- **Use separate USB ports.** Two cameras on one USB 2.0 hub do not work: each streams alone, but the second cannot open while the first runs. Put one camera on the hub and one straight into the laptop.
- `tools/two_cam_directions.py` and `tools/two_cam_run.py` have the indices 2 and 0 (and COM6) **written into the file**, not read from settings.py: edit them if yours differ.

## 8. Lens calibration and the board lock

1. Print the ChArUco board, `webapp/ui/public/charuco-board-A4.pdf` (also a download on the Setup page), on A4 at 100 % (not "fit to page"). One square must measure **38 mm**. Glue it to flat card.
2. Lens, once per camera, at 640 x 480. Keep tilting the board; it takes 20 views. Accept under 1 px:

```powershell
python calibrate_camera.py --camera 2 --name front
python calibrate_camera.py --camera 0 --name overhead
```

   The repository already has `calibration/front.npz` and `overhead.npz` for this lab's two cameras; redo them for any other camera.
3. Board lock and hand directions, whenever a camera moves: web app Setup step 6 (c then d), or `python tools/two_cam_directions.py`. The lock is saved in `calibration/two_cam_lock.npz`; the directions only hold with the lock they were measured with.

## 9. Start the web app

Practice first, nothing real (pretend arm, pretend cameras):

```powershell
python webapp/serve.py --arm fake --cameras fake
```

With the real arm and cameras (**the arm moves** on hard home and following). Use the Python you installed requirements.txt into; the server
says at the top of the Setup page if a package is missing (pyserial, mediapipe 0.10.21, OpenCV with aruco):

```powershell
python webapp/serve.py --arm real --cameras real
```

Open http://localhost:8765 and work down the Setup page. The page lists the serial ports to choose the controller's
(step 2), finds the cameras and lets you say which is front and which overhead (step 5), and takes the board's measured
size (step 6a). It remembers all three in `calibration/webapp_choices.json`. `--arm COM6`, `--front N` and `--overhead N`
still work and set the same choices. Ctrl+C stops the server. `python webapp/serve.py` alone runs the built-in simulator.

## 10. Troubleshooting (from the lab notebook)

| Symptom | Cause | Fix |
|---|---|---|
| `>ESTOP` to every command | E-stop latched | Section 6: release, then power-cycle; technician if it stays |
| No reply at all after power-on | Terminal not in remote host control | Set it again after every power cycle |
| `>OK` to `remote` but no `?` status line | Normal: the line comes only on first entry to remote mode | Nothing to fix |
| `>BUSY` | Terminal in a jog or Teach menu, or a move still running | Terminal to main menu; wait |
| Hard home stalls at `>STEP 1` | A joint resting on its limit switch (status field 8 not 0) | Jog every joint to mid-range, power-cycle, retry |
| Nothing responds, red "Disabled" LED | Motors disabled | Enable MOTORS, power-cycle |
| Port will not open; "PHASED OUT SINCE 2012" | Driver 3.9.6 bound to the adapter | Section 5, step 3 |
| `could not open port` | Wrong COM number, or another program holds it | Device Manager; close other serial programs and Python windows |
| Second camera will not open | Both cameras on one USB 2.0 hub | One camera straight into the laptop |
| `mp.solutions` missing | Another Python's MediaPipe 0.10.32 loaded | Use the `.venv`; check prints 0.10.21 |
| Lock refused, or views disagree | Board seen edge-on or small, or a camera moved | Tilt the board toward each camera, fill more of the picture, lock again |
| Arm moves the wrong way | HAND_TO_ARM does not match the camera layout | Redo the direction check (section 8.3) |
| Hand lost often | Hand leaves the overhead view, or dim light | Raise or tilt the overhead camera; more light |
| Server crashes natively (0xC0000374) | Not explained; low memory suspected | Close other programs; restart serve.py |

## Website gaps

Steps in this guide that the web app's Setup page (`webapp/ui/src/pages/Setup.tsx`, with `TwoCameraCheck.tsx`) does not cover:

1. Installing Python, the `.venv`, the pinned packages, and the MediaPipe 0.10.21 check.
2. Building the React site: without `npm run build` the Setup page does not exist (dist/ is not in git).
3. The PL2303 driver (3.3.11.152, not 3.9.6). *Partly fixed 8 Dec:* step 2 lists the ports and says how to set the driver back in Device Manager; it cannot install it.
4. ~~Remote host control after every power cycle~~ fixed 27 Nov (step 1 checklist).
5. ~~MOTORS / Disabled light, cables only with the controller off~~ fixed 27 Nov (step 1 checklist).
6. Safety glasses and loose clothing.
7. ~~E-stop that stays latched: power-cycle~~ fixed 27 Nov (step 3 text).
8. ~~Hard home stalling at step 1~~ fixed 27 Nov (step 4 text).
9. ~~Choosing the camera indices~~ fixed 8 Dec (step 5, Find cameras). The USB 2.0 hub warning appears only in step 6, not in step 5 where the cameras are turned on.
10. Running the lens calibration: the page checks the lens files and names the command, but cannot run it.
11. Running the tests.
