"""Original cartoon fixture, CC0-1.0. This is not a photograph or biometric reference."""

from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    image = np.full((480, 640, 3), 235, dtype=np.uint8)
    cv2.ellipse(image, (320, 250), (120, 160), 0, 0, 360, (180, 200, 220), -1)
    # Hair, eyes, brows, nose and mouth are manually drawn geometric shapes.
    cv2.ellipse(image, (320, 115), (106, 34), 0, 180, 360, (40, 35, 30), -1)
    for x in (275, 365):
        cv2.ellipse(image, (x, 215), (24, 14), 0, 0, 360, (250, 250, 250), -1)
        cv2.circle(image, (x, 215), 9, (35, 35, 35), -1)
        cv2.line(image, (x - 24, 188), (x + 24, 185), (55, 45, 40), 6)
    cv2.line(image, (320, 230), (307, 280), (130, 140, 160), 3)
    cv2.line(image, (307, 280), (330, 280), (130, 140, 160), 3)
    cv2.ellipse(image, (320, 307), (47, 21), 0, 0, 180, (60, 60, 90), 5)
    cv2.imwrite(str(Path(__file__).with_name("synthetic-face.png")), image)


if __name__ == "__main__":
    main()
