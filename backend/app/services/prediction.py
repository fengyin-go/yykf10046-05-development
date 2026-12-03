"""预测结果领域服务：按来件渠道校准打分，低分送人工复核并签发分流凭据。

- “提交分流”按当前生效的校准曲线与送入门槛判定去向，签发分流凭据，
  送人工时同时挂出人工复核记录。
- 预测详情（GET）附带实时判定视图，复核员可以据此重新核对分数与门槛。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import scoring
from app.store import store

ACTION_ROUTE = "提交分流"
ACTION_CONFIRM = "确认预测"


class PredictionService(BaseModuleService):
    MODULE = "prediction"
    ENTITY = "预测结果"
    OPERATION_TERM = "确认预测"
    LIST_FIELDS = ["案例编号", "预测类别", "置信度", "来件渠道", "原始分", "模型版本", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["案例编号", "预测类别", "置信度"]
    EXTRA_FIELDS = ["来件渠道", "原始分"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        ACTION_CONFIRM: "已确认",
        ACTION_ROUTE: "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def edit_modules(self) -> tuple[str, ...]:
        return (self.MODULE, "review", "routing")

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        return self._decorate(entry)

    def list_entries(self, **kwargs):
        items, total = super().list_entries(**kwargs)
        return [self._decorate(item) for item in items], total

    def _decorate(self, entry: dict[str, Any]) -> dict[str, Any]:
        view = dict(entry)
        view["分流判定"] = scoring.routing_view(entry)
        return view

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if entry.get("status") == "已撤回" and action not in ("撤回记录",):
            return None, f"{self.ENTITY} {entry_id} 已撤回，不能再执行{action}"

        has_score = scoring.prediction_score(entry) is not None
        if action == ACTION_ROUTE or (action == ACTION_CONFIRM and has_score and entry.get("分流凭据") is None):
            return self._route(entry)

        if target == "已确认" and has_score:
            result = scoring.resolve(
                scoring.prediction_score(entry) or 0.0,
                scoring.channel_for_prediction(entry),
            )
            entry["abnormal"] = result["是否低于门槛"]
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        return entry, f"{self.ENTITY}已{action}"

    def _route(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        score = scoring.prediction_score(entry)
        if score is None:
            return None, "缺少可用的原始分，无法计算分流去向"

        # 首次办理的渠道一经签发凭据就固定：之后管理员修正案例渠道，
        # 已挂队的分流联不会因为案例字段变化被转到另一个渠道。
        channel = self._locked_channel(entry)
        if channel is None:
            channel = scoring.channel_for_prediction(entry)

        # 判定使用“当前生效配置”；曲线与门槛都改过之后，指纹变化，本次签发新凭据。
        result = scoring.resolve(score, channel)
        result["来件渠道"] = scoring.channel_label(channel)

        credential = self._issue_credential(entry, result)
        entry["分流凭据"] = credential
        review = None
        if result["分流去向"] == scoring.DEST_MANUAL:
            review = self._ensure_review(entry, credential)
        else:
            review = self._existing_review(entry)

        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = result["是否低于门槛"]
        message = (
            f"{self.ENTITY}已提交分流：{result['分流去向']}"
            f"（分流凭据 {credential['凭据编号']}）"
        )
        if result["分流去向"] == scoring.DEST_MANUAL and review:
            message += f"，并挂出人工复核 {review['登记编号']}"
        elif review is not None:
            message += f"，此前的人工复核 {review['登记编号']} 仍在办"
        return entry, message

    def _locked_channel(self, entry: dict[str, Any]) -> str | None:
        """已签发的分流凭据里的渠道优先，保证已挂队记录不被改写。"""
        return scoring.locked_channel(entry)

    def _existing_review(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        pred_ref = str(entry.get("案例编号") or entry.get("id"))
        for row in store.rows("review"):
            if str(row.get("预测编号")) == pred_ref and row.get("status") != "已撤回":
                return row
        return None

    def _ensure_review(self, entry: dict[str, Any], credential: dict[str, Any]) -> dict[str, Any]:
        """同一预测只挂一条在办复核；重复分流或改配置后复用已有复核。"""
        existing = self._existing_review(entry)
        if existing is not None:
            return existing
        reviews = store.rows("review")
        new_id = max((int(row.get("id", 0)) for row in reviews), default=0) + 1
        review = {
            "id": new_id,
            "status": "待确认",
            "pending": True,
            "abnormal": False,
            "预测编号": credential["预测编号"],
            "复核人员": "待分配",
            "复核意见": credential["分流原因"],
            "最终类别": "",
            "分流凭据编号": credential["凭据编号"],
            "来件渠道": credential["来件渠道"],
            "原始分": credential["原始分"],
            "校准分": credential["校准分"],
            "送入门槛": credential["送入门槛"],
            "登记编号": f"REVI-{new_id:04d}",
            "负责人": "待分配",
            "附注": f"由预测 {credential['预测记录编号']} 分流自动挂起",
        }
        reviews.append(review)
        return review

    def _issue_credential(self, entry: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        credentials = store.rows("routing")
        new_id = max((int(row.get("id", 0)) for row in credentials), default=0) + 1
        pred_ref = str(entry.get("案例编号") or entry.get("id"))
        credential = {
            "id": new_id,
            "status": "已签发",
            "pending": False,
            "abnormal": result["是否低于门槛"],
            "凭据编号": f"ROUT-{new_id:04d}",
            "预测记录编号": entry.get("id"),
            "预测编号": pred_ref,
            "案例编号": entry.get("案例编号"),
            "来件渠道": result["来件渠道"],
            "原始分": result["原始分"],
            "校准分": result["校准分"],
            "送入门槛": result["送入门槛"],
            "分流去向": result["分流去向"],
            "校准规则": result["校准规则"],
            "校准配置编号": result["校准配置编号"],
            "校准配置名称": result["校准配置名称"],
            "阈值配置编号": result["阈值配置编号"],
            "阈值配置名称": result["阈值配置名称"],
            "配套状态": result["配套状态"],
            "判定说明": result["判定说明"],
            "分流原因": result["判定说明"],
            "签发时间": scoring.now_text(),
            "登记编号": f"ROUT-{new_id:04d}",
            "负责人": entry.get("负责人", ""),
            "附注": "分流凭据：记录首次办理使用的渠道与三个实测值。",
        }
        credentials.append(credential)
        return credential
