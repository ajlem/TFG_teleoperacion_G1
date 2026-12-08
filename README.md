# Teleoperación VR del robot humanoide Unitree G1

Interfaz nativa de teleoperación usando **Unity + OpenXR** para el robot humanoide [Unitree G1](https://www.unitree.com/g1), desarrollada como Trabajo de Fin de Grado del **Grado en Ingeniería Informática** (durante el curso 2025-26).

El proyecto sustituye la capa de captura WebXR del framework oficial [`xr_teleoperate`](https://github.com/unitreerobotics/xr_teleoperate) por una aplicación de realidad virtual propia que envía las poses del operador a un backend en Python. El núcleo matemático de cinemática inversa del robot, validado por Unitree, se aprovecha del framework original y se mantiene sin cambios.

![Unity](https://img.shields.io/badge/Unity-6.3-black?logo=unity)
![OpenXR](https://img.shields.io/badge/OpenXR-1.x-blue)
![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![HMD](https://img.shields.io/badge/HMD-PICO_4_%7C_Meta_Quest_3-lightgrey)

![Robot G1 en el laboratorio](docs/Unitree_G1_lab.jpg)

## Índice

- [Contexto](#contexto)
- [Características](#características)
- [Arquitectura](#arquitectura)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Requisitos](#requisitos)
- [Instalación y puesta en marcha](#instalación-y-puesta-en-marcha)
- [Uso](#uso)
- [Protocolo de comunicación](#protocolo-de-comunicación)
- [Tecnologías](#tecnologías)
- [Limitaciones y trabajo futuro](#limitaciones-y-trabajo-futuro)
- [Licencias](#licencias)
- [Estado del proyecto](#estado-del-proyecto)

## Contexto

La solución oficial de Unitree (`xr_teleoperate`) utiliza `televuer`, un envoltorio sobre [Vuer](https://vuer.ai) que sirve una interfaz WebXR desde el navegador del visor. Funciona, pero en la práctica plantea varios problemas, principalmente:

- hay que generar e instalar un certificado SSL aurofirmado en cada visor VR que se quiera usar
- imposibilidad de uso de las manos dex3 en modo controlador
- el renderizado pasa por la pila WebGL/WebXR del navegador (mayor latencia, principalmente en entornos fuera de laboratorio)
- el inicio y la parada dependen de ejecutar manualmente un script en la terminal (en la práctica, se necesita de otra persona controlando el PC de ejecución)
- la conexión exige conocer y configurar la IP del robot

Este TFG sustituye principalmente la capa de captura y transporte de datos del operador. La aplicación Unity captura las poses con OpenXR y las envía por UDP al PC que ejecuta el backend; a partir de ahí, `xr_teleoperate` sigue haciendo lo mismo que antes: resolver la cinemática inversa, aplicar el retargeting de la mano y publicar los comandos articulares por DDS al robot.

## Características

- **Captura de posición con OpenXR**: cabeza, controladores y 25 articulaciones por mano, con una implementación común para distintos visores.
- **Protocolo binario sobre UDP**: paquetes de longitud fija de **235 bytes** en modo controlador y **3413 bytes** en modo mano.
- **Sustitución transparente de TeleVuer**: la clase propia `UnityTeleVuer` mantiene la misma interfaz que `TeleVuer` (`head_pose`, `left_arm_pose`, `right_arm_pose`, `motion_data_ready`, etc.), por lo que el resto del pipeline que termina llamando a la cinemática inversa no necesita cambios.
- **Control directo de la mano Dex3** con el grip del controlador: apertura y cierre con una rampa suave, **sin retargeting**.
- **Descubrimiento automático del robot** mediante broadcast UDP, con panel de conexión manual como alternativa.
- **Control remoto de la sesión** (START / STOP / REC) desde la aplicación, reutilizando y adaptando el modo original `--ipc` de `xr_teleoperate` sobre TCP.
- **Vídeo del robot en el visor**: captura con OpenCV, envío JPEG por TCP y publicación con ZeroMQ; Unity lo recibe con NetMQ.
- **Passthrough** (*video see-through*) con implementaciones para PICO y Meta Quest.
- **Orquestador único**: `teleoperacion_full.py` arranca el receptor UDP, los controladores, el broadcast y el servidor de comandos con un solo comando.

## Arquitectura

El sistema se organiza en tres bloques principales que se comunican por la red local:

![Arquitectura del sistema: cliente VR en Unity, backend Python y robot G1](docs/arquitectura.png)

Flujo resumido:

1. Unity captura las posiciones de los controladores o las manos (según el modo de uso) y las empaqueta en un mensaje binario de tamaño fijo.
2. El mensaje se envía por UDP al PC que ejecuta el backend (puerto `9000` por defecto).
3. `UnityTeleVuer` desempaqueta el mensaje y `UnityTeleVuerWrapper` transforma las poses al sistema de coordenadas del robot.
4. `xr_teleoperate` resuelve la cinemática inversa y el retargeting, y publica los comandos articulares por DDS.
5. El vídeo sigue el camino inverso: el robot captura con OpenCV, envía JPEG por TCP al PC y este lo republica por ZeroMQ para que la aplicación Unity lo muestre con NetMQ.
6. Los comandos de sesión (inicio, parada y grabación) viajan de la app VR al backend por TCP.

El vídeo en vivo y el control de sesión usan canales independientes, y no está implementada la ejecución automática del canal de vídeo en `teleoperacion_full.py`, de manera que se tiene que ejeciutar manualmente los dos scripts correspondientes para obtener el vídeo de la cámara del robot en la interfaz.

## Estructura del repositorio

```text
.
├── app_unity/                          # Cliente VR (Unity 6.3 + OpenXR)
│   ├── Assets/
│   │   ├── Conectividad/               # TeleopSender, RobotDiscoveryListener,
│   │   │                               # TeleopIPCPanel, ZMQCameraReceiver, ...
│   │   ├── Passthrough/                # Interfaz común + proveedores PICO/Meta/Null
│   │   └── Scenes/EscenaMain.unity     # Escena principal
│   ├── Packages/                       # Paquetes de Unity
│   └── ProjectSettings/
├── xr_teleoperate/                     # Backend Python (base de Unitree + adaptaciones)
│   ├── teleop/
│   │   ├── teleoperacion_full.py       # Orquestador principal
│   │   ├── unity_televuer.py           # Receptor UDP de posiciones
│   │   ├── unity_tv_wrapper.py         # Transformación de coordenadas para IK
│   │   ├── unity_teleop_hand_and_arm.py # Versión previa del entrypoint
│   │   ├── test_direct_joint_controller.py
│   │   ├── robot_control/
│   │   │   ├── robot_hand_unitree_direct.py  # Controlador directo de la Dex3
│   │   │   └── dex-retargeting/              # Submódulo de dex-retargeting
│   │   ├── utils/
│   │   │   ├── hand_poses/             # Ángulos .npy de apertura y cierre
│   │   │   └── ipc.py                  # Servidor/cliente IPC
│   │   ├── controlador.json            # Configuración de ejemplo: modo controlador
│   │   ├── manos.json                  # Configuración de ejemplo: modo manos
│   │   ├── televuer/                   # Submódulo original de Unitree
│   │   └── teleimager/                 # Submódulo original de Unitree
│   ├── discovery_broadcaster.py        # Broadcast de descubrimiento independiente
│   ├── pc_receiver_forward.py          # Puente TCP -> ZeroMQ para el vídeo
│   ├── meter_en_robot/robot_stream.py  # Emisor de vídeo que se ejecuta en el robot G1
│   └── assets/                         # URDF y mallas
└── README.md
```

Los directorios `teleop/televuer/`, `teleop/teleimager/` y `teleop/robot_control/dex-retargeting/` son submódulos del proyecto original de Unitree. Las aportaciones propias se concentran en `teleoperacion_full.py`, `unity_televuer.py`, `unity_tv_wrapper.py`, `unity_teleop_hand_and_arm.py`, `robot_hand_unitree_direct.py`, `test_direct_joint_controller.py`, `discovery_broadcaster.py`, `pc_receiver_forward.py`, `meter_en_robot/robot_stream.py`, `utils/hand_poses/` y los scripts de `app_unity/Assets/Conectividad/` y `app_unity/Assets/Passthrough/`.

## Requisitos

### Hardware

- Robot **Unitree G1 29 DoF EDU** con mano **Dex3-1**.
- Visor compatible con OpenXR. El sistema se probó con **PICO 4** y **Meta Quest 3**.
- PC de control con Ubuntu 22.04 conectado al robot y a la misma red local que el visor.
- Red WiFi local; no se probó/implementó el uso a través de Internet global.

### Software

- **Unity 6.3** (`6000.3.19f1`) con los paquetes OpenXR, XR Interaction Toolkit, XR Hands, AR Foundation y el SDK del fabricante correspondiente. El paquete de PICO (`com.unity.xr.picoxr`) se declara como dependencia Git en `Packages/manifest.json`, así que la primera apertura del proyecto necesita conexión a Internet.
- **Python 3.10** (entorno Conda recomendado).
- [`unitree_sdk2_python`](https://github.com/unitreerobotics/unitree_sdk2_python) y CycloneDDS.
- Una copia funcional de [`xr_teleoperate`](https://github.com/unitreerobotics/xr_teleoperate). Este repositorio parte de ella y añade capas adicionales.

## Instalación y puesta en marcha

### 1. Backend Python

Primero que nada, clona el repositorio con los submódulos (`git clone --recursive <URL_REPO>`).

Luego, crea el entorno e instala las dependencias:

```bash
conda create -n teleop python=3.10 -y
conda activate teleop
pip install -r requirements.txt
pip install -e teleop/televuer
pip install -e teleop/teleimager
pip install -e teleop/robot_control/dex-retargeting
```

Después instala el SDK del robot:

```bash
git clone https://github.com/unitreerobotics/unitree_sdk2_python.git
cd unitree_sdk2_python
pip install -e .
```

Sigue el README de [`unitree_sdk2_python`](https://github.com/unitreerobotics/unitree_sdk2_python) para instalar CycloneDDS y configurar la interfaz de red.

### 2. Cliente Unity

1. Abre `app_unity/` con **Unity 6.3** (`6000.3.19f1`).
2. Comprueba que las DLL de NetMQ están disponibles en `Assets/Packages/`. Si faltan, restaura los paquetes con **NuGetForUnity** a partir de `Assets/packages.config`.
3. En **XR Plug-in Management**, para Android:
   - PICO 4: activa **PICO XR** y deja definido el símbolo `PICO_XR` (en principio viene ya configurado por defecto).
   - Meta Quest 3: activa **OpenXR** y el proveedor **Meta OpenXR**, y cambia el símbolo `PICO_XR` por `META_XR` en *Player Settings > Scripting Define Symbols*.
   - Para Meta Quest 3, usa **Vulkan** como API gráfica y activa la característica **Camera (Passthrough)** de OpenXR. La implementación de Meta también espera una **AR Session** en la escena y un **AR Camera Manager** en la cámara principal (aunque se debería añadir automáticamente si no existe, al hacer el cambio de proveedor a Meta Quest).
4. Abre la escena `Assets/Scenes/EscenaMain.unity`.
5. Compila el APK para Android e instálalo en el visor:

```bash
adb install -r <ruta_del_apk_en_tu_ordenador>
```

### 3. Vídeo desde el robot

El emisor que se ejecuta en el G1 está en `xr_teleoperate/meter_en_robot/robot_stream.py`. Antes de lanzarlo, conviene confirmar las constantes del principio:

```python
PC_IP = "192.168.123.222"   # IP del PC de control
PORT = 9999   # Si se usa otro puerto, cambiar
cap = cv2.VideoCapture("/dev/video4", cv2.CAP_V4L2)   # Si el stream de video es en otro /dev/videoX, cambiar 'X' por el número correspondiente
```

En el PC de control, inicia primero el receptor de vídeo:

```bash
python pc_receiver_forward.py
```

Y después, en el robot, ejecutar (habiendo hecho cd previo al directorio del robot donde lo hayas ubicado):

```bash
python robot_stream.py
```

Tal como viene programado, el receptor escucha el flujo TCP en el puerto `9999` y lo republica por ZeroMQ en `tcp://*:55555`, que es la dirección que consume `ZMQCameraReceiver` en Unity.

El orquestador también inicializa `ImageClient` de **teleimager** para obtener la configuración de las cámaras y grabar episodios. Si no usas teleimager, tendrás que adaptar esa parte de `teleoperacion_full.py` o mantener un servidor compatible en `img_server_ip:60000`.

### 4. Arranque de la teleoperación

Modo interactivo (pregunta por consola el modo de entrada, la velocidad, el nombre del robot, etc.):

```bash
cd xr_teleoperate/teleop
python teleoperacion_full.py --ipc
```

Modo automático con uno de los JSON pre-configurados de ejemplo:

```bash
python teleoperacion_full.py --auto --config controlador.json
python teleoperacion_full.py --auto --config manos.json
```

Algunas observaciones y detalles a tener en cuenta:

- En modo interactivo, `--ipc` es necesario para controlar START/STOP/REC desde Unity. Sin ese flag, la sesión se controla con las teclas `r` (iniciar), `s` (grabar) y `q` (parar) en la terminal.
- En modo `--auto`, el servidor IPC se activa siempre, aunque el JSON tenga `"ipc": false`.
- Los JSON de ejemplo usan `"sim": true` y `"network_interface": "lo"`. Para el robot real, cambia `sim` a `false` y pon la interfaz de red correcta.
- El modo de entrada del backend (`hand` o `controller`) debe coincidir con el que detecta Unity. Si no coinciden, `UnityTeleVuer` descarta los paquetes y avisa por consola.
- El propio orquestador anuncia el robot por broadcast. `discovery_broadcaster.py` es una alternativa para lanzar el anuncio por separado, y es un archivo *legacy* de como se usaba el modo de descubrimiento automático antes de disponer del script de orquestación completo.

### Parámetros de configuración

Los archivos `controlador.json` y `manos.json` son plantillas. Los campos principales de `DEFAULT_CONFIG` son:

| Campo | Descripción |
|---|---|
| `input_mode` | `hand` o `controller`. Debe coincidir con el modo de Unity. |
| `use_dex3` | Activa el control de la mano Dex3. |
| `arm_type` | `G1_29` o `G1_23` (el 23DoF no está verificado en robot real, solo el 29DoF) |
| `velocity_limit` | Límite de velocidad articular en rad/s (se recomienda dejarlo por defecto: 20) |
| `robot_name` | Nombre personalizado que aparece en el panel de descubrimiento. |
| `cmd_port` | Puerto UDP de las poses |
| `video_port` | Puerto de vídeo que se anuncia por broadcast |
| `broadcast_port` | Puerto UDP del descubrimiento |
| `ipc_cmd_port` / `ipc_heartbeat_port` | Puertos TCP del canal adpatado de IPC. |
| `frequency` | Frecuencia del bucle de control, en Hz |
| `sim` | Modo simulación: usa el dominio DDS 1 y los topics de IsaacSim. |
| `motion` | Habilita el control de locomoción (no llegó a funcionar en el robot real). |
| `record` | Habilita la grabación de episodios. |
| `task_dir` / `task_name` | Directorio donde guardar y nombre de la tarea grabada en modo `record`. |
| `img_server_ip` | IP del servidor de teleimager para la configuración de cámaras. |
| `ipc` | Activa el servidor IPC (en `--auto` se activa siempre). |
| `network_interface` | Interfaz de red para DDS; `null` usa la interfaz por defecto. |
| `headless` | Desactiva la visualización con rerun. |

## Uso

1. Ejecuta el backend en el PC de control.
2. Abre la aplicación en el visor. El panel de **descubrimiento automático** mostrará los robots detectados en la red; pulsa *Conectar* en el deseado.
3. Si el broadcast no está disponible, usa el **panel de conexión manual**: introduce la IP, el puerto de teleoperación, el puerto de vídeo y la frecuencia de envío.
4. Una vez conectado, aparecen el panel de vídeo y los controles de sesión:
   - **START / STOP**: inicia o detiene el envío de comandos al robot.
   - **REC / STOP REC**: activa o desactiva la grabación de episodios (si el backend se lanzó con grabación habilitada).
   - **QUIT**: envía STOP y detiene la teleoperación; la aplicación del visor sigue abierta.
5. El botón de **passthrough** cambia entre la vista virtual y la imagen de la cámara frontal del visor.

La conexión manual rellena también los campos que usa el panel IPC, de modo que los comandos de sesión se envían siempre a la IP del robot conectado.

## Protocolo de comunicación

Cada paquete UDP contiene la información de un único fotograma. El primer byte indica el modo:

- `0x00`: modo controlador.
- `0x01`: modo mano.

### Modo controlador (235 bytes)

| Offset | Campo | Tamaño | Contenido |
|---:|---|---:|---|
| 0 | `mode` | 1 | `0x00` |
| 1 | `head_pose` | 64 | Matriz 4x4 de la cabeza |
| 65 | `left_arm_pose` | 64 | Matriz 4x4 de la muñeca izquierda |
| 129 | `right_arm_pose` | 64 | Matriz 4x4 de la muñeca derecha |
| 193 | `left_ctrl_state` | 21 | Estado del controlador izquierdo |
| 214 | `right_ctrl_state` | 21 | Estado del controlador derecho |

Estado de un controlador (21 bytes): `trigger` (bool), `triggerValue` (float), `squeeze` (bool), `squeezeValue` (float), `thumbstick` (bool), `thumbstickX` (float), `thumbstickY` (float), `aButton` (bool), `bButton` (bool).

### Modo mano (3413 bytes)

| Offset | Campo | Tamaño | Contenido |
|---:|---|---:|---|
| 0 | `mode` | 1 | `0x01` |
| 1 | `head_pose` | 64 | Matriz 4x4 de la cabeza |
| 65 | `left_arm_pose` | 64 | Matriz 4x4 de la muñeca izquierda |
| 129 | `right_arm_pose` | 64 | Matriz 4x4 de la muñeca derecha |
| 193 | `left_hand_joints` | 1600 | 25 matrices 4x4 |
| 1793 | `right_hand_joints` | 1600 | 25 matrices 4x4 |
| 3393 | `left_hand_state` | 10 | Estado de la mano izquierda |
| 3403 | `right_hand_state` | 10 | Estado de la mano derecha |

Las 25 articulaciones siguen el orden de `XRHandJointID`/WebXR (`Wrist`, `ThumbMetacarpal`, ..., `LittleTip`). El estado de cada mano se compone de `pinch` (bool), `pinchValue` (float, en centímetros), `squeeze` (bool) y `squeezeValue` (float).

Las matrices se envían en formato **column-major**, igual que OpenXR y Vuer. En el emisor se aplica la conversión de Unity (left-handed) a OpenXR (right-handed): se invierte la coordenada Z y se refleja el cuaternión en X e Y.

### Puertos por defecto

| Función | Protocolo | Puerto |
|---|---|---:|
| Poses Unity -> backend | UDP | `9000` |
| Descubrimiento de robots | UDP broadcast | `9999` |
| Comandos IPC | TCP / ZeroMQ REQ-REP | `5560` |
| Heartbeat IPC | TCP / ZeroMQ PUB-SUB | `5561` |
| Vídeo ZeroMQ | TCP / ZeroMQ PUB-SUB | `55555` |
| Vídeo robot -> PC | TCP | `9999` |
| Configuración de teleimager | TCP | `60000` |
| Batería (opcional) | UDP | `5577` |

El puerto `9999` se usa tanto en UDP (descubrimiento) como en TCP (vídeo); al ser protocolos distintos, no entran en conflicto.

## Tecnologías

- **Unity 6.3**, **OpenXR Plugin**, **XR Interaction Toolkit** y **XR Hands** para el cliente VR.
- **NetMQ** (binding .NET de ZeroMQ) para la recepción de vídeo y el canal IPC.
- **Python 3.10**, **NumPy** y **OpenCV** en el backend y en el emisor de vídeo.
- **ZeroMQ** para la publicación de vídeo y el control de sesión.
- **UDP** con sockets nativos para las poses.
- **Unitree SDK2 (Python)** y **CycloneDDS** para la comunicación con el robot.
- **`xr_teleoperate`** como base del pipeline de cinemática inversa y retargeting; **dex-retargeting** (DexPilot) para la mano.
- **PICO Unity Integration SDK** y **Meta OpenXR + AR Foundation** para el passthrough.

## Limitaciones y trabajo futuro

- **Realimentación visual**: se usó una imagen plana del stream de vídeo, sin buena percepción de profundidad. Se propone incorporar una cámara estéreo o RGB-D y permitir mover la cabeza del robot.
- **Latencia**: no se realizó una medición instrumental extremo a extremo ni una comparación formal con la solución WebXR. Sería lo suyo cuantificarla y probarla con entornos ajenos a laboratorio/localhost (*por ejemplo, teleoperación en remoto con condiciones de red desfavorables*).
- **Mano Dex3**: el control por grip del controlador es limitado y discreto (abrir/cerrar con rampa).
- **Portabilidad**: validada en PICO 4 y Meta Quest 3. Seríua conveniente probar otros HMD OpenXR y adaptar el passthrough según sea necesario.
- **Red local**: el sistema está pensado para una LAN de confianza. No incluye cifrado ni autenticación; serían necesarios para un despliegue fuera del laboratorio.
- **Dependencia de teleimager**: el orquestador sigue usando `ImageClient` para obtener la configuración de cámaras y grabar episodios, aunque el vídeo en vivo para Unity use la ruta ligera OpenCV + TCP + ZeroMQ.

## Licencias
El código reutiliza componentes de Unitree Robotics y de terceros, que conservan sus licencias originales (consultar en sus respectivos repositorios):
- `xr_teleoperate`
- `teleop/televuer`
- `teleop/teleimager`
- `teleop/robot_control/dex-retargeting`
- `unitree_sdk2_python`

## Estado del proyecto

Este repositorio se publica como **snapshot** del código y trabajo defendido en septiembre de 2026. No hay un plan de mantenimiento activo, pero los *issues* con dudas de instalación o reproducción son bienvenidos y se responderán en la medida de lo posible.

Algunos valores del código están pensados para el laboratorio (IPs, `DEBUG_VERBOSE`, el robot de prueba del panel de descubrimiento, etc). Es recomendable (o más bien, necesario) revisar antes de desplegar el sistema en otro entorno.