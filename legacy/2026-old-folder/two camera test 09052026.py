import cv2
import mediapipe as mp
import numpy as np

# Initialize MediaPipe Hands
mp_hands = mp.solutions.hands
mp_drawing = mp.solutions.drawing_utils

# Setup hand tracking for both cameras
# min_detection_confidence can be adjusted based on lighting
hands_front = mp_hands.Hands(min_detection_confidence=0.7, min_tracking_confidence=0.7, max_num_hands=1)
hands_top = mp_hands.Hands(min_detection_confidence=0.7, min_tracking_confidence=0.7, max_num_hands=1)

# Initialize cameras (0 is usually default webcam, 1 is the external USB webcam)
# If the top camera doesn't open, try changing index 1 to 2.
cap_front = cv2.VideoCapture(0)
cap_top = cv2.VideoCapture(1)

if not cap_front.isOpened() or not cap_top.isOpened():
    print("Error: Could not open one or both cameras. Check your device indices.")
    exit()

print("Cameras initialized. Press 'q' to exit.")

while True:
    ret_front, frame_front = cap_front.read()
    ret_top, frame_top = cap_top.read()

    if not ret_front or not ret_top:
        print("Failed to grab frames.")
        break

    # Flip front frame horizontally for a more natural mirror view
    frame_front = cv2.flip(frame_front, 1)
    
    # You might need to flip or rotate the top frame depending on how it's mounted!
    # e.g., frame_top = cv2.flip(frame_top, -1) # Flips both horizontally and vertically

    # Resize frames to be identical so they can be concatenated side-by-side
    target_height = 480
    target_width = 640
    frame_front = cv2.resize(frame_front, (target_width, target_height))
    frame_top = cv2.resize(frame_top, (target_width, target_height))

    # Convert to RGB for MediaPipe processing
    rgb_front = cv2.cvtColor(frame_front, cv2.COLOR_BGR2RGB)
    rgb_top = cv2.cvtColor(frame_top, cv2.COLOR_BGR2RGB)

    # Process hands
    results_front = hands_front.process(rgb_front)
    results_top = hands_top.process(rgb_top)

    real_world_x = None
    real_world_y = None
    real_world_z = None

    # --- Extract X and Y from the Front Camera ---
    if results_front.multi_hand_landmarks:
        for hand_landmarks in results_front.multi_hand_landmarks:
            mp_drawing.draw_landmarks(frame_front, hand_landmarks, mp_hands.HAND_CONNECTIONS)
            
            # Using the Wrist (landmark 0) as the reference point
            # Coordinates are normalized [0.0, 1.0], multiply by width/height for pixels
            real_world_x = int(hand_landmarks.landmark[0].x * target_width)
            real_world_y = int(hand_landmarks.landmark[0].y * target_height)
            
            cv2.putText(frame_front, f"X: {real_world_x} Y: {real_world_y}", (10, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)

    # --- Extract Z from the Top Camera ---
    if results_top.multi_hand_landmarks:
        for hand_landmarks in results_top.multi_hand_landmarks:
            mp_drawing.draw_landmarks(frame_top, hand_landmarks, mp_hands.HAND_CONNECTIONS)
            
            # On a top-down camera, the hand's position on the screen's Y-axis 
            # represents depth (Z-axis) moving toward or away from the laptop.
            real_world_z = int(hand_landmarks.landmark[0].y * target_height)
            
            cv2.putText(frame_top, f"Z (Depth): {real_world_z}", (10, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

    # Print the unified coordinates to the console
    if real_world_x is not None and real_world_z is not None:
        print(f"Unified Coordinates -> X: {real_world_x}, Y: {real_world_y}, Z: {real_world_z}")

    # Combine the two frames horizontally
    combined_frame = np.hstack((frame_front, frame_top))

    # Display the result
    cv2.imshow('Multi-Camera Tracking (Left: Front | Right: Top)', combined_frame)

    # Exit on 'q'
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# Cleanup
cap_front.release()
cap_top.release()
cv2.destroyAllWindows()