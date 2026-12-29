"""[6] QUALITY GATES: reject faces that are too small or too blurred (the *_dim values in DIM light).
In DARK no face is trusted. Anti-spoof later."""
import cv2


def sharpness(aligned) -> float:
    """Measured on the 112 x 112 face, so photos of different sizes can be compared."""
    return float(cv2.Laplacian(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def faults(face_px: int, sharp: float, light: str, limits: dict, min_face_px: int | None = None) -> list[str]:
    """dark | small | blurred. Empty when the face is good enough."""
    if light == "DARK":
        return ["dark"]
    suffix = "_dim" if light == "DIM" else ""
    return (["small"] if face_px < max(min_face_px or 0, limits[f"min_face_px{suffix}"]) else []) + (
        ["blurred"] if sharp < limits[f"min_sharpness{suffix}"] else [])


def problems(face_px: int, sharp: float, light: str, limits: dict, min_face_px: int | None = None) -> list[str]:
    """Why this face must not be used. Empty when it is good enough."""
    smallest = max(min_face_px or 0, limits["min_face_px_dim" if light == "DIM" else "min_face_px"])
    text = {"dark": "The picture is too dark or has too little contrast.", "blurred": "The face is blurred.",
            "small": f"The face is too small: {face_px} pixels, and it needs {smallest}."}
    return [text[fault] for fault in faults(face_px, sharp, light, limits, min_face_px)]
