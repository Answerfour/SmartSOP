"""测试新状态机流转逻辑"""
import sys
sys.path.insert(0, 'e:/Project/Beiyang/SmartSOP')

from backend.state_machine.machine import SOPStateMachine
from backend.config.settings import Settings
from backend.events.event_types import SafetyEvent, SOPDetectionEvent

s = Settings.from_yaml()
s.sop.detergent_still_frames = 3
s.sop.rod_vertical_confirm_frames = 2
sm = SOPStateMachine(settings=s)

# S0 → S1
for i in range(3):
    sm.handle_safety_event(SafetyEvent(
        frame_id=i+1,
        detections=[
            {'class_id': 0, 'bbox': [0, 0, 10, 10], 'conf': 0.9},
            {'class_id': 1, 'bbox': [20, 20, 30, 30], 'conf': 0.8},
        ]
    ))
assert sm.current_state.value.startswith("S1"), f"Expected S1, got {sm.current_state.value}"
snap = sm.pop_pending_snapshot()
assert snap is not None and "S0" in snap["label"], f"S0 snapshot missing: {snap}"
print(f"OK S0→S1: {snap['label']}")

# S1 → S2: detergent 静止 3 帧 (bbox 不变 → 移动=0 < thresh)
for i in range(3):
    sm.handle_sop_detection(SOPDetectionEvent(
        frame_id=10+i, timestamp=10+i,
        detections=[{'class_name': 'detergent', 'bbox': [100, 100, 105, 105], 'conf': 0.9, 'track_id': 1}]
    ))
assert sm.current_state.value.startswith("S2"), f"Expected S2, got {sm.current_state.value}"
snap = sm.pop_pending_snapshot()
assert snap is not None and "S1" in snap["label"], f"S1 snapshot missing: {snap}"
print(f"OK S1→S2: {snap['label']}")

# S2 → S3: rod 垂直 2 帧 (bbox 高>宽 → vertical)
for i in range(2):
    sm.handle_sop_detection(SOPDetectionEvent(
        frame_id=20+i, timestamp=20+i,
        detections=[{'class_name': 'rod', 'bbox': [200, 100, 210, 300], 'conf': 0.9, 'track_id': 1}]
    ))
assert sm.current_state.value.startswith("S3"), f"Expected S3, got {sm.current_state.value}"
snap = sm.pop_pending_snapshot()
assert snap is not None and "S2" in snap["label"], f"S2 snapshot missing: {snap}"
print(f"OK S2→S3: {snap['label']}")

# S3: 终态 — 更多事件不应触发状态变化
for i in range(10):
    sm.handle_sop_detection(SOPDetectionEvent(
        frame_id=30+i, timestamp=30+i,
        detections=[{'class_name': 'rod', 'bbox': [200, 100, 210, 300], 'conf': 0.9, 'track_id': 1}]
    ))
assert sm.current_state.value.startswith("S3"), f"S3 should be terminal, got {sm.current_state.value}"
print(f"OK S3 terminal: {sm.current_state.value}")

# 测试 S2 rod 非垂直不触发
sm2 = SOPStateMachine(settings=s)
for i in range(3):
    sm2.handle_safety_event(SafetyEvent(frame_id=i+1, detections=[{'class_id': 0, 'bbox': [0,0,10,10], 'conf': 0.9}, {'class_id': 1, 'bbox': [20,20,30,30], 'conf': 0.8}]))
sm2.pop_pending_snapshot()
for i in range(3):
    sm2.handle_sop_detection(SOPDetectionEvent(frame_id=10+i, timestamp=10+i, detections=[{'class_name': 'detergent', 'bbox': [100,100,105,105], 'conf': 0.9, 'track_id': 1}]))
sm2.pop_pending_snapshot()
# rod 水平 (宽>高) → 不应触发 S2→S3
for i in range(10):
    sm2.handle_sop_detection(SOPDetectionEvent(frame_id=20+i, timestamp=20+i, detections=[{'class_name': 'rod', 'bbox': [100, 200, 400, 210], 'conf': 0.9, 'track_id': 1}]))
assert sm2.current_state.value.startswith("S2"), f"Horizontal rod should stay S2, got {sm2.current_state.value}"
print(f"OK S2 horizontal rod stays: {sm2.current_state.value}")

# 事件日志
print(f"\nEvents log ({len(sm.events_log)} entries):")
for e in sm.events_log:
    print(f"  {e['state']}: {e['action']}")

print("\n=== ALL TESTS PASSED ===")
