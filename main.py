"""Aimlabs cyan Gridshot • local practice and read-only replay benchmark."""

import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

from targeting import Camera, Controller, Detector, STOP, WAIT


BASE = Path.home() / "AppData/LocalLow/Statespace/aimlab_tb"


def calibration(guest=False):
    files = (BASE / ("UserDefault" if guest else "Users")).rglob("WindowsPlayer_PlayerSettingsData.json")
    path = max(files, key=lambda p: p.stat().st_mtime, default=None)
    if path is None:
        raise ValueError("找不到 Aimlabs 本机设置，请先启动游戏并保存灵敏度。")
    control = json.loads(path.read_text(encoding="utf-8-sig"))["controlSettings"]
    profile = control["gameProfile"].upper()
    yaw = {"VALORANT": .07, "AIM LAB": .05}.get(profile)
    if not yaw:
        raise ValueError("仅支持 VALORANT 和 Aim Lab 灵敏度配置。")
    if any(control.get(k) for k in ("sensitivityRandomizer", "mouseSmoothingEnabled", "inputYAxisInvert")):
        raise ValueError("请先在练习设置中关闭随机灵敏度、鼠标平滑和 Y 轴反转。")
    x, y = float(control["mouseSensitivityX"]), float(control["mouseSensitivityY"])
    fov = float(control["lookVertFov"])
    if not (0 < x <= 10 and 0 < y <= 10 and 30 < fov < 130):
        raise ValueError("灵敏度或视野值超出支持范围。")
    print(f"Aimlabs / {profile}   灵敏度 {x:.3f} × {y:.3f}   垂直视野 {fov:.2f}°")
    # Calibrated on this machine. The observed first turn covered about 71%
    # of the predicted distance at 1.4. Leave other profiles unchanged.
    if profile == "VALORANT" and abs(x-1.4) < .001 and abs(y-1.4) < .001:
        yaw /= 1.40
    return fov, yaw*x, yaw*y


def benchmark(files):
    samples = 0
    best = None
    for file in files:
        img = cv2.imdecode(np.fromfile(file, np.uint8), cv2.IMREAD_COLOR)
        if img is None or min(img.shape[:2]) < 100:
            continue
        samples += 1
        det = Detector(img.shape[1], img.shape[0])
        roi = img[det.top:det.top+det.h, det.left:det.left+det.w]
        bgra = cv2.cvtColor(roi, cv2.COLOR_BGR2BGRA)
        balls = det.detect(bgra)
        if balls:
            print(file.name, "  球心与半径(px)", [
                (round(b.x+img.shape[1]/2), round(b.y+img.shape[0]/2), round(b.r)) for b in balls])
            if best is None or len(balls) == 3:
                best = det, bgra
    print(f"只读检测完成，共 {samples} 张。未控制鼠标。")
    if best is None:
        print("没找到青色圆球。可将游戏截图拖到 check.cmd 上测试。")
        return
    det, bgra = best
    timings = []
    for i in range(330):
        start = time.perf_counter()
        det.detect(bgra)
        if i >= 30:
            timings.append((time.perf_counter()-start)*1000)
    median, p95 = np.percentile(timings, [50, 95])
    print(f"识别耗时（300 次） 中位数 {median:.3f} ms   P95 {p95:.3f} ms")
    print("仅含图像处理，不含截屏、输入与游戏响应。")


