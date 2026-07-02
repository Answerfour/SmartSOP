"""
功能测试：SOP 状态机严格顺序流转（S0 → S1 → S2 → S3）

测试场景：
  1. S0: PPE ≥ 2种，连续 3 帧 → S1
  2. S1: rod/lever 从靠近到分离，连续 5 帧 → S2
  3. S1 超时备选：30s 超时 + detergent 静止 30 帧 → S2
  4. S2: 手-detergent 距离 < 100px，连续 5 帧 → S3
  5. S3: rod 方向变化连续 3 帧 → S4
  6. 状态感知过滤：各状态的 active_detection_classes 正确
  7. 快照请求机制：状态转换时设置正确的 label
"""

import sys
sys.path.insert(0, r"e:\Project\Beiyang\SmartSOP\ai-engine")
sys.path.insert(0, r"e:\Project\Beiyang\SmartSOP")

from backend.state_machine.states import SOPState, STATE_ORDER
from backend.state_machine.machine import SOPStateMachine
from backend.events.event_types import (
    SafetyEvent, SOPDetectionEvent, HandInteractionEvent, RodMotionEvent,
)


def _make_settings():
    """构造测试用 Settings（覆盖默认阈值）"""
    from backend.config.settings import Settings, SOPConfig
    s = Settings()
    s.sop = SOPConfig(
        min_ppe_count=2,
        safety_confirm_frames=3,
        lever_close_thresh=50.0,
        lever_rod_separation_thresh=100.0,
        lever_confirm_frames=5,
        s1_timeout_seconds=30.0,
        hand_detergent_dist_thresh=100.0,
        clean_confirm_frames=5,
        detergent_still_thresh=15.0,
        detergent_still_frames=30,
        rod_lift_threshold=10.0,
        rod_confirm_frames=3,
    )
    return s


def _ppe_event(frame_id, classes):
    """构造 SafetyEvent"""
    dets = [{"class_id": i, "class_name": n, "bbox": [0,0,10,10], "conf": 0.9}
            for i, n in enumerate(classes)]
    return SafetyEvent(frame_id=frame_id, detections=dets)


def _sop_event(frame_id, timestamp, dets):
    """构造 SOPDetectionEvent"""
    return SOPDetectionEvent(frame_id=frame_id, timestamp=timestamp, detections=dets)


def _hand_event(frame_id, timestamp, distance):
    """构造 HandInteractionEvent"""
    return HandInteractionEvent(
        frame_id=frame_id, timestamp=timestamp,
        hand_keypoints=[], target_bbox=[0,0,0,0], distance=distance,
    )


def _rod_event(frame_id, bbox, orientation, orientation_changed=False, delta_cy=0.0):
    """构造 RodMotionEvent"""
    return RodMotionEvent(
        frame_id=frame_id, track_id=1,
        bbox=tuple(bbox), orientation=orientation,
        delta_cy=delta_cy, orientation_changed=orientation_changed,
    )


# ── 测试用例 ────────────────────────────────────────────────────────────────

def test_init_state():
    """初始状态为 S0"""
    sm = SOPStateMachine(settings=_make_settings())
    assert sm.current_state == SOPState.S0_SAFETY_CHECK, \
        f"Expected S0, got {sm.current_state}"
    print("  [PASS] test_init_state: 初始状态 = S0")


def test_s0_to_s1_ppe():
    """S0 → S1: PPE ≥ 2种，连续 3 帧"""
    sm = SOPStateMachine(settings=_make_settings())

    # 帧 1: 2 种 PPE
    sm.handle_safety_event(_ppe_event(1, ["helmet", "gloves"]))
    assert sm.current_state == SOPState.S0_SAFETY_CHECK

    # 帧 2: 2 种 PPE
    sm.handle_safety_event(_ppe_event(2, ["helmet", "gloves"]))
    assert sm.current_state == SOPState.S0_SAFETY_CHECK

    # 帧 3: 2 种 PPE → 触发 S0→S1
    sm.handle_safety_event(_ppe_event(3, ["helmet", "gloves"]))
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # 验证快照请求
    snap = sm.pop_pending_snapshot()
    assert snap is not None, "Expected snapshot request"
    assert snap["label"] == "S0_劳保检查完成", f"Wrong label: {snap['label']}"
    print("  [PASS] test_s0_to_s1_ppe: S0→S1 PPE x3 帧")


def test_s1_close_to_far():
    """S1 → S2: rod/lever 从靠近到分离，连续 5 帧"""
    sm = SOPStateMachine(settings=_make_settings())

    # 先完成 S0
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()  # 清除 S0 快照
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # S1: 靠近阶段（距离 < 50）
    dets = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [110, 110, 140, 140], "conf": 0.9, "track_id": 2},
    ]
    sm.handle_sop_detection(_sop_event(10, 1.0, dets))
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # S1: 分离阶段（距离 > 100），连续 5 帧
    dets_far = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [300, 300, 330, 330], "conf": 0.9, "track_id": 2},
    ]
    for i in range(4):
        sm.handle_sop_detection(_sop_event(20+i, 2.0+i, dets_far))
        assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # 第 5 帧 → 触发 S1→S2
    sm.handle_sop_detection(_sop_event(25, 7.0, dets_far))
    assert sm.current_state == SOPState.S2_CLEAN_BALL_JOINT

    snap = sm.pop_pending_snapshot()
    assert snap is not None
    assert snap["label"] == "S1_杆杠杆分离完成"
    print("  [PASS] test_s1_close_to_far: S1→S2 靠近→分离 x5 帧")


