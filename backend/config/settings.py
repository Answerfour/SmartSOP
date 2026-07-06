"""
Backend Settings
────────────────
全局配置，从 rules.yaml 加载参数。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


# ── 默认 rules.yaml 路径 ─────────────────────────────────────────────────────
_DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "rules.yaml"


@dataclass
class SOPConfig:
    """SOP 相关配置"""
    # S0: 劳保检查
    min_ppe_count: int = 2
    safety_confirm_frames: int = 3

    # S1: 拆卸杠杆
    lever_close_thresh: float = 50.0
    lever_rod_separation_thresh: float = 100.0
    lever_confirm_frames: int = 5
    s1_timeout_seconds: float = 30.0

    # S2: 清洁球头（监控 detergent 静止 + rod 垂直触发）
    hand_detergent_dist_thresh: float = 50.0
    clean_confirm_frames: int = 5
    detergent_still_thresh: float = 15.0
    detergent_still_frames: int = 5
    rod_vertical_confirm_frames: int = 1   # S2→S3: rod 垂直检测到即触发

    # S3: 检查整杆（终态）
    rod_lift_threshold: float = 10.0
    rod_confirm_frames: int = 3


@dataclass
class ReportsConfig:
    """报告输出配置"""
    output_dir: str = "storage/reports"
    format: str = "json"


@dataclass
class ServerConfig:
    """服务配置"""
    host: str = "0.0.0.0"
    port: int = 8000
    db_path: str = "storage/data/smartsop.db"


@dataclass
class WebRTCConfig:
    """WebRTC 配置"""
    enabled: bool = False
    port_range_start: int = 10000
    port_range_end: int = 10100


@dataclass
class ScoringConfig:
    """评分相关配置"""
    total_score: int = 100
    steps: dict = field(default_factory=dict)


@dataclass
class Settings:
    """
    后端全局配置

    从 backend/config/rules.yaml 加载，也可手动构造。
    """
    sop: SOPConfig = field(default_factory=SOPConfig)
    reports: ReportsConfig = field(default_factory=ReportsConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    webrtc: WebRTCConfig = field(default_factory=WebRTCConfig)

    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> Settings:
        """从 YAML 文件加载配置"""
        p = Path(path) if path else _DEFAULT_RULES_PATH
        if not p.exists():
            return cls()

        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        sop_data = data.get("sop", {})
        reports_data = data.get("reports", {})
        scoring_data = data.get("scoring", {})
        server_data = data.get("server", {})
        webrtc_data = data.get("webrtc", {})

        return cls(
            sop=SOPConfig(
                min_ppe_count=sop_data.get("min_ppe_count", 2),
                safety_confirm_frames=sop_data.get("safety_confirm_frames", 3),
                lever_close_thresh=sop_data.get("lever_close_thresh", 50.0),
                lever_rod_separation_thresh=sop_data.get("lever_rod_separation_thresh", 100.0),
                lever_confirm_frames=sop_data.get("lever_confirm_frames", 5),
                s1_timeout_seconds=sop_data.get("s1_timeout_seconds", 30.0),
                hand_detergent_dist_thresh=sop_data.get("hand_detergent_dist_thresh", 50.0),
                clean_confirm_frames=sop_data.get("clean_confirm_frames", 5),
                detergent_still_thresh=sop_data.get("detergent_still_thresh", 15.0),
                detergent_still_frames=sop_data.get("detergent_still_frames", 15),
                rod_vertical_confirm_frames=sop_data.get("rod_vertical_confirm_frames", 1),
                rod_lift_threshold=sop_data.get("rod_lift_threshold", 10.0),
                rod_confirm_frames=sop_data.get("rod_confirm_frames", 3),
            ),
            reports=ReportsConfig(
                output_dir=reports_data.get("output_dir", "storage/reports"),
                format=reports_data.get("format", "json"),
            ),
            scoring=ScoringConfig(
                total_score=scoring_data.get("total_score", 100),
                steps=scoring_data.get("steps", {}),
            ),
            server=ServerConfig(
                host=server_data.get("host", "0.0.0.0"),
                port=server_data.get("port", 8000),
                db_path=server_data.get("db_path", "storage/data/smartsop.db"),
            ),
            webrtc=WebRTCConfig(
                enabled=webrtc_data.get("enabled", False),
                port_range_start=webrtc_data.get("port_range_start", 10000),
                port_range_end=webrtc_data.get("port_range_end", 10100),
            ),
        )
