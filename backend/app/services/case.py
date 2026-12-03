"""案例登记领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CaseService(BaseModuleService):
    MODULE = "case"
    ENTITY = "案例"
    OPERATION_TERM = "登记案例"
    ACTION_HOLD = None
    LIST_FIELDS = ["案例描述", "收集渠道", "收件日期", "紧急程度", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["案例描述", "收集渠道", "收件日期"]
    EXTRA_FIELDS = ["案例编号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记案例": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
