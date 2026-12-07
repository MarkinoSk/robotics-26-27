import unittest

import cv2
import numpy as np

import kruhy


COLORS = {
    "cierna": (0, 0, 0),
    "cervena": (0, 0, 255),
    "zlta": (0, 255, 255),
    "zelena": (0, 180, 0),
    "modra": (255, 120, 0),
    "biela": (255, 255, 255),
}


def target_image(colors):
    frame = np.full((300, 300, 3), 255, dtype=np.uint8)
    for i in range(4, -1, -1):
        cv2.circle(frame, (150, 150), (i + 1) * 18, COLORS[colors[i]], -1)
    return frame


class TargetTests(unittest.TestCase):
    def test_scoring_and_repeated_rings(self):
        cases = [
            (["zlta", "modra", "cervena", "cierna", "zelena"], 0),
            (["zlta", "modra", "cervena", "cierna", "modra"], 1),
            (["zlta", "modra", "zlta", "cierna", "modra"], 2),
            (["modra", "zlta", "cierna", "cierna", "cierna"], -4),
        ]
        for colors, expected in cases:
            with self.subTest(colors=colors):
                targets = kruhy.detect_targets(target_image(colors))
                self.assertEqual(len(targets), 1)
                self.assertEqual(targets[0][3], colors)
                self.assertEqual(sum(kruhy.COLOR_VALUES[c] for c in colors), expected)

    def test_unrecognized_color_is_not_scored(self):
        colors = ["zlta", "modra", "biela", "cierna", "zelena"]
        targets = kruhy.detect_targets(target_image(colors))
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0][3], ["zlta", "modra", None, "cierna", "zelena"])

    def test_blank_image_has_no_targets(self):
        frame = np.full((300, 300, 3), 255, dtype=np.uint8)
        self.assertEqual(kruhy.detect_targets(frame), [])


if __name__ == "__main__":
    unittest.main()
