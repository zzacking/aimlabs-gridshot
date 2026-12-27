"""Offline tests only. All paths capable of sending input are mocked."""

import ctypes
from math import radians, tan
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import windows_io as io
import main
from targeting import Action, Ball, Camera, Controller, Detector, FIRE, STOP, WAIT


CAM = Camera(1080, 70.53, .098, .098)
BALLS = [Ball(140, -110, 50), Ball(340, 60, 52)]
CENTER = [Ball(4, 1, 50), BALLS[1]]
WIN = (41, 20, 0, 0, 1920, 1080)
CYAN = (215, 216, 71, 255)


def render(det, coords, radius):
    pixels = np.full((det.h, det.w, 4), 128, np.uint8)
    for x, y in coords:
        cv2.circle(pixels, (round(det.w/2+x), round(det.h/2+y)), radius, CYAN, -1)
    cv2.drawMarker(pixels, (det.w//2, det.h//2), (255, 255, 255, 255), 0, 12, 2)
    return det.detect(pixels)


class VisionTests(unittest.TestCase):
    def test_scales_and_crosshair(self):
        for w, h in [(1280, 720), (1920, 1080), (2560, 1600), (3840, 2160)]:
            det = Detector(w, h)
            balls = render(det, [(0, 0), (.2*h, -.15*h), (-.3*h, .3*h)], round(.058*h))
            self.assertEqual(len(balls), 3)
            self.assertLess(balls[0].distance, 5)
            self.assertAlmostEqual(balls[1].x, .2*h, delta=5)
            self.assertAlmostEqual(balls[1].y, -.15*h, delta=5)
            self.assertEqual(len(render(Detector(w, h, True), [(0, 0)], round(.058*h))), 1)

    def test_ignore_ui_and_noncyan(self):
        det = Detector(1920, 1080)
        p = np.zeros((det.h, det.w, 3), np.uint8)
        cv2.rectangle(p, (120, 20), (240, 140), CYAN, -1)
        cv2.rectangle(p, (300, 50), (900, 80), CYAN, -1)
        cv2.circle(p, (660, 440), 60, (255, 255, 255), -1)
        cv2.circle(p, (50, 320), 6, CYAN, -1)
        self.assertEqual(det.detect(p), [])

    def test_delayed_perspective_feedback(self):
        # Generate new RGB frames after simulated turns. Vary actual gain
        # and FOV independently from the camera values used by the controller.
        rng = np.random.default_rng(451)
        det = Detector(1920, 1080)
        zoom = Detector(1920, 1080, True)
        for _ in range(100):
            ctl = Controller(CAM)
            f = 540/tan(radians(rng.uniform(65, 76)/2))
            gain = rng.uniform(.088, .108)
            yaw, pitch = rng.uniform(-25, 25), rng.uniform(-18, 18)
            for frame in range(5):
                x = f * tan(radians(yaw))
                y = np.hypot(f, x) * tan(radians(pitch))
                coords = [(x, y), (-650, 380)]
                balls = render(zoom, coords, 55) if frame else []
                if not balls or balls[0].distance > balls[0].r*.57:
                    balls = render(det, coords, 55)
                t = 1 + frame*.045
                cmd = ctl.step(balls, t)
                if cmd == FIRE:
                    self.assertLess(np.hypot(x, y), 35)
                    break
                self.assertEqual(cmd.kind, "move")
                self.assertEqual(ctl.step(balls, t+.010), WAIT)
                yaw -= cmd.dx * gain
                pitch -= cmd.dy * gain
            else:
                self.fail("target did not converge")


class ControlTests(unittest.TestCase):
    def test_observed_fast_repeat(self):
        c = Controller(CAM, 32, adaptive=True)
        self.assertEqual(c.step(CENTER, .056), FIRE)
        self.assertEqual(c.step(BALLS, .083).kind, "move")
        self.assertEqual(c.step(CENTER, .102), FIRE)
        self.assertEqual(c.step(CENTER, .150), WAIT)
        self.assertEqual(c.step(CENTER, .195), FIRE)
        self.assertEqual(c.retry_clicks, 1)
        self.assertAlmostEqual(c.interval, .058)
        self.assertEqual(c.step(BALLS, .220).kind, "move")
        self.assertEqual(c.step(CENTER, .243), WAIT)
        self.assertEqual(c.step(CENTER, .260), FIRE)
        self.assertEqual(c.retry_clicks, 1)

    def test_nearby_coordinates_match_full_scan(self):
        for det in (Detector(2560, 1600), Detector(2560, 1600, nearby=True)):
            balls = render(det, [(-356, -194), (-356, -486)], 61)
            self.assertEqual(len(balls), 2)
            self.assertAlmostEqual(balls[0].x, -356, delta=3)
            self.assertAlmostEqual(balls[0].y, -194, delta=3)

    @patch.object(io, "send_input")
    @patch.object(io, "interrupted", return_value=False)
    @patch.object(io, "foreground", return_value=WIN)
    def test_trial_timeout(self, foreground, interrupted, send):
        self.assertFalse(io.dispatch(FIRE, WIN, io.F8, until=0))
        interrupted.return_value = True
        self.assertFalse(io.dispatch(FIRE, WIN, io.F8, until=float('inf')))
        send.assert_not_called()

    @patch.object(io, "send_input")
    @patch.object(io, "foreground", return_value=WIN)
    @patch.object(io, "mode")
    def test_complete_hold(self, mode, foreground, send):
        # Full acquisition -> delayed turn -> center check -> one click -> release.
        fired = []
        mode.side_effect = lambda: 0 if fired else io.F8
        def record(n, events, size):
            if n == 2:
                fired.append(True)
            return n
        send.side_effect = record

        class FakeScreen:
            frames = 0
            def grab(self, rect):
                self.frames += 1
                if self.frames > 10:
                    raise AssertionError("control loop failed to stop")
                h, w = rect["height"], rect["width"]
                p = np.zeros((h, w, 4), np.uint8)
                for x, y in ([(220, 100), (-380, 280)] if self.frames <= 2 else [(0, 0), (-620, 160)]):
                    cv2.circle(p, (w//2+x, h//2+y), 55, CYAN, -1)
                return p
        screen = FakeScreen()
        with patch("builtins.print"):
            main.run_hold(WIN, io.F8, (70.53, .098, .098), 32, screen, screen)
        self.assertEqual([call.args[0] for call in send.call_args_list], [1, 2])

    def test_no_blind_repeats(self):
        c = Controller(CAM)
        self.assertEqual(c.step(BALLS, 1).kind, "move")
        self.assertEqual(c.step(BALLS, 1.02), WAIT)
        self.assertEqual(c.step(BALLS, 1.26), STOP)

    def test_click_cadence_and_ghost(self):
        c = Controller(CAM)
        self.assertEqual(c.step(CENTER, 1), FIRE)
        self.assertEqual(c.step(CENTER, 1.05), WAIT)
        self.assertEqual(c.step(BALLS, 1.06).kind, "move")
        self.assertEqual(c.step(CENTER, 1.07), FIRE)
        self.assertEqual(c.step(CENTER, 1.2), FIRE)
        self.assertEqual(c.step(CENTER, 1.34), FIRE)
        self.assertEqual(c.step(CENTER, 1.5), STOP)

    def test_reject_unexpected_counts_and_hold_fire(self):
        c = Controller(CAM)
        for balls in ([], CENTER[:1], CENTER*2, [Ball(0, 0, 20), BALLS[1]]):
            self.assertEqual(c.step(balls, 1), WAIT)
        self.assertEqual(c.step(CENTER, 1, fire=False), WAIT)
        self.assertEqual(c.step(CENTER, 1.01), FIRE)
        self.assertEqual(c.step(BALLS, 1.02).kind, "move")
        self.assertEqual(c.step(CENTER, 1.03), WAIT)
        self.assertEqual(c.step(CENTER, 1.05), FIRE)

    @patch.object(io, "send_input", return_value=2)
    @patch.object(io, "mode", return_value=io.F8)
    @patch.object(io, "foreground", return_value=WIN)
    def test_input_guard(self, foreground, mode, send):
        self.assertEqual(ctypes.sizeof(io.Input), 40 if ctypes.sizeof(ctypes.c_void_p)==8 else 28)
        self.assertFalse(io.dispatch(FIRE, WIN, io.F6))
        foreground.return_value = None
        self.assertFalse(io.dispatch(FIRE, WIN, io.F8))
        foreground.return_value = WIN
        mode.return_value = 0
        self.assertFalse(io.dispatch(Action("move", 42, 23), WIN, io.F8))
        send.assert_not_called()
        mode.return_value = io.F8
        self.assertTrue(io.dispatch(FIRE, WIN, io.F8))
        self.assertEqual([e.mouse.flags for e in send.call_args.args[1]], [2, 4])

    @patch.object(io, "foreground", return_value=WIN)
    @patch.object(io, "executable", return_value=io.GAME.parent / "else.exe")
    def test_other_apps(self, executable, foreground):
        self.assertIsNone(io.acquire())


if __name__ == "__main__":
    unittest.main()
