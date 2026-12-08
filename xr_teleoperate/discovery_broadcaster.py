import socket, json, time

ROBOT_NAME, TELEOP_CMD_PORT, VIDEO_PORT, BCAST_PORT, INTERVAL = "G1-Robot-01", 9000, 55555, 9999, 0.5

IP_SI_LOCALHOST = "127.0.0.1"
IP_SI_NORMAL = "255.255.255.255"

def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close(); return ip

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
print(f"[Discovery] broadcasting every {INTERVAL}s on UDP:{BCAST_PORT}")
while True:
    payload = json.dumps({"robot_name": ROBOT_NAME, "ip": local_ip(),
                           "teleop_cmd_port": TELEOP_CMD_PORT, "video_port": VIDEO_PORT}).encode()
    sock.sendto(payload, (IP_SI_NORMAL, BCAST_PORT))
    #sock.sendto(payload, (IP_SI_LOCALHOST, BCAST_PORT))
    time.sleep(INTERVAL)
