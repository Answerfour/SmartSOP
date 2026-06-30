"""
Report Generator
────────────────
检测报告生成器 — 收集状态转换数据，输出 JSON 格式报告。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


class ReportGenerator:
    """
    SOP 检测报告生成器

    用法:
        gen = ReportGenerator(video_path="xxx.mp4")
        gen.add_state_transition("S0: 劳保检查", 10, 0.33, {"ppe_count": 3})
        gen.add_state_transition("S1: 拆卸杠杆", 120, 4.0, {"distance": 150.0})
        report = gen.generate()
        gen.save("storage/reports")
    """

    def __init__(self, video_path: str = "", fps: float = 30.0):
        self._video_path = video_path
        self._fps = fps
        self._start_time = datetime.now().isoformat()
        self._transitions: list[dict] = []
        self._frame_count: int = 0
        self._final_state: str = ""

    def add_state_transition(
        self,
        state: str,
        frame_id: int,
        timestamp: float,
        details: dict | None = None,
    ) -> None:
        """记录一次状态转换"""
        entry = {
            "state": state,
            "status": "passed",
            "start_frame": frame_id,
            "start_time": f"{timestamp:.2f}s",
            "details": details or {},
        }
        self._transitions.append(entry)

    def set_final_state(self, state: str) -> None:
        """设置最终状态"""
        self._final_state = state

    def set_frame_count(self, count: int) -> None:
        """设置总帧数"""
        self._frame_count = count

    def generate(self) -> dict:
        """生成完整报告 dict"""
        total_duration = self._frame_count / self._fps if self._fps > 0 else 0

        return {
            "video": self._video_path,
            "start_time": self._start_time,
            "end_time": datetime.now().isoformat(),
            "fps": self._fps,
            "total_frames": self._frame_count,
            "states": self._transitions,
            "summary": {
                "final_state": self._final_state,
                "total_duration": f"{total_duration:.1f}s",
                "states_completed": len(self._transitions),
            },
        }

    def save(self, output_dir: str | Path) -> Path:
        """
        保存报告到 JSON 文件。

        Args:
            output_dir: 输出目录

        Returns:
            保存的文件路径
        """
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        # 生成文件名: report_{video_name}_{timestamp}.json
        video_name = Path(self._video_path).stem if self._video_path else "unknown"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"report_{video_name}_{ts}.json"
        filepath = out / filename

        report = self.generate()

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        return filepath
