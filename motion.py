"""Measure physical list movement only. Detail text, OCR names and mouse clicks
are deliberately excluded from page identity.
"""

from collections import deque

import cv2
import numpy as np


def stable(a, b):
    if a.shape != b.shape or not a.size:
        return False
    d = cv2.absdiff(a, b)
    if np.mean(d) < 2.5 and np.mean(d > 22) < 0.025:
        return True
    # A pulse of brightness or a foil highlight is not vertical displacement.
    # Compare corresponding regions before searching for matches at other rows.
    h, w = a.shape
    x, y = int(w * 0.04), int(h * 0.03)
    a = a[y : h - y, x : w - x].astype(np.float32)
    b = b[y : h - y, x : w - x].astype(np.float32)
    delta = a - b
    delta -= delta.mean()
    if np.mean(np.abs(delta) > 20) < 0.022 and np.mean(np.abs(delta)) < 4:
        return True
    # Tolerate a few animated tiles but require correspondence throughout the grid.
    if min(h, w) < 30:
        return False
    matched = 0
    for aa, bb in zip(np.array_split(a, 5), np.array_split(b, 5)):
        for left, right in zip(np.array_split(aa, 6, 1), np.array_split(bb, 6, 1)):
            if left.std() < 9 or right.std() < 9:
                continue
            if cv2.matchTemplate(left, right, cv2.TM_CCOEFF_NORMED)[0, 0] > 0.94:
                matched += 1
    return matched >= 27


def shift_pixels(old, new, pitch):
    """Find consensus between strips, rejecting ambiguous and backwards moves."""
    if stable(old, new):
        return 0
    h, w = old.shape
    strip = max(12, int(pitch * 0.55))
    lo, hi = int(w * 0.07), int(w * 0.93)
    hits = []
    for y in [int(h * f) for f in (0.18, 0.30, 0.43, 0.56, 0.69, 0.82)]:
        if y + strip >= h:
            continue
        patch = old[y : y + strip, lo:hi]
        if patch.std() < 12:
            continue
        scores = cv2.matchTemplate(new[:, lo:hi], patch, cv2.TM_CCOEFF_NORMED)[:, 0]
        pos = int(scores.argmax())
        best = float(scores[pos])
        dy = y - pos
        if best < 0.81 or not 2 <= dy <= h - 1.5 * pitch:
            continue
        # A tie (especially a matching row at displacement zero) isn't evidence.
        scores[max(0, pos - 3) : pos + 4] = -1
        if best - float(scores.max()) >= 0.025:
            hits.append(dy)
    if not hits:
        return None
    shift = int(round(float(np.median(hits))))
    if sum(abs(value - shift) <= 3 for value in hits) >= max(2, len(hits) * 0.7):
        return shift
    return None


class PageGuard:
    """Bound both a viewport cycle and a sequence of tiny, unproductive scrolls."""

    def __init__(self):
        self.history = deque(maxlen=16)
        self.idle = 0

    def enter(self, frame):
        small = cv2.resize(frame, (144, 180), interpolation=cv2.INTER_AREA)
        if any(stable(small, previous) for previous in self.history):
            raise RuntimeError("列表回到了已经扫描的画面。已停止重复点击，保留本次记录。")
        self.history.append(small)

    def progress(self, added):
        self.idle = 0 if added else self.idle + 1
        if self.idle >= 5:
            raise RuntimeError("连续 5 屏没有新增卡位，已停止并保留已有结果。")


def same_view_after_resize(before, after):
    """Check corresponding artwork, allowing small template rounding shifts."""

    def normalize(frame):
        small = cv2.resize(frame, (240, 300), interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(small, (5, 5), 1)

    a, b = normalize(before), normalize(after)
    tested = matched = 0
    for y in range(30, 300, 60):
        for x in range(20, 240, 40):
            patch = a[y - 18 : y + 18, x - 13 : x + 13]
            candidate = b[y - 23 : y + 23, x - 16 : x + 16]
            if patch.std() < 6 and candidate.std() < 6:
                continue
            tested += 1
            if min(patch.std(), candidate.std()) >= 5:
                match = cv2.matchTemplate(candidate, patch, cv2.TM_CCOEFF_NORMED)
                matched += int(match.max() >= 0.78)
    return tested >= 2 and matched >= 0.88 * tested
