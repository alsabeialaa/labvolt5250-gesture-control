import cv2
import mediapipe as mp
import numpy as np

class VisionTracker:
    """
    Computer Vision module using MediaPipe to track hand coordinates.
    Includes a calibration sequence to establish a 'Home' position and estimate relative Z-depth.
    """
    def __init__(self, camera_index=None):
        self.mp_hands = mp.solutions.hands
        self.mp_drawing = mp.solutions.drawing_utils
        self.hands = self.mp_hands.Hands(
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        )
        
        # Camera setup
        self.cap = self._find_camera(camera_index)
        
        # Calibration state variables
        self.is_calibrated = False
        self.home_x = 0
        self.home_y = 0
        self.home_z_dist = 0.0 # Distance between wrist and middle finger base

    def _find_camera(self, preferred_index):
        if preferred_index is not None:
            cap = cv2.VideoCapture(preferred_index)
            if cap.isOpened():
                return cap
                
        for i in range(4):
            cap = cv2.VideoCapture(i)
            if cap.isOpened():
                print(f"[INFO] Found working camera at index: {i}")
                return cap
        print("[ERROR] No camera found.")
        return None

    def calculate_distance(self, p1, p2):
        """Calculates Euclidean distance between two MediaPipe landmarks in pixel space."""
        return np.linalg.norm(np.array([p1[0], p1[1]]) - np.array([p2[0], p2[1]]))

    def run_vision_loop(self):
        if self.cap is None:
            return

        print("[INFO] Starting Vision Loop. Press 'c' to Calibrate Home Position. Press 'q' to Quit.")

        while True:
            success, frame = self.cap.read()
            if not success:
                break
            
            # Flip frame for a natural mirror view
            frame = cv2.flip(frame, 1)
            h, w, c = frame.shape
            
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.hands.process(rgb)

            # Draw a center target for calibration guidance
            cv2.rectangle(frame, (w//2 - 50, h//2 - 50), (w//2 + 50, h//2 + 50), (255, 255, 255), 1)
            cv2.putText(frame, "Home Zone", (w//2 - 40, h//2 - 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

            if results.multi_hand_landmarks:
                for hand_landmarks in results.multi_hand_landmarks:
                    self.mp_drawing.draw_landmarks(frame, hand_landmarks, self.mp_hands.HAND_CONNECTIONS)

                    # Extract Key Landmarks
                    wrist = hand_landmarks.landmark[0]
                    thumb = hand_landmarks.landmark[4]
                    index = hand_landmarks.landmark[8]
                    mid_base = hand_landmarks.landmark[9] # Base of middle finger (very stable)

                    # Convert to pixel coordinates
                    wrist_px = (int(wrist.x * w), int(wrist.y * h))
                    thumb_px = (int(thumb.x * w), int(thumb.y * h))
                    index_px = (int(index.x * w), int(index.y * h))
                    mid_base_px = (int(mid_base.x * w), int(mid_base.y * h))

                    # 1. Calculate Claw (Gripper) Distance
                    claw_dist = self.calculate_distance(thumb_px, index_px)
                    
                    # Visualizing the Claw Line
                    cv2.line(frame, thumb_px, index_px, (0, 255, 255), 3)
                    cv2.circle(frame, thumb_px, 8, (0, 0, 255), cv2.FILLED)
                    cv2.circle(frame, index_px, 8, (0, 0, 255), cv2.FILLED)

                    # 2. Handle Calibration & Movement Offsets
                    current_z_dist = self.calculate_distance(wrist_px, mid_base_px)

                    key = cv2.waitKey(1) & 0xFF
                    if key == ord('c'):
                        # Lock in the Home Position
                        self.home_x = wrist_px[0]
                        self.home_y = wrist_px[1]
                        self.home_z_dist = current_z_dist
                        self.is_calibrated = True
                        print(f"[INFO] Calibrated! Home X:{self.home_x}, Y:{self.home_y}, Z-Ref:{self.home_z_dist:.2f}")

                    if self.is_calibrated:
                        # Calculate movement relative to Home Position
                        delta_x = wrist_px[0] - self.home_x
                        delta_y = wrist_px[1] - self.home_y
                        
                        # Z-Factor: > 1 means hand is further away, < 1 means closer
                        z_factor = self.home_z_dist / current_z_dist if current_z_dist > 0 else 1.0

                        # Display Active Tracking Data
                        cv2.putText(frame, f"Delta X: {delta_x} px", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                        cv2.putText(frame, f"Delta Y: {delta_y} px", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                        cv2.putText(frame, f"Z Factor: {z_factor:.2f}x", (10, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                        cv2.putText(frame, f"Claw: {claw_dist:.1f} px", (10, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                        
                        # Draw line from home to current position
                        cv2.line(frame, (self.home_x, self.home_y), wrist_px, (255, 0, 0), 2)
                    else:
                        cv2.putText(frame, "Align wrist in box and press 'c' to calibrate", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

            else:
                cv2.putText(frame, "No hand detected", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

            cv2.imshow("Phase 2: Vision Tracker", frame)
            
            # Press 'q' to quit (checking here again in case no hands are detected)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

        self.cap.release()
        cv2.destroyAllWindows()

if __name__ == "__main__":
    tracker = VisionTracker()
    tracker.run_vision_loop()