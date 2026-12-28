import serial
import time

import settings  # PORT: the one place the COM number is set

class RobotArm:
    """
    Python driver for the LabVolt 5250 Robot Arm.
    Handles low-level serial communication and coordinate transformations.
    """
    
    def __init__(self, port=None):
        self.port_name = port or settings.PORT
        self.ser = None
        
        self.connection_settings = {
            'port': self.port_name,
            'baudrate': 9600,
            'bytesize': serial.EIGHTBITS,
            'parity': serial.PARITY_NONE,
            'stopbits': serial.STOPBITS_ONE,
            'timeout': 2, # Timeout fortified to prevent pipeline freezing
            'xonxoff': False,
            'rtscts': False,
            'dsrdtr': False,
        }
        
        # OSRI Coordinate Transformations (Kept exactly as tested)
        self.racu_to_world_transforms = {
            'base': lambda n: n / 666.667,
            'shoulder': lambda n: 105 + n * 0.0015,
            'elbow': lambda n: -n / 666.66667,
            'wrist': lambda n: -n * 0.001699,
            'gripper_rotate': lambda n: n / 525
        }
        
        self.world_to_racu_transforms = {
            'base': lambda deg: int(deg * 666.667),
            'shoulder': lambda deg: int((deg - 105) / 0.0015),
            'elbow': lambda deg: int(deg * 666.6667 * -1),
            'wrist': lambda deg: int(deg / 0.001699 * -1),
            'gripper_rotate': lambda deg: int(deg * 525)
        }

    def connect(self):
        try:
            self.ser = serial.Serial(**self.connection_settings)
            self.ser.rts = False
            self.ser.dtr = False
            print(f"[INFO] Successfully connected to {self.port_name}.")
            time.sleep(1)
            return True
        except serial.SerialException as e:
            print(f"[ERROR] Opening serial port {self.port_name}: {e}")
            return False

    def send_command(self, command, terminator='\r', wait_for_reply=True):
        if not self.ser or not self.ser.is_open:
            print("[ERROR] Serial port is not open.")
            return ""
        try:
            self.ser.reset_input_buffer()
            full_command = command + terminator
            self.ser.write(full_command.encode('ascii'))
            
            if wait_for_reply:
                # Adding a small timeout catch to prevent infinite blocking
                response = self.ser.read_until(b'\n').decode('ascii').strip()
                return response
            return ""
        except serial.SerialTimeoutException:
            print(f"[WARNING] Timeout while waiting for reply to: {command}")
            return ""
        except serial.SerialException as e:
            print(f"[ERROR] During serial communication: {e}")
            return ""
            
    def release_emergency(self):
        self.send_command("set estop 0", wait_for_reply=False)
        print("[INFO] E-Stop release command sent.")

    def free_motors(self):
        """
        Note: The physical arm currently tested has a known hardware/firmware 
        quirk where this command may not physically release the motors.
        """
        response = self.send_command("free", wait_for_reply=True)
        if "OK" in response:
            print("[INFO] Motors are FREE (Command accepted).")
            return True
        else:
            print(f"[WARNING] Failed to free motors. Response: '{response}'")
            return False

    def torque_motors(self):
        response = self.send_command("torque", wait_for_reply=True)
        if "OK" in response:
            print("[INFO] Motors are torqued.")
            return True
        else:
            print(f"[WARNING] Failed to torque motors. Response: {response}")
            return False

    def calibrate(self):
        if not self.ser or not self.ser.is_open:
            print("[ERROR] Serial port is not open.")
            return False
        
        self.ser.write(b'hardhome\r')
        print("[INFO] Sent: 'hardhome'")
        
        response = ""
        while ">END" not in response: 
            response = self.ser.read_until(b'\n').decode('ascii').strip()
            if "ERR" in response:
                print("[ERROR] --- CALIBRATION FAILED! ---")
                return False
        print("[INFO] Basic calibration complete.")
        return True

    def smart_home(self):
        """The robust calibration sequence."""
        print("\n--- STARTING SMART HOMING SEQUENCE ---")
        
        if not self.calibrate(): return False
        time.sleep(0.5)
        if not self.torque_motors(): return False

        limits = {
            'base': 150, 'shoulder': 140, 'shoulder_min': 30, 
            'elbow': 100, 'wrist': 90, 'gripper_rot': 180
        }

        print("[INFO] Verifying Ranges & Centering...")
        self.go_to_position_degrees(base=limits['base'])
        time.sleep(4)
        self.go_to_position_degrees(base=-limits['base'])
        time.sleep(6)
        self.go_to_position_degrees(base=0)
        time.sleep(4)

        print("--- SMART HOMING COMPLETE ---")
        return True

    def get_position_degrees(self):
        response = self.send_command("Get POS", wait_for_reply=True) 
        if response and response.startswith('P'):
            try:
                parts = response[1:-2].split() 
                racu_vals = {
                    'base': int(parts[0]), 'shoulder': int(parts[1]), 'elbow': int(parts[2]),
                    'wrist': int(parts[3]), 'gripper_rotate': int(parts[4]), 'gripper_open': int(parts[5]) 
                }
                degree_vals = {
                    'base': self.racu_to_world_transforms['base'](racu_vals['base']),
                    'shoulder': self.racu_to_world_transforms['shoulder'](racu_vals['shoulder']),
                    'elbow': self.racu_to_world_transforms['elbow'](racu_vals['elbow']),
                    'wrist': self.racu_to_world_transforms['wrist'](racu_vals['wrist']),
                    'gripper_rotate': self.racu_to_world_transforms['gripper_rotate'](racu_vals['gripper_rotate']),
                    'gripper_open': racu_vals['gripper_open']
                }
                return degree_vals
            except Exception as e:
                print(f"[ERROR] Parsing position: {e}")
                return None
        return None

    def go_to_position_degrees(self, base=0, shoulder=105, elbow=0, wrist=0, gripper_rotate=0, gripper_open=0):
        try:
            racu_base = self.world_to_racu_transforms['base'](base)
            racu_shoulder = self.world_to_racu_transforms['shoulder'](shoulder)
            racu_elbow = self.world_to_racu_transforms['elbow'](elbow)
            racu_wrist = self.world_to_racu_transforms['wrist'](wrist)
            racu_grip_rot = self.world_to_racu_transforms['gripper_rotate'](gripper_rotate)
            racu_grip_open = int(gripper_open) 
            self.go_to_racu_position(racu_base, racu_shoulder, racu_elbow, racu_wrist, racu_grip_rot, racu_grip_open)
        except Exception as e:
            print(f"[ERROR] In angle calculation: {e}")

    def go_to_racu_position(self, base, shoulder, elbow, wrist, grip_rot, grip_open):
        command_str = f"run 50 0 {grip_open} {grip_rot} {wrist} {elbow} {shoulder} {base} 0 1"
        self.send_command(command_str, wait_for_reply=True)

    def disconnect(self):
        self.send_command("shutdown", wait_for_reply=True) 
        if self.ser and self.ser.is_open:
            self.ser.close()
            print("[INFO] Serial port closed.")

if __name__ == "__main__":
    print("--- Robot Driver Standalone Test ---")
    arm = RobotArm()
    if arm.connect():
        try:
            arm.release_emergency()
            time.sleep(0.5) 
            input("Arm is in a safe, unfolded, CENTERED position. Press Enter to start...")
            
            if not arm.smart_home():
                raise Exception("Smart Homing Failed")
            
            print("\n[INFO] Ready for operation.")

        except Exception as e:
            print(f"\n[ERROR] An error occurred: {e}")
        finally:
            arm.disconnect()
    else:
        print("[ERROR] Failed to initialize robot arm.")