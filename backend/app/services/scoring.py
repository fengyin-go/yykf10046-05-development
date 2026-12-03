"""分流计分：按来件渠道读取生效的校准曲线与送入门槛。

所有判断都基于“生效配置”：
- 校准曲线配置（参数类型为“校准曲线”）把模型原始分换算成校准分；
- 送入门槛配置（参数类型为“送入门槛”）给出低于即送人工的分数门槛；
- 同一渠道没有门槛时退回通用门槛，再没有时使用内置的通用 70。

本模块只读配置、不写业务记录，供预测详情与分流凭据共用，保证两边算出同一组数值。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

CHANNELS = ("邮件", "门户")
GENERIC = "通用"
KIND_CURVE = "校准曲线"
KIND_THRESHOLD = "送入门槛"
EFFECTIVE_STATUSES = ("已确认", "生效")
DEFAULT_THRESHOLD = 70.0
DEST_MANUAL = "人工复核"
DEST_DIRECT = "直接确认"

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_MAPPING = re.compile(
    r"(-?\d+(?:\.\d+)?)(?:→|->|=>|=|:|：|＞|>)(-?\d+(?:\.\d+)?)"
)
_EQUATION = re.compile(
    r"y\s*=\s*(-?\d+(?:\.\d+)?)\s*x\s*(?:\+\s*(-?\d+(?:\.\d+)?))?",
    re.IGNORECASE,
)
_COEFFICIENT = re.compile(
    r"(?:系数|斜率|factor|coefficient)\s*[:：=]?\s*(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_OFFSET = re.compile(r"(?:偏移|截距|offset)\s*[:：=]?\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE)


def to_number(value: Any) -> float | None:
    """从字段里取出第一个数；无法解释时返回 None，避免把占位文本当成 0。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUMBER.search(str(value))
    return float(match.group()) if match else None


