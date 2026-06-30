"""
Rules Engine
────────────
考评规则引擎 — 从 rules.yaml 加载评分规则。
预留框架，目前返回空评分。
"""

from __future__ import annotations

from pathlib import Path

import yaml

from ..state_machine.states import SOPState


_DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "rules.yaml"


class RulesEngine:
    """
    考评规则引擎

    从 rules.yaml 加载评分配置，根据各步骤规则进行扣分。
    """

    def __init__(self, rules_path: str | Path | None = None):
        p = Path(rules_path) if rules_path else _DEFAULT_RULES_PATH
        self._config = self._load_config(p)

    @staticmethod
    def _load_config(path: Path) -> dict:
        if not path.exists():
            return {}
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def evaluate_step(self, state: SOPState, events: list) -> dict:
        """
        评估某步骤的执行质量，返回评分详情。

        Args:
            state:  当前 SOP 状态
            events: 该步骤相关的事件列表

        Returns:
            dict: {
                "state": str,        # 状态名
                "score": float|None, # 得分（None=未评分）
                "deductions": list,  # 扣分明细
            }
        """
        # TODO: 根据 rules.yaml 中 scoring.steps 配置实现各步骤评分逻辑
        return {
            "state": state.value,
            "score": None,
            "deductions": [],
        }

    def get_total_score(self) -> dict:
        """
        返回总体评分汇总。

        Returns:
            dict: {
                "total_score": float|None,
                "step_scores": dict,
            }
        """
        # TODO: 汇总各步骤评分
        total = self._config.get("scoring", {}).get("total_score")
        return {
            "total_score": None,
            "step_scores": {},
        }
