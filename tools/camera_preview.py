"""Live camera preview with an overlay that can be changed while it runs.

    python tools/camera_preview.py [--camera 0] [--minutes 30]

Shows one camera like a mirror, with hand tracking running. The drawing is in tools/overlay.py:
save that file and the picture changes within a second, without restarting. If the overlay has an
error, the error is shown on the picture instead of closing the window. Nothing is saved or sent.
Keys: q or closing the window quits.
"""
import argparse
import importlib
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tools')]

import cv2  # noqa: E402

import overlay  # noqa: E402
from hand_tracking import HandCamera  # noqa: E402

OVERLAY_FILE = ROOT / 'tools' / 'overlay.py'
WINDOW = 'Camera preview (q to quit)'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--minutes', type=float, default=30, help='closes by itself after this long')
    args = parser.parse_args()

    camera = HandCamera(args.camera, width=1280, height=720)
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)  # resizable, never stretched
    loaded_at, error = OVERLAY_FILE.stat().st_mtime, None
    fps, counted, since = 0.0, camera.frames, time.monotonic()
    end = time.monotonic() + args.minutes * 60
    try:
        while time.monotonic() < end:
            frame, sample, points = camera.view()
            if frame is None:
                time.sleep(0.02)
                continue
            now = time.monotonic()
            if now - since >= 0.5:
                fps, counted, since = (camera.frames - counted) / (now - since), camera.frames, now
            mtime = OVERLAY_FILE.stat().st_mtime
            if mtime != loaded_at:
                loaded_at = mtime
                try:
                    importlib.reload(overlay)
                    error = None
                except Exception:
                    error = traceback.format_exc(limit=1)
            image = cv2.flip(frame, 1)  # a mirror is what the operator expects
            w = image.shape[1]
            hand = None
            if sample is not None:  # mirror the hand's coordinates to match the picture
                hand = {'points': [(w - x, y) for x, y in points], 'point': (w - sample.point[0], sample.point[1]),
                        'pinch': sample.pinch, 't': sample.t}
            if error is None:
                try:
                    overlay.draw(image, hand, {'fps': fps, 'camera': args.camera})
                except Exception:
                    error = traceback.format_exc(limit=1)
            if error:
                for i, line in enumerate(error.strip().splitlines()[-3:]):
                    cv2.putText(image, line[:110], (16, 40 + 30 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (248, 248, 248), 2)
            cv2.imshow(WINDOW, image)
            if (cv2.waitKey(1) & 0xFF) == ord('q') or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        camera.close()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
