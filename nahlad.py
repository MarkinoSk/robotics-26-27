import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np


HOST = "127.0.0.1"
PORT = 8000
WIDTH = 640
HEIGHT = 480
FPS = 70


class VideoServer(ThreadingHTTPServer):
    # Kazdy prehliadac moze citat posledny snimok samostatne.
    daemon_threads = True

    def __init__(self):
        super().__init__((HOST, PORT), VideoHandler)
        self.condition = threading.Condition()
        self.frame = None
        self.sequence = 0
        self.stopping = False


class VideoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            page = b'<!doctype html><title>Kamera</title><img src="/stream" alt="Kamera">'
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif self.path == "/stream":
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            self.stream()
        else:
            self.send_error(404)

    def stream(self):
        sequence = 0
        try:
            while True:
                with self.server.condition:
                    # Cakame na novy snimok alebo na ukoncenie programu.
                    self.server.condition.wait_for(
                        lambda: self.server.sequence != sequence or self.server.stopping
                    )
                    if self.server.stopping:
                        return
                    frame = self.server.frame
                    sequence = self.server.sequence
                self.wfile.write(
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(frame)).encode("ascii")
                    + b"\r\n\r\n"
                    + frame
                    + b"\r\n"
                )
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


def camera_frames(output):
    # rpicam-vid posiela JPEG snimky za sebou; podla znaciek ich rozdelime.
    buffer = bytearray()
    while True:
        chunk = output.read1(65536)
        if not chunk:
            raise RuntimeError("Kamera prestala posielat obraz. Pozri chyby rpicam-vid vyssie.")
        buffer.extend(chunk)
        while True:
            start = buffer.find(b"\xff\xd8")
            if start < 0:
                # Zachovaj posledny bajt pre pripad, ze znacka zacina na hranici citania.
                del buffer[:-1]
                break
            if start:
                del buffer[:start]
            end = buffer.find(b"\xff\xd9", 2)
            if end < 0:
                if len(buffer) > 8 * 1024 * 1024:
                    raise RuntimeError("Neplatny alebo prilis velky snimok z kamery.")
                break
            yield bytes(buffer[: end + 2])
            del buffer[: end + 2]


def start_camera(process_frame):
    # Kamera bezi ako samostatny program a posiela obraz cez svoj vystup.
    command = [
        "rpicam-vid", "--nopreview", "--timeout", "0", "--codec", "mjpeg",
        "--width", str(WIDTH), "--height", str(HEIGHT),
        "--framerate", str(FPS), "--output", "-",
    ]
    with VideoServer() as server:
        camera = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        # Server musi bezat sucasne s citanim obrazkov z kamery.
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        print(f"Nahlad: http://{HOST}:{PORT}  |  Ukoncenie: Ctrl+C", flush=True)
        try:
            for jpeg in camera_frames(camera.stdout):
                frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    raise RuntimeError("Nepodarilo sa dekodovat snimok z kamery.")
                ok, encoded = cv2.imencode(".jpg", process_frame(frame))
                if not ok:
                    raise RuntimeError("Nepodarilo sa zakodovat snimok pre prehliadac.")
                with server.condition:
                    # Novy snimok spristupnime vsetkym pripojenym prehliadacom.
                    server.frame = encoded.tobytes()
                    server.sequence += 1
                    server.condition.notify_all()
        finally:
            with server.condition:
                server.stopping = True
                server.condition.notify_all()
            camera.terminate()
            try:
                camera.wait(timeout=3)
            except subprocess.TimeoutExpired:
                camera.kill()
                camera.wait()
            camera.stdout.close()
            server.shutdown()
            server_thread.join()
