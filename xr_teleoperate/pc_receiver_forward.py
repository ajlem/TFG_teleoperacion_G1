import socket
import struct
import zmq

# -------------------------------
# TCP server (robot -> PC)
# -------------------------------

HOST = "0.0.0.0"
TCP_PORT = 9999

# -------------------------------
# ZeroMQ publisher (PC -> Unity)
# -------------------------------

ZMQ_ADDRESS = "tcp://*:55555"

# -------------------------------

context = zmq.Context()

publisher = context.socket(zmq.PUB)
publisher.bind(ZMQ_ADDRESS)

print(f"ZMQ publisher listening on {ZMQ_ADDRESS}")

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

server.bind((HOST, TCP_PORT))
server.listen(1)

print("Waiting for robot...")

conn, addr = server.accept()

print(f"Robot connected from {addr}")


def recv_exact(sock, n):
    data = b""

    while len(data) < n:
        packet = sock.recv(n - len(data))

        if not packet:
            return None

        data += packet
    return data


frame_count = 0

try:
    while True:
        header = recv_exact(conn, 4)

        if header is None:
            break

        frame_size = struct.unpack(">I", header)[0]

        jpg = recv_exact(conn, frame_size)

        if jpg is None:
            break

        # Forward JPEG directly
        publisher.send(jpg)

        frame_count += 1

        if frame_count % 100 == 0: # DEBUG cada 100 frames
            print(f"Forwarded {frame_count} frames")

except KeyboardInterrupt:
    pass

finally:
    conn.close()
    server.close()

    publisher.close()
    context.term()