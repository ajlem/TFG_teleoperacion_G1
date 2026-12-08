"""
Este script orquesta todos los componentes para la teleoperación de un robot Unitree G1, integrando:
- Receptor UDP de movimiento (UnityTeleVuerWrapper)
- Controlador de brazo y mano (con soporte para Dex3 directo)
- Broadcast de descubrimiento (por UDP)
- Servidor IPC para control remoto desde Unity (basado en ZeroMQ)
- Gestión del ciclo de vida: bajo consumo -> START -> STOP -> bajo consumo

Uso:
    python teleoperacion_full.py                                    # Modo interactivo
    python teleoperacion_full.py --auto                             # Modo automático (usa config por defecto)
    python teleoperacion_full.py --auto --config mi_config.json
"""

# 1. Importaciones estándar (no dependen de logging_mp)
import os
import sys
import json
import time
import socket
import threading
import argparse
from multiprocessing import Value, Array, Lock
import numpy as np

# 2. Configurar logging_mp ANTES de cualquier otra importación que pueda usarlo
import logging_mp
logging_mp.basicConfig(level=logging_mp.INFO)  
logger_mp = logging_mp.getLogger(__name__) 

# 3. Ajustar path para importar módulos de xr_teleoperate
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.append(parent_dir)

# 4. Ahora importar los módulos de xr_teleoperate
from unitree_sdk2py.core.channel import ChannelFactoryInitialize
from unitree_sdk2py.core.channel import ChannelPublisher
from unitree_sdk2py.idl.std_msgs.msg.dds_ import String_
from unity_tv_wrapper import UnityTeleVuerWrapper as TeleVuerWrapper
from teleop.robot_control.robot_arm import G1_29_ArmController, G1_23_ArmController
from teleop.robot_control.robot_arm_ik import G1_29_ArmIK, G1_23_ArmIK
from teleimager.image_client import ImageClient
from teleop.utils.episode_writer import EpisodeWriter
from teleop.utils.ipc import IPC_Server
from teleop.utils.motion_switcher import MotionSwitcher, LocoClientWrapper
from sshkeyboard import listen_keyboard, stop_listening

# ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
# CAMBIOS: N/A
# ------------------------------------------------------------------
def publish_reset_category(category: int, publisher): # Scene Reset signal
    msg = String_(data=str(category))
    publisher.Write(msg)
    logger_mp.info(f"published reset category: {category}")
# ---------- FIN COPIA -----------

# ==========================================================================
# Configuración por defecto
# ===========================================================================
DEFAULT_CONFIG = {
    "input_mode": "hand",               # "hand" o "controller"
    "use_dex3": True,                   # Usar Dex3 como end-effector
    "arm_type": "G1_29",                # "G1_29", "G1_23", etc.
    "velocity_limit": 20.0,             # rad/s
    "robot_name": "G1-Robot-01",
    "cmd_port": 9000,                   # Puerto UDP para comandos de movimiento
    "video_port": 55555,                # Puerto TCP para vídeo (ZeroMQ)
    "broadcast_port": 9999,             # Puerto para broadcast de descubrimiento
    "ipc_cmd_port": 5560,               # Puerto TCP para comandos IPC
    "ipc_heartbeat_port": 5561,         # Puerto TCP para heartbeat IPC
    "frequency": 30.0,                  # Frecuencia de control (Hz)
    "sim": False,
    "motion": False,
    "record": False,
    "task_dir": "./utils/data/",
    "task_name": "pick_cube",
    "img_server_ip": "192.168.123.164", # IP del servidor de imágenes (TeleImager)
    "ipc": False,
    "network_interface": None,
    "headless": False,
}