def strict_number(value: Any) -> float | None:
    """只接受纯数值字段（可带百分号）；占位文本一律视为没有分数。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().rstrip("%").strip()
    if _NUMBER.fullmatch(text):
        return float(text)
    return None


def normalize_channel(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    lowered = text.casefold()
    if "邮件" in text or "email" in lowered or "mail" in lowered:
        return "邮件"
    if "门户" in text or "portal" in lowered or "网页" in text:
        return "门户"
    if "通用" in text or "默认" in text or "历史" in text or "generic" in lowered:
        return GENERIC
    return None


def row_channel(row: dict[str, Any]) -> str | None:
    """配置记录声明的来件渠道；生效范围里写的渠道也算数。"""
    for field in ("来件渠道", "渠道", "适用渠道", "生效范围"):
        channel = normalize_channel(row.get(field))
        if channel:
            return channel
    return None


def config_kind(row: dict[str, Any]) -> str:
    declared = str(row.get("参数类型") or row.get("配置类型") or "").strip()
    if declared:
        if "校准" in declared or "曲线" in declared:
            return KIND_CURVE
        if "门槛" in declared or "阈值" in declared or "送" in declared:
            return KIND_THRESHOLD
    if any(str(row.get(field) or "").strip() for field in ("校准规则", "校准曲线", "曲线规则", "校准参数")):
        return KIND_CURVE
    if "曲线" in str(row.get("配置名称") or ""):
        return KIND_CURVE
    return KIND_THRESHOLD


def _effective(row: dict[str, Any]) -> bool:
    return str(row.get("status") or "") in EFFECTIVE_STATUSES


def _curve_spec(row: dict[str, Any]) -> str:
    for field in ("校准规则", "校准曲线", "曲线规则", "校准参数"):
        value = row.get(field)
        if str(value or "").strip():
            return str(value).strip()
    if config_kind(row) == KIND_CURVE:
        return str(row.get("阈值参数") or "").strip()
    return ""


def _threshold_value(row: dict[str, Any]) -> float | None:
    for field in ("阈值参数", "门槛", "最低阈值", "阈值", "分数门槛"):
        if str(row.get(field) or "").strip():
            return strict_number(row.get(field))
    return None


def _bundle(row: dict[str, Any]) -> str:
    for field in ("配套编号", "配套配置", "配置组"):
        value = str(row.get(field) or "").strip()
        if value:
            return value
    return ""


def curve_signature(row: dict[str, Any] | None) -> str:
    """曲线配置的内容签名；门槛记录用它核对“自己配套的是哪一版曲线”。"""
    if row is None:
        return "内置恒等"
    return f"{row.get('id', '')}|{_curve_spec(row)}"


def pairing_state(curve_row: dict[str, Any] | None, threshold_row: dict[str, Any] | None) -> str:
    """两份配置是否出自同一套可核对且已一同生效的配置。

    门槛一旦登记时盖过“配套校准签名”，签名必须和当前生效曲线一致；
    校准曲线被更正后签名随之变化，配套门槛在重新提交前都视为未配套生效。
    """
    if threshold_row is None:
        return "未配置门槛"
    if curve_row is None:
        return "仅门槛生效"
    stamped = str(threshold_row.get("配套校准签名") or "").strip()
    if stamped:
        return "已配套生效" if stamped == curve_signature(curve_row) else "未配套生效"
    if _bundle(curve_row) or _bundle(threshold_row):
        if _bundle(curve_row) == _bundle(threshold_row) and _bundle(curve_row):
            return "已配套生效"
        return "未配套生效"
    # 没有配套标记时，同一渠道的曲线与门槛默认视为一套。
    if row_channel(curve_row) == row_channel(threshold_row):
        return "已配套生效"
    return "未配套生效"


def _select(kind: str, channel: str | None) -> tuple[dict[str, Any] | None, str]:
    """返回 (生效配置, 来源)。渠道配置优先，缺失时退到通用配置。"""
    rows = [row for row in store.rows("threshold") if _effective(row) and config_kind(row) == kind]
    ordered = sorted(rows, key=lambda row: int(row.get("id", 0)))
    if channel:
        for row in reversed(ordered):
            if row_channel(row) == channel:
                return row, "渠道配置"
    for row in reversed(ordered):
        if row_channel(row) in (GENERIC, None):
            return row, "通用配置"
    return None, "未配置"


def effective_curve(channel: str | None) -> tuple[dict[str, Any] | None, str]:
    return _select(KIND_CURVE, channel)


def effective_threshold(channel: str | None) -> tuple[dict[str, Any] | None, str]:
    return _select(KIND_THRESHOLD, channel)


def parse_curve(spec: str | None) -> dict[str, Any]:
    """解析校准规则。支持 76→62 这样的映射，也支持系数、偏移与 y=ax+b。"""
    text = str(spec or "").strip()
    if not text or text.casefold() in ("恒等", "不变", "同分", "原样", "identity", "无", "none"):
        return {"kind": "identity", "description": "恒等曲线（分数不变）", "points": []}

    compact = re.sub(r"[ \t分]", "", text)
    points = [
        (float(raw), float(calibrated))
        for raw, calibrated in _MAPPING.findall(compact)
        if float(raw) >= 0
    ]
    if points:
        unique = dict(points)
        return {
            "kind": "points",
            "description": text,
            "points": sorted(unique.items()),
        }

    equation = _EQUATION.search(compact)
    if equation:
        slope = float(equation.group(1))
        offset = float(equation.group(2) or 0)
        return {"kind": "linear", "description": text, "slope": slope, "offset": offset, "points": []}

    coefficient = _COEFFICIENT.search(text)
    if coefficient:
        slope = float(coefficient.group(1))
        offset_match = _OFFSET.search(text)
        offset = float(offset_match.group(1)) if offset_match else 0.0
        return {"kind": "linear", "description": text, "slope": slope, "offset": offset, "points": []}

    plain = to_number(text)
    if plain is not None and _NUMBER.fullmatch(text):
        # 只写一个数时按校准系数处理（如 0.9）。
        return {"kind": "linear", "description": text, "slope": plain, "offset": 0.0, "points": []}

    return {"kind": "identity", "description": f"无法解析（{text}），按恒等处理", "points": []}


def apply_curve(score: float, curve: dict[str, Any]) -> float:
    kind = curve["kind"]
    if kind == "identity":
        calibrated = score
    elif kind == "linear":
        calibrated = score * curve["slope"] + curve["offset"]
    else:
        points: list[tuple[float, float]] = curve["points"]
        if not points:
            calibrated = score
        elif len(points) == 1:
            # 单点映射按平移处理：76→62 表示整体下移 14 分。
            raw, target = points[0]
            calibrated = score + (target - raw)
        elif score <= points[0][0]:
            calibrated = points[0][1]
        elif score >= points[-1][0]:
            calibrated = points[-1][1]
        else:
            calibrated = score
            for (raw_a, cal_a), (raw_b, cal_b) in zip(points, points[1:]):
                if raw_a <= score <= raw_b:
                    if raw_b == raw_a:
                        calibrated = cal_b
                    else:
                        ratio = (score - raw_a) / (raw_b - raw_a)
                        calibrated = cal_a + ratio * (cal_b - cal_a)
                    break
    return round(max(0.0, min(100.0, calibrated)), 2)


def _config_ref(row: dict[str, Any] | None, fallback: str) -> str:
    if row is None:
        return fallback
    return str(row.get("id", fallback))


def _config_name(row: dict[str, Any] | None, fallback: str) -> str:
    if row is None:
        return fallback
    return str(row.get("配置名称") or row.get("登记编号") or row.get("id") or fallback)


def locked_channel(prediction: dict[str, Any]) -> str | None:
    """已签发的凭据锁定的首次办理渠道；案例字段后续更正不会改写它。"""
    credential = prediction.get("分流凭据")
    if isinstance(credential, dict):
        channel = normalize_channel(credential.get("来件渠道"))
        if channel in CHANNELS:
            return channel
    pred_id = prediction.get("id")
    if pred_id is None:
        return None
    for row in store.rows("routing"):
        if row.get("预测记录编号") != pred_id:
            continue
        channel = normalize_channel(row.get("来件渠道"))
        if channel in CHANNELS:
            return channel
    return None


def channel_for_prediction(prediction: dict[str, Any]) -> str | None:
    """预测的来件渠道：已签发凭据的渠道优先，其次预测自身字段，再次案例收集渠道。"""
    locked = locked_channel(prediction)
    if locked:
        return locked
    for field in ("来件渠道", "来件方式", "渠道", "收集渠道"):
        channel = normalize_channel(prediction.get(field))
        if channel and channel != GENERIC:
            return channel
    case_key = str(prediction.get("案例编号") or "").strip()
    if not case_key:
        return None
    for case in store.rows("case"):
        keys = {
            str(case.get("案例编号") or "").strip(),
            str(case.get("登记编号") or "").strip(),
            str(case.get("id") or "").strip(),
        }
        if case_key in keys:
            channel = normalize_channel(case.get("收集渠道"))
            if channel and channel != GENERIC:
                return channel
    return None


def prediction_score(prediction: dict[str, Any]) -> float | None:
    for field in ("原始分", "置信度", "模型分", "分数"):
        score = strict_number(prediction.get(field))
        if score is not None:
            return score
    return None


def resolve(score: float, channel: str | None) -> dict[str, Any]:
    """用当前生效的曲线和门槛算出一次完整分流结果，并留下可核对的配置引用。"""
    curve_row, curve_source = effective_curve(channel)
    curve = parse_curve(_curve_spec(curve_row) if curve_row else "")
    calibrated = apply_curve(score, curve)

    threshold_row, threshold_source = effective_threshold(channel)
    threshold = _threshold_value(threshold_row) if threshold_row else None
    if threshold is None:
        threshold = DEFAULT_THRESHOLD
        if threshold_row is None:
            threshold_source = "内置通用门槛"
        else:
            threshold_source = f"{threshold_source}（数值缺失，按内置 70）"

    below = calibrated < threshold
    destination = DEST_MANUAL if below else DEST_DIRECT

    if curve_row is not None and threshold_row is not None:
        pairing = pairing_state(curve_row, threshold_row)
    elif threshold_row is not None:
        pairing = pairing_state(None, threshold_row)
    else:
        pairing = "未配套生效"

    used_channel = channel if channel in CHANNELS else GENERIC
    curve_name = _config_name(curve_row, "内置恒等曲线")
    threshold_name = _config_name(threshold_row, "内置通用门槛")

    direction = "低于" if below else "不低于"
    explanation = (
        f"原始分 {score:g}，按{used_channel}校准规则（{curve['description']}）"
        f"得校准分 {calibrated:g}；校准分{direction}送入门槛 {threshold:g}，"
        f"{'进入' if below else ''}{destination}。"
    )

    return {
        "来件渠道": used_channel,
        "原始分": score,
        "校准分": calibrated,
        "送入门槛": threshold,
        "是否低于门槛": below,
        "分流去向": destination,
        "校准规则": curve["description"],
        "校准配置编号": _config_ref(curve_row, "内置"),
        "校准配置名称": curve_name,
        "校准配置来源": curve_source,
        "阈值配置编号": _config_ref(threshold_row, "内置"),
        "阈值配置名称": threshold_name,
        "阈值配置来源": threshold_source,
        "配套状态": pairing,
        "判定说明": explanation,
        "校准配置": curve_row,
        "阈值配置": threshold_row,
    }


ROUTING_KEYS = (
    "来件渠道",
    "原始分",
    "校准分",
    "送入门槛",
    "是否低于门槛",
    "分流去向",
    "校准规则",
    "校准配置编号",
    "校准配置名称",
    "阈值配置编号",
    "阈值配置名称",
    "配套状态",
    "判定说明",
)


def routing_view(prediction: dict[str, Any]) -> dict[str, Any]:
    """预测详情页使用的只读视图；无渠道的历史预测走通用门槛。"""
    channel = channel_for_prediction(prediction)
    score = prediction_score(prediction)
    if score is None:
        threshold_row, threshold_source = effective_threshold(channel)
        threshold = _threshold_value(threshold_row) if threshold_row else None
        return {
            "来件渠道": channel or "通用（未登记渠道）",
            "原始分": None,
            "校准分": None,
            "送入门槛": threshold if threshold is not None else DEFAULT_THRESHOLD,
            "是否低于门槛": None,
            "分流去向": "待定",
            "校准规则": "无有效原始分",
            "校准配置编号": "—",
            "校准配置名称": "—",
            "阈值配置编号": _config_ref(threshold_row, "内置"),
            "阈值配置名称": _config_name(threshold_row, "内置通用门槛"),
            "阈值配置来源": threshold_source,
            "配套状态": "待定",
            "判定说明": "预测记录没有可用的原始分，无法按校准规则判定。",
        }
    result = resolve(score, channel)
    result["来件渠道"] = channel or "通用（未登记渠道）"
    return {key: result[key] for key in ROUTING_KEYS}


def channel_label(channel: str | None) -> str:
    return channel if channel in CHANNELS else "通用（未登记渠道）"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
