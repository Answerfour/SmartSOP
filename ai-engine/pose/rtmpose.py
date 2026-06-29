"""
RTMPose ONNX Runtime
─────────────────────
RTMPose 姿态估计模型的 ONNX 推理封装，支持自动下载模型、SimCC / Heatmap 双解码。

用法:
    rtm = RTMPose()                        # 自动下载 rtmpose-m
    rtm = RTMPose(model_path="xxx.onnx")   # 使用本地模型
    keypoints = rtm(frame, x1, y1, x2, y2) # 返回 (17, 3) [x, y, conf]
"""

from __future__ import annotations

import os
import ssl
import urllib.request
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import onnxruntime as ort

# ── 禁用 SSL 验证（解决企业代理 / 自签证书环境下载失败）─────────────────────
ssl._create_default_https_context = ssl._create_unverified_context
os.environ["CURL_CA_BUNDLE"] = ""
os.environ["REQUESTS_CA_BUNDLE"] = ""
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

# 全局禁用 requests SSL 验证
try:
    import requests as _requests
    _requests.packages.urllib3.disable_warnings()
    _orig_session_init = _requests.Session.__init__

    def _patched_session_init(self, *a, **kw):
        _orig_session_init(self, *a, **kw)
        self.verify = False

    _requests.Session.__init__ = _patched_session_init
except Exception:
    pass

# ── 默认模型存放目录 ─────────────────────────────────────────────────────────
_MODELS_DIR = Path(__file__).resolve().parent.parent.parent / "models" / "pose"
_DEFAULT_MODEL_NAME = "rtmpose-m_simcc_256x192.onnx"

# ── 模型下载源（按优先级排列）────────────────────────────────────────────────
_DOWNLOAD_SOURCES = [
    # 1. Hugging Face — OpenMMLab RTMPose 官方仓库
    {
        "type": "hf",
        "repo_id": "openmmlab/RTMPose",
        "filename": "rtmpose-m_simcc-aic-coco_pt-aic-coco_700e-256x192-63eb25f7_20230126.onnx",
        "desc": "OpenMMLab/RTMPose (Hugging Face)",
    },
    # 2. Hugging Face — DWPose 项目（社区常用）
    {
        "type": "hf",
        "repo_id": "yzd-v/DWPose",
        "filename": "dw-ll_ucoco_384.onnx",
        "desc": "yzd-v/DWPose (Hugging Face)",
    },
]

