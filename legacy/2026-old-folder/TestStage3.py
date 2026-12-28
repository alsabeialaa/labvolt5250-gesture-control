import numpy as np
import math
from phaseOne import RobotArm

# Physical Link Lengths for LabVolt 5250 (in mm)
# Based on the 732mm max reach specified in the user manual
L1 = 300  # Shoulder to Elbow (Upper Arm)
L2 = 300  # Elbow to Wrist (Forearm)
L3 = 132  # Wrist to Gripper center

def solve_ik(x, y, z):
    """
    Solves Inverse Kinematics for the LabVolt 5250.
    Returns angles for Base, Shoulder, and Elbow in degrees.
    """
    # 1. Base Angle (Theta 0)
    # atan2(y, x) gives the horizontal rotation
    theta_base = math.degrees(math.atan2(y, x))

    # 2. Distance to target in the vertical plane
    r = math.sqrt(x**2 + y**2)
    # Distance from shoulder to wrist (r, z)
    # Note: RACU integers define shoulder at 105 deg as "0" position
    d = math.sqrt(r**2 + z**2)

    # Check for reachability
    if d > (L1 + L2):
        print("Target point is out of reach!")
        return None

    # 3. Law of Cosines for Shoulder and Elbow
    # Angle of the 'd' line relative to the horizontal
    phi1 = math.atan2(z, r)
    # Inner angle at the shoulder
    phi2 = math.acos((L1**2 + d**2 - L2**2) / (2 * L1 * d))
    
    # Shoulder angle (Theta 1)
    theta_shoulder = math.degrees(phi1 + phi2)
    
    # Inner angle at the elbow
    phi3 = math.acos((L1**2 + L2**2 - d**2) / (2 * L1 * L2))
    # Elbow angle (Theta 2) relative to the upper arm
    theta_elbow = 180 - math.degrees(phi3)

    return {
        'base': theta_base,
        'shoulder': theta_shoulder,
        'elbow': theta_elbow,
        'wrist': 0,           # Keep wrist level for simple gesture control
        'gripper_rotate': 0,
        'gripper_open': 0
    }

# Example Integration with your phaseOne.py
if __name__ == "__main__":
    arm = RobotArm(port='COM5')
    if arm.connect():
        arm.release_emergency()
        
        # Example Target: 400mm forward, 100mm up
        target_xyz = (400, 0, 100)
        angles = solve_ik(*target_xyz)
        
        if angles:
            print(f"Calculated Angles: {angles}")
            # Use your existing world_to_racu_transforms in phaseOne.py
            arm.go_to_position_degrees(**angles)