# =========================================================================
# Funciones auxiliares
# =========================================================================
def get_local_ip():
    """Obtiene la IP del PC local para anunciar en broadcast."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def load_config_from_json(path):
    """Carga configuración desde archivo JSON"""
    with open(path, 'r') as f:
        return json.load(f)

def interactive_config():
    """Solicita parámetros al usuario por consola"""
    print("\n=== Configuración interactiva de teleoperación ===\n")
    input_mode = input("Modo de entrada (hand/controller) [controller]: ").strip() or "controller"
    use_dex3 = input("¿Usar mano Dex3? (s/n) [s]: ").strip().lower() != 'n'
    velocity = input("Límite de velocidad (rad/s) [20]: ").strip()
    velocity = float(velocity) if velocity else 20.0
    robot_name = input("Nombre del robot [G1-Robot-01]: ").strip() or "G1-Robot-01"
    sim = input("¿Simulación? (s/n) [n]: ").strip().lower() == 's'
    motion = input("¿Modo motion control? (s/n) [n]: ").strip().lower() == 's'
    record = input("¿Habilitar grabación? (s/n) [n]: ").strip().lower() == 's'
    img_server_ip = input(f"IP del servidor de imágenes [{DEFAULT_CONFIG['img_server_ip']}]: ").strip() or DEFAULT_CONFIG['img_server_ip']
    task_name = input(f"Nombre de la tarea [{DEFAULT_CONFIG['task_name']}]: ").strip() or DEFAULT_CONFIG['task_name']

    config = DEFAULT_CONFIG.copy()
    config.update({
        "input_mode": input_mode,
        "use_dex3": use_dex3,
        "velocity_limit": velocity,
        "robot_name": robot_name,
        "sim": sim,
        "motion": motion,
        "record": record,
        "img_server_ip": img_server_ip,
        "task_name": task_name,
        # Los puertos se mantienen por defecto
    })
    return config

# ============================================================================
# Broadcaster (descubrimiento automático)
# ============================================================================
class DiscoveryBroadcaster:
    """Emisor de broadcast UDP para anunciar el robot"""
    def __init__(self, config):
        self.config = config
        self.running = False
        self.thread = None
        self.sock = None

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._broadcast_loop, daemon=True)
        self.thread.start()
        logger_mp.info("DiscoveryBroadcaster iniciado")

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)
        if self.sock:
            self.sock.close()
        logger_mp.info("DiscoveryBroadcaster detenido")

    def _broadcast_loop(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self.sock.settimeout(1.0)  # Para poder interrumpir
        except Exception as e:
            logger_mp.error(f"Error creando socket broadcast: {e}")
            return

        local_ip = get_local_ip()
        message = {
            "robot_name": self.config["robot_name"],
            "ip": local_ip,
            "teleop_cmd_port": self.config["cmd_port"],
            "video_port": self.config["video_port"],
        }
        payload = json.dumps(message).encode('utf-8')
        broadcast_addr = ('255.255.255.255', self.config["broadcast_port"])

        while self.running:
            try:
                self.sock.sendto(payload, broadcast_addr)
            except Exception as e:
                logger_mp.debug(f"Error en broadcast: {e}")
            time.sleep(0.5)  # Frecuencia de anuncio

# =============================================================================
# Script principal
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Teleoperación unificada para Unitree G1")
    parser.add_argument('--auto', action='store_true', help='Modo automático (sin interacción)')
    parser.add_argument('--config', type=str, default=None, help='Ruta al archivo de configuración JSON')
    parser.add_argument('--headless', action='store_true', help='Modo headless (sin interfaz)')
    parser.add_argument('--ipc', action='store_true', help='Habilitar servidor IPC (por defecto si --auto)')
    parser.add_argument('--network-interface', type=str, default=None, help='Interfaz de red para DDS')
    parser.add_argument('--sim', action='store_true', help='Modo simulación (sobrescribe config)')
    parser.add_argument('--input-mode', type=str, choices=['hand','controller'], help='Modo entrada (sobrescribe)')
    parser.add_argument('--velocity', type=float, help='Límite velocidad (sobrescribe)')
    parser.add_argument('--robot-name', type=str, help='Nombre del robot (sobrescribe)')
    parser.add_argument('--cmd-port', type=int, help='Puerto UDP comandos (sobrescribe)')
    parser.add_argument('--video-port', type=int, help='Puerto TCP vídeo (sobrescribe)')
    parser.add_argument('--broadcast-port', type=int, help='Puerto broadcast (sobrescribe)')
    parser.add_argument('--record', action='store_true', help='Habilitar grabación de episodios')
    parser.add_argument('--img-server-ip', type=str, help='IP del servidor de imágenes (TeleImager)')
    parser.add_argument('--task-dir', type=str, help='Directorio base para guardar datos')
    parser.add_argument('--task-name', type=str, help='Nombre de la tarea para grabación')
    parser.add_argument('--save-config', type=str, default=None, help='Guardar la configuración efectiva en este JSON y salir')
    args = parser.parse_args()

    # ---------- 1. Configuración ----------
    if args.auto:
        if args.config:
            loaded = load_config_from_json(args.config)
            config = {**DEFAULT_CONFIG, **loaded}
        else:
            # Usar configuración por defecto
            config = DEFAULT_CONFIG.copy()
            logger_mp.info("Modo automático: usando configuración por defecto.")

        if args.input_mode:
            config["input_mode"] = args.input_mode
        if args.velocity:
            config["velocity_limit"] = args.velocity
        if args.robot_name:
            config["robot_name"] = args.robot_name
        if args.cmd_port:
            config["cmd_port"] = args.cmd_port
        if args.video_port:
            config["video_port"] = args.video_port
        if args.broadcast_port:
            config["broadcast_port"] = args.broadcast_port
        if args.sim:
            config["sim"] = True
        if args.record:
            config["record"] = True
        if args.img_server_ip:
            config["img_server_ip"] = args.img_server_ip
        if args.task_dir:
            config["task_dir"] = args.task_dir
        if args.task_name:
            config["task_name"] = args.task_name
        # Si no se especifica --ipc, en modo auto se activa por defecto
        #######ipc_enabled = True
    else:
        # Modo interactivo
        config = interactive_config()

        if args.input_mode:
            config["input_mode"] = args.input_mode
        if args.velocity:
            config["velocity_limit"] = args.velocity
        if args.robot_name:
            config["robot_name"] = args.robot_name
        if args.cmd_port:
            config["cmd_port"] = args.cmd_port
        if args.video_port:
            config["video_port"] = args.video_port
        if args.broadcast_port:
            config["broadcast_port"] = args.broadcast_port
        if args.sim:
            config["sim"] = True
        if args.record:
            config["record"] = True
        if args.img_server_ip:
            config["img_server_ip"] = args.img_server_ip
        if args.task_dir:
            config["task_dir"] = args.task_dir
        if args.task_name:
            config["task_name"] = args.task_name
        #######ipc_enabled = args.ipc or args.auto  # En modo interactivo, ipc solo si se pide

    # Forzar simulación si se pide
    if args.sim:
        config["sim"] = True

    # Sobrescrituras desde CLI para ipc / headless / network_interface
    if args.ipc:
        config["ipc"] = True
    if args.headless:
        config["headless"] = True
    if args.network_interface:
        config["network_interface"] = args.network_interface

    # Resolver el switch efectivo de IPC:
    #   --auto fuerza IPC on, si no, respeta config["ipc"]
    ipc_enabled = config["ipc"] or args.auto

    logger_mp.info("Configuración cargada:")
    for k, v in config.items():
        logger_mp.info(f"  {k}: {v}")

    # Guardar configuración y salir si se pidió
    if args.save_config:
        with open(args.save_config, 'w') as f:
            json.dump(config, f, indent=2)
        logger_mp.info(f"Configuración guardada en {args.save_config}")
        return

    # ---------- 2. Inicialización del  DDS ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config["sim"] en vez de args.sim
    # ------------------------------------------------------------------
    if config["sim"]:
        ChannelFactoryInitialize(1, networkInterface=config["network_interface"])
    else:
        ChannelFactoryInitialize(0, networkInterface=config["network_interface"])
    # ---------- FIN COPIA -----------

    # ---------- 2b. Inicializar ImageClient ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config[] en vez de args
    # ------------------------------------------------------------------
    img_client = ImageClient(host=config["img_server_ip"], request_bgr=True)
    camera_config = img_client.get_cam_config()
    logger_mp.debug(f"Camera config: {camera_config}")
    # ---------- FIN COPIA -----------

    # ---------- 3. Crear el receptor UDP (UnityTeleVuerWrapper) ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config["input_mode"] y config["cmd_port"]
    # ------------------------------------------------------------------
    use_hand = config["input_mode"] == "hand"
    tv_wrapper = TeleVuerWrapper(
        use_hand_tracking=use_hand,
        listen_port=config["cmd_port"],
        arm_reference_mode="head_yaw",
        #torso_tracking_mode="follow_head" if use_hand else "locked"
    )
    # ---------- FIN COPIA -----------

    # ---------- 4. Inicializar controlador de brazo ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: se limita a G1_29 / G1_23; usa config[] en vez de args; añade velocity_limit
    # ------------------------------------------------------------------
    arm_type = config.get("arm_type", "G1_29")
    if arm_type == "G1_29":
        arm_ik = G1_29_ArmIK()
        arm_ctrl = G1_29_ArmController(
            motion_mode=config.get("motion", False),
            simulation_mode=config["sim"],
            velocity_limit=config["velocity_limit"],
            apply_limit_in_sim=False  # En sim no limitamos por defecto
        )
    elif arm_type == "G1_23":
        arm_ik = G1_23_ArmIK()
        arm_ctrl = G1_23_ArmController(
            motion_mode=config.get("motion", False),
            simulation_mode=config["sim"]
        )
    else:
        raise ValueError(f"Tipo de brazo no soportado: {arm_type}")
    # ---------- FIN COPIA -----------

    # ---------- 5. Inicializar end-effector (Dex3) ----------
    use_dex3 = config.get("use_dex3", False)

    # Variables que se usarán en los distintos modos (inicializar a None)
    xr_motion_data_ready = None
    left_hand_pos_array = None
    right_hand_pos_array = None
    joint_targets = None
    use_direct = None
    open_angles = None
    closed_angles = None
    progress_left = 0.0
    progress_right = 0.0
    RAMP_TIME = 0.3   # valor por defecto, se ajusta si es necesario

    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: se limita a Dex3; usa config[] en vez de args; se omiten los casos
    #          dex1 / inspire_dfx / inspire_ftp / brainco por simplicidad
    # ------------------------------------------------------------------
    if use_dex3 and config["input_mode"] == "hand":
        from teleop.robot_control.robot_hand_unitree import Dex3_1_Controller
        left_hand_pos_array = Array('d', 75, lock=True)
        right_hand_pos_array = Array('d', 75, lock=True)
        dual_hand_data_lock = Lock()
        dual_hand_state_array = Array('d', 14, lock=False)
        dual_hand_action_array = Array('d', 14, lock=False)
        xr_motion_data_ready = Value('b', False, lock=True)
        hand_ctrl = Dex3_1_Controller(
            left_hand_pos_array, right_hand_pos_array,
            dual_hand_data_lock, dual_hand_state_array, dual_hand_action_array,
            simulation_mode=config["sim"], xr_motion_data_ready_in=xr_motion_data_ready
        )
        # Para el bucle principal usamos estas variables
        joint_targets = None
        use_direct = None
        open_angles = None
        closed_angles = None
        progress_left = 0.0
        progress_right = 0.0
    elif use_dex3 and config["input_mode"] == "controller":
        from teleop.robot_control.robot_hand_unitree_direct import Dex3_1_DirectJointController
        # Cargar ángulos de apertura/cierre
        pose_dir = os.path.join(current_dir, "utils", "hand_poses")
        open_angles = np.load(os.path.join(pose_dir, "open_angles.npy"))
        closed_angles = np.load(os.path.join(pose_dir, "closed_angles.npy"))
        joint_targets = Array('d', 14, lock=True)
        use_direct = Value('b', True, lock=True)
        dual_hand_data_lock = Lock()
        dual_hand_state_array = Array('d', 14, lock=False)
        dual_hand_action_array = Array('d', 14, lock=False)
        hand_ctrl = Dex3_1_DirectJointController(
            joint_targets_in=joint_targets,
            use_direct_flag=use_direct,
            dual_hand_data_lock=dual_hand_data_lock,
            dual_hand_state_array_out=dual_hand_state_array,
            dual_hand_action_array_out=dual_hand_action_array,
            fps=config["frequency"],
            simulation_mode=config["sim"],
            real_robot=not config["sim"]
        )
        left_hand_pos_array = None
        right_hand_pos_array = None
        # Variables de rampa suave
        progress_left = 0.0
        progress_right = 0.0
        RAMP_TIME = 0.3
    else:
        hand_ctrl = None
        joint_targets = None
        use_direct = None
        open_angles = None
        closed_angles = None
        left_hand_pos_array = None
        right_hand_pos_array = None
        progress_left = 0.0
        progress_right = 0.0
    # ---------- FIN COPIA -----------

    # ---------- 6. Broadcast de descubrimiento ----------
    broadcaster = DiscoveryBroadcaster(config)
    broadcaster.start()

    # ---------- 7. Variables de estado globales (para IPC y teclado) ----------
    START = Value('b', False, lock=True)
    STOP = Value('b', False, lock=True)
    READY = Value('b', False, lock=True)
    RECORD_READY   = Value('b', False, lock=True)
    RECORD_RUNNING = Value('b', False, lock=True)
    RECORD_TOGGLE = Value('b', False, lock=True)
    FREEZE = Value('b', False, lock=True)

    # Función de teclado (si no se usa IPC)
    def on_press_local(key):
        # No usar 'global', solo modificar atributos
        if key == 'r':
            START.value = True
        elif key == 'q':
            START.value = False
            STOP.value = True
        elif key == 's' and START.value:
            RECORD_TOGGLE.value = True
        elif key == 'f':
            FREEZE.value = not FREEZE.value
            logger_mp.info(f"[FREEZE] {'FREEZED' if FREEZE.value else 'released'}")
        else:
            logger_mp.warning(f"Tecla {key} sin acción definida.")

    # ---------- 8. Servidor IPC (control remoto) ----------
    if ipc_enabled:
        # Definimos funciones de estado para el servidor IPC
        def get_state():
            return {
                "START": START.value,
                "STOP": STOP.value,
                "READY": READY.value,
                "RECORD_READY":   RECORD_READY.value,
                "RECORD_RUNNING": RECORD_RUNNING.value,
            }

        def on_press_ipc(key):
            # No usar 'global'
            if key == 'r':
                START.value = True
            elif key == 'q':
                START.value = False
                STOP.value = True
            elif key == 's':
                if not START.value:
                    logger_mp.warning("[on_press] 's' ignorado: pulsa START primero")
                elif not RECORD_READY.value and not RECORD_RUNNING.value:
                    logger_mp.warning("[on_press] 's' ignorado: recorder no está listo")
                else:
                    RECORD_TOGGLE.value = True
            elif key == 'f':
                FREEZE.value = not FREEZE.value
                logger_mp.info(f"[FREEZE] {'FREEZED' if FREEZE.value else 'released'}")

        ipc_server = IPC_Server(
            on_press=on_press_ipc,
            get_state=get_state,
            cmd_port=config["ipc_cmd_port"],
            heartbeat_port=config["ipc_heartbeat_port"]
        )
        ipc_server.start()
        logger_mp.info(f"Servidor IPC iniciado en puertos {config['ipc_cmd_port']} (cmd) y {config['ipc_heartbeat_port']} (heartbeat)")
    else:
        # Usar teclado local
        listen_keyboard_thread = threading.Thread(target=listen_keyboard,
                                                kwargs={"on_press": on_press_local, "until": None, "sequential": False},
                                                daemon=True)
        listen_keyboard_thread.start()

    # ---------- 9. Modo motion (si procede) ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config[] en vez de args
    # ------------------------------------------------------------------
    if config.get("motion", False) and config["input_mode"] == "controller":
        loco_wrapper = LocoClientWrapper()
    else:
        motion_switcher = MotionSwitcher()
        status, result = motion_switcher.Enter_Debug_Mode()
        logger_mp.info(f"Modo debug: {'Success' if status == 0 else 'Failed'}")
    # ---------- FIN COPIA -----------

    # ---------- 9b. Modo simulación ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config["sim"] en vez de args.sim; añade rama else para no romper fuera de sim
    # ------------------------------------------------------------------
    if config["sim"]:
        reset_pose_publisher = ChannelPublisher("rt/reset_pose/cmd", String_)
        reset_pose_publisher.Init()
        from teleop.utils.sim_state_topic import start_sim_state_subscribe
        sim_state_subscriber = start_sim_state_subscribe()
    else:
        reset_pose_publisher = None
        sim_state_subscriber = None
    # ---------- FIN COPIA -----------

    # ---------- 10. Preparar grabación (opcional) ----------
    # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
    # CAMBIOS: usa config[] en vez de args
    # ------------------------------------------------------------------
    if config.get("record", False):
        recorder = EpisodeWriter(
            task_dir=os.path.join(config["task_dir"], config["task_name"]),
            task_goal="task goal",
            task_desc="task description",
            task_steps="steps",
            frequency=config["frequency"],
            rerun_log=not config["headless"]
        )
    else:
        recorder = None
    # ---------- FIN COPIA -----------

    # ---------- 11. Bucle principal (bajo consumo hasta START) ----------
    READY.value = True

    # Variables para imágenes (usadas por grabación)
    head_img = None
    left_wrist_img = None
    right_wrist_img = None

    try:
        while True:
            logger_mp.info("----------------------------------------------------------------")
            logger_mp.info("🟢  Presiona [r] o envía comando START para iniciar teleoperación.")
            if recorder is not None:
                logger_mp.info("🟡  Presiona [s] o envía RECORD_TOGGLE para grabar (toggle).")
            else:
                logger_mp.info("🔵  Grabación DESHABILITADA (ejecuta con --record para habilitarla).")
            logger_mp.info("🔴  Presiona [q] o envía STOP para detener y volver a bajo consumo.")
            logger_mp.info("⚠️  IMPORTANTE: Mantén distancia y seguridad.")

            # Esperar señal de START (desde IPC o teclado)
            while not START.value and not STOP.value:
                time.sleep(0.033)

            # STOP durante el modo de espera => salir del programa
            if STOP.value:
                logger_mp.info("Salida solicitada en modo de espera.")
                break

            # Cuando START se activa, detener broadcast y comenzar teleoperación
            broadcaster.stop()
            logger_mp.info("---------------------🚀 INICIANDO TELEOPERACIÓN 🚀-------------------------")
            arm_ctrl.speed_gradual_max()

            if recorder is not None:
                RECORD_READY.value = recorder.is_ready()

            # --------- Bucle principal de teleoperación ---------
            while not STOP.value:
                loop_start = time.time()

                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: recorder is not None en vez de args.record
                # ------------------------------------------------------------------
                if camera_config['head_camera']['enable_zmq']:
                    if recorder is not None:
                        head_img = img_client.get_head_frame()
                if camera_config['left_wrist_camera']['enable_zmq']:
                    if recorder is not None:
                        left_wrist_img = img_client.get_left_wrist_frame()
                if camera_config['right_wrist_camera']['enable_zmq']:
                    if recorder is not None:
                        right_wrist_img = img_client.get_right_wrist_frame()

                if recorder is not None and RECORD_TOGGLE.value:
                    RECORD_TOGGLE.value = False
                    if not RECORD_RUNNING.value:
                        if recorder.create_episode():
                            RECORD_RUNNING.value = True
                        else:
                            logger_mp.error("Failed to create episode. Recording not started.")
                    else:
                        RECORD_RUNNING.value = False
                        recorder.save_episode()
                        if config["sim"]:
                            publish_reset_category(1, reset_pose_publisher)
                # ---------- FIN COPIA -----------

                # 1. Obtener datos de movimiento del wrapper
                tele_data = tv_wrapper.get_tele_data()

                # 2. Control directo de Dex3 (si está activo y en modo controller)
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: usa config[] en vez de args
                # ------------------------------------------------------------------
                if use_dex3 and config["input_mode"] == "controller":
                    left_squeeze = tele_data.left_ctrl_squeezeValue
                    right_squeeze = tele_data.right_ctrl_squeezeValue
                    left_target_closed = left_squeeze > 0.5
                    right_target_closed = right_squeeze > 0.5
                    dt = 1.0 / config["frequency"]
                    step = dt / RAMP_TIME
                    if left_target_closed:
                        progress_left = min(1.0, progress_left + step)
                    else:
                        progress_left = max(0.0, progress_left - step)
                    if right_target_closed:
                        progress_right = min(1.0, progress_right + step)
                    else:
                        progress_right = max(0.0, progress_right - step)
                    left_target = (1 - progress_left) * open_angles[:7] + progress_left * closed_angles[:7]
                    right_target = (1 - progress_right) * open_angles[7:] + progress_right * closed_angles[7:]
                    joint_target = np.concatenate((left_target, right_target))
                    with joint_targets.get_lock():
                        joint_targets[:] = joint_target
                # ---------- FIN COPIA -----------

                # 3. Actualizar arrays de mano (si modo hand)
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: se limita a Dex3 (no hay gripper/inspire/brainco en este script)
                # ------------------------------------------------------------------
                if use_dex3 and config["input_mode"] == "hand":
                    with left_hand_pos_array.get_lock():
                        left_hand_pos_array[:] = tele_data.left_hand_pos.flatten()
                    with right_hand_pos_array.get_lock():
                        right_hand_pos_array[:] = tele_data.right_hand_pos.flatten()
                # ---------- FIN COPIA -----------

                # 4. Señal de datos listos
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: chequeo de None (en el original siempre existe)
                # ------------------------------------------------------------------
                if xr_motion_data_ready is not None:
                    with xr_motion_data_ready.get_lock():
                        xr_motion_data_ready.value = tele_data.motion_data_ready
                # ---------- FIN COPIA -----------

                # 5. Control de movimiento (motion mode) si está activo
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: usa config[] en vez de args
                # ------------------------------------------------------------------
                if config.get("motion", False) and config["input_mode"] == "controller":
                    if tele_data.right_ctrl_aButton:
                        START.value = False
                        STOP.value = True
                    if tele_data.left_ctrl_thumbstick and tele_data.right_ctrl_thumbstick:
                        loco_wrapper.Damp()
                    loco_wrapper.Move(
                        -tele_data.left_ctrl_thumbstickValue[1] * 0.3,
                        -tele_data.left_ctrl_thumbstickValue[0] * 0.3,
                        -tele_data.right_ctrl_thumbstickValue[0] * 0.3
                    )
                # ---------- FIN COPIA -----------

                # 6. IK y control de brazos
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: se añade rama FREEZE (no existía en el original); en el
                #          caso normal, el IK y ctrl_dual_arm son idénticos
                # ------------------------------------------------------------------
                current_lr_arm_q = arm_ctrl.get_current_dual_arm_q()
                current_lr_arm_dq = arm_ctrl.get_current_dual_arm_dq()
                if not FREEZE.value:
                    sol_q, sol_tauff = arm_ik.solve_ik(
                        tele_data.left_wrist_pose,
                        tele_data.right_wrist_pose,
                        current_lr_arm_q,
                        current_lr_arm_dq
                    )
                    arm_ctrl.ctrl_dual_arm(sol_q, sol_tauff)
                else:
                    sol_q = current_lr_arm_q  # Mantener posición
                # ---------- FIN COPIA -----------

                # 7. Grabación (si está activa)
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: recorder is not None en vez de args.record; RECORD_* son Values;
                #          config["sim"] en vez de args.sim; se añade caso dex3+controller
                #          leyendo joint_targets (no existía en el original)
                # ------------------------------------------------------------------
                if recorder is not None:
                    RECORD_READY.value = recorder.is_ready()
                    # dex hand or gripper
                    if use_dex3 and config["input_mode"] == "hand":
                        with dual_hand_data_lock:
                            left_ee_state = dual_hand_state_array[:7]
                            right_ee_state = dual_hand_state_array[-7:]
                            left_hand_action = dual_hand_action_array[:7]
                            right_hand_action = dual_hand_action_array[-7:]
                            current_body_state = []
                            current_body_action = []
                    elif use_dex3 and config["input_mode"] == "controller":
                        with joint_targets.get_lock():
                            jt = list(joint_targets[:])
                        left_ee_state = jt[:7]
                        right_ee_state = jt[-7:]
                        left_hand_action = jt[:7]
                        right_hand_action = jt[-7:]
                        current_body_state = []
                        current_body_action = []
                    else:
                        left_ee_state = []
                        right_ee_state = []
                        left_hand_action = []
                        right_hand_action = []
                        current_body_state = []
                        current_body_action = []

                    # arm state and action
                    left_arm_state  = current_lr_arm_q[:7]
                    right_arm_state = current_lr_arm_q[-7:]
                    left_arm_action = sol_q[:7]
                    right_arm_action = sol_q[-7:]
                    if RECORD_RUNNING.value:
                        colors = {}
                        depths = {}
                        if camera_config['head_camera']['binocular']:
                            if head_img is not None:
                                colors[f"color_{0}"] = head_img.bgr[:, :camera_config['head_camera']['image_shape'][1]//2]
                                colors[f"color_{1}"] = head_img.bgr[:, camera_config['head_camera']['image_shape'][1]//2:]
                            else:
                                logger_mp.warning("Head image is None!")
                            if camera_config['left_wrist_camera']['enable_zmq']:
                                if left_wrist_img is not None:
                                    colors[f"color_{2}"] = left_wrist_img.bgr
                                else:
                                    logger_mp.warning("Left wrist image is None!")
                            if camera_config['right_wrist_camera']['enable_zmq']:
                                if right_wrist_img is not None:
                                    colors[f"color_{3}"] = right_wrist_img.bgr
                                else:
                                    logger_mp.warning("Right wrist image is None!")
                        else:
                            if head_img is not None:
                                colors[f"color_{0}"] = head_img.bgr
                            else:
                                logger_mp.warning("Head image is None!")
                            if camera_config['left_wrist_camera']['enable_zmq']:
                                if left_wrist_img is not None:
                                    colors[f"color_{1}"] = left_wrist_img.bgr
                                else:
                                    logger_mp.warning("Left wrist image is None!")
                            if camera_config['right_wrist_camera']['enable_zmq']:
                                if right_wrist_img is not None:
                                    colors[f"color_{2}"] = right_wrist_img.bgr
                                else:
                                    logger_mp.warning("Right wrist image is None!")
                        states = {
                            "left_arm": {
                                "qpos":   left_arm_state.tolist(),
                                "qvel":   [],
                                "torque": [],
                            },
                            "right_arm": {
                                "qpos":   right_arm_state.tolist(),
                                "qvel":   [],
                                "torque": [],
                            },
                            "left_ee": {
                                "qpos":   left_ee_state,
                                "qvel":   [],
                                "torque": [],
                            },
                            "right_ee": {
                                "qpos":   right_ee_state,
                                "qvel":   [],
                                "torque": [],
                            },
                            "body": {
                                "qpos": current_body_state,
                            },
                        }
                        actions = {
                            "left_arm": {
                                "qpos":   left_arm_action.tolist(),
                                "qvel":   [],
                                "torque": [],
                            },
                            "right_arm": {
                                "qpos":   right_arm_action.tolist(),
                                "qvel":   [],
                                "torque": [],
                            },
                            "left_ee": {
                                "qpos":   left_hand_action,
                                "qvel":   [],
                                "torque": [],
                            },
                            "right_ee": {
                                "qpos":   right_hand_action,
                                "qvel":   [],
                                "torque": [],
                            },
                            "body": {
                                "qpos": current_body_action,
                            },
                        }
                        if config["sim"]:
                            sim_state = sim_state_subscriber.read_data()
                            recorder.add_item(colors=colors, depths=depths, states=states, actions=actions, sim_state=sim_state)
                        else:
                            recorder.add_item(colors=colors, depths=depths, states=states, actions=actions)
                # ---------- FIN COPIA -----------

                # 8. Control de frecuencia
                # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
                # CAMBIOS: N/A
                # ------------------------------------------------------------------
                elapsed = time.time() - loop_start
                sleep_time = max(0, (1.0 / config["frequency"]) - elapsed)
                time.sleep(sleep_time)
                # ---------- FIN COPIA -----------

            # ---------- 12. Detener teleoperación (STOP) ----------
            logger_mp.info("⏹️ Teleoperación detenida. Volviendo a bajo consumo.")
            arm_ctrl.ctrl_dual_arm_go_home()  # Llevar brazos a home

            # Si quedó una grabación a medias, guardarla
            if recorder is not None and RECORD_RUNNING.value:
                RECORD_RUNNING.value = False
                try:
                    recorder.save_episode()
                    logger_mp.info("💾 Episodio en curso guardado al detener.")
                    if config["sim"]:
                        publish_reset_category(1, reset_pose_publisher)
                except Exception as e:
                    logger_mp.error(f"save_episode al detener: {e}")

            # Reactivar broadcast
            broadcaster.start()
            logger_mp.info("Broadcast reactivado. Esperando nueva conexión...")

            # Reiniciar flags para permitir un nuevo ciclo START/STOP
            START.value          = False
            STOP.value           = False
            RECORD_READY.value   = False
            RECORD_RUNNING.value = False
            RECORD_TOGGLE.value  = False

    finally:
        # ---------- Limpieza final (una sola vez, al salir del programa) ----------
        try:
            arm_ctrl.ctrl_dual_arm_go_home()
        except Exception as e:
            logger_mp.error(f"ctrl_dual_arm_go_home: {e}")

        # Cerrar controlador de mano (solo aquí, NO en cada STOP)
        # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
        # CAMBIOS: N/A
        # ------------------------------------------------------------------
        try:
            if hand_ctrl is not None and hasattr(hand_ctrl, 'close'):
                hand_ctrl.close()
        except Exception as e:
            logger_mp.error(f"hand_ctrl.close: {e}")
        # ---------- FIN COPIA -----------

        try:
            broadcaster.stop()
        except Exception:
            pass

        try:
            if ipc_enabled:
                ipc_server.stop()
        except Exception as e:
            logger_mp.error(f"ipc_server.stop: {e}")

        # ---------- SECCION COPIADA DE UNITREE ORIGINAL ----------
        # CAMBIOS: N/A
        # ------------------------------------------------------------------
        try:
            if img_client is not None:
                img_client.close()
        except Exception as e:
            logger_mp.error(f"img_client.close: {e}")

        try:
            tv_wrapper.close()
        except Exception as e:
            logger_mp.error(f"tv_wrapper.close: {e}")

        try:
            if config["sim"]:
                sim_state_subscriber.stop_subscribe()
        except Exception as e:
            logger_mp.error(f"sim_state_subscriber.stop_subscribe: {e}")

        try:
            if recorder is not None:
                recorder.close()
        except Exception as e:
            logger_mp.error(f"recorder.close: {e}")
        # ---------- FIN COPIA -----------

        logger_mp.info("✅ Programa finalizado.")

if __name__ == "__main__":
    main()