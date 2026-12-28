import threading
import queue
import time
import cv2

# Import our custom modules
from robot_driver import RobotArm
from vision_tracker import VisionTracker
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
                
            delta_x, delta_y, z_factor, claw_dist = vision_data
            
            # 1. Brain: Translate pixels to millimeters
            target_xyz = brain.translate_pixels_to_mm(delta_x, delta_y, z_factor)
            
            # 2. Brain: Solve Inverse Kinematics
            angles = brain.solve_ik(*target_xyz)
            
            if angles:
                # 3. Muscle: Map claw distance to gripper open/close (0 or 1)
                # You may need to tune this threshold (e.g., 50 pixels) based on testing
                gripper_open = 1 if claw_dist > 50 else 0 
                
                # 4. Muscle: Move the physical arm
                arm.go_to_position_degrees(
                    base=angles['base'],
                    shoulder=angles['shoulder'],
                    elbow=angles['elbow'],
                    wrist=angles['wrist'],
                    gripper_rotate=angles['gripper_rotate'],
                    gripper_open=gripper_open
                )
            
        except queue.Empty:
            continue
        except Exception as e:
            print(f"[ERROR] In Robot Worker Thread: {e}")

def main():
    print("--- Starting Phase 4 Integration ---")
    
    # Initialize the modules
    arm = RobotArm()  # port from settings.PORT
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

                    claw_dist = tracker.calculate_distance(thumb_px, index_px)
                    current_z_dist = tracker.calculate_distance(wrist_px, mid_base_px)

                    # Handle Calibration
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord('c'):
                        tracker.home_x, tracker.home_y = wrist_px
                        tracker.home_z_dist = current_z_dist
                        tracker.is_calibrated = True
                        print("[INFO] Calibrated!")

                    if tracker.is_calibrated:
                        delta_x = wrist_px[0] - tracker.home_x
                        delta_y = wrist_px[1] - tracker.home_y
                        z_factor = tracker.home_z_dist / current_z_dist if current_z_dist > 0 else 1.0

                        # --- Send data to the robot thread ---
                        # If the queue is full (robot is busy), we just drop the old frame 
                        # and replace it with the newest one so the robot doesn't lag behind.
                        if not data_queue.empty():
                            try:
                                data_queue.get_nowait()
                            except queue.Empty:
                                pass
                        data_queue.put((delta_x, delta_y, z_factor, claw_dist))

                        # UI Overlays
                        cv2.putText(frame, "Tracking Active", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            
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