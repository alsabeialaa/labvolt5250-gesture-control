import threading
import queue
import time
import cv2

# Import our custom modules
from robot_driver import RobotArm
from vision_trackerV2 import VisionTracker 
from mapping import KinematicsBrain

# A thread-safe queue to pass data from the Eyes to the Brain/Muscles
# maxsize=1 ensures the robot only cares about the most recent frame, dropping older ones
data_queue = queue.Queue(maxsize=1)

def robot_worker(arm, brain):
    """
    This function runs in the background. It waits for coordinates from the camera,
    calculates the math, and moves the physical arm.
    """
    while True:
        try:
            # Get the latest vision data (blocks until data is available)
            vision_data = data_queue.get(timeout=1)
            
            # If we receive a shutdown signal, exit the loop
            if vision_data == "SHUTDOWN":
                break
                
            # Unpack the new ratio data
            delta_x, delta_y, z_factor, claw_ratio = vision_data
            
            # 1. Brain: Translate pixels to millimeters
            target_xyz = brain.translate_pixels_to_mm(delta_x, delta_y, z_factor)
            
            # 2. Brain: Solve Inverse Kinematics
            angles = brain.solve_ik(*target_xyz)
            
            if angles:
                # 3. Muscle: Proportional Analog Gripper Mapping
                
                # Define your comfortable finger ratio limits (Tune these based on your hand)
                fully_closed_ratio = 0.3
                fully_open_ratio = 1.2
                
                # Define the physical RACU limits for the gripper (Tune based on interactive_test.py)
                racu_closed_val = 0     # The integer for closed
                racu_open_val = 100     # The integer for fully open
                
                # Clamp the raw ratio so it doesn't exceed our limits
                clamped_ratio = max(fully_closed_ratio, min(claw_ratio, fully_open_ratio))
                
                # Linear Mapping (Translate the 0.3-1.2 scale to the 0-100 scale)
                mapped_val = (clamped_ratio - fully_closed_ratio) / (fully_open_ratio - fully_closed_ratio)
                target_gripper_open = int(mapped_val * (racu_open_val - racu_closed_val) + racu_closed_val)
                
                # --- DEADBAND FILTER ---
                # Only send the new command if your hand moved significantly (e.g., > 5 units)
                # This prevents the motor from vibrating due to camera noise!
                if not hasattr(arm, 'last_gripper_val'):
                    arm.last_gripper_val = target_gripper_open # Initialize
                    
                if abs(target_gripper_open - arm.last_gripper_val) > 5:
                    gripper_open = target_gripper_open
                    arm.last_gripper_val = target_gripper_open
                else:
                    gripper_open = arm.last_gripper_val # Hold steady
                
                # Failsafe: Extract angles and ensure we NEVER pass a NoneType to the hardware
                base_ang = angles.get('base')
                shldr_ang = angles.get('shoulder')
                elbow_ang = angles.get('elbow')
                wrist_ang = angles.get('wrist')
                rot_ang = angles.get('gripper_rotate')
                
                # 4. Muscle: Move the physical arm (using defaults if an angle is missing)
                arm.go_to_position_degrees(
                    base=base_ang if base_ang is not None else 0.0,
                    shoulder=shldr_ang if shldr_ang is not None else 105.0,
                    elbow=elbow_ang if elbow_ang is not None else 0.0,
                    wrist=wrist_ang if wrist_ang is not None else 0.0,
                    gripper_rotate=rot_ang if rot_ang is not None else 0.0,
                    gripper_open=gripper_open
                )
            
        except queue.Empty:
            continue
        except Exception as e:
            print(f"[ERROR] In Robot Worker Thread: {e}")

