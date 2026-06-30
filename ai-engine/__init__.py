"""
SmartSOP AI Engine
──────────────────
Pure perception layer: YOLO detection + RTMPose + ByteTrack tracking.

This package is not importable as a Python module due to the hyphen in
the directory name. Use sys.path to add the ai-engine/ directory, then
import sub-packages directly:

    from detectors.rod_detector import RodDetector
    from pose.rtmpose import RTMPose
    from tracking.rod_tracker import RodTracker
    from perception import PerceptionPipeline
"""