# ── 预处理常量 ────────────────────────────────────────────────────────────────
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class RTMPose:
    """RTMPose ONNX 推理封装"""

    # COCO 17 关键点名称
    KEYPOINT_NAMES = [
        "鼻子", "左眼", "右眼", "左耳", "右耳",
        "左肩", "右肩", "左肘", "右肘", "左腕", "右腕",
        "左髋", "右髋", "左膝", "右膝", "左踝", "右踝",
    ]

    def __init__(
        self,
        model_path: Optional[str] = None,
        input_size: tuple[int, int] = (192, 256),
    ):
        if model_path:
            self.model_path = Path(model_path)
        else:
            self.model_path = _MODELS_DIR / _DEFAULT_MODEL_NAME

        # 根据模型文件名自动调整输入尺寸
        name = self.model_path.name.lower()
        if "384" in name or "dw-ll" in name or "dwpose" in name:
            input_size = (288, 384)  # DWPose 384x288
        elif "256" in name:
            input_size = (192, 256)  # RTMPose 256x192
        # 如果模型已存在，从 ONNX 读取实际输入尺寸
        if self.model_path.exists():
            try:
                import onnxruntime as _ort
                _sess = _ort.InferenceSession(str(self.model_path), providers=["CPUExecutionProvider"])
                _inp_shape = _sess.get_inputs()[0].shape  # [batch, c, h, w]
                if len(_inp_shape) == 4:
                    h, w = _inp_shape[2], _inp_shape[3]
                    if isinstance(h, int) and isinstance(w, int) and h > 0 and w > 0:
                        input_size = (w, h)
                        print(f"  [RTMPose] 从模型读取输入尺寸: {w}x{h}")
                del _sess
            except Exception:
                pass

        self.input_w, self.input_h = input_size

        if not self.model_path.exists():
            self._download_model()

        if not self.model_path.exists():
            raise FileNotFoundError(
                f"\n[ERROR] RTMPose 模型文件不存在: {self.model_path}\n"
                f"请手动下载模型并放置到上述路径，或使用 --rtmpose-model 参数指定路径。\n"
                f"推荐下载源:\n"
                f"  1. https://huggingface.co/openmmlab/RTMPose\n"
                f"  2. https://huggingface.co/yzd-v/DWPose\n"
            )

        self._load_session()

    # ── 模型加载 ──────────────────────────────────────────────────────────────

    def _load_session(self) -> None:
        """加载 ONNX session 并分析输出格式（强制GPU推理）"""
        available = ort.get_available_providers()
        if "CUDAExecutionProvider" not in available:
            raise RuntimeError(
                f"[RTMPose] CUDA 不可用！可用后端: {available}\n"
                "请确保已安装 onnxruntime-gpu: pip install onnxruntime-gpu"
            )
        providers = ["CUDAExecutionProvider"]
        self.session = ort.InferenceSession(str(self.model_path), providers=providers)
        active = self.session.get_providers()
        print(f"  [RTMPose] ONNX Runtime 后端: {active} (GPU强制模式)")

        outputs = self.session.get_outputs()
        self.output_names = [o.name for o in outputs]
        self.output_shapes = [o.shape for o in outputs]

        # 根据输出数量自动选择解码器
        # SimCC: 2 个输出 (simcc_x, simcc_y)
        # Heatmap: 1 个输出 (heatmaps)
        if len(outputs) >= 2:
            self._decode_fn = self._decode_simcc
            print(f"  [RTMPose] 输出格式: SimCC  "
                  f"(x: {self.output_shapes[0]}, y: {self.output_shapes[1]})")
        else:
            self._decode_fn = self._decode_heatmap
            print(f"  [RTMPose] 输出格式: Heatmap  ({self.output_shapes[0]})")

    # ── 模型下载 ──────────────────────────────────────────────────────────────

    def _download_model(self) -> None:
        """尝试从多个源下载模型"""
        _MODELS_DIR.mkdir(parents=True, exist_ok=True)

        # 方法 1: 直接构造 CDN URL 下载（绕过 SSL，优先国内镜像）
        for source in _DOWNLOAD_SOURCES:
            if source["type"] == "hf":
                # 国内镜像
                url = f"https://hf-mirror.com/{source['repo_id']}/resolve/main/{source['filename']}"
                if self._try_download_url(url):
                    return
                # HuggingFace 官方
                url = f"https://huggingface.co/{source['repo_id']}/resolve/main/{source['filename']}"
                if self._try_download_url(url):
                    return

        # 方法 2: huggingface_hub
        for source in _DOWNLOAD_SOURCES:
            if source["type"] == "hf":
                if self._try_download_hf(source["repo_id"], source["filename"]):
                    return

        print("\n[WARN] 自动下载 RTMPose 模型失败。")
        print("       请手动下载并放置到以下路径之一:")
        print(f"         {self.model_path}")
        print("       或使用 --rtmpose-model 参数指定模型路径。")

    def _try_download_hf(self, repo_id: str, filename: str) -> bool:
        """尝试通过 huggingface_hub 下载"""
        try:
            from huggingface_hub import hf_hub_download
            print(f"  [RTMPose] 从 HuggingFace 下载: {repo_id}/{filename}")
            local_path = hf_hub_download(
                repo_id=repo_id,
                filename=filename,
                local_dir=str(_MODELS_DIR),
            )
            # 如果下载的文件名与默认名不同，创建符号或重命名
            src = Path(local_path)
            dst = self.model_path
            if src != dst and src.exists():
                import shutil
                shutil.copy2(str(src), str(dst))
                print(f"  [RTMPose] 模型已复制到: {dst}")
            return True
        except Exception as e:
            print(f"  [RTMPose] HuggingFace 下载失败 ({repo_id}): {e}")
            return False

    def _try_download_url(self, url: str) -> bool:
        """尝试通过 URL 直接下载（禁用 SSL 验证）"""
        try:
            print(f"  [RTMPose] 从 URL 下载: {url}")
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, context=ctx) as resp:
                data = resp.read()
            with open(str(self.model_path), "wb") as f:
                f.write(data)
            print(f"  [RTMPose] 模型已下载到: {self.model_path}")
            return True
        except Exception as e:
            print(f"  [RTMPose] URL 下载失败: {e}")
            return False

    # ── 推理 ──────────────────────────────────────────────────────────────────

    def __call__(
        self,
        frame: np.ndarray,
        x1: float, y1: float, x2: float, y2: float,
    ) -> np.ndarray:
        """
        对单人区域进行姿态估计。

        Args:
            frame: BGR 原始帧 (H, W, 3)
            x1, y1, x2, y2: 检测框坐标

        Returns:
            keypoints: (17, 3) 数组，每行 [x, y, confidence]（原图坐标系）
        """
        h, w = frame.shape[:2]

        # 裁剪并 letterbox resize
        crop, info = self._crop_and_resize(frame, x1, y1, x2, y2)

        # 预处理: BGR→RGB, HWC→CHW, 归一化
        blob = crop[:, :, ::-1].astype(np.float32) / 255.0
        blob = (blob - IMAGENET_MEAN) / IMAGENET_STD
        blob = blob.transpose(2, 0, 1)[np.newaxis, ...]

        # ONNX 推理
        ort_outputs = self.session.run(
            self.output_names,
            {self.session.get_inputs()[0].name: blob},
        )

        # 解码关键点（模型输入坐标系）
        keypoints = self._decode_fn(ort_outputs)

        # 映射回原图坐标系
        scale = info["scale"]
        pad_x, pad_y = info["pad"]
        keypoints[:, 0] = (keypoints[:, 0] - pad_x) / scale + x1
        keypoints[:, 1] = (keypoints[:, 1] - pad_y) / scale + y1

        # 边界检查
        keypoints[:, 0] = np.clip(keypoints[:, 0], 0, w - 1)
        keypoints[:, 1] = np.clip(keypoints[:, 1], 0, h - 1)

        return keypoints

    # ── 解码器 ────────────────────────────────────────────────────────────────

    @staticmethod
    def _decode_simcc(outputs: list[np.ndarray]) -> np.ndarray:
        """SimCC 格式解码: 输出 (simcc_x, simcc_y) → (17, 3)"""
        simcc_x, simcc_y = outputs[0][0], outputs[1][0]  # (17, Wx), (17, Wy)

        x_idx = np.argmax(simcc_x, axis=1)   # (17,)
        y_idx = np.argmax(simcc_y, axis=1)   # (17,)
        x_conf = np.max(simcc_x, axis=1)     # (17,)
        y_conf = np.max(simcc_y, axis=1)     # (17,)

        # SimCC 输出通常是 2x 分辨率的坐标
        x_coords = x_idx.astype(np.float32) / 2.0
        y_coords = y_idx.astype(np.float32) / 2.0
        conf = np.minimum(x_conf, y_conf)

        return np.stack([x_coords, y_coords, conf], axis=1)  # (17, 3)

    @staticmethod
    def _decode_heatmap(outputs: list[np.ndarray]) -> np.ndarray:
        """Heatmap 格式解码: 输出 (1, 17, H, W) → (17, 3)"""
        heatmap = outputs[0][0]  # (17, H, W)
        num_kpts = heatmap.shape[0]
        flat = heatmap.reshape(num_kpts, -1)

        idx = np.argmax(flat, axis=1)                       # (17,)
        max_val = np.max(flat, axis=1)                      # (17,)

        h, w = heatmap.shape[1], heatmap.shape[2]
        x = (idx % w).astype(np.float32)
        y = (idx // w).astype(np.float32)

        # 缩放回输入尺寸
        scale_x = 192.0 / w
        scale_y = 256.0 / h
        x *= scale_x
        y *= scale_y

        return np.stack([x, y, max_val], axis=1)  # (17, 3)

    # ── 图像预处理 ────────────────────────────────────────────────────────────

    def _crop_and_resize(
        self,
        frame: np.ndarray,
        x1: float, y1: float, x2: float, y2: float,
    ) -> tuple[np.ndarray, dict]:
        """裁剪检测区域并 letterbox resize 到模型输入尺寸"""
        h, w = frame.shape[:2]

        # 边界修正
        x1_i, y1_i = max(0, int(x1)), max(0, int(y1))
        x2_i, y2_i = min(w, int(x2)), min(h, int(y2))

        crop = frame[y1_i:y2_i, x1_i:x2_i].copy()
        if crop.size == 0:
            crop = np.zeros((self.input_h, self.input_w, 3), dtype=np.uint8)
            return crop, {"scale": 1.0, "pad": (0, 0)}

        crop_h, crop_w = crop.shape[:2]
        scale = min(self.input_w / crop_w, self.input_h / crop_h)
        new_w, new_h = int(crop_w * scale), int(crop_h * scale)

        resized = cv2.resize(crop, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        # Letterbox 填充（灰色 128）
        padded = np.full((self.input_h, self.input_w, 3), 128, dtype=np.uint8)
        pad_x = (self.input_w - new_w) // 2
        pad_y = (self.input_h - new_h) // 2
        padded[pad_y:pad_y + new_h, pad_x:pad_x + new_w] = resized

        return padded, {"scale": scale, "pad": (pad_x, pad_y)}
