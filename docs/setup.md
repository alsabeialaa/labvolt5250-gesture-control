# Setup

> For a laptop that has never seen the arm, the fuller step-by-step guide is [setup-guide.md](setup-guide.md) (27 Nov).

How to prepare a Windows laptop to run this project. Verified on Windows 11 with Python 3.11.9 (2026-11-17).

## 1. The USB-to-serial adapter (PL2303)

The arm's controller (RACU) has an RS-232 serial port. A laptop reaches it through a Prolific PL2303 USB-to-serial adapter.

1. Plug the adapter into the laptop. Connect its serial end to the RACU's rear **Serial Port** with the controller **switched off** (user guide p. 2-3: never connect or remove cables while it is powered).
2. Open **Device Manager** → **Ports (COM & LPT)**. You should see **Prolific USB-to-Serial Comm Port (COMn)**. Note the number `n`.
3. If it shows a yellow warning, or the text "PL2303HXA PHASED OUT SINCE 2012", install the legacy driver with `PL2303LegacyUpdaterSetup-1.1.0 (1).exe` from the project folder. The driver that worked on 2026-11-15 is Prolific **3.3.11.152**.
4. Put the port name in `settings.py` (on the project laptop: `COM5` on its own USB port, `COM6` through the USB hub, 26 Nov).

The serial settings are fixed and set by the library: 9600 baud, 8 data bits, no parity, 1 stop bit, no flow control (OSRI, Table I).

## 2. Python

Install Python 3.11 from python.org (3.12 and newer have not been tried with MediaPipe 0.10.21). Then, from the project folder:

```bash
python -m venv .venv
```

```bash
.venv\Scripts\python -m pip install -r requirements.txt
```

Always run the project with `.venv\Scripts\python`. Do not move the project folder after creating `.venv`: a moved virtual environment keeps pointing at its old location and breaks (this is what broke the old environments in `Graduation Project Files`). If the folder has to move, delete `.venv` and create it again.

Install **only** `opencv-contrib-python`. If `opencv-python` is also installed, the two overwrite each other's files:

```bash
.venv\Scripts\python -m pip uninstall -y opencv-python
```

Check the installation (no hardware needed):

```bash
.venv\Scripts\python -m unittest discover -s tests
```

## 3. The library on its own

Another project that only needs to drive the arm can install the library alone:

```bash
pip install C:\path\to\this\project
```

and then `from labvolt5250.arm import Arm`. Its only dependency is pyserial.

## 4. Cameras

- **Front camera:** the laptop's built-in webcam, camera index `0`.
- **Overhead camera:** a USB webcam above the operator's head, usually index `1`.

Set both in `settings.py`. Light the operator's hand well: the built-in webcam ran at 29 frames per second in a bright room and 17 in a dim one.

Print the ChArUco board at **100 % scale** (no "fit to page"). Generate it with `legacy/2026-old-folder/ChArUco gen.py`. Measure one square with a ruler: it must be **38 mm**. If it is not, the 3D positions will be scaled wrongly; change the 38.0 and 19.0 in `vision3d.py` to the measured sizes. Tape the board to something flat and stiff.

## 5. LaTeX (for the thesis)

MiKTeX was installed for the current user with:

```bash
winget install --id MiKTeX.MiKTeX --exact --scope user
```

To build the thesis, double-click `thesis\build.bat`. Every build also saves a full dated copy (the PDF and all sources) in `thesis\versions\<date>_<time>\`, so every version of the thesis is kept. (TeXworks with **pdfLaTeX+MakeIndex+BibTeX** also builds it, but makes no dated copy.)

## 6. Web interface (mock)

No installation. From the project folder:

```bash
python webapp/serve.py
```

Open http://localhost:8765. It runs on simulated data and does not touch the arm or cameras.
