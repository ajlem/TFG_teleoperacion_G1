import os, sys, time
import threading
import numpy as np
from multiprocessing import Value, Array, Lock
from sshkeyboard import listen_keyboard, stop_listening

current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.dirname(current_dir))

from unitree_sdk2py.core.channel import ChannelFactoryInitialize
from robot_control.robot_hand_unitree_direct import Dex3_1_DirectJointController  # new class

# Load recorded angles
open_angles = np.load("open_angles.npy")
closed_angles = np.load("closed_angles.npy")

# Initialize DDS for simulation (domain 1, loopback)
ChannelFactoryInitialize(1, networkInterface="lo")

# Shared data
joint_targets = Array('d', 14, lock=True)
use_direct = Value('b', True)   # always on for this test
dual_hand_data_lock = Lock()
dual_hand_state_array = Array('d', 14, lock=False)
dual_hand_action_array = Array('d', 14, lock=False)

# Create the controller (simulation mode, not real robot)
controller = Dex3_1_DirectJointController(
    joint_targets_in=joint_targets,
    use_direct_flag=use_direct,
    dual_hand_data_lock=dual_hand_data_lock,
    dual_hand_state_array_out=dual_hand_state_array,
    dual_hand_action_array_out=dual_hand_action_array,
    fps=100.0,
    simulation_mode=True,
    real_robot=False
)

# Keyboard state
grasp_closed = {"left": False, "right": False}
progress = {"left": 0.0, "right": 0.0}
RAMP_SEC = 0.3
STOP = False

def on_press(key):
    global STOP
    if key == "l":
        grasp_closed["left"] = not grasp_closed["left"]
        print(f"LEFT  -> {'CLOSED' if grasp_closed['left'] else 'OPEN'}")
    elif key == "r":
        grasp_closed["right"] = not grasp_closed["right"]
        print(f"RIGHT -> {'CLOSED' if grasp_closed['right'] else 'OPEN'}")
    elif key == "q":
        STOP = True

threading.Thread(target=listen_keyboard, kwargs={"on_press": on_press}, daemon=True).start()
print("Press 'l' / 'r' to toggle each hand, 'q' to quit.")

dt = 1 / 60
step = dt / RAMP_SEC

try:
    while not STOP:
        # Ramp progress
        for side in ("left", "right"):
            target = 1.0 if grasp_closed[side] else 0.0
            p = progress[side]
            if p < target:
                progress[side] = min(target, p + step)
            else:
                progress[side] = max(target, p - step)

        lp = progress["left"]
        rp = progress["right"]
        left_target = (1 - lp) * open_angles[:7] + lp * closed_angles[:7]
        right_target = (1 - rp) * open_angles[7:] + rp * closed_angles[7:]
        current_target = np.concatenate((left_target, right_target))

        with joint_targets.get_lock():
            joint_targets[:] = current_target

        time.sleep(dt)
finally:
    stop_listening()
    controller.close()
