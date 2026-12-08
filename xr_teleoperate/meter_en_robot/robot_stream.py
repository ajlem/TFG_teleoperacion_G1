import cv2
import socket
import struct

# ===== Configuration =====
PC_IP = "192.168.123.222" # IP del PC al que el robot hará streaming del video
PORT = 9999
JPEG_QUALITY = 80

# =========================

cap = cv2.VideoCapture("/dev/video4", cv2.CAP_V4L2)

if not cap.isOpened():
    raise RuntimeError("Cannot open /dev/video4")

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

print(f"Connecting to {PC_IP}:{PORT}...")

sock.connect((PC_IP, PORT))

print("Connected!")

encode_param = [
    cv2.IMWRITE_JPEG_QUALITY,
    JPEG_QUALITY
]

try:
    while True:

        ret, frame = cap.read()

        if not ret:
            continue

        ok, encoded = cv2.imencode(".jpg", frame, encode_param)

        if not ok:
            continue

        data = encoded.tobytes()

        # Send 4-byte length followed by JPEG bytes
        sock.sendall(struct.pack(">I", len(data)))
        sock.sendall(data)

except KeyboardInterrupt:
    pass

finally:
    cap.release()
    sock.close()