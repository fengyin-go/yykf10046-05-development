"""阈值配置领域服务：按来件渠道维护校准曲线与送入门槛，两者可配套核对。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import scoring
from app.store import store


class ThresholdService(BaseModuleService):
    MODULE = "threshold"
    ENTITY = "阈值配置"
    OPERATION_TERM = "确认阈值"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "配置名称",
        "阈值参数",
        "生效范围",
        "参数类型",
        "来件渠道",
        "校准规则",
        "配套编号",
        "最后修改",
        "登记编号",
        "负责人",
        "附注",
    ]
    REQUIRED_FIELDS = ["配置名称", "阈值参数", "生效范围"]
    EXTRA_FIELDS = ["参数类型", "来件渠道", "校准规则", "配套编号", "配套校准签名"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认阈值": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def update_entry(self, entry_id: int, values: dict[str, Any]):
        """门槛被更正时重新盖章：配套签名指向此刻生效的校准曲线。"""
        current = store.find(self.MODULE, entry_id) or {}
        if scoring.config_kind(current) == scoring.KIND_THRESHOLD:
            values = dict(values)
            if "配套校准签名" not in values:
                channel = scoring.row_channel({**current, **values})
                curve_row, _ = scoring.effective_curve(channel)
                values["配套校准签名"] = scoring.curve_signature(curve_row)
        return super().update_entry(entry_id, values)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if target == "已确认" and scoring.config_kind(entry) == scoring.KIND_THRESHOLD:
            channel = scoring.row_channel(entry)
            curve_row, _ = scoring.effective_curve(channel)
            entry["配套校准签名"] = scoring.curve_signature(curve_row)
            entry["最后修改"] = scoring.now_text()
        elif target == "已确认" and scoring.config_kind(entry) == scoring.KIND_CURVE:
            entry["最后修改"] = scoring.now_text()
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        view = dict(entry)
        view["配置类型判定"] = scoring.config_kind(entry)
        if entry.get("status") == "已确认":
            channel = scoring.row_channel(entry)
            curve_row, curve_source = scoring.effective_curve(channel)
            threshold_row, threshold_source = scoring.effective_threshold(channel)
            view["配套状态"] = scoring.pairing_state(curve_row, threshold_row)
            view["生效校准曲线"] = scoring._config_name(curve_row, "内置恒等曲线")
            view["生效曲线来源"] = curve_source
            view["生效门槛"] = scoring._config_name(threshold_row, "内置通用门槛")
            view["生效门槛来源"] = threshold_source
            if scoring.config_kind(entry) == scoring.KIND_CURVE:
                view["曲线解析"] = scoring.parse_curve(scoring._curve_spec(entry))
            else:
                view["门槛数值"] = scoring._threshold_value(entry)
        return view
