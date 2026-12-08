import numpy as np
import time
import threading
from multiprocessing import Process, Array, Value, Lock
from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber, ChannelFactoryInitialize
from unitree_sdk2py.idl.unitree_hg.msg.dds_ import HandCmd_, HandState_
from unitree_sdk2py.idl.default import unitree_hg_msg_dds__HandCmd_
from teleop.robot_control.robot_hand_unitree import Dex3_1_Left_JointIndex, Dex3_1_Right_JointIndex, Dex3_Num_Motors, kTopicDex3LeftCommand, kTopicDex3RightCommand, kTopicDex3LeftState, kTopicDex3RightState
import logging_mp
logger_mp = logging_mp.getLogger(__name__)

class Dex3_1_DirectJointController:
    """
    A controller for Dex3-1 that sends raw joint targets (14 values) directly to the motors.
    Does NOT use hand retargeting – ideal for binary open/close from a trigger.
    """
    def __init__(self, joint_targets_in, use_direct_flag,
                 dual_hand_data_lock=None, dual_hand_state_array_out=None,
                 dual_hand_action_array_out=None,
                 fps=100.0, simulation_mode=False, real_robot=False):
        """
        joint_targets_in: multiprocessing Array('d', 14) containing the desired joint angles.
        use_direct_flag: multiprocessing Value('b') to enable/disable direct mode (set to True).
        dual_hand_data_lock, dual_hand_state_array_out, dual_hand_action_array_out: same as original.
        fps: control frequency.
        simulation_mode: if True, uses DDS domain 1 (sim), else domain 0 (real) – but we set networkInterface.
        real_robot: if True, use real robot settings (like motor limits, safety).
        """
        logger_mp.info("Initialize Dex3_1_DirectJointController...")

        self.fps = fps
        self.simulation_mode = simulation_mode
        self.real_robot = real_robot
        self.joint_targets_in = joint_targets_in
        self.use_direct_flag = use_direct_flag

        # Publishers
        self.left_pub = ChannelPublisher(kTopicDex3LeftCommand, HandCmd_)
        self.left_pub.Init()
        self.right_pub = ChannelPublisher(kTopicDex3RightCommand, HandCmd_)
        self.right_pub.Init()

        # Subscribers (to get current state, for monitoring)
        self.left_sub = ChannelSubscriber(kTopicDex3LeftState, HandState_)
        self.left_sub.Init()
        self.right_sub = ChannelSubscriber(kTopicDex3RightState, HandState_)
        self.right_sub.Init()

        # Shared state arrays (for output)
        self.left_state_array = Array('d', Dex3_Num_Motors, lock=True)
        self.right_state_array = Array('d', Dex3_Num_Motors, lock=True)

        # Start subscriber thread
        self.sub_thread = threading.Thread(target=self._subscribe_hand_state)
        self.sub_thread.daemon = True
        self.sub_thread.start()

        # Wait for first state
        while True:
            if any(self.left_state_array) or any(self.right_state_array):
                break
            time.sleep(0.01)
            logger_mp.warning("[DirectJointController] Waiting for hand state...")
        logger_mp.info("[DirectJointController] Subscribers ready.")

        # Start control process
        self.control_proc = Process(target=self._control_process,
                                    args=(dual_hand_data_lock, dual_hand_state_array_out,
                                          dual_hand_action_array_out))
        self.control_proc.daemon = True
        self.control_proc.start()

        logger_mp.info("Dex3_1_DirectJointController initialized.")

    def _subscribe_hand_state(self):
        while True:
            left_msg = self.left_sub.Read()
            right_msg = self.right_sub.Read()
            if left_msg is not None and right_msg is not None:
                for idx, id in enumerate(Dex3_1_Left_JointIndex):
                    self.left_state_array[idx] = left_msg.motor_state[id].q
                for idx, id in enumerate(Dex3_1_Right_JointIndex):
                    self.right_state_array[idx] = right_msg.motor_state[id].q
            time.sleep(0.002)

    def _control_process(self, dual_hand_data_lock, dual_hand_state_array_out, dual_hand_action_array_out):
        running = True
        # Prepare motor command messages
        left_msg = unitree_hg_msg_dds__HandCmd_()
        right_msg = unitree_hg_msg_dds__HandCmd_()

        # Set gains (soft for real robot)
        if self.real_robot:
            kp = 0.8   # softer for safety
            kd = 0.1
        else:
            kp = 1.5
            kd = 0.2

        # Initialize all joints with zero and RIS mode
        for id in Dex3_1_Left_JointIndex:
            left_msg.motor_cmd[id].mode = 0x01 | (id & 0x0F)  # RIS mode
            left_msg.motor_cmd[id].q = 0.0
            left_msg.motor_cmd[id].dq = 0.0
            left_msg.motor_cmd[id].tau = 0.0
            left_msg.motor_cmd[id].kp = kp
            left_msg.motor_cmd[id].kd = kd
        for id in Dex3_1_Right_JointIndex:
            right_msg.motor_cmd[id].mode = 0x01 | (id & 0x0F)
            right_msg.motor_cmd[id].q = 0.0
            right_msg.motor_cmd[id].dq = 0.0
            right_msg.motor_cmd[id].tau = 0.0
            right_msg.motor_cmd[id].kp = kp
            right_msg.motor_cmd[id].kd = kd

        try:
            while running:
                start_time = time.time()

                # Read current joint state (for output and safety)
                left_state = np.array(self.left_state_array[:])
                right_state = np.array(self.right_state_array[:])
                state_data = np.concatenate((left_state, right_state))

                # Read joint targets if direct mode is enabled
                if self.use_direct_flag.value:
                    with self.joint_targets_in.get_lock():
                        targets = np.array(self.joint_targets_in[:])
                    left_target = targets[:Dex3_Num_Motors]
                    right_target = targets[Dex3_Num_Motors:]

                    # Safety clamp for real robot (prevent over-extension)
                    if self.real_robot:
                        # You can add joint limits here (e.g., -2.0 to 2.0 rad)
                        left_target = np.clip(left_target, -2.5, 2.5)
                        right_target = np.clip(right_target, -2.5, 2.5)
                else:
                    # Fallback: hold current position
                    left_target = left_state
                    right_target = right_state

                # Write commands
                for idx, id in enumerate(Dex3_1_Left_JointIndex):
                    left_msg.motor_cmd[id].q = left_target[idx]
                for idx, id in enumerate(Dex3_1_Right_JointIndex):
                    right_msg.motor_cmd[id].q = right_target[idx]

                self.left_pub.Write(left_msg)
                self.right_pub.Write(right_msg)

                # Output arrays for monitoring
                if dual_hand_state_array_out and dual_hand_action_array_out:
                    with dual_hand_data_lock:
                        dual_hand_state_array_out[:] = state_data
                        dual_hand_action_array_out[:] = np.concatenate((left_target, right_target))

                # Maintain control frequency
                elapsed = time.time() - start_time
                sleep_time = max(0, (1.0 / self.fps) - elapsed)
                time.sleep(sleep_time)
        except Exception as e:
            logger_mp.error(f"DirectJointController crashed: {e}")
        finally:
            logger_mp.info("DirectJointController stopped.")

    def close(self):
        """Cleanly terminate the controller."""
        self.running = False
        if self.control_proc.is_alive():
            self.control_proc.terminate()
