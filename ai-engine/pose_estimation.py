"""
SmartSOP AI Engine - YOLO12 杆检测 + RTMPose + ByteTrack 行为追踪

Pipeline 架构:
    YOLO12 (杆检测) → RTMPose (人体姿态估计) → ByteTrack (IoU 杆跟踪) → 行为识别

Usage:
    python pose_estimation.py --video <video_path>
    python pose_estimation.py --no-roi --device auto

Controls:
    - First frame: drag mouse to select ROI (Region of Interest)
    - Enter / Space: confirm ROI and start detection
    - r: reset ROI selection
    - p: pause / resume playback
    - Mouse wheel: zoom in / zoom out (保持原始比例)
    - Drag window edge: resize window freely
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

from pose import PosePipeline, RTMPose, RodAction, SafetyDetector, SafetyStatus

# ─── 默认路径 ─────────────────────────────────────────────────────────────────
DEFAULT_VIDEO = (
    Path(__file__).resolve().parent.parent
    / "storage"
    / "video"
    / "processing"
    / "12号检修工作台_小部件检修线_20260624100634_20260624104153_323199-00.15.51.707-00.21.59.756-step3-00.03.04.288-00.03.19.993-rob2.mp4"
)

# 默认 YOLO 杆检测模型
DEFAULT_DET_MODEL = str(Path(__file__).resolve().parent.parent / "models" / "detection" / "yolo12s-rod.pt")

# 默认 YOLO 劳保检测模型
DEFAULT_SAFETY_MODEL = str(Path(__file__).resolve().parent.parent / "models" / "detection" / "yolo12s-safety.pt")

# ─── 颜色 ─────────────────────────────────────────────────────────────────────
COLOR_ROI = (0, 255, 255)
COLOR_TEXT = (255, 255, 255)
COLOR_BG = (0, 0, 0)

# ─── 缩放控制 ─────────────────────────────────────────────────────────────
ZOOM_STEP = 0.15     # 每次缩放步长 (15%)
ZOOM_MIN = 0.3       # 最小缩放
ZOOM_MAX = 3.0       # 最大缩放

# 全局缩放状态（供鼠标回调访问）
_zoom_state = {"zoom": 1.0, "window": "", "video_w": 0, "video_h": 0,
               "screen_w": 1920, "screen_h": 1080}


def _on_mouse(event, x, y, flags, param):
    """鼠标回调：滚轮缩放"""
    if event == cv2.EVENT_MOUSEWHEEL:
        delta = flags >> 16  # 滚轮方向: +1=上滚, -1=下滚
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
    """
    检测计算设备（强制GPU模式）

    preference:
        "gpu"   - 强制使用 GPU（若无 GPU 则报错退出）
        "0"/"1" - 指定 GPU 编号
        "cpu"   - 调试用，生产环境禁止

    返回: "0"/"1"/...
    """
    print("\n[INFO] ─── 计算设备检测 ─────────────────────────────────────")
    print(f"  PyTorch 版本:      {torch.__version__}")
    print(f"  CUDA 是否可用:     {'是' if torch.cuda.is_available() else '否'}")

    if torch.cuda.is_available():
        gpu_count = torch.cuda.device_count()
        print(f"  GPU 数量:          {gpu_count}")
        for i in range(gpu_count):
            name = torch.cuda.get_device_name(i)
            mem = torch.cuda.get_device_properties(i).total_memory / (1024 ** 3)
            print(f"    [{i}] {name}  ({mem:.1f} GB)")

    print("─" * 60)

    # ── 强制GPU规则：无GPU则报错退出 ──────────────────────────────────────────
    if not torch.cuda.is_available():
        print("[ERROR] ████████████████████████████████████████████████")
        print("[ERROR]   GPU 不可用！本系统强制要求 CUDA GPU 推理")
        print("[ERROR]   请检查: 1) GPU驱动 2) PyTorch CUDA版本")
        print("[ERROR] ████████████████████████████████████████████████")
        sys.exit(1)

    if preference == "cpu":
        print("[ERROR] CPU 模式在生产环境被禁止，请使用 GPU")
        sys.exit(1)

    if preference == "gpu":
        print("  → 使用 GPU:0 (强制模式)\n")
        return "0"

    if preference.isdigit():
        idx = int(preference)
        if idx >= torch.cuda.device_count():
            print(f"[ERROR] 指定的 GPU[{idx}] 不存在，可用 GPU: {torch.cuda.device_count()}")
            sys.exit(1)
        print(f"  → 使用 GPU:{idx}\n")
        return preference

    # 默认
    print("  → 自动选择 GPU:0\n")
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
    """
    在已有窗口上用鼠标拖拽选择 ROI，回车确认，r重选，q/Esc取消。
    返回 (x, y, w, h)，若用户取消则返回 None。
    """
    # ── 鼠标回调状态 ──────────────────────────────────────────────────────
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

        # 绘制当前选框
        x0, y0, x1, y1 = state["x0"], state["y0"], state["x1"], state["y1"]
        if (x0 != x1 or y0 != y1):
            cv2.rectangle(display, (min(x0, x1), min(y0, y1)),
                          (max(x0, x1), max(y0, y1)), COLOR_ROI, 2)

        cv2.imshow(window_name, display)
        key = cv2.waitKey(30) & 0xFF

        if key == 13:  # Enter 确认
            rx, ry = min(x0, x1), min(y0, y1)
            rw, rh = abs(x1 - x0), abs(y1 - y0)
            if rw > 5 and rh > 5:
                state["done"] = True
                break
        elif key == ord("r"):  # 重选
            state = {"drawing": False, "x0": 0, "y0": 0, "x1": 0, "y1": 0, "done": False}
        elif key in (ord("q"), 27):  # q 或 Esc 跳过
            break

    # 清除 ROI 鼠标回调
    cv2.setMouseCallback(window_name, lambda *a: None)

    if not state["done"]:
        return None

    # 计算区域占比
    area_ratio = (rw * rh) / (video_w * video_h) * 100

    print(f"\n{'=' * 60}")
    print(f"  ✅ 识别区域 (ROI) 已设定")
    print(f"{'=' * 60}")
    print(f"  视频分辨率:  {video_w} x {video_h}")
    print(f"  ROI 坐标:")
    print(f"    左上角:    ({rx}, {ry})")
    print(f"    右下角:    ({rx + rw}, {ry + rh})")
    print(f"    宽:        {rw} px")
    print(f"    高:        {rh} px")
    print(f"    面积占比:  {area_ratio:.1f}%")
    print(f"{'=' * 60}")
    print(f"  ⚠  检测仅在此区域内进行，杆移出区域后将不被跟踪")
    print(f"{'=' * 60}\n")

    return rx, ry, rw, rh


# ═══════════════════════════════════════════════════════════════════════════════
# 终端输出：杆状态 + 人体关键点
# ═══════════════════════════════════════════════════════════════════════════════

def print_rod_status(rods: list, frame_no: int, timestamp: float) -> None:
    """将杆状态和人体关键点输出到终端"""
    for rod in rods:
        action_str = rod.action.value
        action_icon = "✓" if rod.action == RodAction.INSPECTION_COMPLETE else "→"
        
        print(f"\n[帧 {frame_no:05d} | {timestamp:.2f}s] "
              f"杆 ID:{rod.track_id}  conf={rod.confidence:.2f}  "
              f"方向:{rod.orientation}  "
              f"{action_icon} 状态: {action_str}")
        
        # 杆 bbox
        rx1, ry1, rx2, ry2 = rod.rod_bbox
        print(f"    杆位置: ({int(rx1)}, {int(ry1)})-({int(rx2)}, {int(ry2)})")
        
        # 关键点（仅显示高置信度的）
        kpts = rod.person_keypoints
        visible = [
            (i, kpts[i])
            for i in range(len(kpts))
            if kpts[i, 2] > 0.5
        ]
        if visible:
            print("    人体关键点:")
            for idx, kp in visible[:6]:  # 只显示前 6 个
                name = (RTMPose.KEYPOINT_NAMES[idx]
                        if idx < len(RTMPose.KEYPOINT_NAMES)
                        else f"KP{idx}")
                print(f"      {name:6s}: ({int(kp[0]):4d}, {int(kp[1]):4d})  conf={kp[2]:.2f}")
        
        # 检查整杆事件高亮
        if rod.action == RodAction.INSPECTION_COMPLETE:
            print(f"    {'=' * 50}")
            print(f"    ✓✓✓ 检测到「检查整杆」动作！杆 ID:{rod.track_id} ✓✓✓")
            print(f"    {'=' * 50}")


# ═══════════════════════════════════════════════════════════════════════════════
# HUD 绘制
# ═══════════════════════════════════════════════════════════════════════════════

def draw_hud(
    frame: np.ndarray,
    frame_no: int,
    total_frames: int,
    fps: float,
    rod_count: int,
    paused: bool,
    device_name: str = "",
    zoom: float = 1.0,
) -> None:
    """绘制顶部信息栏"""
    h, w = frame.shape[:2]
    bar_h = 40
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, bar_h), COLOR_BG, -1)
    cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)

    status = "PAUSED" if paused else "PLAYING"
    zoom_str = f"{zoom:.1f}x" if zoom != 1.0 else "1.0x"
    info = (
        f"Frame: {frame_no}/{total_frames} | "
        f"FPS: {fps:.1f} | "
        f"Rods: {rod_count} | "
        f"Zoom: {zoom_str} | "
        f"Device: {device_name} | "
        f"[{status}] | "
        f"p=Pause +/-=Zoom q=Quit"
    )
    cv2.putText(
        frame, info,
        (10, bar_h - 12),
        cv2.FONT_HERSHEY_SIMPLEX, 0.55, COLOR_TEXT, 1, cv2.LINE_AA,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 参数解析
# ═══════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="YOLO12 杆检测 + RTMPose + ByteTrack 行为追踪 Pipeline"
    )
    parser.add_argument(
        "--video", type=str, default=str(DEFAULT_VIDEO),
        help="输入视频文件路径",
    )
    parser.add_argument(
        "--det-model", type=str, default=DEFAULT_DET_MODEL,
        help=f"YOLO 杆检测模型 (默认: {DEFAULT_DET_MODEL})",
    )
    parser.add_argument(
        "--rtmpose-model", type=str, default=None,
        help="RTMPose ONNX 模型路径 (默认自动下载)",
    )
    parser.add_argument(
        "--safety-model", type=str, default=DEFAULT_SAFETY_MODEL,
        help=f"YOLO 劳保检测模型 (默认: {DEFAULT_SAFETY_MODEL})",
    )
    parser.add_argument(
        "--no-safety", action="store_true",
        help="禁用劳保检查功能",
    )
    parser.add_argument(
        "--conf", type=float, default=0.3,
        help="检测置信度阈值 (默认: 0.3)",
    )
    parser.add_argument(
        "--draw-roi", action="store_true",
        help="启用手动绘制 ROI 区域（默认使用预设 ROI）",
    )
    parser.add_argument(
        "--roi", type=int, nargs=4, default=[556, 355, 1635, 1119],
        metavar=("X", "Y", "W", "H"),
        help="默认ROI区域: x y w h (默认: 556 355 1635 1119)",
    )
    parser.add_argument(
        "--imgsz", type=int, default=640,
        help="YOLO输入分辨率上限 (默认: 640)",
    )
    parser.add_argument(
        "--device", type=str, default="gpu",
        help="计算设备: gpu(默认) | auto(自动) | cpu(强制CPU) | 0/1/...(指定GPU编号)",
    )
    parser.add_argument(
        "--track-buffer", type=int, default=30,
        help="跟踪丢失缓冲帧数 (默认: 30)",
    )
    parser.add_argument(
        "--skip-frames", type=int, default=5,
        help="每 N 帧检测一次，中间帧跳过 (默认: 5)",
    )
    parser.add_argument(
        "--pose-skip-frames", type=int, default=3,
        help="RTMPose 姿态估计每 N 次检测执行一次 (默认: 3)",
    )
    return parser.parse_args()


# ═══════════════════════════════════════════════════════════════════════════════
# 主循环
# ═══════════════════════════════════════════════════════════════════════════════

def run(args: argparse.Namespace) -> None:
    video_path = Path(args.video)
    if not video_path.exists():
        print(f"[ERROR] 视频文件不存在: {video_path}")
        sys.exit(1)

    det_model_path = Path(args.det_model)
    if not det_model_path.exists():
        print(f"[ERROR] YOLO 杆检测模型不存在: {det_model_path}")
        sys.exit(1)

    # ── 检测计算设备 ──────────────────────────────────────────────────────────
    device = detect_device(args.device)
    # GPU强制模式下 device 一定是 GPU 编号
    gpu_idx = int(device)
    device_name = torch.cuda.get_device_name(gpu_idx)

    # ── 初始化 Pipeline ──────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print("  初始化 YOLO 杆检测 → RTMPose → ByteTrack → 行为识别 Pipeline")
    print(f"{'=' * 60}\n")

    pipeline = PosePipeline(
        det_model=args.det_model,
        rtmpose_model=args.rtmpose_model,
        safety_model=None if args.no_safety else args.safety_model,
        conf_threshold=args.conf,
        device=device,
        track_buffer=args.track_buffer,
    )

    # ── 打开视频 ──────────────────────────────────────────────────────────────
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        print(f"[ERROR] 无法打开视频: {video_path}")
        sys.exit(1)

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = total_frames / fps_video if fps_video else 0

    print(f"\n[INFO] 视频信息:")
    print(f"       分辨率: {width}x{height}")
    print(f"       帧数:   {total_frames}")
    print(f"       帧率:   {fps_video:.1f} FPS")
    print(f"       时长:   {duration:.1f}s ({duration / 60:.1f}min)")

    # ── 读取首帧用于 ROI 选择 ─────────────────────────────────────────────────
    ret, first_frame = cap.read()
    if not ret:
        print("[ERROR] 无法读取视频首帧")
        sys.exit(1)

    # ── 创建主窗口（居中、适配屏幕）──────────────────────────────────────────
    cv2.destroyAllWindows()  # 清理残留窗口
    window_name = "YOLO-Rod-Detection SmartSOP"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.waitKey(1)  # 确保窗口就绪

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

    # ── ROI 配置（默认使用预设值，--draw-roi 才手动绘制）───────────────────
    default_roi = tuple(args.roi)  # 默认: (556, 355, 1635, 1119)
    roi: Optional[tuple[int, int, int, int]] = default_roi

    if args.draw_roi:
        # 用户手动绘制 ROI
        print(f"[INFO] --draw-roi 已启用，等待用户绘制识别区域...")
        selected_roi = select_roi(first_frame, width, height, window_name)
        if selected_roi is not None:
            roi = selected_roi
            print("[INFO] 已使用用户绘制的ROI")
        else:
            print(f"[INFO] 未绘制ROI，使用默认值: {default_roi}")
    else:
        # 默认使用预设 ROI
        print(f"[INFO] 使用预设ROI: x={default_roi[0]}, y={default_roi[1]}, w={default_roi[2]}, h={default_roi[3]}")
        print(f"[INFO] 如需手动绘制，请使用 --draw-roi 参数")

    # ── 回到视频开头 ──────────────────────────────────────────────────────────
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    cv2.setMouseCallback(window_name, _on_mouse)

    # 立即显示首帧
    cv2.imshow(window_name, first_frame)
    cv2.waitKey(1)

    # 初始化缩放状态
    _zoom_state["window"] = window_name
    _zoom_state["video_w"] = width
    _zoom_state["video_h"] = height
    _zoom_state["zoom"] = 1.0
    _zoom_state["screen_w"] = screen_w
    _zoom_state["screen_h"] = screen_h

    paused = False
    zoom = 1.0
    frame_no = 0
    t_prev = time.time()
    inspection_events = []  # 记录检查整杆事件
    skip_frames = args.skip_frames
    pose_skip_frames = args.pose_skip_frames
    rods = []  # 上一次检测结果
    detect_count = 0  # 检测计数器（用于 RTMPose 跳帧）
    safety_result = None  # 劳保检查结果

    print("\n[INFO] 开始检测")
    print(f"  操作: 鼠标滚轮=缩放 | 拖拽窗口边缘=调整大小 | p=暂停 | q/Esc=退出")
    print(f"  YOLO跳帧: 每 {skip_frames} 帧检测一次")
    print(f"  RTMPose跳帧: 每 {pose_skip_frames} 次YOLO检测执行一次")
    print("=" * 60)

    try:
        while True:
            if not paused:
                ret, frame = cap.read()
                if not ret:
                    print(f"\n[INFO] 视频播放完毕 (共 {frame_no} 帧)")
                    break
                frame_no += 1

            # ── Pipeline: 杆检测 → 人体姿态(可跳帧) → 跟踪 → 行为识别 ──────
            if frame_no % skip_frames == 1 or paused:
                detect_count += 1
                # RTMPose 每 pose_skip_frames 次检测运行一次
                run_pose = (detect_count % pose_skip_frames == 1)
                rods = pipeline.process_frame(
                    frame, roi=roi, imgsz=args.imgsz, run_pose=run_pose
                )

                # ── 劳保检查 ────────────────────────────────────────────────
                safety_result = pipeline.check_safety(frame, imgsz=args.imgsz)

            # ── 绘制结果 ─────────────────────────────────────────────────────
            PosePipeline.draw_results(frame, rods, roi=roi)

            # 绘制劳保检查结果
            if safety_result is not None:
                SafetyDetector.draw_results(frame, safety_result)

            # ── 终端输出杆状态（每 30 帧）────────────────────────────────────
            if frame_no % skip_frames == 1 and rods:
                timestamp = frame_no / fps_video
                print_rod_status(rods, frame_no, timestamp)
                
                # 记录检查整杆事件
                for rod in rods:
                    if rod.action == RodAction.INSPECTION_COMPLETE:
                        inspection_events.append({
                            "frame": frame_no,
                            "time": timestamp,
                            "rod_id": rod.track_id,
                        })

            # ── HUD ──────────────────────────────────────────────────────────
            t_now = time.time()
            dt = t_now - t_prev
            fps = 1.0 / dt if dt > 0 else 0.0
            t_prev = t_now

            draw_hud(
                frame, frame_no, total_frames, fps,
                len(rods), paused, device_name, zoom,
            )

            # ── 同步鼠标缩放状态 ────────────────────────────────────────────────
            zoom = _zoom_state["zoom"]

            # ── 缩放渲染（仅用于 HUD 显示，实际缩放由窗口大小控制）─────────
            display_frame = frame

            cv2.imshow(window_name, display_frame)

            # ── 键盘控制 ─────────────────────────────────────────────────────
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                print("\n[INFO] 用户退出")
                break
            elif key == ord("p"):
                paused = not paused
                state = "已暂停" if paused else "已恢复"
                print(f"[INFO] {state}")
            elif key == ord(" "):
                paused = not paused

    finally:
        cap.release()
        cv2.destroyAllWindows()
        
        # ── 输出汇总 ──────────────────────────────────────────────────────
        # 劳保检查结果
        if pipeline.safety_detector is not None:
            safety_status = pipeline.safety_detector.status
            print(f"\n{'=' * 60}")
            print(f"  劳保检查 (S0: SAFETY_CHECK): {safety_status.value}")
            print(f"{'=' * 60}")
            if pipeline.safety_detector.is_passed:
                print(f"  ✓ 所有劳保用品已确认穿戴")
            else:
                missing = pipeline.safety_detector._confirmed_items
                print(f"  ✗ 未完全通过，已确认项: {missing}")
            print(f"{'=' * 60}\n")

        # 检查整杆事件
        if inspection_events:
            print(f"\n{'=' * 60}")
            print(f"  检测到 {len(inspection_events)} 次「检查整杆」事件:")
            print(f"{'=' * 60}")
            for evt in inspection_events:
                print(f"  帧 {evt['frame']:05d} | {evt['time']:.2f}s | 杆 ID:{evt['rod_id']}")
            print(f"{'=' * 60}\n")


def main() -> None:
    args = parse_args()
    run(args)


if __name__ == "__main__":
    main()
