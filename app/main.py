"""
SmartSOP Application Entry Point
──────────────────────────────────
应用编排层：视频循环 + 感知调用 + 事件驱动状态机 + 可视化。

Usage:
    python -m app.main --video <video_path>
    python -m app.main --no-roi --device auto
    python -m app.main --sop-model models/detection/yolo12s-sop.pt

Controls:
    - First frame: drag mouse to select ROI
    - Enter / Space: confirm ROI and start detection
    - r: reset ROI selection
    - p: pause / resume playback
    - Mouse wheel: zoom in / zoom out
    - q / Esc: quit
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import torch

# ── AI 感知层 ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-engine"))
from perception import PerceptionPipeline, SOPPerceptionPipeline
from utils import compute_rod_motion

# ── 后端 ─────────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import (
    SOPState, SOPStateMachine, RulesEngine,
    SafetyEvent, RodMotionEvent, EventBus, Settings,
    SOPDetectionEvent, HandInteractionEvent,
)

# ── 可视化 ───────────────────────────────────────────────────────────────────
from .visualizer import (
    draw_detections, draw_safety_overlay, draw_state_overlay,
    draw_hud, draw_roi_overlay,
)

# ── 默认路径 ─────────────────────────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VIDEO = (
    _PROJECT_ROOT / "storage" / "video" / "processing"
    / "12号检修工作台_小部件检修线_20260624100634_20260624104153_323199-00.11.18.965-00.19.38.532-step123.mp4"
)
DEFAULT_DET_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-rod.pt")
DEFAULT_SAFETY_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-safety.pt")
DEFAULT_SOP_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-sop.pt")


# ── 辅助函数 ──────────────────────────────────────────────────────────────────

def _point_to_bbox_dist(px: float, py: float, bbox: list) -> float:
    x1, y1, x2, y2 = bbox[:4]
    cx = max(x1, min(px, x2))
    cy = max(y1, min(py, y2))
    return float(((px - cx) ** 2 + (py - cy) ** 2) ** 0.5)


def _compute_hand_detergent_distance(person_keypoints, sop_detections):
    detergents = [d for d in sop_detections if d["class_name"] == "detergent"]
    if not detergents:
        return float("inf"), [], []
    det_bbox = detergents[0]["bbox"]
    min_dist = float("inf")
    best_kpts = []
    for track_id, kpts in person_keypoints.items():
        if kpts is None or not hasattr(kpts, "__len__") or len(kpts) < 17:
            continue
        for wrist_idx in [9, 10]:
            kp = kpts[wrist_idx]
            if kp[2] > 0.3:
                dist = _point_to_bbox_dist(kp[0], kp[1], det_bbox)
                if dist < min_dist:
                    min_dist = dist
                    best_kpts = [[float(kp[0]), float(kp[1]), float(kp[2])]]
    return min_dist, best_kpts, det_bbox


# ── 颜色/缩放 ─────────────────────────────────────────────────────────────────
COLOR_ROI = (0, 255, 255)
COLOR_TEXT = (255, 255, 255)
COLOR_BG = (0, 0, 0)
ZOOM_STEP = 0.15
ZOOM_MIN = 0.3
ZOOM_MAX = 3.0

_zoom_state = {"zoom": 1.0, "window": "", "video_w": 0, "video_h": 0, "screen_w": 1920, "screen_h": 1080}


def _on_mouse(event, x, y, flags, param):
    if event == cv2.EVENT_MOUSEWHEEL:
        delta = flags >> 16
        old_zoom = _zoom_state["zoom"]
        if delta > 0:
            _zoom_state["zoom"] = min(old_zoom + ZOOM_STEP, ZOOM_MAX)
        else:
            _zoom_state["zoom"] = max(old_zoom - ZOOM_STEP, ZOOM_MIN)
        new_zoom = _zoom_state["zoom"]
        if new_zoom != old_zoom:
            vw, vh = _zoom_state["video_w"], _zoom_state["video_h"]
            sw, sh = _zoom_state["screen_w"] - 80, _zoom_state["screen_h"] - 120
            cv2.resizeWindow(_zoom_state["window"], min(max(int(vw * new_zoom), 320), sw), min(max(int(vh * new_zoom), 240), sh))


def detect_device(preference: str = "gpu") -> str:
    print("\n[INFO] --- 计算设备检测 ---")
    print(f"  PyTorch: {torch.__version__}  CUDA: {'Yes' if torch.cuda.is_available() else 'No'}")
    if torch.cuda.is_available():
        for i in range(torch.cuda.device_count()):
            print(f"    [{i}] {torch.cuda.get_device_name(i)}")
    if not torch.cuda.is_available():
        print("[ERROR] GPU not available!"); sys.exit(1)
    if preference == "cpu":
        print("[ERROR] CPU disabled!"); sys.exit(1)
    return "0" if preference in ("gpu", "auto") else preference


def select_roi(frame, video_w, video_h, window_name):
    state = {"drawing": False, "x0": 0, "y0": 0, "x1": 0, "y1": 0, "done": False}
    def _m(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN: state["drawing"] = True; state["x0"] = state["x1"] = x; state["y0"] = state["y1"] = y
        elif event == cv2.EVENT_MOUSEMOVE and state["drawing"]: state["x1"] = x; state["y1"] = y
        elif event == cv2.EVENT_LBUTTONUP: state["drawing"] = False; state["x1"] = x; state["y1"] = y
    cv2.setMouseCallback(window_name, _m)
    while True:
        display = frame.copy()
        h, w = display.shape[:2]
        overlay = display.copy(); cv2.rectangle(overlay, (0, 0), (w, 50), COLOR_BG, -1); cv2.addWeighted(overlay, 0.6, display, 0.4, 0, display)
        cv2.putText(display, "Drag=ROI | Enter=Confirm | r=Reset | q/Esc=Skip", (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, COLOR_ROI, 2)
        x0, y0, x1, y1 = state["x0"], state["y0"], state["x1"], state["y1"]
        if x0 != x1 or y0 != y1: cv2.rectangle(display, (min(x0, x1), min(y0, y1)), (max(x0, x1), max(y0, y1)), COLOR_ROI, 2)
        cv2.imshow(window_name, display)
        key = cv2.waitKey(30) & 0xFF
        if key == 13:
            rw, rh = abs(x1 - x0), abs(y1 - y0)
            if rw > 5 and rh > 5: state["done"] = True; break
        elif key == ord("r"): state = {"drawing": False, "x0": 0, "y0": 0, "x1": 0, "y1": 0, "done": False}
        elif key in (ord("q"), 27): break
    cv2.setMouseCallback(window_name, lambda *a: None)
    if not state["done"]: return None
    return min(state["x0"], state["x1"]), min(state["y0"], state["y1"]), abs(state["x1"] - state["x0"]), abs(state["y1"] - state["y0"])


def print_frame_status(perception_result, sop_state, frame_no, timestamp):
    for rod in perception_result.rods:
        print(f"\n[Frame {frame_no:05d} | {timestamp:.2f}s] Rod ID:{rod['track_id']} conf={rod['conf']:.2f} orient={rod['orientation']} STATE={sop_state.value}")


def parse_args():
    p = argparse.ArgumentParser(description="SmartSOP - YOLO + RTMPose + ByteTrack + SOP State Machine")
    p.add_argument("--video", type=str, default=str(DEFAULT_VIDEO))
    p.add_argument("--det-model", type=str, default=DEFAULT_DET_MODEL)
    p.add_argument("--rtmpose-model", type=str, default=None)
    p.add_argument("--safety-model", type=str, default=DEFAULT_SAFETY_MODEL)
    p.add_argument("--sop-model", type=str, default=None, help="YOLO SOP model (enables dual-model mode)")
    p.add_argument("--no-safety", action="store_true")
    p.add_argument("--conf", type=float, default=0.3)
    p.add_argument("--draw-roi", action="store_true")
    p.add_argument("--roi", type=int, nargs=4, default=[556, 355, 1635, 1119], metavar=("X", "Y", "W", "H"))
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--device", type=str, default="gpu")
    p.add_argument("--track-buffer", type=int, default=30)
    p.add_argument("--skip-frames", type=int, default=5)
    p.add_argument("--pose-skip-frames", type=int, default=3)
    return p.parse_args()


def run(args):
    video_path = Path(args.video)
    if not video_path.exists(): print(f"[ERROR] Video not found: {video_path}"); sys.exit(1)

    device = detect_device(args.device)
    gpu_idx = int(device)
    device_name = torch.cuda.get_device_name(gpu_idx)

    print(f"\n{'=' * 60}\n  Perception Pipeline + SOP State Machine\n{'=' * 60}\n")

    use_sop_mode = args.sop_model is not None

    if use_sop_mode:
        print("[INFO] Dual-model SOP mode enabled")
        perception = SOPPerceptionPipeline(
            safety_model=None if args.no_safety else args.safety_model,
            sop_model=args.sop_model, rtmpose_model=args.rtmpose_model,
            conf_threshold=args.conf, device=device, track_buffer=args.track_buffer,
        )
    else:
        perception = PerceptionPipeline(
            det_model=args.det_model, rtmpose_model=args.rtmpose_model,
            safety_model=None if args.no_safety else args.safety_model,
            conf_threshold=args.conf, device=device, track_buffer=args.track_buffer,
        )

    settings = Settings.from_yaml()
    state_machine = SOPStateMachine(settings=settings)
    rules_engine = RulesEngine()
    event_bus = EventBus()
    event_bus.register_state_machine(state_machine)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened(): print(f"[ERROR] Cannot open video: {video_path}"); sys.exit(1)

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"\n[INFO] Video: {width}x{height}, {total_frames} frames, {fps_video:.1f} FPS")

    ret, first_frame = cap.read()
    if not ret: print("[ERROR] Cannot read first frame"); sys.exit(1)

    cv2.destroyAllWindows()
    window_name = "SmartSOP"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.waitKey(1)

    import ctypes
    try: user32 = ctypes.windll.user32; screen_w, screen_h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except Exception: screen_w, screen_h = 1920, 1080

    scale = min((screen_w - 80) / width, (screen_h - 120) / height, 1.0)
    init_w, init_h = int(width * scale), int(height * scale)
    cv2.resizeWindow(window_name, init_w, init_h)
    cv2.moveWindow(window_name, (screen_w - init_w) // 2, (screen_h - init_h) // 2)

    default_roi = tuple(args.roi)
    roi: Optional[tuple[int, int, int, int]] = default_roi
    if args.draw_roi:
        print("[INFO] --draw-roi enabled, draw ROI on window...")
        selected_roi = select_roi(first_frame, width, height, window_name)
        if selected_roi is not None: roi = selected_roi

    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    cv2.setMouseCallback(window_name, _on_mouse)
    cv2.imshow(window_name, first_frame)
    cv2.waitKey(1)

    _zoom_state.update({"window": window_name, "video_w": width, "video_h": height, "zoom": 1.0, "screen_w": screen_w, "screen_h": screen_h})

    paused = False; frame_no = 0; t_prev = time.time(); skip_frames = args.skip_frames
    pose_skip_frames = args.pose_skip_frames; detect_count = 0; prev_rod_bbox = None

    print(f"\n[INFO] Starting detection (skip={skip_frames}, pose_skip={pose_skip_frames})\n{'=' * 60}")

    try:
        while True:
            if not paused:
                ret, frame = cap.read()
                if not ret: print(f"\n[INFO] Video finished ({frame_no} frames)"); break
                frame_no += 1

            perception_result = None
            if frame_no % skip_frames == 1 or paused:
                detect_count += 1
                run_pose = (detect_count % pose_skip_frames == 1)
                perception_result = perception.process_frame(frame, roi=roi, imgsz=args.imgsz, run_pose=run_pose)

                # S0: 劳保事件
                if perception_result.safety_detections:
                    event_bus.publish_safety(SafetyEvent(frame_id=frame_no, detections=perception_result.safety_detections))

                # S1/S3: SOP 检测事件
                if use_sop_mode and perception_result.sop_detections:
                    event_bus.publish_sop_detection(SOPDetectionEvent(
                        frame_id=frame_no, timestamp=frame_no / fps_video, detections=perception_result.sop_detections))

                    # S2: 手-清洁剂交互事件
                    if perception_result.person_keypoints:
                        dist, hand_kpts, det_bbox = _compute_hand_detergent_distance(
                            perception_result.person_keypoints, perception_result.sop_detections)
                        if dist < float("inf"):
                            event_bus.publish_hand_interaction(HandInteractionEvent(
                                frame_id=frame_no, timestamp=frame_no / fps_video,
                                hand_keypoints=hand_kpts, target_bbox=det_bbox, distance=dist))

                # S3: 杆运动事件（兼容旧接口）
                for rod in perception_result.rods:
                    curr_bbox = rod["bbox"]
                    delta_cy = 0.0; orientation_changed = False
                    if prev_rod_bbox is not None:
                        motion = compute_rod_motion(prev_rod_bbox, curr_bbox)
                        delta_cy = motion["delta_cy"]; orientation_changed = motion["orientation_changed"]
                    event_bus.publish_rod_motion(RodMotionEvent(
                        frame_id=frame_no, track_id=rod["track_id"], bbox=tuple(curr_bbox),
                        orientation=rod["orientation"], delta_cy=delta_cy, orientation_changed=orientation_changed))
                    prev_rod_bbox = curr_bbox

            # ── 可视化 ──
            if perception_result is not None:
                draw_detections(frame, perception_result.rods, perception_result.person_keypoints, sop_state=state_machine.current_state.value)
                draw_safety_overlay(frame, perception_result.safety_detections, state_machine.get_safety_status())
                if roi: draw_roi_overlay(frame, roi)
            draw_state_overlay(frame, state_machine.current_state.value)

            t_now = time.time(); dt = t_now - t_prev; fps = 1.0 / dt if dt > 0 else 0.0; t_prev = t_now
            rod_count = len(perception_result.rods) if perception_result else 0
            draw_hud(frame, frame_no, total_frames, fps, rod_count, paused, device_name, _zoom_state["zoom"])

            if perception_result is not None and frame_no % skip_frames == 1 and perception_result.rods:
                print_frame_status(perception_result, state_machine.current_state, frame_no, frame_no / fps_video)

            cv2.imshow(window_name, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27): print("\n[INFO] User quit"); break
            elif key in (ord("p"), ord(" ")): paused = not paused; print(f"[INFO] {'Paused' if paused else 'Resumed'}")

    finally:
        cap.release(); cv2.destroyAllWindows()
        print(f"\n{'=' * 60}\n  Session Summary\n{'=' * 60}")
        print(f"  Final State: {state_machine.current_state.value}")
        ss = state_machine.get_safety_status()
        print(f"  S0 Safety: {'PASSED' if ss['passed'] else 'NOT PASSED'}")
        ls = state_machine.get_lever_status()
        print(f"  S1 Lever:  {'PASSED' if ls['passed'] else 'NOT TRIGGERED'}")
        cs = state_machine.get_clean_status()
        print(f"  S2 Clean:  {'PASSED' if cs['passed'] else 'NOT TRIGGERED'}")
        rs = state_machine.get_rod_status()
        print(f"  S3 Rod:    {'PASSED' if rs['inspection_done'] else 'NOT TRIGGERED'}")
        print(f"  Score: {rules_engine.get_total_score()['total_score']}")
        if state_machine.events_log:
            print(f"\n  Transitions:")
            for evt in state_machine.events_log:
                print(f"    {evt['state']} -> {evt['action']} (frame {evt['frame_id']})")
        print(f"{'=' * 60}\n")


def main():
    args = parse_args()
    run(args)


if __name__ == "__main__":
    main()