def test_s1_timeout_detergent_still():
    """S1 → S2 备选触发: 超时 30s + detergent 静止 30 帧"""
    sm = SOPStateMachine(settings=_make_settings())

    # 先完成 S0
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # S1: 只看到 rod，没看到 lever（不会触发靠近→分离）
    dets_rod = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
    ]
    sm.handle_sop_detection(_sop_event(1, 0.0, dets_rod))

    # 超时触发：30s 后 + detergent 静止
    dets_with_det = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "detergent", "bbox": [200, 200, 220, 220], "conf": 0.9, "track_id": 3},
    ]

    # 前 29 帧：只有 rod（模拟时间流逝）
    for i in range(29):
        sm.handle_sop_detection(_sop_event(10+i, 1.0+i, dets_rod))
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    # 第 30 帧开始：rod + 静止的 detergent
    for i in range(30):
        sm.handle_sop_detection(_sop_event(50+i, 31.0+i, dets_with_det))
        if i < 29:
            assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER

    assert sm.current_state == SOPState.S2_CLEAN_BALL_JOINT
    snap = sm.pop_pending_snapshot()
    assert snap is not None
    assert snap["label"] == "S2_清洁球头静止触发"
    print("  [PASS] test_s1_timeout_detergent_still: S1→S2 超时+detergent静止")


def test_s2_hand_detergent():
    """S2 → S3: 手-detergent 距离 < 100px，连续 5 帧"""
    sm = SOPStateMachine(settings=_make_settings())

    # 先推进到 S2
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()

    dets_far = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [300, 300, 330, 330], "conf": 0.9, "track_id": 2},
    ]
    # 先靠近再分离
    dets_close = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [110, 110, 140, 140], "conf": 0.9, "track_id": 2},
    ]
    sm.handle_sop_detection(_sop_event(5, 0.5, dets_close))
    for i in range(5):
        sm.handle_sop_detection(_sop_event(10+i, 1.0+i, dets_far))
    sm.pop_pending_snapshot()
    assert sm.current_state == SOPState.S2_CLEAN_BALL_JOINT

    # S2: 手-detergent 距离 < 100px，连续 5 帧
    for i in range(4):
        sm.handle_hand_interaction(_hand_event(20+i, 2.0+i, 80.0))
        assert sm.current_state == SOPState.S2_CLEAN_BALL_JOINT

    sm.handle_hand_interaction(_hand_event(25, 7.0, 80.0))
    assert sm.current_state == SOPState.S3_INSPECT_ROD
    print("  [PASS] test_s2_hand_detergent: S2→S3 手-detergent x5 帧")


def test_s3_rod_direction():
    """S3: rod 方向变化连续 3 帧 → S4 + 快照"""
    sm = SOPStateMachine(settings=_make_settings())

    # 推进到 S3
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()

    dets_close = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [110, 110, 140, 140], "conf": 0.9, "track_id": 2},
    ]
    sm.handle_sop_detection(_sop_event(5, 0.5, dets_close))

    dets_far = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [300, 300, 330, 330], "conf": 0.9, "track_id": 2},
    ]
    for i in range(5):
        sm.handle_sop_detection(_sop_event(10+i, 1.0+i, dets_far))
    sm.pop_pending_snapshot()

    # 推进 S2→S3
    for i in range(5):
        sm.handle_hand_interaction(_hand_event(20+i, 2.0+i, 80.0))
    assert sm.current_state == SOPState.S3_INSPECT_ROD

    # S3: rod 从 horizontal 变为 vertical（方向变化），连续 3 帧
    # 初始帧：horizontal
    sm.handle_sop_detection(_sop_event(30, 3.0, [
        {"class_name": "rod", "bbox": [100, 100, 200, 130], "conf": 0.9, "track_id": 1},
    ]))
    assert sm.current_state == SOPState.S3_INSPECT_ROD

    # 方向变化：vertical (w < h)
    for i in range(2):
        sm.handle_sop_detection(_sop_event(31+i, 3.1+i, [
            {"class_name": "rod", "bbox": [100, 100, 130, 200], "conf": 0.9, "track_id": 1},
        ]))
    assert sm.current_state == SOPState.S3_INSPECT_ROD

    # 第 3 帧 → S4
    sm.handle_sop_detection(_sop_event(34, 3.4, [
        {"class_name": "rod", "bbox": [100, 100, 130, 200], "conf": 0.9, "track_id": 1},
    ]))
    assert sm.current_state == SOPState.S4_ASSEMBLE_BALL_JOINT

    snap = sm.pop_pending_snapshot()
    assert snap is not None
    assert snap["label"] == "S3_杆方向变化完成"
    print("  [PASS] test_s3_rod_direction: S3→S4 rod方向变化 x3 帧")


