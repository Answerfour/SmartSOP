"""
AI Engine Controller
────────────────────
控制 AI 引擎的生命周期：启动、停止、循环播放。
引擎在独立线程中运行，通过 WebRTC 推送视频帧，通过 EventBus 推送状态事件。
"""

from __future__ import annotations

import asyncio
import logging
import queue
import sys
import threading
import time
import copy
import uuid
from pathlib import Path
from typing import Optional, Any

import numpy as np

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VIDEO_DIR = _PROJECT_ROOT / "storage" / "video"
_SNAPSHOT_DIR = _PROJECT_ROOT / "storage" / "snapshots"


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


def _find_default_video() -> Optional[Path]:
    """查找默认视频文件（processing 目录优先，然后 pending）"""
    for subdir in ["processing", "pending"]:
        d = _VIDEO_DIR / subdir
        if d.exists():
            # 优先使用不带 step 后缀的完整视频
            for f in sorted(d.glob("*.mp4")):
                if "step" not in f.name:
                    return f
            for f in sorted(d.glob("*.mp4")):
                return f
    return None


class EngineController:
    """
    AI 引擎控制器

    - start(): 启动引擎线程（加载模型 → 播放视频 → 识别 → 推送）
    - stop():  停止引擎线程
    - status:  当前状态 (idle / running / stopping)
    """

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._state = "idle"
        self._lock = threading.Lock()
        self._session_id: str = ""
        self._error: Optional[str] = None

        # 配置参数
        self.video_path: Optional[str] = None
        self.sop_model_path: Optional[str] = None
        self.safety_model_path: Optional[str] = None
        self.det_model_path: Optional[str] = None
        self.device: str = "gpu"
        self.conf_threshold: float = 0.15
        self.batch_size: int = 4
        self.skip_frames: int = 2
        self.imgsz: int = 640
        self.roi: tuple = (556, 355, 1635, 1119)
        self.loop: bool = True  # 循环播放
        self.realtime: bool = True  # 实时播放（按原始帧率限速）

    @property
    def state(self) -> str:
        return self._state

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def error(self) -> Optional[str]:
        return self._error

    def start(
        self,
        video_path: Optional[str] = None,
        sop_model: Optional[str] = None,
        safety_model: Optional[str] = None,
        loop: bool = True,
        realtime: bool = True,
        session_id: Optional[str] = None,
    ) -> dict:
        """启动 AI 引擎"""
        with self._lock:
            if self._state == "running":
                return {"status": "already_running", "session_id": self._session_id}

            self._stop_event.clear()
            self._error = None
            self._session_id = session_id or f"smartsop-{uuid.uuid4().hex[:8]}"
            self.loop = loop
            self.realtime = realtime

            if video_path:
                self.video_path = video_path
            if sop_model:
                self.sop_model_path = sop_model
            if safety_model:
                self.safety_model_path = safety_model

            self._state = "running"
            self._thread = threading.Thread(
                target=self._engine_loop, daemon=True, name="ai-engine"
            )
            self._thread.start()

            logger.info(f"[Engine] Started: session={self._session_id}")
            return {
                "status": "started",
                "session_id": self._session_id,
                "video": self.video_path,
            }

    def stop(self) -> dict:
        """停止 AI 引擎"""
        with self._lock:
            if self._state != "running":
                return {"status": "not_running", "state": self._state}
            self._state = "stopping"
            self._stop_event.set()

        # 等待线程结束（最多 10 秒）
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=10.0)

        with self._lock:
            self._state = "idle"
            logger.info("[Engine] Stopped")
            return {"status": "stopped"}

    def get_status(self) -> dict:
        """获取引擎状态"""
        return {
            "state": self._state,
            "session_id": self._session_id,
            "loop": self.loop,
            "video": self.video_path,
            "error": self._error,
        }

    def _engine_loop(self):
        """AI 引擎主循环（在独立线程中运行）"""
        import cv2
        import torch

        # 延迟导入 AI 引擎模块
        sys.path.insert(0, str(_PROJECT_ROOT / "ai-engine"))
        sys.path.insert(0, str(_PROJECT_ROOT))

        try:
            from perception import PerceptionPipeline, SOPPerceptionPipeline
            from perception import _expand_to_person, PerceptionResult, classify_orientation
            from utils import compute_rod_motion
            from tracking import ClassFixedTracker
            from backend import (
                SOPStateMachine, RulesEngine, Settings,
                SafetyEvent, RodMotionEvent, EventBus,
                SOPDetectionEvent, HandInteractionEvent,
            )
        except ImportError as e:
            self._error = f"模块导入失败: {e}"
            self._state = "idle"
            logger.error(f"[Engine] Import error: {e}")
            return

        # ── 确定视频路径 ──
        video_path = self.video_path
        if not video_path:
            default = _find_default_video()
            if default:
                video_path = str(default)
                self.video_path = video_path
            else:
                self._error = "未找到视频文件"
                self._state = "idle"
                logger.error("[Engine] No video file found")
                return

        # ── 设备检测 ──
        device = "0" if self.device in ("gpu", "auto") else self.device

        # ── 加载模型 ──
        logger.info("[Engine] Loading models...")
        use_sop_mode = self.sop_model_path is not None

        try:
            if use_sop_mode:
                perception = SOPPerceptionPipeline(
                    safety_model=None,
                    sop_model=self.sop_model_path,
                    rtmpose_model=None,
                    conf_threshold=self.conf_threshold,
                    device=device,
                    track_buffer=30,
                )
            else:
                perception = PerceptionPipeline(
                    det_model=str(_PROJECT_ROOT / "models" / "detection" / "yolo12s-rod.pt"),
                    rtmpose_model=None,
                    safety_model=None,
                    conf_threshold=self.conf_threshold,
                    device=device,
                    track_buffer=30,
                )
        except Exception as e:
            self._error = f"模型加载失败: {e}"
            self._state = "idle"
            logger.error(f"[Engine] Model load error: {e}")
            return

        _sop_det = getattr(perception, 'sop_detector', None)
        _rod_det = getattr(perception, 'rod_detector', None)
        _yolo_model = _sop_det.model if _sop_det else (_rod_det.model if _rod_det else None)
        _class_names = _sop_det.class_names if _sop_det else (_rod_det.class_names if _rod_det else {})
        _yolo_device = _sop_det._yolo_device if _sop_det else _rod_det._yolo_device

        # Safety 模型
        _safety_det = None
        if self.safety_model_path:
            try:
                from detectors import SafetyDetector
                _safety_det = SafetyDetector(model_path=self.safety_model_path, device=device)
                logger.info(f"[Engine] Safety model loaded: {self.safety_model_path}")
            except Exception as e:
                logger.warning(f"[Engine] Safety model load failed: {e}")

        # RTMPose
        _separate_pose = None
        try:
            from pose import RTMPose as _RTMPose
            _separate_pose = _RTMPose(model_path=None)
            logger.info("[Engine] RTMPose loaded")
        except Exception as e:
            logger.warning(f"[Engine] RTMPose load failed: {e}")

        # ── 状态机 & 事件总线 ──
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
        logger.info(f"[Engine] 截图目录: {_run_snapshot_dir}")

        # 连接 WebSocket 广播器
        _broadcaster = None
        try:
            from backend.websocket.broadcaster import get_broadcaster
            _broadcaster = get_broadcaster()
            event_bus.set_broadcaster(_broadcaster, self._session_id)
            logger.info(f"[Engine] EventBus connected to broadcaster, session={self._session_id}")
        except Exception as e:
            logger.warning(f"[Engine] Broadcaster connection failed: {e}")

        # 更新 session 状态
        try:
            from backend.api.v1.session import update_session_state
            update_session_state(
                session_id=self._session_id,
                state_machine_state=state_machine.current_state.value,
            )
        except Exception:
            pass

        # 获取 WebRTC manager
        _webrtc_manager = None
        _uvicorn_loop = None
        try:
            from backend.webrtc.service import get_manager
            _webrtc_manager = get_manager()
            # 使用全局共享的 uvicorn 事件循环
            _uvicorn_loop = _uvicorn_event_loop
            if _uvicorn_loop is None:
                try:
                    _uvicorn_loop = asyncio.get_event_loop()
                except RuntimeError:
                    pass
            logger.info(f"[Engine] WebRTC manager acquired, loop={_uvicorn_loop is not None}")
        except Exception as e:
            logger.warning(f"[Engine] WebRTC manager not available: {e}")

        if _webrtc_manager is None or _uvicorn_loop is None:
            logger.warning(f"[Engine] WebRTC disabled: manager={_webrtc_manager is not None}, loop={_uvicorn_loop is not None}")

        logger.info(f"[Engine] Starting video processing: {video_path}")

        # ── 视频处理循环（支持 loop）──
        _round = 0
        while not self._stop_event.is_set():
            _round += 1
            logger.info(f"[Engine] === Round {_round} ===")

            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                self._error = f"无法打开视频: {video_path}"
                self._state = "idle"
                logger.error(f"[Engine] Cannot open video: {video_path}")
                return

            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps_video = cap.get(cv2.CAP_PROP_FPS) or 30.0
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            logger.info(f"[Engine] Video: {width}x{height}, {total_frames} frames, {fps_video:.1f} FPS")

            # 重置状态机（新一轮）
            if _round > 1:
                state_machine = SOPStateMachine(settings=settings)
                rules_engine = RulesEngine()
                event_bus = EventBus()
                event_bus.register_state_machine(state_machine)
                # 新一轮使用新的截图子目录
                _run_ts = time.strftime("%Y%m%d_%H%M%S")
                _run_snapshot_dir = _SNAPSHOT_DIR / f"run_{_run_ts}"
                _run_snapshot_dir.mkdir(parents=True, exist_ok=True)
                state_machine.set_run_snapshot_dir(_run_snapshot_dir)
                if _broadcaster:
                    event_bus.set_broadcaster(_broadcaster, self._session_id)
                try:
                    from backend.api.v1.session import update_session_state
                    update_session_state(state_machine_state=state_machine.current_state.value)
                except Exception:
                    pass

            frame_no = 0
            detect_count = 0
            prev_rod_bbox = None
            last_perception = None
            _safety_batch_counter = 0
            _safety_every_n = 15
            pose_skip_frames = 3
            roi = self.roi
            render_interval = 1.0 / fps_video

            # 类别固定ID跟踪器（每个类别始终唯一 track_id，短暂消失后恢复同一 ID）
            _class_tracker = ClassFixedTracker(max_lost_frames=-1)

            # 帧队列（decode → YOLO）
            _frame_q = queue.Queue(maxsize=self.batch_size * 2)
            _lock = threading.Lock()
            _pose_needed = threading.Event()

            _shared = {
                "frame": None,
                "frame_no": 0,
                "yolo_result": None,
                "merged_result": None,
                "merged_frame_no": 0,
                "eof": False,
            }

            ret, first_frame = cap.read()
            if not ret:
                logger.error("[Engine] Cannot read first frame")
                cap.release()
                break
            _shared["frame"] = first_frame

            # ── Decode 线程 ──
            _frame_interval = 1.0 / fps_video  # 按原始帧率限速

            def _decode_thread():
                nonlocal frame_no
                while not self._stop_event.is_set():
                    if self.realtime:
                        _t_read = time.time()
                    ret, frm = cap.read()
                    if not ret:
                        with _lock:
                            _shared["eof"] = True
                        break
                    # 按原始帧率限速（实时模式）
                    if self.realtime:
                        _elapsed = time.time() - _t_read
                        _sleep = _frame_interval - _elapsed
                        if _sleep > 0:
                            time.sleep(_sleep)
                    with _lock:
                        frame_no += 1
                        _shared["frame"] = frm
                        _shared["frame_no"] = frame_no
                        fn = frame_no
                    if fn % self.skip_frames == 1:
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

            # ── YOLO 线程 ──
            def _yolo_thread():
                nonlocal detect_count, _safety_batch_counter
                _empty_kpts = np.zeros((17, 3), dtype=np.float32)

                while not self._stop_event.is_set():
                    try:
                        batch = []
                        while len(batch) < self.batch_size:
                            try:
                                item = _frame_q.get(timeout=0.5)
                                batch.append(item)
                            except queue.Empty:
                                break
                        if not batch:
                            continue

                        frames_list = [f for f, _ in batch]
                        fns = [fn for _, fn in batch]
                        n = len(frames_list)

                        _cur_sm_state = state_machine.current_state.value
                        _s0_done = not _cur_sm_state.startswith("S0")
                        run_safety = (_safety_det is not None and not _s0_done and
                                     _safety_batch_counter % _safety_every_n == 0)
                        _safety_batch_counter += n
                        if run_safety:
                            safety_batch = _safety_det.detect_batch(frames_list, imgsz=self.imgsz)
                        else:
                            safety_batch = [[] for _ in range(n)]

                        for i in range(n):
                            detect_count += 1
                            fn = fns[i]
                            frame = frames_list[i]
                            h_f, w_f = frame.shape[:2]

                            if _yolo_model is None:
                                continue

                            # YOLO 检测（predict 而非 track，由 ClassFixedTracker 管理 ID）
                            det_results = _yolo_model.predict(
                                frame, conf=self.conf_threshold,
                                verbose=False, device=_yolo_device, imgsz=self.imgsz,
                            )
                            det_result = det_results[0]

                            # 解析检测 → 按类别保留最高置信度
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
                            _det_classes = {d["class_name"] for d in _raw_dets}
                            for _det in _raw_dets:
                                _track = _track_map.get(_det["class_name"])
                                _tid = _track.track_id if _track else -1
                                # 使用卡尔曼平滑后的 bbox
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
                            _active_cls = state_machine.active_detection_classes
                            sop_dets = [d for d in sop_dets if d["class_name"] in _active_cls]

                            perc_result = PerceptionResult(
                                frame_id=detect_count,
                                safety_detections=safety_batch[i],
                                sop_detections=sop_dets if use_sop_mode else [],
                            )

                            for rod in rod_dets:
                                orientation = classify_orientation(np.array(rod["bbox"]))
                                perc_result.rods.append({
                                    "track_id": rod["track_id"], "bbox": rod["bbox"],
                                    "conf": rod["conf"], "orientation": orientation,
                                })
                                perc_result.person_keypoints[rod["track_id"]] = _empty_kpts.copy()

                            with _lock:
                                _shared["yolo_result"] = perc_result
                                _shared["merged_result"] = perc_result
                                _shared["merged_frame_no"] = fn

                            if _separate_pose is not None and detect_count % pose_skip_frames == 1:
                                _pose_needed.set()

                    except Exception as e:
                        logger.error(f"[Engine] YOLO thread error: {e}")

            # ── RTMPose 线程 ──
            def _pose_thread():
                while not self._stop_event.is_set():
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
                        if any(d["class_name"] == "detergent" for d in yolo_res.sop_detections):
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
                        with _lock:
                            if _shared["merged_frame_no"] == fn:
                                _shared["merged_result"] = merged
                    except Exception as e:
                        logger.warning(f"[Engine] Pose error: {e}")

            # ── 启动子线程 ──
            t_decode = threading.Thread(target=_decode_thread, daemon=True)
            t_yolo = threading.Thread(target=_yolo_thread, daemon=True)
            t_pose = threading.Thread(target=_pose_thread, daemon=True)
            t_decode.start()
            t_yolo.start()
            t_pose.start()

            # ── 主渲染循环（在引擎线程中，无 cv2 窗口）──
            from app.visualizer import (
                draw_detections, draw_sop_detections, draw_safety_overlay,
                draw_state_overlay, draw_hud,
            )
            # 注意：serve-only 模式无 cv2 窗口，draw_hud 不用于渲染但保留导入

            _render_start = time.time()
            _render_frame_count = 0
            _prev_state = state_machine.current_state.value
            _prev_state_for_snapshot = state_machine.current_state.value

            try:
                while not self._stop_event.is_set():
                    # 帧率控制
                    target_time = _render_start + _render_frame_count * render_interval
                    now = time.time()
                    if target_time - now > 0.001:
                        time.sleep(target_time - now - 0.001)
                    _render_frame_count += 1

                    with _lock:
                        frame = _shared["frame"]
                        fn = _shared["frame_no"]
                        merged = _shared["merged_result"]
                        is_eof = _shared["eof"]

                    if frame is None:
                        time.sleep(0.01)
                        continue

                    if is_eof and fn <= frame_no:
                        logger.info(f"[Engine] Round {_round} finished ({fn} frames)")
                        break

                    # 事件发布
                    if merged is not None and merged is not last_perception:
                        last_perception = merged
                        _prev = state_machine.current_state.value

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
                            delta_cy = 0.0
                            orientation_changed = False
                            if prev_rod_bbox is not None:
                                motion = compute_rod_motion(prev_rod_bbox, curr_bbox)
                                delta_cy = motion["delta_cy"]
                                orientation_changed = motion["orientation_changed"]
                            event_bus.publish_rod_motion(RodMotionEvent(
                                frame_id=fn, track_id=rod["track_id"],
                                bbox=tuple(curr_bbox), orientation=rod["orientation"],
                                delta_cy=delta_cy, orientation_changed=orientation_changed))
                            prev_rod_bbox = curr_bbox

                        # 状态变更更新 session
                        _new_state = state_machine.current_state.value
                        if _new_state != _prev:
                            try:
                                from backend.api.v1.session import update_session_state
                                update_session_state(state_machine_state=_new_state)
                            except Exception:
                                pass

                    # 可视化（渲染帧推送到 WebRTC）
                    render_frame = frame.copy()
                    if last_perception is not None:
                        draw_detections(render_frame, last_perception.rods,
                                       last_perception.person_keypoints,
                                       sop_state=state_machine.current_state.value)
                        draw_sop_detections(render_frame, last_perception.sop_detections)
                        draw_safety_overlay(render_frame, last_perception.safety_detections,
                                           state_machine.get_safety_status())
                    draw_state_overlay(render_frame, state_machine.current_state.value)

                    # 状态转换自动截图（在绘制识别框之后保存，确保截图带框）
                    _cur_snap_state = state_machine.current_state.value
                    if _cur_snap_state != _prev_state_for_snapshot:
                        _pending_snap = state_machine.pop_pending_snapshot()
                        try:
                            import cv2 as _cv2
                            _snap_dir = state_machine.run_snapshot_dir or _SNAPSHOT_DIR
                            _snap_dir.mkdir(parents=True, exist_ok=True)
                            if _pending_snap is not None:
                                _label = _pending_snap["label"]
                                _safe_name = _label.replace(":", "_").replace(" ", "_").replace("/", "_")
                            else:
                                _safe_name = _cur_snap_state.replace(":", "_").replace(" ", "_").replace("/", "_")
                            _ts = time.strftime("%Y%m%d_%H%M%S")
                            _snap_path = _snap_dir / f"{_safe_name}_frame{fn:05d}_{_ts}.jpg"
                            _cv2.imwrite(str(_snap_path), render_frame)
                            logger.info(f"[Engine] 状态截图已保存: {_snap_path}")
                        except Exception as e:
                            logger.debug(f"[Engine] 截图保存失败: {e}")
                        _prev_state_for_snapshot = _cur_snap_state

                    # WebRTC 帧推送
                    if _webrtc_manager is not None and _uvicorn_loop is not None:
                        try:
                            asyncio.run_coroutine_threadsafe(
                                _webrtc_manager.push_frame_all(render_frame), _uvicorn_loop
                            )
                        except Exception:
                            pass

            except Exception as e:
                logger.error(f"[Engine] Render loop error: {e}")
                import traceback
                traceback.print_exc()

            finally:
                cap.release()
                # 等待子线程结束
                t_decode.join(timeout=2.0)
                t_yolo.join(timeout=2.0)
                t_pose.join(timeout=2.0)

            # 循环检查
            if not self.loop or self._stop_event.is_set():
                break

            logger.info("[Engine] Looping: restarting video...")
            time.sleep(0.5)  # 短暂停顿后重新开始

        # 清理
        self._state = "idle"
        logger.info(f"[Engine] Engine thread exited after {_round} round(s)")


# ── 全局单例 ──
_engine_controller: Optional[EngineController] = None
_uvicorn_event_loop: Optional[asyncio.AbstractEventLoop] = None


def get_engine_controller() -> EngineController:
    """获取全局引擎控制器"""
    global _engine_controller
    if _engine_controller is None:
        _engine_controller = EngineController()
    return _engine_controller
