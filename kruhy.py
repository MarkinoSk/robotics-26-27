import math
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np


HOST = "127.0.0.1"
PORT = 8000
WIDTH = 640
HEIGHT = 480
FPS = 15

# Uprav tieto hodnoty podla velkosti kruhov a osvetlenia.
MIN_RADIUS = 30
MAX_RADIUS = 200
COLOR_VALUES = {"cierna": -2, "cervena": -1, "zlta": 0, "zelena": 1, "modra": 2}
STATES = {0: "nezraneny", 1: "stabilny", 2: "zraneny"}
ANGLES = np.linspace(0, 2 * np.pi, 32, endpoint=False)


def ring_color(hsv, x, y, radius, ring):
    samples = []
    for distance in (0.06, 0.1, 0.14):
        scale = (ring * 0.2 + distance) * radius
        xs = np.rint(x + scale * np.cos(ANGLES)).astype(int)
        ys = np.rint(y + scale * np.sin(ANGLES)).astype(int)
        samples.extend(hsv[ys, xs])

    counts = {name: 0 for name in COLOR_VALUES}
    for h, s, v in samples:
        if v < 70:
            color = "cierna"
        elif s < 90 or v < 90:
            continue
        elif h <= 10 or h >= 170:
            color = "cervena"
        elif 20 <= h <= 38:
            color = "zlta"
        elif 39 <= h <= 90:
            color = "zelena"
        elif 91 <= h <= 135:
            color = "modra"
        else:
            continue
        counts[color] += 1
    color = max(counts, key=counts.get)
    return color if counts[color] >= len(samples) * 0.8 else None


def detect_targets(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 100)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    height, width = frame.shape[:2]
    candidates = []
    for contour in contours:
        (x, y), radius = cv2.minEnclosingCircle(contour)
        perimeter = cv2.arcLength(contour, True)
        if not MIN_RADIUS <= radius <= MAX_RADIUS or not perimeter:
            continue
        if 4 * math.pi * cv2.contourArea(contour) / perimeter**2 < 0.78:
            continue
        x, y, radius = round(x), round(y), round(radius)
        if x - radius < 0 or y - radius < 0 or x + radius >= width or y + radius >= height:
            continue
        candidates.append((x, y, radius))

    targets = []
    for x, y, radius in sorted(candidates, key=lambda candidate: candidate[2], reverse=True):
        if any(math.hypot(x - tx, y - ty) < tr * 0.5 for tx, ty, tr, _ in targets):
            continue
        colors = [ring_color(hsv, x, y, radius, ring) for ring in range(5)]
        if len(set(color for color in colors if color is not None)) < 2:
            continue
        targets.append((x, y, radius, colors))
    return targets


def draw_circles(frame):
    for x, y, radius, colors in detect_targets(frame):
        if None in colors:
            label = "Necitatelny terc"
        else:
            total = sum(COLOR_VALUES[color] for color in colors)
            label = f"{STATES.get(total, 'neplatny terc')} ({total})"
        cv2.circle(frame, (x, y), radius, (0, 255, 0), 2)
        text_y = max(20, y - radius - 8)
        cv2.putText(frame, label, (max(0, x - radius), text_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, label, (max(0, x - radius), text_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 1, cv2.LINE_AA)
        color_text = ", ".join(color if color is not None else "?" for color in colors)
        color_y = min(frame.shape[0] - 5, y + radius + 18)
        cv2.putText(frame, color_text, (max(0, x - radius), color_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, color_text, (max(0, x - radius), color_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1, cv2.LINE_AA)
    return frame


class VideoServer(ThreadingHTTPServer):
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


def main():
    command = [
        "rpicam-vid", "--nopreview", "--timeout", "0", "--codec", "mjpeg",
        "--width", str(WIDTH), "--height", str(HEIGHT),
        "--framerate", str(FPS), "--output", "-",
    ]
    with VideoServer() as server:
        camera = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        print(f"Nahlad: http://{HOST}:{PORT}  |  Ukoncenie: Ctrl+C", flush=True)
        try:
            for jpeg in camera_frames(camera.stdout):
                frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    raise RuntimeError("Nepodarilo sa dekodovat snimok z kamery.")
                ok, encoded = cv2.imencode(".jpg", draw_circles(frame))
                if not ok:
                    raise RuntimeError("Nepodarilo sa zakodovat snimok pre prehliadac.")
                with server.condition:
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


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nUkoncene.")
    except (OSError, RuntimeError) as error:
        print(f"Chyba: {error}", file=sys.stderr)
        sys.exit(1)