def run_hold(window, key, params, interval, wide, narrow, trial=0, middle=None):
    import windows_io as io
    _, _, x, y, w, h = window
    ctl = Controller(Camera(h, *params), interval, adaptive=True)
    scan, zoom = Detector(w, h), Detector(w, h, close=True)
    nearby = Detector(w, h, nearby=True)
    full_scan = True
    shots = moves = frames = 0
    grabs, detections, offsets, delays = [], [], [], []
    moved_at = None
    start = seen = time.perf_counter()
    until = start + trial if trial else None
    while io.foreground() == window:
        now = time.perf_counter()
        if until is None:
            if io.mode() != key:
                break
        elif now >= until or io.interrupted():
            break
        if now-seen > 1.5 or now-start > 65:
            print("目标丢失或本轮超时，请松开按键。")
            break
        # After a move we only need to verify the crosshair. Keep separate
        # capture buffers so GDI doesn't resize its bitmap on every switch.
        close = ctl.moved_from is not None and now-ctl.last_move < .030
        if close:
            det, screen = zoom, narrow
        elif middle and ctl.acquired and not full_scan:
            det, screen = nearby, middle
        else:
            det, screen = scan, wide
        rect = dict(left=x+det.left, top=y+det.top, width=det.w, height=det.h)
        picture = screen.grab(rect)
        captured = time.perf_counter()
        balls = det.detect(np.asarray(picture))
        frames += 1
        t = time.perf_counter()
        grabs.append((captured-now)*1000)
        detections.append((t-captured)*1000)
        if trial and frames == 1:
            print("开局目标 (dx,dy,r)", [tuple(round(v) for v in b) for b in balls])
        if t-now > .10:
            continue
        if not close:
            full_scan = not balls or len(balls) > 3
        if close and (not balls or balls[0].distance > .57*balls[0].r):
            continue
        if balls and len(balls) <= 3:
            seen = t
        action = ctl.step(balls, t, fire=(key == io.F8))
        if action == STOP:
            print("画面未按预期变化，已停止。请松开按键，检查画面和灵敏度。")
            break
        if action != WAIT:
            if not io.dispatch(action, window, key, until=until):
                break
            if action.kind == "move" and moved_at is None:
                moved_at = time.perf_counter()
            shots += action.kind == "fire"
            moves += action.kind == "move"
            if trial and shots < 4:
                print(round((t-start)*1000), action, tuple(round(v) for v in balls[0]))
        if balls and ctl.acquired and balls[0].distance <= .57*balls[0].r:
            if action.kind == "fire" or (moved_at and key == io.F6):
                offsets.append(balls[0].distance)
                if moved_at is not None:
                    delays.append((t-moved_at)*1000)
                    moved_at = None
    elapsed = max(.001, time.perf_counter()-start)
    print(f"已暂停   {elapsed:.1f} 秒   {frames/elapsed:.0f} 帧/秒   移动 {moves}   发出点击 {shots}（不代表命中）")
    if shots:
        print(f"共 {shots/elapsed:.1f} 次点击/秒，其中同一目标重试 {ctl.retry_clicks} 次，"
              f"结束时最短间隔 {ctl.interval*1000:.0f} ms。请以游戏显示的积分和精准度为准。")
    for name, samples, unit in (("抓帧", grabs, "ms"), ("识别", detections, "ms"),
                                 ("首次移动至对准", delays, "ms"), ("中心偏差", offsets, "px")):
        if samples:
            p50, p95 = np.percentile(samples, [50, 95])
            print(f"{name} n={len(samples)}   中位 {p50:.2f} {unit}   P95 {p95:.2f} {unit}")


def practice(interval, guest=False, trial=0):
    import mss
    import windows_io as io
    io.physical_coordinates()
    if not io.GAME.is_file():
        raise ValueError(f"未找到游戏文件 {io.GAME}。请按 README 设置 AIMLABS_EXE。")
    params = calibration(guest)
    print("仅用于获准的本地练习。自动操作可能违反游戏条款，请勿用于排行榜。")
    if trial:
        import win32api
        print(f"单次测试，轻按 F6 试瞄或 F8 试射，最多 {trial} 秒，F10 停止。", flush=True)
        with mss.MSS() as wide, mss.MSS() as narrow, mss.MSS() as middle:
            deadline = time.perf_counter()+30
            for key in (io.F6, io.F8):
                win32api.GetAsyncKeyState(key)
            while time.perf_counter() < deadline:
                if io.down(io.F10) or io.down(0x1B):
                    return
                for key in (io.F6, io.F8):
                    if win32api.GetAsyncKeyState(key) & 0x8001:
                        window = io.acquire()
                        if not window:
                            print("当前不是前台练习画面或光标可见，取消测试。")
                            return
                        print("画面大小", window[-2:])
                        run_hold(window, key, params, interval, wide, narrow, trial, middle)
                        return
                time.sleep(.001)
            print("等待按键超时，未启动测试。")
        return
    print("请先点击游戏开始，等计时器从 01:00 开始减少。按住 F6 仅瞄准，按住 F8 瞄准并开枪。")
    print(f"松开即停，F10 退出。最快点击间隔 {interval} ms。等待按键中…", flush=True)
    with mss.MSS() as wide, mss.MSS() as narrow, mss.MSS() as middle:
        ready = False
        while not io.down(io.F10):
            if not (io.down(io.F6) or io.down(io.F8)):
                ready = True
            elif ready:
                ready = False
                key = io.mode()
                window = io.acquire() if key else None
                if window:
                    run_hold(window, key, params, interval, wide, narrow, middle=middle)
                else:
                    print("请在 Aimlabs 练习画面中隐藏光标，松开按键后重试。")
            time.sleep(.012)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--practice", action="store_true", help="启用按住操作模式")
    parser.add_argument("--guest", action="store_true", help="使用访客的本地配置")
    parser.add_argument("--trial", type=int, default=0, choices=range(0,11), help="单次测试秒数，0 为按住模式")
    parser.add_argument("--interval", type=int, default=32, help="两次点击的最短间隔，毫秒")
    parser.add_argument("images", type=Path, nargs="*", help="只读检测的截图")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    if args.practice:
        if args.images or not 16 <= args.interval <= 500:
            parser.error("练习模式不接受图片，间隔范围为 16 至 500 ms。")
        practice(args.interval, args.guest, args.trial)
    else:
        benchmark(args.images or sorted((BASE / "ReplayThumbnailsCache").glob("*.png")))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        raise SystemExit(f"已停止，原因是 {exc}")
