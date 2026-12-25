"""[6] QUALITY GATES: reject faces that are too small or too blurred (the *_dim values in DIM light).
In DARK no face is trusted. Anti-spoof later."""
import cv2


def sharpness(aligned) -> float:
    """Measured on the 112 x 112 face, so photos of different sizes can be compared."""
    return float(cv2.Laplacian(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def problems(face_px: int, sharp: float, light: str, limits: dict, min_face_px: int | None = None) -> list[str]:
    """Why this face must not be used. Empty when it is good enough."""
    if light == "DARK":
        return ["The picture is too dark or has too little contrast."]
    suffix = "_dim" if light == "DIM" else ""
    smallest = max(min_face_px or 0, limits[f"min_face_px{suffix}"])
    found = []
    if face_px < smallest:
        found.append(f"The face is too small: {face_px} pixels, and it needs {smallest}.")
    if sharp < limits[f"min_sharpness{suffix}"]:
        found.append("The face is blurred.")
    return found
