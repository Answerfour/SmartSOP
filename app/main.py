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
import threading
import queue
import copy
import asyncio
import uuid
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import torch

# ── AI 感知层 ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-engine"))
from perception import PerceptionPipeline, SOPPerceptionPipeline
from perception import _expand_to_person, PerceptionResult, classify_orientation
from utils import compute_rod_motion
from tracking import ClassFixedTracker

# ── 后端 ─────────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import (
    SOPState, SOPStateMachine, RulesEngine,
    SafetyEvent, RodMotionEvent, EventBus, Settings,
    SOPDetectionEvent, HandInteractionEvent,
)

# ── 可视化 ───────────────────────────────────────────────────────────────────
from app.visualizer import (
    draw_detections, draw_sop_detections, draw_safety_overlay, draw_state_overlay,
    draw_hud, draw_roi_overlay,
)

# ── 默认路径 ─────────────────────────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VIDEO = (
    _PROJECT_ROOT / "storage" / "video" / "processing"
    / "12号检修工作台_小部件检修线_20260624100634_20260624104153_323199-00.10.24.073-00.19.38.532-step123.mp4"
)
DEFAULT_DET_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-rod.pt")
DEFAULT_SAFETY_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-safety.pt")
DEFAULT_SOP_MODEL = str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-sop.pt")

# ── 快照保存路径 ──────────────────────────────────────────────────────────────
_SNAPSHOT_DIR = _PROJECT_ROOT / "storage" / "snapshots"


def save_state_snapshot(frame: np.ndarray, frame_no: int, prev_state: str, new_state: str,
                        snapshot_dir: Path | None = None) -> None:
    """状态转换时保存关键帧到 snapshots 目录"""
    _dir = snapshot_dir or _SNAPSHOT_DIR
    _dir.mkdir(parents=True, exist_ok=True)
    # Windows 文件名不允许特殊字符，替换掉冒号和空格
    safe_state = new_state.replace(":", "_").replace(" ", "_").replace("/", "_")
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_state}_frame{frame_no:05d}_{timestamp}.jpg"
    filepath = _dir / filename
    cv2.imwrite(str(filepath), frame)
    print(f"  [SNAPSHOT] 状态转换截图已保存: {filepath}")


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
    p.add_argument("--safety-model", type=str, default=DEFAULT_SAFETY_MODEL, help="YOLO safety model (S0 PPE check)")
    p.add_argument("--sop-model", type=str, default=None, help="YOLO SOP model (enables dual-model mode)")
    p.add_argument("--conf", type=float, default=0.15, help="检测置信度阈值 (默认0.15，ROI内单物品场景)")
    p.add_argument("--draw-roi", action="store_true")
    p.add_argument("--roi", type=int, nargs=4, default=[556, 355, 1635, 1119], metavar=("X", "Y", "W", "H"))
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--device", type=str, default="gpu")
    p.add_argument("--track-buffer", type=int, default=30)
    p.add_argument("--skip-frames", type=int, default=2)
    p.add_argument("--pose-skip-frames", type=int, default=3)
    p.add_argument("--batch-size", type=int, default=4, help="YOLO batch size for inference")
    p.add_argument("--render-fps", type=int, default=10, help="Render FPS when --no-smooth is used")
    p.add_argument("--no-smooth", action="store_true",
                   help="Disable smooth playback, render at fixed --render-fps instead")
    # ── Backend API 服务 ──
    p.add_argument("--serve", action="store_true",
                   help="启动 Backend API 服务 (WebRTC + WebSocket + REST)")
    p.add_argument("--serve-only", action="store_true",
                   help="仅启动 API 服务器，不运行 AI 引擎（通过前端控制引擎）")
    p.add_argument("--host", type=str, default="0.0.0.0", help="API 服务监听地址")
    p.add_argument("--port", type=int, default=8000, help="API 服务监听端口")
    p.add_argument("--session-id", type=str, default=None,
                   help="会话 ID (默认自动生成)")
    return p.parse_args()


