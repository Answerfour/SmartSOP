"""
SmartSOP Pose Module
─────────────────────
人体姿态估计模块，封装 RTMPose ONNX 推理。
"""

from .rtmpose import RTMPose

__all__ = ["RTMPose"]
