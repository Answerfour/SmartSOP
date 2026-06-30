"""
SmartSOP Batch SOP Detection
─────────────────────────────
无头批处理脚本：读取视频 → 双模型感知 → 状态机驱动 → 报告生成。

Usage:
    python -m app.run_sop --video <path> --output-dir storage/reports
"""

import argparse
import math
import sys
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import torch

# ── AI 感知层 ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-engine"))
from perception import SOPPerceptionPipeline
from utils import compute_rod_motion

# ── 后端 ─────────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import (
    SOPState, SOPStateMachine,
    SafetyEvent, SOPDetectionEvent, HandInteractionEvent, RodMotionEvent,
    EventBus, Settings, ReportGenerator,
)

# ── 默认路径 ─────────────────────────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VIDEO = (
    _PROJECT_ROOT / "storage" / "video" / "processing"
    / "12号检修工作台_小部件检修线_20260624100634_20260624104153_323199-00.11.18.965-00.19.38.532-step123.mp4"
)
DEFAULT_SAFETY_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-safety.pt")
DEFAULT_SOP_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-sop.pt")
DEFAULT_OUTPUT_DIR = str(_PROJECT_ROOT / "storage" / "reports")


# ═══════════════════════════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════════════════════════

def detect_device(preference: str = "gpu") -> str:
    """检测计算设备（强制 GPU 模式）"""
    print("\n[INFO] --- 计算设备检测 ---")
    print(f"  PyTorch: {torch.__version__}")
    print(f"  CUDA:    {'Yes' if torch.cuda.is_available() else 'No'}")

    if not torch.cuda.is_available():
        print("[ERROR] GPU not available!")
        sys.exit(1)

    if preference == "gpu":
        print("  -> Using GPU:0\n")
        return "0"

    if preference.isdigit():
        idx = int(preference)
        if idx >= torch.cuda.device_count():
            print(f"[ERROR] GPU[{idx}] not found")
            sys.exit(1)
        print(f"  -> Using GPU:{idx}\n")
        return preference

    return "0"


def _point_to_bbox_dist(px: float, py: float, bbox: list) -> float:
    """计算点到 bbox 最近边界的距离"""
    x1, y1, x2, y2 = bbox
    if x1 <= px <= x2 and y1 <= py <= y2:
        return 0.0
    dx = max(x1 - px, 0, px - x2)
    dy = max(y1 - py, 0, py - y2)
    return math.sqrt(dx * dx + dy * dy)


def _compute_hand_detergent_distance(
    person_keypoints: dict,
    sop_detections: list[dict],
) -> tuple[float, list, list]:
    """
    计算手部关键点与 detergent 的最短距离。

    Returns:
        (min_distance, hand_keypoints_list, detergent_bbox)
    """
    # 查找 detergent
    detergents = [d for d in sop_detections if d["class_name"] == "detergent"]
    if not detergents:
        return float("inf"), [], []

    det_bbox = detergents[0]["bbox"]

    # 从所有 tracked person 中提取手腕关键点 (9=右腕, 10=左腕)
    min_dist = float("inf")
    best_kpts = []

    for track_id, kpts in person_keypoints.items():
        if kpts is None or not hasattr(kpts, "__len__") or len(kpts) < 17:
            continue

        for wrist_idx in [9, 10]:
            kp = kpts[wrist_idx]
            if kp[2] > 0.1:  # 置信度门槛降低，捕捉更多手部关键点
                dist = _point_to_bbox_dist(kp[0], kp[1], det_bbox)
                if dist < min_dist:
                    min_dist = dist
                    best_kpts = [[float(kp[0]), float(kp[1]), float(kp[2])]]

    return min_dist, best_kpts, det_bbox


