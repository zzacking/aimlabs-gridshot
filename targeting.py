"""Image-only detector and feedback controller. No OS input or screen access."""

from dataclasses import dataclass
from math import atan2, degrees, hypot, pi, radians, tan
from typing import NamedTuple

import cv2
import numpy as np


class Ball(NamedTuple):
    x: float  # offsets in physical pixels, positive right/down
    y: float
    r: float

    @property
    def distance(self):
        return hypot(self.x, self.y)


class Detector:
    def __init__(self, width, height, close=False, nearby=False):
        self.height = height
        # Keep enough room for the outer grid when looking at a corner.
        span = .36 if close else .78 if nearby else None
        self.w = min(width, round((span or 1.48) * height)) & ~1
        self.h = (round(span * height) if span else height) & ~1
        self.left = (width - self.w) // 2
        self.top = (height - self.h) // 2
        self.small = (round(400 * self.w / height), round(400 * self.h / height))
        self.sx = self.w / self.small[0]
        self.sy = self.h / self.small[1]
        self.tiny = None
        self.hsv = np.empty((self.small[1], self.small[0], 3), np.uint8)
        self.mask = np.empty(self.hsv.shape[:2], np.uint8)

    def detect(self, roi):
        # Use the same code for BGRA screen buffers and BGR replay pictures.
        self.tiny = cv2.resize(roi, self.small, dst=self.tiny, interpolation=cv2.INTER_NEAREST)
        cv2.cvtColor(self.tiny, cv2.COLOR_BGR2HSV, dst=self.hsv)
        cv2.inRange(self.hsv, (80, 108, 85), (103, 255, 255), dst=self.mask)
        contours, _ = cv2.findContours(self.mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        balls = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if not (10 <= min(w, h) and max(w, h) <= 72 and 0.78 <= w / h <= 1.28):
                continue
            if x <= 0 or y <= 0 or x+w >= self.small[0] or y+h >= self.small[1]:
                continue
            area = cv2.contourArea(c)
            if not (0.58 < area / (w*h) < 0.86):
                continue
            if 4*pi*area < 0.72 * cv2.arcLength(c, True)**2:
                continue
            balls.append(Ball((x+(w-1)/2)*self.sx - self.w/2,
                              (y+(h-1)/2)*self.sy - self.h/2,
                              (w*self.sx+h*self.sy)/4))
        return sorted(balls, key=lambda b: b.distance)


@dataclass(frozen=True)
class Camera:
    height: int
    vfov: float
    degrees_x: float
    degrees_y: float

    def counts(self, ball):
        focal = self.height / (2 * tan(radians(self.vfov / 2)))
        yaw = degrees(atan2(ball.x, focal))
        pitch = degrees(atan2(ball.y, hypot(focal, ball.x)))
        return round(yaw / self.degrees_x), round(pitch / self.degrees_y)


class Action(NamedTuple):
    kind: str
    dx: int = 0
    dy: int = 0


WAIT = Action("wait")
STOP = Action("stop")
FIRE = Action("fire")


class Controller:
    """One command per observed change. Requires a new picture after moving."""

    def __init__(self, camera, interval_ms=32, *, adaptive=False):
        self.camera = camera
        self.interval = interval_ms / 1000
        self.adaptive = adaptive
        self.retry_clicks = 0
        self.previous_gap = float("inf")
        self.moved_from = None
        self.last_move = self.last_shot = -1.
        self.shot_pending = False
        self.corrections = self.retries = 0
        self.acquired = False

    def step(self, balls, now, fire=True):
        if not balls or len(balls) > 3:
            return WAIT
        target = balls[0]
        if len(balls) >= 2:
            if max(b.r for b in balls) > 1.65 * min(b.r for b in balls):
                return WAIT
            self.acquired = True
        if not self.acquired:
            return WAIT

        if self.shot_pending:
            # Avoid clicking the same ball while the hit is still being rendered.
            if target.distance < target.r:
                timeout = .085 if self.adaptive and self.previous_gap < .100 else .115
                if now - self.last_shot < max(timeout, self.interval):
                    return WAIT
                if self.retries >= 2:
                    return STOP
                self.retries += 1
                # If rapid clicks leave the same ball in place, allow more
                # recovery time between successive targets in this run.
                if self.adaptive and self.previous_gap < .105:
                    self.interval = max(self.interval, min(.105, self.previous_gap + .012))
            else:
                self.retries = 0
            self.shot_pending = False

        if self.moved_from is not None:
            old = self.moved_from
            if hypot(target.x-old.x, target.y-old.y) < 0.18*old.r:
                # Delayed or unsupported mouse input. Never accumulate movements.
                return STOP if now - self.last_move > .25 else WAIT
            self.moved_from = None

        if target.distance <= target.r * .57:
            self.corrections = 0
            if not fire or now-self.last_shot < self.interval:
                return WAIT
            self.previous_gap = now - self.last_shot
            if self.retries:
                self.retry_clicks += 1
            self.last_shot = now
            self.shot_pending = True
            return FIRE

        if self.corrections >= 4 or now - self.last_move < .006:
            return STOP if self.corrections >= 4 else WAIT
        dx, dy = self.camera.counts(target)
        if max(abs(dx), abs(dy)) > 1600 or (dx == dy == 0):
            return STOP
        self.moved_from = target
        self.last_move = now
        self.corrections += 1
        return Action("move", dx, dy)