def main():
    print("--- Starting Phase 4 Integration ---")
    
    # Initialize the modules
    arm = RobotArm(port='COM5') # Make sure this matches your current active port!
    brain = KinematicsBrain()
    tracker = VisionTracker()
    
    if not arm.connect():
        print("[ERROR] Could not connect to robot. Exiting.")
        return
        
    try:
        # Prepare the robot
        arm.release_emergency()
        time.sleep(0.5)
        print("[INFO] Running Smart Home Sequence...")
        if not arm.smart_home():
            raise Exception("Smart Homing Failed")
            
        # Start the background robot thread
        robot_thread = threading.Thread(target=robot_worker, args=(arm, brain), daemon=True)
        robot_thread.start()
        print("[INFO] Background Robot Thread Started.")
        
        # Start the main Vision loop
        if tracker.cap is None:
            raise Exception("Camera not initialized.")
            
        print("[INFO] System Live. Press 'c' to Calibrate Home. Press 'q' to Quit.")
        
        while True:
            success, frame = tracker.cap.read()
            if not success:
                break
                
            frame = cv2.flip(frame, 1)
            h, w, c = frame.shape
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = tracker.hands.process(rgb)

            # Draw Home Zone
            cv2.rectangle(frame, (w//2 - 50, h//2 - 50), (w//2 + 50, h//2 + 50), (255, 255, 255), 1)

            if results.multi_hand_landmarks:
                for hand_landmarks in results.multi_hand_landmarks:
                    tracker.mp_drawing.draw_landmarks(frame, hand_landmarks, tracker.mp_hands.HAND_CONNECTIONS)

                    wrist = hand_landmarks.landmark[0]
                    thumb = hand_landmarks.landmark[4]
                    index = hand_landmarks.landmark[8]
                    mid_base = hand_landmarks.landmark[9]

                    wrist_px = (int(wrist.x * w), int(wrist.y * h))
                    thumb_px = (int(thumb.x * w), int(thumb.y * h))
                    index_px = (int(index.x * w), int(index.y * h))
                    mid_base_px = (int(mid_base.x * w), int(mid_base.y * h))

                    # Calculate distances
                    claw_dist = tracker.calculate_distance(thumb_px, index_px)
                    current_z_dist = tracker.calculate_distance(wrist_px, mid_base_px)
                    
                    # --- NEW: Calculate the Depth-Immune Claw Ratio ---
                    claw_ratio = claw_dist / current_z_dist if current_z_dist > 0 else 0

                    # Handle Calibration (Now locking onto Landmark 9: mid_base_px)
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord('c'):
                        tracker.home_x, tracker.home_y = mid_base_px # Latch onto centroid
                        tracker.home_z_dist = current_z_dist
                        tracker.is_calibrated = True
                        print("[INFO] Calibrated to Palm Centroid!")

                    if tracker.is_calibrated:
                        # Movement calculated from the stable centroid, not the pivoting wrist
                        delta_x = mid_base_px[0] - tracker.home_x
                        delta_y = mid_base_px[1] - tracker.home_y
                        z_factor = tracker.home_z_dist / current_z_dist if current_z_dist > 0 else 1.0

                        # --- Send data to the robot thread ---
                        if not data_queue.empty():
                            try:
                                data_queue.get_nowait()
                            except queue.Empty:
                                pass
                        # Push the claw_ratio into the queue instead of the raw distance
                        data_queue.put((delta_x, delta_y, z_factor, claw_ratio))

                        # UI Overlays
                        cv2.putText(frame, "Tracking Active (Centroid Lock)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                        cv2.putText(frame, f"Claw Ratio: {claw_ratio:.2f}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
                        cv2.line(frame, (tracker.home_x, tracker.home_y), mid_base_px, (255, 0, 0), 2)
            
            cv2.imshow("Agentic Robot Control", frame)
            
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
                
    except Exception as e:
        print(f"\n[ERROR] System fault: {e}")
    finally:
        # Cleanup routine
        print("\n[INFO] Shutting down system...")
        data_queue.put("SHUTDOWN")
        tracker.cap.release()
        cv2.destroyAllWindows()
        arm.disconnect()

if __name__ == "__main__":
    main()