# ═══════════════════════════════════════════════════════════════════════════════
# 参数解析
# ═══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SmartSOP - Batch SOP State Detection"
    )
    parser.add_argument("--video", type=str, default=str(DEFAULT_VIDEO),
                        help="Input video path")
    parser.add_argument("--safety-model", type=str, default=DEFAULT_SAFETY_MODEL,
                        help="YOLO safety detection model")
    parser.add_argument("--sop-model", type=str, default=DEFAULT_SOP_MODEL,
                        help="YOLO SOP detection model")
    parser.add_argument("--rtmpose-model", type=str, default=None,
                        help="RTMPose ONNX model path")
    parser.add_argument("--output-dir", type=str, default=DEFAULT_OUTPUT_DIR,
                        help="Report output directory")
    parser.add_argument("--conf", type=float, default=0.3,
                        help="Detection confidence threshold")
    parser.add_argument("--roi", type=int, nargs=4, default=[556, 355, 1635, 1119],
                        metavar=("X", "Y", "W", "H"),
                        help="Default ROI: x y w h")
    parser.add_argument("--no-roi", action="store_true",
                        help="Disable ROI filtering")
    parser.add_argument("--imgsz", type=int, default=640,
                        help="YOLO input resolution")
    parser.add_argument("--device", type=str, default="gpu",
                        help="Device: gpu|0|1|...")
    parser.add_argument("--skip-frames", type=int, default=3,
                        help="Process every N frames")
    parser.add_argument("--track-buffer", type=int, default=30,
                        help="Track lost buffer frames")
    return parser.parse_args()


# ═══════════════════════════════════════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════════════════════════════════════