def test_s3_vertical_snapshot():
    """S3: rod 变为 vertical 时触发竖直杆快照"""
    sm = SOPStateMachine(settings=_make_settings())

    # 推进到 S3
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()

    dets_close = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [110, 110, 140, 140], "conf": 0.9, "track_id": 2},
    ]
    sm.handle_sop_detection(_sop_event(5, 0.5, dets_close))

    dets_far = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [300, 300, 330, 330], "conf": 0.9, "track_id": 2},
    ]
    for i in range(5):
        sm.handle_sop_detection(_sop_event(10+i, 1.0+i, dets_far))
    sm.pop_pending_snapshot()

    for i in range(5):
        sm.handle_hand_interaction(_hand_event(20+i, 2.0+i, 80.0))
    assert sm.current_state == SOPState.S3_INSPECT_ROD

    # S3: 发送 vertical rod
    sm.handle_sop_detection(_sop_event(30, 3.0, [
        {"class_name": "rod", "bbox": [100, 100, 130, 200], "conf": 0.9, "track_id": 1},
    ]))

    snap = sm.pop_pending_snapshot()
    assert snap is not None
    assert snap["label"] == "S3_竖直杆校验"
    print("  [PASS] test_s3_vertical_snapshot: 竖直杆快照触发")


def test_active_detection_classes():
    """各状态的 active_detection_classes 正确"""
    sm = SOPStateMachine(settings=_make_settings())

    # S0: rod + lever
    assert sm.active_detection_classes == {"rod", "lever"}

    # S1: rod + lever + detergent (超时备选需要)
    for i in range(3):
        sm.handle_safety_event(_ppe_event(i+1, ["helmet", "gloves"]))
    sm.pop_pending_snapshot()
    assert sm.current_state == SOPState.S1_DISASSEMBLE_LEVER
    assert sm.active_detection_classes == {"rod", "lever", "detergent"}

    # S2: rod + detergent
    dets_close = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [110, 110, 140, 140], "conf": 0.9, "track_id": 2},
    ]
    sm.handle_sop_detection(_sop_event(5, 0.5, dets_close))
    dets_far = [
        {"class_name": "rod", "bbox": [100, 100, 130, 130], "conf": 0.9, "track_id": 1},
        {"class_name": "lever", "bbox": [300, 300, 330, 330], "conf": 0.9, "track_id": 2},
    ]
    for i in range(5):
        sm.handle_sop_detection(_sop_event(10+i, 1.0+i, dets_far))
    sm.pop_pending_snapshot()
    assert sm.current_state == SOPState.S2_CLEAN_BALL_JOINT
    assert sm.active_detection_classes == {"rod", "detergent"}

    # S3: rod
    for i in range(5):
        sm.handle_hand_interaction(_hand_event(20+i, 2.0+i, 80.0))
    assert sm.current_state == SOPState.S3_INSPECT_ROD
    assert sm.active_detection_classes == {"rod"}

    print("  [PASS] test_active_detection_classes: 各状态检测类别正确")


def test_no_skip_states():
    """不允许跳跃状态"""
    sm = SOPStateMachine(settings=_make_settings())

    # 直接发 S2 事件，但当前是 S0，不应跳转
    sm.handle_hand_interaction(_hand_event(1, 0.1, 50.0))
    assert sm.current_state == SOPState.S0_SAFETY_CHECK

    # 直接发 S3 事件，当前是 S0，不应跳转
    sm.handle_rod_motion(_rod_event(2, [100, 100, 200, 130], "horizontal"))
    assert sm.current_state == SOPState.S0_SAFETY_CHECK

    print("  [PASS] test_no_skip_states: 不允许跳跃状态")


def test_state_order_no_init():
    """STATE_ORDER 不包含 INIT_IDLE"""
    assert SOPState.S0_SAFETY_CHECK in STATE_ORDER
    assert not hasattr(SOPState, "INIT_IDLE")
    assert STATE_ORDER[0] == SOPState.S0_SAFETY_CHECK
    print("  [PASS] test_state_order_no_init: STATE_ORDER 不包含 INIT")


# ── 主入口 ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("SOP 状态机功能测试 (S0 → S1 → S2 → S3)")
    print("=" * 60)

    tests = [
        test_state_order_no_init,
        test_init_state,
        test_s0_to_s1_ppe,
        test_s1_close_to_far,
        test_s1_timeout_detergent_still,
        test_s2_hand_detergent,
        test_s3_rod_direction,
        test_s3_vertical_snapshot,
        test_active_detection_classes,
        test_no_skip_states,
    ]

    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print("=" * 60)
    print(f"结果: {passed} passed, {failed} failed")
    print("=" * 60)
