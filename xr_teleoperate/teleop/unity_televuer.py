"""
unity_televuer.py: reemplazo directo de la capa de datos crudos de TeleVuer.
Recibe pose/input desde la app Unity/OpenXR por UDP en lugar de una sesión
WebXR/Vuer del navegador. Las propiedades son idénticas a
TeleVuer, así que las mates de transformación de coords de
tv_wrapper.py (ahora unity_tv_wrapper.py) no necesita ningún cambio.
"""
import socket
import struct
import threading
import time
import numpy as np

DEBUG_VERBOSE = True          # PONER EN FALSO MEJOR
DEBUG_PRINT_HZ = 2.0          # rate limit (no hay necesidad de imprimir 30-90Hz)

MODE_CONTROLLER = 0
MODE_HAND = 1

MAT4 = struct.Struct("<16f")                 # 64 bytes, column-major (== Vuer/OpenXR)
CTRL = struct.Struct("<B f B f B f f B B")   # 21 bytes: trig,trigVal,squeeze,squeezeVal,thumb,thumbX,thumbY,A,B
HEADER = struct.Struct("<B")                 # 1 byte: modo

CONTROLLER_PACKET_SIZE = HEADER.size + MAT4.size * 3 + CTRL.size * 2   # 235 bytes

# Manos
HAND_JOINTS = 25
HAND_MAT4_BLOCK = struct.Struct(f"<{HAND_JOINTS*16}f")   # 1600 bytes
HAND_STATE = struct.Struct("<BfBf")                       # 10 bytes: pinch,pinchVal,squeeze,squeezeVal
HAND_PACKET_SIZE = HEADER.size + MAT4.size*3 + HAND_MAT4_BLOCK.size*2 + HAND_STATE.size*2  # 3413 bytes


def _unpack_ctrl(buf, offset):
    trig, trigVal, sq, sqVal, thumb, tx, ty, a, b = CTRL.unpack_from(buf, offset)
    return dict(trigger=bool(trig), triggerValue=trigVal,
                squeeze=bool(sq), squeezeValue=sqVal,
                thumbstick=bool(thumb), thumbstickValue=np.array([tx, ty]),
                aButton=bool(a), bButton=bool(b))


