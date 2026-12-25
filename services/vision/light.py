"""[2] LIGHT CHECK: mean brightness + contrast of each frame -> BRIGHT / DIM / DARK using the
light.* cut-offs. Picks which thresholds the later stages use; stored with every face."""
import cv2


def light_level(image, limits: dict) -> str:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mean, contrast = float(gray.mean()), float(gray.std())
    if mean <= limits["dark_max"] or contrast < limits["contrast_min"]:
        return "DARK"
    return "BRIGHT" if mean >= limits["bright_min"] else "DIM"
