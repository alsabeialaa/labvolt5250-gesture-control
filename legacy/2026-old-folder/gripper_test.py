import cv2
import mediapipe as mp
import numpy as np
import time
from robot_driver import RobotArm

def main():
    print("--- Starting Gripper Isolation Test ---")
    
    # 1. Connect to the Robot
    # CHECK THIS PORT: Make sure it matches what your Device Manager currently says
    arm = RobotArm(port='COM5') 
    
    if not arm.connect():
        print("[ERROR] Robot connection failed. Exiting.")
        return

    arm.release_emergency()
    time.sleep(0.5)
    
    print("[INFO] Sending robot to safe home position...")
    # Lock the arm in place so it doesn't flail around while testing the claw
    arm.go_to_position_degrees(base=0, shoulder=105, elbow=0, wrist=0, gripper_rotate=0, gripper_open=0)
    time.sleep(3) # Give it time to get there

    # 2. Setup the Camera
    cap = cv2.VideoCapture(0)
    mp_hands = mp.solutions.hands
    hands = mp_hands.Hands(max_num_hands=1, min_detection_confidence=0.7)

    print("\n[INFO] Ready! Show your hand to the camera. Press 'q' to quit.")

    last_gripper_val = -1

    while True:
        success, frame = cap.read()
        if not success: 
            break

        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = hands.process(rgb)

        if results.multi_hand_landmarks:
            hand = results.multi_hand_landmarks[0]
            
            # Get pixel coordinates for Thumb (4) and Index (8)
            h, w, _ = frame.shape
            thumb = np.array([int(hand.landmark[4].x * w), int(hand.landmark[4].y * h)])
            index = np.array([int(hand.landmark[8].x * w), int(hand.landmark[8].y * h)])

            # Calculate raw pixel distance
            dist = np.linalg.norm(thumb - index)

            # Map pixel distance to RACU limits (0 - 100)
            # np.interp clamps the values automatically. 
            # If your hand is small, change 200 to 150.
            target_gripper = int(np.interp(dist, [20, 200], [0, 100]))

            # Draw visuals
            cv2.line(frame, tuple(thumb), tuple(index), (0, 255, 0), 3)
            cv2.putText(frame, f"Pixels: {dist:.1f}px", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.putText(frame, f"RACU Cmd: {target_gripper}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

            # Send to robot
            if abs(target_gripper - last_gripper_val) > 5:
                print(f"\n[DEBUG] Sending Gripper Target: {target_gripper}")
                
                # Bypass the transformation math and send the raw string directly
                # so we can catch the exact RACU reply
                test_cmd = f"run 50 0 {target_gripper} 0 0 0 0 0 0 1"
                reply = arm.send_command(test_cmd, wait_for_reply=True)
                print(f"[DEBUG] RACU Replied: '{reply}'")
                
                last_gripper_val = target_gripper
                
        cv2.imshow("Gripper Isolation Test", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()
    arm.disconnect()

if __name__ == "__main__":
    main()