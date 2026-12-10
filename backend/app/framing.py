"""Face-aware horizontal framing with OpenCV Haar cascades.

Samples frames across a clip, finds the largest face in each, smooths the track
and returns crop keyframes. Falls back to a centered crop when no cascade file
or no face is available. This is single-subject framing, not true multi-speaker
detection."""
from __future__ import annotations

import os
import statistics
from pathlib import Path

import cv2


def find_cascade(custom: str = "") -> str | None:
    names = ["haarcascade_frontalface_default.xml"]
    cands = [custom] if custom else []
    data = getattr(cv2, "data", None)
    if data is not None and getattr(data, "haarcascades", None):
        cands += [os.path.join(data.haarcascades, n) for n in names]
    cands += ["/usr/share/opencv4/haarcascades/" + names[0],
              "/usr/share/opencv/haarcascades/" + names[0]]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def smooth_track(samples: list[tuple[float, float]], deadzone: float = 0.06,
                 max_keys: int = 12) -> list[tuple[float, float]]:
    """samples: [(t, cx_fraction)] -> median-filtered keyframes without jitter."""
    if not samples:
        return []
    xs = [x for _, x in samples]
    med = [statistics.median(xs[max(0, i - 1):i + 2]) for i in range(len(xs))]
    keys = [(samples[0][0], med[0])]
    for (t, _), x in zip(samples[1:], med[1:]):
        if abs(x - keys[-1][1]) > deadzone:
            keys.append((t, x))
    if len(keys) > max_keys:
        step = len(keys) / max_keys
        keys = [keys[int(i * step)] for i in range(max_keys)]
    return keys


def face_track(video: Path, start: float, end: float, cascade_path: str = "",
               samples: int = 10) -> tuple[list[tuple[float, float]], str]:
    """Returns (keyframes [(t_rel, cx_fraction)], note). Empty list = use center."""
    path = find_cascade(cascade_path)
    if not path:
        return [], "Deteksi wajah tidak tersedia (file cascade OpenCV tidak ditemukan); crop di tengah."
    det = cv2.CascadeClassifier(path)
    if det.empty():
        return [], "Cascade wajah gagal dimuat; crop di tengah."
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return [], "Video tidak bisa dibuka untuk deteksi wajah; crop di tengah."
    found: list[tuple[float, float]] = []
    try:
        dur = end - start
        for i in range(samples):
            t = dur * (i + 0.5) / samples
            cap.set(cv2.CAP_PROP_POS_MSEC, (start + t) * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            h, w = frame.shape[:2]
            scale = 480 / w if w > 480 else 1.0
            small = cv2.resize(frame, None, fx=scale, fy=scale) if scale != 1.0 else frame
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            faces = det.detectMultiScale(gray, 1.15, 5, minSize=(30, 30))
            if len(faces):
                x, _, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                found.append((t, (x + fw / 2) / small.shape[1]))
    finally:
        cap.release()
    if len(found) < max(2, samples // 3):
        return [], "Wajah tidak terdeteksi stabil; crop di tengah."
    return smooth_track(found), f"Wajah terdeteksi di {len(found)}/{samples} sampel."
