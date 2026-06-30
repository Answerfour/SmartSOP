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
    required_ppe_items: list[int] = field(default_factory=lambda: [0, 1, 2, 3])
    safety_confirm_frames: int = 3
    rod_lift_threshold: float = 10.0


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
    scoring: ScoringConfig = field(default_factory=ScoringConfig)

    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> Settings:
        """从 YAML 文件加载配置"""
        p = Path(path) if path else _DEFAULT_RULES_PATH
        if not p.exists():
            return cls()

        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        sop_data = data.get("sop", {})
        scoring_data = data.get("scoring", {})

        return cls(
            sop=SOPConfig(
                required_ppe_items=sop_data.get("required_ppe_items", [0, 1, 2, 3]),
                safety_confirm_frames=sop_data.get("safety_confirm_frames", 3),
                rod_lift_threshold=sop_data.get("rod_lift_threshold", 10.0),
            ),
            scoring=ScoringConfig(
                total_score=scoring_data.get("total_score", 100),
                steps=scoring_data.get("steps", {}),
            ),
        )
