import cv2
import mediapipe as mp
import numpy as np
from cv2 import aruco

# ==========================================
# 1. Physical Board Configuration (Reality Check)
# ==========================================
# Based on your physical printout
SQUARE_LENGTH = 0.038  # 38mm in meters
MARKER_LENGTH = 0.019  # 19mm in meters
COLUMNS = 7
ROWS = 5

# Set up the ArUco dictionary and board exactly as generated
dictionary = aruco.getPredefinedDictionary(aruco.DICT_5X5_100)
board = aruco.CharucoBoard((COLUMNS, ROWS), SQUARE_LENGTH, MARKER_LENGTH, dictionary)

# ==========================================
# 2. Initialize MediaPipe & Cameras
# ==========================================
mp_hands = mp.solutions.hands
mp_drawing = mp.solutions.drawing_utils

hands_front = mp_hands.Hands(min_detection_confidence=0.7, min_tracking_confidence=0.7, max_num_hands=1)
hands_top = mp_hands.Hands(min_detection_confidence=0.7, min_tracking_confidence=0.7, max_num_hands=1)

cap_front = cv2.VideoCapture(0)
cap_top = cv2.VideoCapture(1)

# Set resolution (Important for math)
target_width, target_height = 640, 480
cap_front.set(cv2.CAP_PROP_FRAME_WIDTH, target_width)
cap_front.set(cv2.CAP_PROP_FRAME_HEIGHT, target_height)
cap_top.set(cv2.CAP_PROP_FRAME_WIDTH, target_width)
cap_top.set(cv2.CAP_PROP_FRAME_HEIGHT, target_height)

# ==========================================
# 3. Math Helpers for Camera Matrices
# ==========================================
# Since we didn't do an intrinsic lens calibration, we assume a standard 
# pinhole camera matrix based on the resolution. 
focal_length = target_width
camera_matrix = np.array([
    [focal_length, 0, target_width / 2],
    [0, focal_length, target_height / 2],
    [0, 0, 1]
], dtype=np.float32)
dist_coeffs = np.zeros((5, 1)) # Assuming minimal lens distortion for now

def get_projection_matrix(frame, window_name):
    """Detects ChArUco board and returns the 3x4 Projection Matrix."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners, ids, rejected = aruco.detectMarkers(gray, dictionary)
    
    if len(corners) > 0:
        ret, charuco_corners, charuco_ids = aruco.interpolateCornersCharuco(corners, ids, gray, board)
        
        if charuco_corners is not None and charuco_ids is not None and len(charuco_corners) > 3:
            # Calculate the camera's rotation (rvec) and translation (tvec) relative to the board
            success, rvec, tvec = aruco.estimatePoseCharucoBoard(charuco_corners, charuco_ids, board, camera_matrix, dist_coeffs, None, None)
            
            if success:
                # Draw axes to visually confirm calibration
                cv2.drawFrameAxes(frame, camera_matrix, dist_coeffs, rvec, tvec, 0.1)
                
                # Convert rvec to a 3x3 Rotation Matrix
                R, _ = cv2.Rodrigues(rvec)
                # Combine Rotation and Translation into a 3x4 Matrix
                Rt = np.hstack((R, tvec))
                # Final Projection Matrix = Camera Matrix * Rt
                P = np.dot(camera_matrix, Rt)
                return P, frame
    return None, frame

# ==========================================
# 4. Phase 1: Wait for Calibration
# ==========================================
print("=== CALIBRATION PHASE ===")
print("1. Place the ChArUco board flat on the table where both cameras can see it.")
print("2. Ensure the board is perfectly flat (taped to glass/wood).")
print("3. Press 'c' to Calibrate and lock in the 3D space.")

P_front = None
P_top = None

while True:
    ret_f, frame_front = cap_front.read()
    ret_t, frame_top = cap_top.read()
    if not ret_f or not ret_t: break
    
    frame_front = cv2.flip(frame_front, 1) # Un-mirror front camera
    
    # Try to find the board and draw axes
    temp_P_front, draw_front = get_projection_matrix(frame_front.copy(), "Front")
    temp_P_top, draw_top = get_projection_matrix(frame_top.copy(), "Top")
    
    cv2.imshow('Calibration (Press C to lock)', np.hstack((draw_front, draw_top)))
    
    key = cv2.waitKey(1) & 0xFF
    if key == ord('c'):
        if temp_P_front is not None and temp_P_top is not None:
            P_front = temp_P_front
            P_top = temp_P_top
            print("\nCalibration Successful! 3D Space Locked.")
            print("You may now remove the board. Commencing Tracking Phase...")
            break
        else:
            print("Error: Both cameras must clearly see the board to calibrate. Try adjusting lighting.")
    elif key == ord('q'):
        exit()

cv2.destroyWindow('Calibration (Press C to lock)')

# ==========================================
# 5. Phase 2: Triangulation and Tracking
# ==========================================
while True:
    ret_f, frame_front = cap_front.read()
    ret_t, frame_top = cap_top.read()
    if not ret_f or not ret_t: break

    frame_front = cv2.flip(frame_front, 1)
    
    rgb_front = cv2.cvtColor(frame_front, cv2.COLOR_BGR2RGB)
    rgb_top = cv2.cvtColor(frame_top, cv2.COLOR_BGR2RGB)

    results_front = hands_front.process(rgb_front)
    results_top = hands_top.process(rgb_top)

    # If both cameras see a hand
    if results_front.multi_hand_landmarks and results_top.multi_hand_landmarks:
        # Get wrist (landmark 0) from Front Camera
        lm_f = results_front.multi_hand_landmarks[0].landmark[0]
        pt_front = np.array([[lm_f.x * target_width], [lm_f.y * target_height]], dtype=np.float32)
        mp_drawing.draw_landmarks(frame_front, results_front.multi_hand_landmarks[0], mp_hands.HAND_CONNECTIONS)

        # Get wrist (landmark 0) from Top Camera
        lm_t = results_top.multi_hand_landmarks[0].landmark[0]
        pt_top = np.array([[lm_t.x * target_width], [lm_t.y * target_height]], dtype=np.float32)
        mp_drawing.draw_landmarks(frame_top, results_top.multi_hand_landmarks[0], mp_hands.HAND_CONNECTIONS)

        # TRIANGULATE! Convert the two 2D pixels into a highly accurate 3D point
        points_4D = cv2.triangulatePoints(P_front, P_top, pt_front, pt_top)
        
        # Convert from homogeneous coordinates to standard 3D (X, Y, Z)
        points_3D = points_4D[:3] / points_4D[3]
        
        real_X, real_Y, real_Z = points_3D[0][0], points_3D[1][0], points_3D[2][0]
        
        # Print coordinates on screen (converted to millimeters for readability)
        coord_text = f"X:{real_X*1000:.0f}mm Y:{real_Y*1000:.0f}mm Z:{real_Z*1000:.0f}mm"
        cv2.putText(frame_front, coord_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        
        print(f"Robotic Arm Target: {coord_text}")

    combined_frame = np.hstack((frame_front, frame_top))
    cv2.imshow('Live 3D Triangulation', combined_frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap_front.release()
cap_top.release()
cv2.destroyAllWindows()