def run(args: argparse.Namespace) -> None:
    video_path = Path(args.video)
    if not video_path.exists():
        print(f"[ERROR] Video not found: {video_path}")
        sys.exit(1)

    # ── 设备检测 ──────────────────────────────────────────────────────────────
    device = detect_device(args.device)

    # ── ROI ───────────────────────────────────────────────────────────────────
    # SOP 模式不使用 ROI：detergent/lever 可能出现在场景任意位置
    roi: Optional[tuple[int, int, int, int]] = None
    print("[INFO] ROI: disabled for SOP mode (targets may appear anywhere)")

    # ── 初始化感知 Pipeline ──────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print("  SOP State Detection - Batch Mode")
    print(f"{'=' * 60}\n")

    perception = SOPPerceptionPipeline(
        safety_model=args.safety_model,
        sop_model=args.sop_model,
        rtmpose_model=args.rtmpose_model,
        conf_threshold=args.conf,
        sop_conf_threshold=args.conf,
        device=device,
        track_buffer=args.track_buffer,
    )

    # ── 初始化后端 ────────────────────────────────────────────────────────────
    settings = Settings.from_yaml()
    state_machine = SOPStateMachine(settings=settings)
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

    # ── 初始化报告生成器 ──────────────────────────────────────────────────────
    report_gen = ReportGenerator(
        video_path=str(video_path),
        fps=fps_video,
    )

    # ── 记录上一个状态用于检测状态转换 ────────────────────────────────────────
    prev_state = state_machine.current_state
    prev_log_len = 0

    skip_frames = args.skip_frames
    frame_no = 0
    prev_rod_bbox: Optional[list] = None

    print(f"\n[INFO] Processing every {skip_frames} frames")
    print(f"[INFO] Skip frames: {skip_frames}")
    print("=" * 60)

    t_start = time.time()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print(f"\n[INFO] Video finished ({frame_no} frames)")
                break
            frame_no += 1

            # ── 跳帧 ────────────────────────────────────────────────────────
            if frame_no % skip_frames != 1:
                continue

            timestamp = frame_no / fps_video

            # ── 感知层处理 ────────────────────────────────────────────────────
            result = perception.process_frame(
                frame, roi=roi, imgsz=args.imgsz
            )

            # ── 转换为事件并通过 EventBus 分发 ──────────────────────────────

            # S0: 劳保事件
            if result.safety_detections:
                safety_event = SafetyEvent(
                    frame_id=frame_no,
                    detections=result.safety_detections,
                )
                event_bus.publish_safety(safety_event)

            # S1/S3: SOP 检测事件
            if result.sop_detections:
                sop_event = SOPDetectionEvent(
                    frame_id=frame_no,
                    timestamp=timestamp,
                    detections=result.sop_detections,
                )
                event_bus.publish_sop_detection(sop_event)

            # S2: 手部-清洁剂交互事件
            if result.sop_detections and result.person_keypoints:
                dist, hand_kpts, det_bbox = _compute_hand_detergent_distance(
                    result.person_keypoints, result.sop_detections,
                )
                hand_event = HandInteractionEvent(
                    frame_id=frame_no,
                    timestamp=timestamp,
                    hand_keypoints=hand_kpts,
                    target_bbox=det_bbox,
                    distance=dist,
                )
                event_bus.publish_hand_interaction(hand_event)

                # S2 调试日志
                curr_st = state_machine.current_state.value
                if "S2" in curr_st and frame_no % (skip_frames * 30) == 1:
                    det_names = [d["class_name"] for d in result.sop_detections]
                    kpt_count = len(result.person_keypoints)
                    cs = state_machine.get_clean_status()
                    print(f"  [S2-DBG] frame={frame_no} dets={det_names} "
                          f"kpts_tracks={kpt_count} dist={dist:.1f} "
                          f"consec={cs['consecutive_frames']}/{settings.sop.clean_confirm_frames}")
            elif state_machine.current_state.value.startswith("S2") and frame_no % (skip_frames * 30) == 1:
                det_names = [d["class_name"] for d in result.sop_detections] if result.sop_detections else []
                has_detergent = any(d["class_name"] == "detergent" for d in result.sop_detections) if result.sop_detections else False
                print(f"  [S2-SKIP] frame={frame_no} dets={det_names} "
                      f"has_detergent={has_detergent} kpts={len(result.person_keypoints)}")

            # S3 (兼容): 杆运动事件
            for rod in result.rods:
                curr_bbox = rod["bbox"]
                if prev_rod_bbox is not None:
                    motion = compute_rod_motion(prev_rod_bbox, curr_bbox)
                    rod_event = RodMotionEvent(
                        frame_id=frame_no,
                        track_id=rod["track_id"],
                        bbox=tuple(curr_bbox),
                        orientation=rod["orientation"],
                        delta_cy=motion["delta_cy"],
                        orientation_changed=motion["orientation_changed"],
                    )
                    event_bus.publish_rod_motion(rod_event)
                prev_rod_bbox = curr_bbox

            # ── 检测状态转换并记录到报告 ──────────────────────────────────────
            curr_state = state_machine.current_state
            if curr_state != prev_state:
                # 新的状态转换发生了，从 events_log 获取最新记录
                if len(state_machine.events_log) > prev_log_len:
                    latest = state_machine.events_log[-1]
                    report_gen.add_state_transition(
                        state=latest["state"],
                        frame_id=latest["frame_id"],
                        timestamp=timestamp,
                        details={k: v for k, v in latest.items()
                                 if k not in ("state", "frame_id")},
                    )
                    prev_log_len = len(state_machine.events_log)

                print(f"\n  [STATE] {prev_state.value} → {curr_state.value}  "
                      f"(frame {frame_no}, t={timestamp:.2f}s)")
                prev_state = curr_state

            # ── 进度输出 ─────────────────────────────────────────────────────
            if frame_no % (skip_frames * 100) == 1:
                progress = frame_no / total_frames * 100
                print(f"  Progress: {progress:.1f}%  "
                      f"({frame_no}/{total_frames})  "
                      f"State: {curr_state.value}")

    finally:
        cap.release()
        t_elapsed = time.time() - t_start

        # ── 生成报告 ──────────────────────────────────────────────────────────
        report_gen.set_final_state(state_machine.current_state.value)
        report_gen.set_frame_count(frame_no)

        report = report_gen.generate()

        # ── 保存报告 ──────────────────────────────────────────────────────────
        report_path = report_gen.save(args.output_dir)

        # ── 终端汇总 ─────────────────────────────────────────────────────────
        print(f"\n{'=' * 60}")
        print("  Session Summary")
        print(f"{'=' * 60}")
        print(f"  Final State:     {state_machine.current_state.value}")
        print(f"  Frames:          {frame_no}")
        print(f"  Elapsed:         {t_elapsed:.1f}s")
        print(f"  Processing FPS:  {frame_no / t_elapsed:.1f}")

        # 各状态结果
        print(f"\n  S0 Safety:   {'PASSED' if state_machine.get_safety_status()['passed'] else 'NOT PASSED'}")
        print(f"  S1 Lever:    {'PASSED' if state_machine.get_lever_status()['passed'] else 'NOT PASSED'}")
        print(f"  S2 Clean:    {'PASSED' if state_machine.get_clean_status()['passed'] else 'NOT PASSED'}")
        print(f"  S3 Rod:      {'PASSED' if state_machine.get_rod_status()['inspection_done'] else 'NOT PASSED'}")

        # 状态转换日志
        if state_machine.events_log:
            print(f"\n  State Transitions:")
            for evt in state_machine.events_log:
                print(f"    {evt['state']} -> {evt['action']} "
                      f"(frame {evt['frame_id']})")

        print(f"\n  Report saved to: {report_path}")
        print(f"{'=' * 60}\n")


def main() -> None:
    args = parse_args()
    run(args)


if __name__ == "__main__":
    main()
