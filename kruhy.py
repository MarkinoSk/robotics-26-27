import math
import sys

import cv2
import numpy as np

from nahlad import start_camera

# Najmensi a najvacsi polomer terca v pixeloch.
MIN_RADIUS = 30
MAX_RADIUS = 400
COLOR_VALUES = {"cierna": -2, "cervena": -1, "zlta": 0, "zelena": 1, "modra": 2}
STATES = {0: "nezraneny", 1: "stabilny", 2: "zraneny"}
ANGLES = np.linspace(0, 2 * np.pi, 32, endpoint=False)


def pixel_color(h, s, v):
    # HSV: h = farebny odtien, s = sytost, v = jas.
    if v < 70:
        return "cierna"
    if s < 55 or v < 90:
        return None
    if h <= 10 or h >= 165:
        return "cervena"
    if 20 <= h <= 38:
        return "zlta"
    if 39 <= h <= 90:
        return "zelena"
    if 91 <= h <= 135:
        return "modra"
    return None


def ring_color(hsv, x, y, radius, ring):
    # V kazdej vrstve skontrolujeme body po troch kruzniciach.
    samples = []
    for distance in (0.06, 0.1, 0.14):
        distance_from_center = (ring * 0.2 + distance) * radius
        xs = np.rint(x + distance_from_center * np.cos(ANGLES)).astype(int)
        ys = np.rint(y + distance_from_center * np.sin(ANGLES)).astype(int)
        samples.extend(hsv[ys, xs])

    counts = {color: 0 for color in COLOR_VALUES}
    for h, s, v in samples:
        color = pixel_color(h, s, v)
        if color is not None:
            counts[color] += 1

    most_common_color = max(counts, key=counts.get)
    if counts[most_common_color] >= len(samples) * 0.8:
        return most_common_color
    return None


def create_masks(frame, hsv):
    # Maska ukazuje, kde sa nachadza okraj alebo dana farba.
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 100)
    red = cv2.inRange(hsv, (0, 55, 90), (10, 255, 255))
    red |= cv2.inRange(hsv, (165, 55, 90), (179, 255, 255))
    yellow = cv2.inRange(hsv, (20, 55, 90), (38, 255, 255))
    green = cv2.inRange(hsv, (39, 55, 90), (90, 255, 255))
    blue = cv2.inRange(hsv, (91, 55, 90), (135, 255, 255))
    return [edges, red, yellow, green, blue]


def detect_targets(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    masks = create_masks(frame, hsv)
    height, width = frame.shape[:2]
    candidates = []

    # Najprv vyhladame dostatocne kruhove obrysy.
    for index, mask in enumerate(masks):
        if index > 0:
            mask = cv2.morphologyEx(
                mask, cv2.MORPH_OPEN,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
            )
        if index == 0:
            retrieval = cv2.RETR_LIST
        else:
            retrieval = cv2.RETR_EXTERNAL
        contours, _ = cv2.findContours(mask, retrieval, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            (x, y), radius = cv2.minEnclosingCircle(contour)
            perimeter = cv2.arcLength(contour, True)
            if not MIN_RADIUS <= radius <= MAX_RADIUS or not perimeter:
                continue
            circularity = 4 * math.pi * cv2.contourArea(contour) / perimeter**2
            if circularity < 0.78:
                continue
            x, y, radius = round(x), round(y), round(radius)
            if x - radius < 0 or y - radius < 0 or x + radius >= width or y + radius >= height:
                continue
            candidates.append((x, y, radius))

    targets = []
    candidates.sort(key=lambda candidate: candidate[2], reverse=True)

    # Vacsi obrys spracujeme skor, aby sme mensie vrstvy nepovazovali za dalsi terc.
    for x, y, radius in candidates:
        already_found = False
        for target_x, target_y, target_radius, _ in targets:
            distance = math.hypot(x - target_x, y - target_y)
            if distance < target_radius * 0.5:
                already_found = True
                break
        if already_found:
            continue

        colors = []
        for ring in range(5):
            colors.append(ring_color(hsv, x, y, radius, ring))
        known_colors = {color for color in colors if color is not None}
        if len(known_colors) < 2:
            continue
        targets.append((x, y, radius, colors))
    return targets


def draw_text(frame, text, position, size):
    # Cierny podklad zvysuje citatelnost zeleneho textu.
    cv2.putText(frame, text, position, cv2.FONT_HERSHEY_SIMPLEX, size, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, text, position, cv2.FONT_HERSHEY_SIMPLEX, size, (0, 255, 0), 1, cv2.LINE_AA)


def draw_circles(frame):
    for x, y, radius, colors in detect_targets(frame):
        if None in colors:
            label = "Necitatelny terc"
        else:
            total = sum(COLOR_VALUES[color] for color in colors)
            label = f"{STATES.get(total, 'neplatny terc')} ({total})"

        cv2.circle(frame, (x, y), radius, (0, 255, 0), 2)
        text_x = max(0, x - radius)
        label_y = max(20, y - radius - 8)
        draw_text(frame, label, (text_x, label_y), 0.55)

        color_text = ", ".join(color if color is not None else "?" for color in colors)
        color_y = min(frame.shape[0] - 5, y + radius + 18)
        draw_text(frame, color_text, (text_x, color_y), 0.4)
    return frame


def main():
    start_camera(draw_circles)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nUkoncene.")
    except (OSError, RuntimeError) as error:
        print(f"Chyba: {error}", file=sys.stderr)
        sys.exit(1)
