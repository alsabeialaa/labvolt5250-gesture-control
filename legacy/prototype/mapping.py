import math

class KinematicsBrain:
    """
    Translates 2D camera offsets into 3D physical coordinates, 
    and solves Inverse Kinematics for the LabVolt 5250.
    """
    def __init__(self):
        # Physical Link Lengths (mm) from your TestStage3 draft
        self.L1 = 300  # Upper Arm
        self.L2 = 300  # Forearm
        
        # Mapping Configuration (Pixels to Millimeters)
        self.camera_fov_px = 300  # Expected range of hand movement on screen (pixels)
        self.workspace_mm = 400   # Safe physical operating window for the robot (mm)
        self.px_to_mm_ratio = self.workspace_mm / self.camera_fov_px
        
        # Robot "Home" Coordinates in 3D Space (X: Forward, Y: Left/Right, Z: Up/Down)
        self.robot_home_x = 350.0  
        self.robot_home_y = 0.0    
        self.robot_home_z = 200.0  

    def translate_pixels_to_mm(self, delta_x_px, delta_y_px, z_factor):
        """
        Converts screen pixels into physical target coordinates for the robot.
        """
        # Camera X (Left/Right) maps to Robot Y
        # Multiplied by -1 to invert the axis so the robot mirrors you naturally
        target_y = self.robot_home_y + (delta_x_px * self.px_to_mm_ratio) * -1 
        
        # Camera Y (Up/Down) maps to Robot Z (Height)
        # Multiplied by -1 because pixel Y goes down, but physical Z goes up
        target_z = self.robot_home_z + (delta_y_px * self.px_to_mm_ratio) * -1
        
        # Camera Z-Factor maps to Robot X (Reach/Depth)
        # If z_factor > 1, you moved away, so the arm reaches forward
        target_x = self.robot_home_x * z_factor
        
        return target_x, target_y, target_z

    def solve_ik(self, x, y, z):
        """
        Solves Inverse Kinematics.
        Returns angles for Base, Shoulder, and Elbow in degrees.
        """
        # 1. Base Angle
        theta_base = math.degrees(math.atan2(y, x))

        # 2. Distance to target in the vertical plane
        r = math.sqrt(x**2 + y**2)
        d = math.sqrt(r**2 + z**2)

        # Check reachability constraint (LabVolt 5250 max radius is ~732mm)
        if d > (self.L1 + self.L2):
            # print("[WARNING] Target out of physical reach!")
            return None

        # 3. Law of Cosines for Shoulder and Elbow
        try:
            phi1 = math.atan2(z, r)
            phi2 = math.acos((self.L1**2 + d**2 - self.L2**2) / (2 * self.L1 * d))
            theta_shoulder = math.degrees(phi1 + phi2)
            
            phi3 = math.acos((self.L1**2 + self.L2**2 - d**2) / (2 * self.L1 * self.L2))
            theta_elbow = 180 - math.degrees(phi3)

            return {
                'base': theta_base,
                'shoulder': theta_shoulder,
                'elbow': theta_elbow,
                'wrist': 0,           # Keeping wrist level for simplicity
                'gripper_rotate': 0
            }
        except ValueError:
            # Catches domain errors if the math tries to calculate an impossible triangle
            return None

# --- Quick Offline Test ---
if __name__ == "__main__":
    brain = KinematicsBrain()
    
    # Simulate moving your hand 50 pixels right, 20 pixels up, and slightly away
    simulated_dx = 50
    simulated_dy = -20 
    simulated_z_factor = 1.1 
    
    print("--- Simulating Camera Input ---")
    print(f"Pixels: dX={simulated_dx}, dY={simulated_dy}, Z-Factor={simulated_z_factor}")
    
    # Step 1: Scale to mm
    target_xyz = brain.translate_pixels_to_mm(simulated_dx, simulated_dy, simulated_z_factor)
    print(f"\nTranslated Physical Target (mm): X={target_xyz[0]:.1f}, Y={target_xyz[1]:.1f}, Z={target_xyz[2]:.1f}")
    
    # Step 2: Calculate IK
    angles = brain.solve_ik(*target_xyz)
    if angles:
        print("\nRequired Robot Angles (Degrees):")
        for joint, angle in angles.items():
            print(f"  {joint.capitalize()}: {angle:.2f}°")
    else:
        print("Calculation failed or point unreachable.")