class UnityTeleVuer:
    """Capa transporte. Recibe datos de pose/input desde la app Unity/OpenXR por UDP."""

    def __init__(self, use_hand_tracking: bool, listen_port: int = 9000):
        self.use_hand_tracking = use_hand_tracking
        
        self.expected_mode_debug = MODE_HAND if use_hand_tracking else MODE_CONTROLLER #TEST_AAA
        
        self._lock = threading.Lock()

        self._head = np.eye(4)
        self._left_arm = np.eye(4)
        self._right_arm = np.eye(4)

        self._left_ctrl = _unpack_ctrl(CTRL.pack(0, 0.0, 0, 0.0, 0, 0.0, 0.0, 0, 0), 0)
        self._right_ctrl = dict(self._left_ctrl)

        self._left_hand_pos = np.zeros((25, 3))
        self._right_hand_pos = np.zeros((25, 3))
        self._left_hand_rot = np.tile(np.eye(3)[None], (25, 1, 1))
        self._right_hand_rot = np.tile(np.eye(3)[None], (25, 1, 1))
        self._left_hand_state = dict(pinch=False, pinchValue=0.0, squeeze=False, squeezeValue=0.0)
        self._right_hand_state = dict(self._left_hand_state)

        self._ready = False
        self._pkt_count = 0
        self._last_debug_t = 0.0

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", listen_port))
        self.sock.settimeout(0.5)
        self._stop = False
        self._thread = threading.Thread(target=self._recv_loop, daemon=True)
        self._thread.start()
        print(f"[UnityTeleVuer] Listening for Unity teleop packets on UDP:{listen_port} "
              f"(mode={'hand' if use_hand_tracking else 'controller'})")

    # ---------------------------------------------------------------- recv
    def _recv_loop(self):
        while not self._stop:
            try:
                data, addr = self.sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            self._handle_packet(data, addr)

    def _handle_packet(self, data: bytes, addr):
        if len(data) < HEADER.size:
            return
        (mode,) = HEADER.unpack_from(data, 0)

        if mode != self.expected_mode_debug: #TEST_AAA
            print(f"[UnityTeleVuer] ERROR: received {'hand' if mode==MODE_HAND else 'controller'} "
                f"packet but server was started with use_hand_tracking={self.use_hand_tracking}. "
                f"Check --input-mode matches your Unity sender's mode.")
            return

        if mode == MODE_CONTROLLER:
            if len(data) != CONTROLLER_PACKET_SIZE:
                if DEBUG_VERBOSE:
                    print(f"[UnityTeleVuer] WARNING: controller packet wrong size: "
                          f"{len(data)} != {CONTROLLER_PACKET_SIZE}")
                return
            off = HEADER.size
            head = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            left_arm = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            right_arm = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            left_ctrl = _unpack_ctrl(data, off); off += CTRL.size
            right_ctrl = _unpack_ctrl(data, off); off += CTRL.size

            with self._lock:
                self._head, self._left_arm, self._right_arm = head, left_arm, right_arm
                self._left_ctrl, self._right_ctrl = left_ctrl, right_ctrl
                self._ready = True
                self._pkt_count += 1

        elif mode == MODE_HAND:
            if len(data) != HAND_PACKET_SIZE:
                if DEBUG_VERBOSE:
                    print(f"[UnityTeleVuer] WARNING: hand packet wrong size: {len(data)} != {HAND_PACKET_SIZE}")
                return
            off = HEADER.size
            head = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            left_arm = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            right_arm = np.array(MAT4.unpack_from(data, off)).reshape(4, 4, order="F"); off += MAT4.size
            left_flat = np.array(HAND_MAT4_BLOCK.unpack_from(data, off)); off += HAND_MAT4_BLOCK.size
            right_flat = np.array(HAND_MAT4_BLOCK.unpack_from(data, off)); off += HAND_MAT4_BLOCK.size
            lp, lpv, lsq, lsqv = HAND_STATE.unpack_from(data, off); off += HAND_STATE.size
            rp, rpv, rsq, rsqv = HAND_STATE.unpack_from(data, off); off += HAND_STATE.size

            # los matrices de mano están en orden column-major (== OpenXR/Vuer), así que se reordenan a 4x4
            left_mats = np.stack([left_flat[i*16:(i+1)*16].reshape(4, 4, order="F") for i in range(HAND_JOINTS)])
            right_mats = np.stack([right_flat[i*16:(i+1)*16].reshape(4, 4, order="F") for i in range(HAND_JOINTS)])

            with self._lock:
                self._head, self._left_arm, self._right_arm = head, left_arm, right_arm
                self._left_hand_pos, self._right_hand_pos = left_mats[:, :3, 3], right_mats[:, :3, 3]
                self._left_hand_rot, self._right_hand_rot = left_mats[:, :3, :3], right_mats[:, :3, :3]
                self._left_hand_state = dict(pinch=bool(lp), pinchValue=lpv, squeeze=bool(lsq), squeezeValue=lsqv)
                self._right_hand_state = dict(pinch=bool(rp), pinchValue=rpv, squeeze=bool(rsq), squeezeValue=rsqv)
                self._ready = True
                self._pkt_count += 1
            if DEBUG_VERBOSE:
                now = time.time()
                if now - self._last_debug_t > 1.0 / DEBUG_PRINT_HZ:
                    self._last_debug_t = now
                    print(f"[UnityTeleVuer] HAND pkt#{self._pkt_count} | "
                        f"L.pinch={lp} ({lpv:.1f}cm) R.pinch={rp} ({rpv:.1f}cm)")
        else:
            if DEBUG_VERBOSE:
                print(f"[UnityTeleVuer] WARNING unknown mode byte: {mode}")
            return

        if DEBUG_VERBOSE:
            now = time.time()
            if now - self._last_debug_t > 1.0 / DEBUG_PRINT_HZ:
                self._last_debug_t = now
                hp = self._head[:3, 3]; lp = self._left_arm[:3, 3]; rp = self._right_arm[:3, 3]
                print(f"[UnityTeleVuer] pkt#{self._pkt_count} from {addr[0]} | "
                    f"head=({hp[0]:+.2f},{hp[1]:+.2f},{hp[2]:+.2f}) "
                    f"L=({lp[0]:+.2f},{lp[1]:+.2f},{lp[2]:+.2f}) "
                    f"R=({rp[0]:+.2f},{rp[1]:+.2f},{rp[2]:+.2f}) | "
                    f"L.trig={self._left_ctrl['triggerValue']:.2f} "
                    f"R.trig={self._right_ctrl['triggerValue']:.2f}")

    # ------------------------------------------------------------- props
    # propiedades (ídem televuer, las lee tv_wrapper.py)
    @property
    def head_pose(self):
        with self._lock: return self._head.copy()
    @property
    def left_arm_pose(self):
        with self._lock: return self._left_arm.copy()
    @property
    def right_arm_pose(self):
        with self._lock: return self._right_arm.copy()
    @property
    def motion_data_ready(self):
        with self._lock: return self._ready

    @property
    def left_hand_positions(self):
        with self._lock: return self._left_hand_pos.copy()
    @property
    def right_hand_positions(self):
        with self._lock: return self._right_hand_pos.copy()
    @property
    def left_hand_orientations(self):
        with self._lock: return self._left_hand_rot.copy()
    @property
    def right_hand_orientations(self):
        with self._lock: return self._right_hand_rot.copy()

    @property
    def left_hand_pinch(self):
        with self._lock: return self._left_hand_state["pinch"]
    @property
    def left_hand_pinchValue(self):
        with self._lock: return self._left_hand_state["pinchValue"]
    @property
    def left_hand_squeeze(self):
        with self._lock: return self._left_hand_state["squeeze"]
    @property
    def left_hand_squeezeValue(self):
        with self._lock: return self._left_hand_state["squeezeValue"]
    @property
    def right_hand_pinch(self):
        with self._lock: return self._right_hand_state["pinch"]
    @property
    def right_hand_pinchValue(self):
        with self._lock: return self._right_hand_state["pinchValue"]
    @property
    def right_hand_squeeze(self):
        with self._lock: return self._right_hand_state["squeeze"]
    @property
    def right_hand_squeezeValue(self):
        with self._lock: return self._right_hand_state["squeezeValue"]

    # propiedades de controllers, "left_ctrl_*" / "right_ctrl_*"
    def __getattr__(self, name):
        # passthrough genérico para las propiedades de left_ctrl_/right_ctrl_ 
        # por no tener que escribir 16 propiedades idénticas
        for prefix, store in (("left_ctrl_", "_left_ctrl"), ("right_ctrl_", "_right_ctrl")):
            if name.startswith(prefix):
                key = name[len(prefix):]
                with self._lock:
                    return getattr(self, store)[key]
        raise AttributeError(name)

    # ------------------------------------------------------------- misc
    def render_to_xr(self, image):
        pass  # no hace falta ya, el video se renderiza directamente en Unity/OpenXR, no en un navegador WebXR

    def close(self):
        self._stop = True
        self.sock.close()
        self._thread.join(timeout=1.0)
