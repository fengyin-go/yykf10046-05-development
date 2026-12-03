"""分流凭据领域服务：每次按生效配置判定去向都签发一条可复核的凭据。

凭据本身只读；复核员可凭“凭据编号”重新查询对应的预测记录和当时的阈值，
三个实际值（原始分、校准分、送入门槛）都在凭据里，可手算核对。
"""
from __future__ import annotations

from typing import Any

from app.services import scoring
from app.services.base import BaseModuleService
from app.store import store


class RoutingService(BaseModuleService):
    MODULE = "routing"
    ENTITY = "分流凭据"
    OPERATION_TERM = "签发凭据"
    LIST_FIELDS = [
        "凭据编号",
        "预测编号",
        "来件渠道",
        "原始分",
        "校准分",
        "送入门槛",
        "分流去向",
        "配套状态",
        "签发时间",
        "登记编号",
        "负责人",
        "附注",
    ]
    REQUIRED_FIELDS = ["凭据编号", "预测编号", "来件渠道"]
    STATUS_ORDER = ["已签发", "已撤回"]
    ACTION_RULES = {"撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def find_credential(self, credential_id: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if str(row.get("凭据编号")) == credential_id:
                return self._decorate(row)
        return None

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        return self._decorate(entry)

    def list_entries(self, **kwargs):
        items, total = super().list_entries(**kwargs)
        return [self._decorate(item) for item in items], total

    def _decorate(self, entry: dict[str, Any]) -> dict[str, Any]:
        """带上可重新查询的引用：预测记录、当前仍生效的阈值与重新核算结果。"""
        view = dict(entry)
        prediction = None
        for row in store.rows("prediction"):
            if row.get("id") == entry.get("预测记录编号"):
                prediction = row
                break
        view["预测记录"] = prediction
        locked = scoring.normalize_channel(entry.get("来件渠道"))
        if locked not in scoring.CHANNELS:
            locked = None
        if prediction is not None:
            channel = locked or scoring.channel_for_prediction(prediction)
            view["当前判定"] = scoring.routing_view(prediction)
            recomputed = scoring.resolve(
                scoring.prediction_score(prediction) or entry.get("原始分"),
                channel,
            )
            view["重新核算"] = {
                "原始分": recomputed["原始分"],
                "校准分": recomputed["校准分"],
                "送入门槛": recomputed["送入门槛"],
                "分流去向": recomputed["分流去向"],
                "配套状态": recomputed["配套状态"],
                "校准配置编号": recomputed["校准配置编号"],
                "阈值配置编号": recomputed["阈值配置编号"],
            }
        else:
            view["重新核算"] = {
                "原始分": entry.get("原始分"),
                "校准分": entry.get("校准分"),
                "送入门槛": entry.get("送入门槛"),
                "分流去向": entry.get("分流去向"),
                "配套状态": entry.get("配套状态"),
                "说明": "预测记录已归档，按凭据快照核算",
            }
        view["凭据核对"] = (
            f"原始分 {entry.get('原始分')}，校准分 {entry.get('校准分')}，"
            f"送入门槛 {entry.get('送入门槛')}；"
            f"{'校准分低于门槛，' if entry.get('分流去向') == scoring.DEST_MANUAL else '校准分不低于门槛，'}"
            f"去向{entry.get('分流去向')}。"
        )
        return view

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["status"] = target
        entry["pending"] = False
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
