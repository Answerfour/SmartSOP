"""
SmartSOP Pose Module
────────────────────
YOLO 杆检测 + ByteTrack 目标跟踪 + RTMPose 姿态估计 + 行为识别
"""

from .rtmpose import RTMPose
from .pipeline import PosePipeline, TrackedRod
from .action import RodAction, RodActionAnalyzer

__all__ = [
    "RTMPose",
    "PosePipeline",
    "TrackedRod",
    "RodAction",
    "RodActionAnalyzer",
]
"""
SmartSOP Pose Module
────────────────────
YOLO 人体检测 + ByteTrack 目标跟踪 + RTMPose 姿态估计
"""

from .rtmpose import RTMPose
from .pipeline import PosePipeline

__all__ = ["RTMPose", "PosePipeline"]