def run(args):
    # ── serve-only 模式：仅启动 API 服务器，不运行 AI 引擎 ──
    if args.serve_only:
        import uvicorn
        from backend.api.app import create_app
        from backend.webrtc.service import init_webrtc
        from backend.websocket.broadcaster import get_broadcaster

        session_id = args.session_id or f"smartsop-{uuid.uuid4().hex[:8]}"
        print(f"\n[SERVER] 启动 Backend API 服务 (serve-only 模式)...")
        print(f"  Session ID: {session_id}")
        print(f"  启动引擎:   POST http://{args.host}:{args.port}/api/v1/engine/start")
        print(f"  停止引擎:   POST http://{args.host}:{args.port}/api/v1/engine/stop")
        print(f"  健康检查:   http://{args.host}:{args.port}/health")
        print(f"  API 文档:   http://{args.host}:{args.port}/docs")

        # 创建事件循环
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)

        # 初始化 WebRTC 服务
        init_webrtc()

        # 初始化 WebSocket 广播器
        broadcaster = get_broadcaster()
        broadcaster.set_event_loop(_loop)

        # 更新会话状态
        from backend.api.v1.session import update_session_state
        update_session_state(
            session_id=session_id,
            state_machine_state="待机",
            host=args.host,
            port=args.port,
        )

        # 存储事件循环供引擎使用
        import backend.engine.runner as _eng_runner
        _eng_runner._uvicorn_event_loop = _loop

        # 设置默认视频路径（前端点击启动时使用此路径）
        _engine = _eng_runner.get_engine_controller()
        _engine.video_path = str(DEFAULT_VIDEO)
        print(f"  默认视频:   {DEFAULT_VIDEO}")

        app = create_app()
        config = uvicorn.Config(
            app, host=args.host, port=args.port,
            log_level="info",
            ws="websockets",
        )
        server = uvicorn.Server(config)
        try:
            _loop.run_until_complete(server.serve())
        except KeyboardInterrupt:
            print("\n[SERVER] 已停止")
        return

    video_path = Path(args.video)
    if not video_path.exists(): print(f"[ERROR] Video not found: {video_path}"); sys.exit(1)

    device = detect_device(args.device)
    gpu_idx = int(device)
    device_name = torch.cuda.get_device_name(gpu_idx)

    print(f"\n{'=' * 60}\n  Perception Pipeline + SOP State Machine\n{'=' * 60}\n")

    use_sop_mode = args.sop_model is not None

    # ── 加载感知模型 ─────────────────────────────────────────────────
    _rtmpose_model_path = args.rtmpose_model

    # Perception pipeline: 只加载 YOLO 检测器 + 跟踪器（不加载 safety）
    if use_sop_mode:
        print("[INFO] SOP mode enabled")
        perception = SOPPerceptionPipeline(
            safety_model=None,  # safety 单独加载
            sop_model=args.sop_model, rtmpose_model=None,
            conf_threshold=args.conf, device=device, track_buffer=args.track_buffer,
        )
    else:
        perception = PerceptionPipeline(
            det_model=args.det_model, rtmpose_model=None,
            safety_model=None,  # safety 单独加载
            conf_threshold=args.conf, device=device, track_buffer=args.track_buffer,
        )

    # ── 提取模型引用（供 YOLO 线程使用）────────────────────────────
    _sop_det = getattr(perception, 'sop_detector', None)
    _rod_det = getattr(perception, 'rod_detector', None)
    # YOLO model 对象（predict() 检测 + ClassFixedTracker 固定ID跟踪）
    _yolo_model = _sop_det.model if _sop_det is not None else (_rod_det.model if _rod_det is not None else None)
    if _yolo_model is not None:
        _yolo_device = _sop_det._yolo_device if _sop_det else _rod_det._yolo_device
        print(f"[INFO] YOLO predict() + ClassFixedTracker 模式 (device={_yolo_device})")

    # ── Safety 模型（可选，单独加载）──────────────────────────────────
    _safety_det = None
    if args.safety_model:
        from detectors import SafetyDetector
        _safety_det = SafetyDetector(model_path=args.safety_model, device=device)
        print(f"[INFO] Safety 模型已加载: {args.safety_model}")
    _safety_batch_counter = 0
    _safety_every_n = 15  # 每 15 帧跑一次 safety（劳保变化很慢）
    _separate_pose = None
    if _rtmpose_model_path or True:  # 始终加载，用于 S2 交互
        try:
            from pose import RTMPose as _RTMPose
            _separate_pose = _RTMPose(model_path=_rtmpose_model_path)
            print("[INFO] RTMPose 独立线程已加载")
        except Exception as e:
            print(f"[WARN] RTMPose 加载失败，姿态估计禁用: {e}")

    settings = Settings.from_yaml()
    state_machine = SOPStateMachine(settings=settings)
    rules_engine = RulesEngine()
    event_bus = EventBus()
    event_bus.register_state_machine(state_machine)

    # 每次运行创建独立截图子目录
    _run_ts = time.strftime("%Y%m%d_%H%M%S")
    _run_snapshot_dir = _SNAPSHOT_DIR / f"run_{_run_ts}"
    _run_snapshot_dir.mkdir(parents=True, exist_ok=True)
    state_machine.set_run_snapshot_dir(_run_snapshot_dir)
    print(f"[INFO] 截图目录: {_run_snapshot_dir}")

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
    last_perception = None
    batch_size = args.batch_size

    # ── 渲染帧率 ──────────────────────────────────────────────────────
    # 默认: 按视频原始帧率播放（流畅）；--no-smooth: 按 render_fps 播放
    if args.no_smooth:
        render_interval = 1.0 / args.render_fps
        print(f"[INFO] 渲染={args.render_fps}FPS (去掉 --no-smooth 可切换原始帧率播放)")
    else:
        render_interval = 1.0 / fps_video
        print(f"[INFO] 平滑模式: 渲染={fps_video:.1f}FPS, 检测每{skip_frames}帧")

    # ═══════════════════════════════════════════════════════════════════════
    # 4-Thread Pipeline: decode → YOLO(batch) → RTMPose(async) → render
    # ═══════════════════════════════════════════════════════════════════════

    _frame_q = queue.Queue(maxsize=batch_size * 2)
    _lock = threading.Lock()
    _stop = threading.Event()
    _pose_needed = threading.Event()

    _class_tracker = ClassFixedTracker(max_lost_frames=-1)

    _shared = {
        "frame": first_frame.copy(),
        "frame_no": 0,
        "yolo_result": None,     # YOLO + tracking 结果
        "merged_result": None,   # YOLO + RTMPose 合并结果
        "merged_frame_no": 0,
        "eof": False,
    }

    # ── Thread 1: Decode (逐帧读取，按原始帧率限速) ─────────────────────
    def _decode_thread():
        nonlocal frame_no
        _frame_interval = 1.0 / fps_video  # 按原始帧率限速
        while not _stop.is_set():
            with _lock:
                is_paused = paused
            if is_paused:
                time.sleep(0.01)
                continue
            _t_read = time.time()
            ret, frm = cap.read()
            if not ret:
                with _lock:
                    _shared["eof"] = True
                break
            # 按原始帧率限速，确保播放节奏与视频时间轴对齐
            _elapsed = time.time() - _t_read
            _sleep = _frame_interval - _elapsed
            if _sleep > 0:
                time.sleep(_sleep)
            with _lock:
                frame_no += 1
                _shared["frame"] = frm
                _shared["frame_no"] = frame_no
                fn = frame_no
            # 所有帧都入队，由 YOLO 线程控制推理频率
            item = (frm.copy(), fn)
            try:
                _frame_q.put_nowait(item)
            except queue.Full:
                try:
                    _frame_q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    _frame_q.put_nowait(item)
                except queue.Full:
                    pass

    # ── Thread 2: YOLO Inference (batch=N, no pose) ───────────────────────
    def _yolo_thread():
        nonlocal detect_count, _safety_batch_counter
        _empty_kpts = np.zeros((17, 3), dtype=np.float32)
        _class_names = _sop_det.class_names if _sop_det else (_rod_det.class_names if _rod_det else {})
        _logged_first = False
        print(f"[YOLO] 线程已启动 (class_names={_class_names})")

        while not _stop.is_set():
            try:
                # ── 攒批（所有帧入队，非推理帧仅跳过不做 YOLO） ──
                batch = []
                while len(batch) < batch_size:
                    try:
                        item = _frame_q.get(timeout=0.5)
                        # skip_frames 控制推理频率：只有符合条件的帧才做推理
                        if item[1] % skip_frames == 1:
                            batch.append(item)
                    except queue.Empty:
                        break
                if not batch:
                    continue

                frames_list = [f for f, _ in batch]
                fns = [fn for _, fn in batch]
                n = len(frames_list)

                # ── Safety: S0 完成后停止检测，否则每 N 帧跑一次 ──────────
                _cur_sm_state = state_machine.current_state.value
                _s0_done = not _cur_sm_state.startswith("S0")
                run_safety = (_safety_det is not None and not _s0_done and
                             _safety_batch_counter % _safety_every_n == 0)
                _safety_batch_counter += n
                if run_safety:
                    safety_batch = _safety_det.detect_batch(frames_list, imgsz=args.imgsz)
                else:
                    safety_batch = [[] for _ in range(n)]

                # ── YOLO predict() + ClassFixedTracker（每个类别固定ID）────
                for i in range(n):
                    detect_count += 1
                    fn = fns[i]
                    frame = frames_list[i]

                    # YOLO 检测（predict 而非 track，由 ClassFixedTracker 管理 ID）
                    det_results = _yolo_model.predict(
                        frame, conf=args.conf,
                        verbose=False, device=_yolo_device, imgsz=args.imgsz,
                    )
                    det_result = det_results[0]

                    # 解析检测 → 按类别保留最高置信度 + ROI 过滤
                    _raw_dets: list[dict] = []
                    if det_result.boxes is not None and len(det_result.boxes) > 0:
                        _boxes = det_result.boxes.xyxy.cpu().numpy()
                        _confs = det_result.boxes.conf.cpu().numpy()
                        _cls_ids = det_result.boxes.cls.cpu().numpy().astype(int)

                        _best_per_cls: dict[int, tuple] = {}
                        for j in range(len(_boxes)):
                            _cid = int(_cls_ids[j])
                            _c = float(_confs[j])
                            if _cid not in _best_per_cls or _c > _best_per_cls[_cid][1]:
                                _best_per_cls[_cid] = (_boxes[j], _c)

                        for _cid, (_bbox, _conf) in _best_per_cls.items():
                            _bx1, _by1, _bx2, _by2 = _bbox
                            if roi:
                                _cx = (_bx1 + _bx2) / 2
                                _cy = (_by1 + _by2) / 2
                                _rx, _ry, _rw, _rh = roi
                                if _cx < _rx or _cx > _rx + _rw or _cy < _ry or _cy > _ry + _rh:
                                    continue
                            _name = _class_names.get(_cid, f"cls{_cid}")
                            _raw_dets.append({
                                "class_id": _cid, "class_name": _name,
                                "bbox": _bbox.tolist(),
                                "conf": _conf,
                            })

                    # ClassFixedTracker 更新：每个类别固定 track_id + 卡尔曼平滑
                    _active_tracks = _class_tracker.update(_raw_dets)
                    _track_map = {t.class_name: t for t in _active_tracks}

                    rod_dets = []
                    sop_dets = []
                    _raw_det_count = len(_raw_dets)
                    _det_classes = {d["class_name"] for d in _raw_dets}
                    for _det in _raw_dets:
                        _track = _track_map.get(_det["class_name"])
                        _tid = _track.track_id if _track else -1
                        _smooth_bbox = _track.bbox.tolist() if _track else _det["bbox"]
                        det = {
                            "class_id": _det["class_id"],
                            "class_name": _det["class_name"],
                            "bbox": _smooth_bbox,
                            "conf": _det["conf"],
                            "track_id": _tid,
                        }
                        if _det["class_name"] == "rod":
                            rod_dets.append(det)
                        sop_dets.append(det)

                    # 添加 tracker 预测位置（目标暂时消失时的静止预测）
                    for _track in _active_tracks:
                        if _track.class_name not in _det_classes and _track.class_name != "rod":
                            sop_dets.append({
                                "class_id": -1,
                                "class_name": _track.class_name,
                                "bbox": _track.bbox.tolist(),
                                "conf": _track.conf,
                                "track_id": _track.track_id,
                                "is_predicted": True,
                            })

                    # 按当前状态的 active_detection_classes 过滤 sop_dets
                    # S2 及之后不再显示 lever（已被拆卸）
                    if use_sop_mode:
                        _active_cls = state_machine.active_detection_classes
                        sop_dets = [d for d in sop_dets if d["class_name"] in _active_cls]

                    # 构建 PerceptionResult
                    perc_result = PerceptionResult(
                        frame_id=detect_count,
                        safety_detections=safety_batch[i],
                        sop_detections=sop_dets if use_sop_mode else [],
                    )

                    # Rod 跟踪结果（ClassFixedTracker 固定ID）
                    for rod in rod_dets:
                        orientation = classify_orientation(np.array(rod["bbox"]))
                        perc_result.rods.append({
                            "track_id": rod["track_id"],
                            "bbox": rod["bbox"],
                            "conf": rod["conf"],
                            "orientation": orientation,
                        })
                        perc_result.person_keypoints[rod["track_id"]] = _empty_kpts.copy()

                    with _lock:
                        _shared["yolo_result"] = perc_result
                        _shared["merged_result"] = perc_result
                        _shared["merged_frame_no"] = fn

                    # 首次检测确认输出
                    if not _logged_first:
                        _logged_first = True
                        det_names = [d["class_name"] for d in sop_dets]
                        rod_names = [d["class_name"] for d in rod_dets]
                        print(f"[YOLO] 首次检测 frame={fn}: "
                              f"原始检测={_raw_det_count}个, "
                              f"ROI后={len(sop_dets)}个{det_names}, "
                              f"rod={len(rod_dets)}个{rod_names}")

                    if _separate_pose is not None and detect_count % pose_skip_frames == 1:
                        _pose_needed.set()

            except Exception as e:
                print(f"[YOLO] 线程异常: {type(e).__name__}: {e}")
                import traceback; traceback.print_exc()

    # ── Thread 3: RTMPose (async, separate CUDA stream) ───────────────────
    def _pose_thread():
        while not _stop.is_set():
            if not _pose_needed.wait(timeout=0.5):
                continue
            _pose_needed.clear()
            with _lock:
                yolo_res = _shared["yolo_result"]
                cur_frame = _shared["frame"]
                fn = _shared["merged_frame_no"]
            if yolo_res is None or cur_frame is None:
                continue
            h_f, w_f = cur_frame.shape[:2]
            needs_pose = False
            if yolo_res.rods:
                for rod in yolo_res.rods:
                    tid = rod["track_id"]
                    if tid not in yolo_res.person_keypoints or (
                        hasattr(yolo_res.person_keypoints.get(tid), "shape") and
                        yolo_res.person_keypoints[tid].sum() == 0
                    ):
                        needs_pose = True
                        break
            elif yolo_res.sop_detections:
                detergent_dets = [d for d in yolo_res.sop_detections if d["class_name"] == "detergent"]
                if detergent_dets:
                    needs_pose = True
            if not needs_pose:
                continue
            try:
                merged = copy.deepcopy(yolo_res)
                if merged.rods:
                    for rod in merged.rods:
                        track_bbox = np.array(rod["bbox"], dtype=np.float32)
                        pb = _expand_to_person(track_bbox, w_f, h_f)
                        kpts = _separate_pose(cur_frame.copy(), *pb)
                        merged.person_keypoints[rod["track_id"]] = kpts
                else:
                    detergent_dets = [d for d in merged.sop_detections if d["class_name"] == "detergent"]
                    if detergent_dets:
                        det_bbox = detergent_dets[0]["bbox"]
                        cx = (det_bbox[0] + det_bbox[2]) / 2
                        cy = (det_bbox[1] + det_bbox[3]) / 2
                        dw, dh = det_bbox[2] - det_bbox[0], det_bbox[3] - det_bbox[1]
                        sz = max(dw, dh) * 3.0 * 1.5
                        pb = np.array([
                            max(0, cx - sz/2), max(0, cy - sz/2),
                            min(w_f, cx + sz/2), min(h_f, cy + sz/2)
                        ], dtype=np.float32)
                        kpts = _separate_pose(cur_frame.copy(), *pb)
                        merged.person_keypoints[-1] = kpts
                with _lock:
                    if _shared["merged_frame_no"] == fn:
                        _shared["merged_result"] = merged
            except Exception as e:
                print(f"[RTMPose] error: {e}")

    # ── 启动 3 个后台线程（Thread 4 = 主线程 render）─────────────────────
    t_decode = threading.Thread(target=_decode_thread, daemon=True)
    t_yolo = threading.Thread(target=_yolo_thread, daemon=True)
    t_pose = threading.Thread(target=_pose_thread, daemon=True)
    t_decode.start(); t_yolo.start(); t_pose.start()

    print(f"\n[INFO] 4-thread pipeline: decode + YOLO(batch={batch_size}) + RTMPose + render({'smooth' if not args.no_smooth else str(args.render_fps)+'fps'})")
    print(f"{'=' * 60}")

    # ═════════════════════════════════════════════════════════════════════
    # Backend API Server (uvicorn in background thread)
    # ═════════════════════════════════════════════════════════════════════
    _webrtc_manager = None
    _uvicorn_loop = None
    session_id = args.session_id or f"smartsop-{uuid.uuid4().hex[:8]}"

    if args.serve:
        print(f"\n[SERVER] 启动 Backend API 服务...")
        _server_ready = threading.Event()
        _server_error = None

        def _start_uvicorn():
            nonlocal _uvicorn_loop, _server_error
            import uvicorn
            from backend.api.app import create_app
            from backend.webrtc.service import init_webrtc, get_manager
            from backend.websocket.broadcaster import get_broadcaster
            from backend.api.v1.session import update_session_state

            try:
                # 创建新的事件循环
                _uvicorn_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(_uvicorn_loop)

                # 初始化 WebRTC 服务
                init_webrtc()

                # 初始化 WebSocket 广播器并注入事件循环
                broadcaster = get_broadcaster()
                broadcaster.set_event_loop(_uvicorn_loop)

                # 更新会话状态
                update_session_state(
                    session_id=session_id,
                    state_machine_state=state_machine.current_state.value,
                    host=args.host,
                    port=args.port,
                )

                # 存储事件循环供引擎使用
                import backend.engine.runner as _eng_runner
                _eng_runner._uvicorn_event_loop = _uvicorn_loop

                app = create_app()
                config = uvicorn.Config(
                    app, host=args.host, port=args.port,
                    log_level="warning",
                    ws="websockets",
                )
                server = uvicorn.Server(config)
                _server_ready.set()
                _uvicorn_loop.run_until_complete(server.serve())
            except Exception as e:
                _server_error = e
                _server_ready.set()
                print(f"[SERVER] 启动失败: {e}")

        t_server = threading.Thread(target=_start_uvicorn, daemon=True)
        t_server.start()
        _server_ready.wait(timeout=10.0)

        if _server_error:
            print(f"[SERVER] 错误: {_server_error}")
        else:
            # 获取 WebRTC manager 引用
            from backend.webrtc.service import get_manager as _get_webrtc_mgr
            from backend.websocket.broadcaster import get_broadcaster as _get_bc
            try:
                _webrtc_manager = _get_webrtc_mgr()
                _broadcaster = _get_bc()
                # 连接 EventBus → WebSocket 广播器
                event_bus.set_broadcaster(_broadcaster, session_id)
                print(f"[SERVER] 已启动: http://{args.host}:{args.port}")
                print(f"  WebRTC Offer: POST http://{args.host}:{args.port}/webrtc/offer")
                print(f"  WebSocket:    ws://{args.host}:{args.port}/ws/{session_id}")
                print(f"  API Docs:     http://{args.host}:{args.port}/docs")
                print(f"  Health:       http://{args.host}:{args.port}/health")
                print(f"  Session:      http://{args.host}:{args.port}/api/v1/session")
                print(f"  Engine Start: POST http://{args.host}:{args.port}/api/v1/engine/start")
                print(f"  Engine Stop:  POST http://{args.host}:{args.port}/api/v1/engine/stop")
            except Exception as e:
                print(f"[SERVER] 引用获取失败: {e}")
                _webrtc_manager = None
    else:
        print(f"\n[INFO] 未启用 API 服务 (添加 --serve 启动 WebRTC + WebSocket + REST)")

    # ── Thread 4: Render (main thread, absolute timing) ─────────────────────
    _render_start = time.time()
    _render_frame_count = 0
    _prev_state_for_snapshot = state_machine.current_state.value
    try:
        while True:
            # 绝对时间戳控制：确保视频按原始帧率播放，不加速不减速
            if not paused:
                target_time = _render_start + _render_frame_count * render_interval
                now = time.time()
                sleep_time = target_time - now
                if sleep_time > 0.001:
                    time.sleep(sleep_time - 0.001)
                _render_frame_count += 1
            else:
                time.sleep(0.03)

            with _lock:
                frame = _shared["frame"].copy()
                fn = _shared["frame_no"]
                merged = _shared["merged_result"]
                is_eof = _shared["eof"]
                is_paused = paused

            if is_eof and fn <= frame_no:
                print(f"\n[INFO] Video finished ({fn} frames)"); break

            # ── 处理新的合并结果 → 发布事件 + 终端输出 ──
            if merged is not None and merged is not last_perception:
                last_perception = merged
                _prev_state = state_machine.current_state.value

                if merged.safety_detections:
                    event_bus.publish_safety(SafetyEvent(
                        frame_id=fn, detections=merged.safety_detections))

                if use_sop_mode and merged.sop_detections:
                    # 状态感知过滤：只发布当前状态相关的检测类别
                    _active = state_machine.active_detection_classes
                    _filtered = [d for d in merged.sop_detections
                                 if d["class_name"] in _active]
                    if _filtered:
                        event_bus.publish_sop_detection(SOPDetectionEvent(
                            frame_id=fn, timestamp=fn / fps_video,
                            detections=_filtered))

                for rod in merged.rods:
                    curr_bbox = rod["bbox"]
                    delta_cy = 0.0; orientation_changed = False
                    if prev_rod_bbox is not None:
                        motion = compute_rod_motion(prev_rod_bbox, curr_bbox)
                        delta_cy = motion["delta_cy"]
                        orientation_changed = motion["orientation_changed"]
                    event_bus.publish_rod_motion(RodMotionEvent(
                        frame_id=fn, track_id=rod["track_id"],
                        bbox=tuple(curr_bbox), orientation=rod["orientation"],
                        delta_cy=delta_cy, orientation_changed=orientation_changed))
                    prev_rod_bbox = curr_bbox

                # ── 终端识别状态输出 ──
                _cur_state = state_machine.current_state.value
                _det_summary = []
                if merged.safety_detections:
                    ppe_names = [d["class_name"] for d in merged.safety_detections]
                    _det_summary.append(f"safety={len(ppe_names)}个{ppe_names}")
                if merged.sop_detections:
                    sop_names = [d["class_name"] for d in merged.sop_detections]
                    _det_summary.append(f"sop={len(sop_names)}个{sop_names}")
                if merged.rods:
                    rod_info = [f"ID{r['track_id']}[{r['orientation'][0].upper()}]" for r in merged.rods]
                    _det_summary.append(f"rod={rod_info}")
                if _det_summary:
                    print(f"\n[Frame {fn:05d} | {fn/fps_video:.2f}s | {_cur_state}]")
                    for s in _det_summary:
                        print(f"  {s}")

            # ── 可视化（先绘制识别框，确保截图包含检测结果）──────────────
            draw_result = last_perception
            if draw_result is not None:
                draw_detections(frame, draw_result.rods, draw_result.person_keypoints,
                                sop_state=state_machine.current_state.value)
                draw_sop_detections(frame, draw_result.sop_detections)
                draw_safety_overlay(frame, draw_result.safety_detections,
                                    state_machine.get_safety_status())
                if roi:
                    draw_roi_overlay(frame, roi)
            draw_state_overlay(frame, state_machine.current_state.value)

            # ── 状态转换截图（在绘制识别框之后保存，确保截图带框）──────────
            _new_state = state_machine.current_state.value
            if _new_state != _prev_state_for_snapshot:
                _pending_snap = state_machine.pop_pending_snapshot()
                if _pending_snap is not None:
                    # 使用自定义标签保存快照
                    save_state_snapshot(frame, fn, _prev_state_for_snapshot,
                                        _pending_snap["label"],
                                        snapshot_dir=_run_snapshot_dir)
                    print(f"\n  >>> 状态完成: {_prev_state_for_snapshot} -> {_new_state} [{_pending_snap['label']}]")
                else:
                    print(f"\n  >>> 状态转换: {_prev_state_for_snapshot} -> {_new_state}")
                    save_state_snapshot(frame, fn, _prev_state_for_snapshot, _new_state,
                                        snapshot_dir=_run_snapshot_dir)
                _prev_state_for_snapshot = _new_state
                # 更新 session API 端点状态
                if args.serve:
                    try:
                        from backend.api.v1.session import update_session_state
                        update_session_state(state_machine_state=_new_state)
                    except Exception:
                        pass

            # ── 待处理快照请求（状态机主动请求的额外截图）────────────
            _snap_req = state_machine.pop_pending_snapshot()
            if _snap_req is not None:
                save_state_snapshot(frame, fn, state_machine.current_state.value,
                                    _snap_req["label"],
                                    snapshot_dir=_run_snapshot_dir)

            t_now = time.time(); dt = t_now - t_prev
            fps = 1.0 / dt if dt > 0 else 0.0; t_prev = t_now
            rod_count = len(draw_result.rods) if draw_result else 0
            draw_hud(frame, fn, total_frames, fps, rod_count, is_paused,
                     device_name, _zoom_state["zoom"])

            # ── WebRTC 帧推送（跨线程安全）───────────────────────────
            if _webrtc_manager is not None and _uvicorn_loop is not None:
                try:
                    asyncio.run_coroutine_threadsafe(
                        _webrtc_manager.push_frame_all(frame), _uvicorn_loop
                    )
                except Exception:
                    pass

            cv2.imshow(window_name, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                print("\n[INFO] User quit"); break
            elif key in (ord("p"), ord(" ")):
                with _lock:
                    paused = not paused
                    if not paused:
                        # resume 时重置时间基准，避免补帧爆发
                        _render_start = time.time()
                        _render_frame_count = 0
                print(f"[INFO] {'Paused' if paused else 'Resumed'}")

    finally:
        _stop.set()
        t_decode.join(timeout=2.0)
        t_yolo.join(timeout=2.0)
        t_pose.join(timeout=2.0)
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
