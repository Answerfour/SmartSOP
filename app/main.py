"""
SmartSOP Application Entry Point
──────────────────────────────────
应用编排层：视频循环 + 感知调用 + 事件驱动状态机 + 可视化。

Usage:
    python -m app.main --video <video_path>
    python -m app.main --no-roi --device auto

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
from perception import PerceptionPipeline
from utils import compute_rod_motion

# ── 后端 ─────────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import (
    SOPState, SOPStateMachine, RulesEngine,
    SafetyEvent, RodMotionEvent, EventBus, Settings,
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
    / "12号检修工作台_小部件检修线_20260624100634_20260624104153_323199-00.15.51.707-00.21.59.756-step3-00.03.04.288-00.03.19.993-rob2.mp4"
)
DEFAULT_DET_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-rod.pt")
DEFAULT_SAFETY_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-safety.pt")

# ── 颜色 ─────────────────────────────────────────────────────────────────────
COLOR_ROI = (0, 255, 255)
COLOR_TEXT = (255, 255, 255)
COLOR_BG = (0, 0, 0)

# ── 缩放控制 ─────────────────────────────────────────────────────────────────
ZOOM_STEP = 0.15
ZOOM_MIN = 0.3
ZOOM_MAX = 3.0

_zoom_state = {
    "zoom": 1.0, "window": "", "video_w": 0, "video_h": 0,
    "screen_w": 1920, "screen_h": 1080,
}


def _on_mouse(event, x, y, flags, param):
    """鼠标回调：滚轮缩放"""
    if event == cv2.EVENT_MOUSEWHEEL:
        delta = flags >> 16
        old_zoom = _zoom_state["zoom"]
        if delta > 0:
            _zoom_state["zoom"] = min(old_zoom + ZOOM_STEP, ZOOM_MAX)
        else:
            _zoom_state["zoom"] = max(old_zoom - ZOOM_STEP, ZOOM_MIN)

        new_zoom = _zoom_state["zoom"]
        if new_zoom != old_zoom:
            vw = _zoom_state["video_w"]
            vh = _zoom_state["video_h"]
            sw = _zoom_state["screen_w"] - 80
            sh = _zoom_state["screen_h"] - 120
            new_w = min(max(int(vw * new_zoom), 320), sw)
            new_h = min(max(int(vh * new_zoom), 240), sh)
            cv2.resizeWindow(_zoom_state["window"], new_w, new_h)


# ═══════════════════════════════════════════════════════════════════════════════
# 设备检测
# ═══════════════════════════════════════════════════════════════════════════════

def detect_device(preference: str = "gpu") -> str:
    """检测计算设备（强制 GPU 模式）"""
    print("\n[INFO] --- 计算设备检测 ---")
    print(f"  PyTorch 版本:      {torch.__version__}")
    print(f"  CUDA 是否可用:     {'Yes' if torch.cuda.is_available() else 'No'}")

    if torch.cuda.is_available():
        gpu_count = torch.cuda.device_count()
        print(f"  GPU 数量:          {gpu_count}")
        for i in range(gpu_count):
            name = torch.cuda.get_device_name(i)
            mem = torch.cuda.get_device_properties(i).total_memory / (1024 ** 3)
            print(f"    [{i}] {name}  ({mem:.1f} GB)")

    if not torch.cuda.is_available():
        print("[ERROR] GPU not available! This system requires CUDA GPU.")
        sys.exit(1)

    if preference == "cpu":
        print("[ERROR] CPU mode is disabled in production.")
        sys.exit(1)

    if preference == "gpu":
        print("  -> Using GPU:0\n")
        return "0"

    if preference.isdigit():
        idx = int(preference)
        if idx >= torch.cuda.device_count():
            print(f"[ERROR] GPU[{idx}] not found, available: {torch.cuda.device_count()}")
            sys.exit(1)
        print(f"  -> Using GPU:{idx}\n")
        return preference

    print("  -> Auto GPU:0\n")
    return "0"


# ═══════════════════════════════════════════════════════════════════════════════
# ROI 选择
# ═══════════════════════════════════════════════════════════════════════════════

def select_roi(
    frame: np.ndarray,
    video_w: int,
    video_h: int,
    window_name: str,
) -> Optional[tuple[int, int, int, int]]:
    """在已有窗口上用鼠标拖拽选择 ROI，回车确认，r重选，q/Esc取消。"""
    state = {"drawing": False, "x0": 0, "y0": 0, "x1": 0, "y1": 0, "done": False}

    def _roi_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            state["drawing"] = True
            state["x0"] = state["x1"] = x
            state["y0"] = state["y1"] = y
        elif event == cv2.EVENT_MOUSEMOVE and state["drawing"]:
            state["x1"] = x
            state["y1"] = y
        elif event == cv2.EVENT_LBUTTONUP:
            state["drawing"] = False
            state["x1"] = x
            state["y1"] = y

    cv2.setMouseCallback(window_name, _roi_mouse)

    while True:
        display = frame.copy()
        h, w = display.shape[:2]
        overlay = display.copy()
        cv2.rectangle(overlay, (0, 0), (w, 50), COLOR_BG, -1)
        cv2.addWeighted(overlay, 0.6, display, 0.4, 0, display)
        cv2.putText(
            display, "Drag to select ROI | Enter=Confirm | r=Reset | q/Esc=Skip",
            (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, COLOR_ROI, 2,
        )

        x0, y0, x1, y1 = state["x0"], state["y0"], state["x1"], state["y1"]
        if (x0 != x1 or y0 != y1):
            cv2.rectangle(display, (min(x0, x1), min(y0, y1)),
                          (max(x0, x1), max(y0, y1)), COLOR_ROI, 2)

        cv2.imshow(window_name, display)
        key = cv2.waitKey(30) & 0xFF

        if key == 13:
            rx, ry = min(x0, x1), min(y0, y1)
            rw, rh = abs(x1 - x0), abs(y1 - y0)
            if rw > 5 and rh > 5:
                state["done"] = True
                break
        elif key == ord("r"):
            state = {"drawing": False, "x0": 0, "y0": 0, "x1": 0, "y1": 0, "done": False}
        elif key in (ord("q"), 27):
            break

    cv2.setMouseCallback(window_name, lambda *a: None)

    if not state["done"]:
        return None

    rx, ry = min(state["x0"], state["x1"]), min(state["y0"], state["y1"])
    rw, rh = abs(state["x1"] - state["x0"]), abs(state["y1"] - state["y0"])

    print(f"\n  ROI set: ({rx}, {ry}) size=({rw}x{rh})")
    return rx, ry, rw, rh


# ═══════════════════════════════════════════════════════════════════════════════
# 终端输出
# ═══════════════════════════════════════════════════════════════════════════════

def print_frame_status(
    perception_result,
    sop_state: SOPState,
    frame_no: int,
    timestamp: float,
) -> None:
    """将杆状态 + SOP 状态输出到终端"""
    for rod in perception_result.rods:
        track_id = rod["track_id"]
        conf = rod["conf"]
        orientation = rod["orientation"]

        print(f"\n[Frame {frame_no:05d} | {timestamp:.2f}s] "
              f"Rod ID:{track_id}  conf={conf:.2f}  "
              f"orient={orientation}  "
              f"STATE={sop_state.value}")

        bbox = rod["bbox"]
        print(f"    bbox: ({int(bbox[0])}, {int(bbox[1])})-({int(bbox[2])}, {int(bbox[3])})")


# ═══════════════════════════════════════════════════════════════════════════════
# 参数解析
# ═══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SmartSOP - YOLO + RTMPose + ByteTrack + SOP State Machine"
    )
    parser.add_argument("--video", type=str, default=str(DEFAULT_VIDEO),
                        help="Input video path")
    parser.add_argument("--det-model", type=str, default=DEFAULT_DET_MODEL,
                        help="YOLO rod detection model")
    parser.add_argument("--rtmpose-model", type=str, default=None,
                        help="RTMPose ONNX model path (auto-download if None)")
    parser.add_argument("--safety-model", type=str, default=DEFAULT_SAFETY_MODEL,
                        help="YOLO safety detection model")
    parser.add_argument("--no-safety", action="store_true",
                        help="Disable safety check")
    parser.add_argument("--conf", type=float, default=0.3,
                        help="Detection confidence threshold")
    parser.add_argument("--draw-roi", action="store_true",
                        help="Enable manual ROI drawing")
    parser.add_argument("--roi", type=int, nargs=4, default=[556, 355, 1635, 1119],
                        metavar=("X", "Y", "W", "H"),
                        help="Default ROI: x y w h")
    parser.add_argument("--imgsz", type=int, default=640,
                        help="YOLO input resolution")
    parser.add_argument("--device", type=str, default="gpu",
                        help="Device: gpu|auto|cpu|0/1/...")
    parser.add_argument("--track-buffer", type=int, default=30,
                        help="Track lost buffer frames")
    parser.add_argument("--skip-frames", type=int, default=5,
                        help="Detect every N frames")
    parser.add_argument("--pose-skip-frames", type=int, default=3,
                        help="RTMPose runs every N detections")
    return parser.parse_args()


# ═══════════════════════════════════════════════════════════════════════════════
# 主循环
# ═══════════════════════════════════════════════════════════════════════════════

def run(args: argparse.Namespace) -> None:
    video_path = Path(args.video)
    if not video_path.exists():
        print(f"[ERROR] Video not found: {video_path}")
        sys.exit(1)

    det_model_path = Path(args.det_model)
    if not det_model_path.exists():
        print(f"[ERROR] YOLO model not found: {det_model_path}")
        sys.exit(1)

    # ── 设备检测 ──────────────────────────────────────────────────────────────
    device = detect_device(args.device)
    gpu_idx = int(device)
    device_name = torch.cuda.get_device_name(gpu_idx)

    # ── 初始化感知 Pipeline ──────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print("  Perception Pipeline + SOP State Machine")
    print(f"{'=' * 60}\n")

    perception = PerceptionPipeline(
        det_model=args.det_model,
        rtmpose_model=args.rtmpose_model,
        safety_model=None if args.no_safety else args.safety_model,
        conf_threshold=args.conf,
        device=device,
        track_buffer=args.track_buffer,
    )

    # ── 初始化后端 ────────────────────────────────────────────────────────────
    settings = Settings.from_yaml()
    state_machine = SOPStateMachine(settings=settings)
    rules_engine = RulesEngine()
    event_bus = EventBus()
    event_bus.register_state_machine(state_machine)

    # ── 打开视频 ──────────────────────────────────────────────────────────────
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"[ERROR] Cannot open video: {video_path}")
        sys.exit(1)

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = total_frames / fps_video if fps_video else 0

    print(f"\n[INFO] Video: {width}x{height}, {total_frames} frames, "
          f"{fps_video:.1f} FPS, {duration:.1f}s")

    # ── 读取首帧用于 ROI 选择 ─────────────────────────────────────────────────
    ret, first_frame = cap.read()
    if not ret:
        print("[ERROR] Cannot read first frame")
        sys.exit(1)

    # ── 创建主窗口 ────────────────────────────────────────────────────────────
    cv2.destroyAllWindows()
    window_name = "SmartSOP"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.waitKey(1)

    import ctypes
    try:
        user32 = ctypes.windll.user32
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
    except Exception:
        screen_w, screen_h = 1920, 1080

    max_w = screen_w - 80
    max_h = screen_h - 120
    scale = min(max_w / width, max_h / height, 1.0)
    init_w = int(width * scale)
    init_h = int(height * scale)

    cv2.resizeWindow(window_name, init_w, init_h)
    pos_x = (screen_w - init_w) // 2
    pos_y = (screen_h - init_h) // 2
    cv2.moveWindow(window_name, pos_x, pos_y)

    # ── ROI 配置 ──────────────────────────────────────────────────────────────
    default_roi = tuple(args.roi)
    roi: Optional[tuple[int, int, int, int]] = default_roi

    if args.draw_roi:
        print("[INFO] --draw-roi enabled, draw ROI on window...")
        selected_roi = select_roi(first_frame, width, height, window_name)
        if selected_roi is not None:
            roi = selected_roi
            print("[INFO] Using user-drawn ROI")
        else:
            print(f"[INFO] Using default ROI: {default_roi}")
    else:
        print(f"[INFO] Using preset ROI: x={default_roi[0]}, y={default_roi[1]}, "
              f"w={default_roi[2]}, h={default_roi[3]}")

    # ── 回到视频开头 ──────────────────────────────────────────────────────────
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    cv2.setMouseCallback(window_name, _on_mouse)

    cv2.imshow(window_name, first_frame)
    cv2.waitKey(1)

    _zoom_state["window"] = window_name
    _zoom_state["video_w"] = width
    _zoom_state["video_h"] = height
    _zoom_state["zoom"] = 1.0
    _zoom_state["screen_w"] = screen_w
    _zoom_state["screen_h"] = screen_h

    paused = False
    frame_no = 0
    t_prev = time.time()
    skip_frames = args.skip_frames
    pose_skip_frames = args.pose_skip_frames
    detect_count = 0

    # 缓存上一帧杆 bbox（用于计算运动）
    prev_rod_bbox: Optional[list] = None

    print("\n[INFO] Starting detection")
    print(f"  YOLO skip: every {skip_frames} frames")
    print(f"  RTMPose skip: every {pose_skip_frames} detections")
    print("=" * 60)

    try:
        while True:
            if not paused:
                ret, frame = cap.read()
                if not ret:
                    print(f"\n[INFO] Video finished ({frame_no} frames)")
                    break
                frame_no += 1

            # ── 感知层：处理帧 ────────────────────────────────────────────────
            perception_result = None
            if frame_no % skip_frames == 1 or paused:
                detect_count += 1
                run_pose = (detect_count % pose_skip_frames == 1)
                perception_result = perception.process_frame(
                    frame, roi=roi, imgsz=args.imgsz, run_pose=run_pose
                )

                # ── 将感知数据转为事件，通过 EventBus 分发 ────────────────────

                # S0: 劳保事件
                if perception_result.safety_detections:
                    safety_event = SafetyEvent(
                        frame_id=frame_no,
                        detections=perception_result.safety_detections,
                    )
                    event_bus.publish_safety(safety_event)

                # S3: 杆运动事件
                for rod in perception_result.rods:
                    curr_bbox = rod["bbox"]
                    delta_cy = 0.0
                    orientation_changed = False

                    if prev_rod_bbox is not None:
                        motion = compute_rod_motion(prev_rod_bbox, curr_bbox)
                        delta_cy = motion["delta_cy"]
                        orientation_changed = motion["orientation_changed"]

                    rod_event = RodMotionEvent(
                        frame_id=frame_no,
                        track_id=rod["track_id"],
                        bbox=tuple(curr_bbox),
                        orientation=rod["orientation"],
                        delta_cy=delta_cy,
                        orientation_changed=orientation_changed,
                    )
                    event_bus.publish_rod_motion(rod_event)

                    prev_rod_bbox = curr_bbox

            # ── 可视化 ────────────────────────────────────────────────────────
            if perception_result is not None:
                # 杆 + 骨架
                draw_detections(
                    frame,
                    perception_result.rods,
                    perception_result.person_keypoints,
                    sop_state=state_machine.current_state.value,
                )

                # 劳保叠加层
                safety_status = state_machine.get_safety_status()
                draw_safety_overlay(frame, perception_result.safety_detections, safety_status)

                # ROI
                if roi:
                    draw_roi_overlay(frame, roi)

            # SOP 状态
            draw_state_overlay(frame, state_machine.current_state.value)

            # HUD
            t_now = time.time()
            dt = t_now - t_prev
            fps = 1.0 / dt if dt > 0 else 0.0
            t_prev = t_now

            rod_count = len(perception_result.rods) if perception_result else 0
            draw_hud(frame, frame_no, total_frames, fps, rod_count, paused, device_name,
                     _zoom_state["zoom"])

            # ── 终端输出（每 skip_frames 帧）───────────────────────────────────
            if (perception_result is not None
                    and frame_no % skip_frames == 1
                    and perception_result.rods):
                timestamp = frame_no / fps_video
                print_frame_status(perception_result, state_machine.current_state,
                                   frame_no, timestamp)

            # ── 显示 ──────────────────────────────────────────────────────────
            cv2.imshow(window_name, frame)

            # ── 键盘控制 ──────────────────────────────────────────────────────
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                print("\n[INFO] User quit")
                break
            elif key == ord("p"):
                paused = not paused
                print(f"[INFO] {'Paused' if paused else 'Resumed'}")
            elif key == ord(" "):
                paused = not paused

    finally:
        cap.release()
        cv2.destroyAllWindows()

        # ── 输出汇总 ──────────────────────────────────────────────────────────
        print(f"\n{'=' * 60}")
        print("  Session Summary")
        print(f"{'=' * 60}")
        print(f"  Final SOP State: {state_machine.current_state.value}")

        # S0 劳保检查结果
        safety_status = state_machine.get_safety_status()
        if safety_status["passed"]:
            print(f"  S0 Safety Check: PASSED")
        else:
            missing = safety_status["missing_items"]
            print(f"  S0 Safety Check: NOT PASSED (missing: {missing})")

        # S3 检查整杆
        rod_status = state_machine.get_rod_status()
        if rod_status["inspection_done"]:
            print(f"  S3 Inspect Rod: PASSED")
        else:
            print(f"  S3 Inspect Rod: NOT TRIGGERED")

        # 评分
        score = rules_engine.get_total_score()
        print(f"  Total Score: {score['total_score']}")

        # 事件日志
        if state_machine.events_log:
            print(f"\n  State Transitions:")
            for evt in state_machine.events_log:
                print(f"    {evt['state']} -> {evt['action']} (frame {evt['frame_id']})")

        print(f"{'=' * 60}\n")


def main() -> None:
    args = parse_args()
    run(args)


if __name__ == "__main__":
    main()
