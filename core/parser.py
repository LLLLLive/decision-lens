"""
core/parser.py — 提案解析器
将用户输入的自然语言提案解析为结构化的 ParsedProposal 对象。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    ParsedProposal,
    ExtractedField,
    DegradationAction,
)


# ============================================================
# 关键词模式库（用于字段检测和实体提取）
# ============================================================

# 5 个必填字段的关键词检测模式
_FIELD_PATTERNS: dict[str, list[str]] = {
    "product_info": [
        r"产品", r"品类", r"系列", r"款式", r"首饰", r"项链", r"戒指",
        r"手镯", r"耳环", r"胸针", r"吊坠", r"宝石", r"钻石", r"黄金",
        r"铂金", r"翡翠", r"珍珠", r"k金", r"足金", r"珠宝",
    ],
    "decision_reason": [
        r"原因", r"理由", r"因为", r"由于", r"背景", r"目的", r"目标",
        r"为什么", r"需求", r"痛点", r"机会", r"市场.*驱动",
    ],
    "data_support": [
        r"数据", r"调研", r"报告", r"市场.*份", r"增长.*率", r"转化.*率",
        r"复购", r"客单价", r"销量", r"同比", r"环比", r"统计",
        r"百分比", r"占比", r"指数", r"趋势",
    ],
    "business_assumption": [
        r"假设", r"预期", r"预计", r"估计", r"预估", r"目标.*达成",
        r"预计.*销量", r"预.*收入", r"假设.*条件", r"基准", r"预测",
    ],
    "timeline": [
        r"时间", r"日期", r"周期", r"节点", r"计划.*日", r"上线",
        r"上市", r"发售", r"月.*份", r"季度", r"Q[1-4]", r"周",
        r"阶段", r"里程碑",
    ],
}

# 实体提取模式
_CATEGORY_PATTERNS: dict[str, list[str]] = {
    "项链": [r"项链", r"锁骨链", r"吊坠链"],
    "戒指": [r"戒指", r"婚戒", r"对戒", r"钻戒"],
    "手镯": [r"手镯", r"手链", r"镯子"],
    "耳环": [r"耳环", r"耳钉", r"耳坠"],
    "胸针": [r"胸针", r"胸花"],
    "吊坠": [r"吊坠", r"挂坠"],
    "套装": [r"套装", r"套件", r"组合"],
}

_PRICE_PATTERNS: list[tuple[str, str]] = [
    (r"(\d[\d,.]*)\s*[~\-至到]\s*(\d[\d,.]*)\s*(?:元|¥|￥)", "range"),
    (r"(?:价格|定价|售价|单价)[:\s]*(\d[\d,.]*)", "single"),
    (r"(\d[\d,.]*)\s*(?:元|¥|￥)\s*[~\-至到]\s*(\d[\d,.]*)", "range"),
    (r"千元", "千"),
    (r"万元", "万"),
]

_CHANNEL_KEYWORDS: dict[str, list[str]] = {
    "线上": [r"电商", r"线上", r"天猫", r"京东", r"抖音.*店", r"小红书", r"直播"],
    "线下门店": [r"门店", r"柜台", r"商场", r"专柜", r"旗舰店"],
    "社交电商": [r"私域", r"社群", r"微信", r"小程序"],
    "全渠道": [r"全渠道", r"线上线下", r"OMO"],
}

_TIMELINE_EXTRACT: list[str] = [
    r"(\d{4})\s*年\s*(\d{1,2})\s*月",
    r"(Q[1-4])",
    r"(\d{1,2})\s*(?:个月|月)",
    r"上半年|下半年|年底|年末|年初",
]


class ProposalParser:
    """
    提案解析器
    负责将自然语言提案解析为结构化数据，并评估信息完整性。
    """

    # 完整性评分权重
    FIELD_WEIGHTS: dict[str, float] = {
        "product_info": 0.25,
        "decision_reason": 0.25,
        "data_support": 0.20,
        "business_assumption": 0.15,
        "timeline": 0.15,
    }

    def parse(self, text: str) -> ParsedProposal:
        """
        解析自然语言提案文本，返回结构化的 ParsedProposal。

        Args:
            text: 用户输入的提案文本

        Returns:
            ParsedProposal 结构化提案对象
        """
        if not text or not text.strip():
            return self._empty_proposal(text or "")

        text = text.strip()

        # 1. 提取各字段
        extracted_fields: dict[str, Optional[ExtractedField]] = {}
        for field_name in self.FIELD_WEIGHTS:
            extracted_fields[field_name] = self._extract_field(text, field_name)

        # 2. 计算完整性评分
        completeness_score = self._compute_completeness_score(extracted_fields)

        # 3. 确定缺失字段
        missing_fields = [
            name for name, field in extracted_fields.items()
            if field is None or field.confidence < 0.3
        ]

        # 4. 确定下一步动作
        action, warning = self._determine_action(completeness_score, missing_fields)

        return ParsedProposal(
            raw_text=text,
            completeness_score=completeness_score,
            extracted_fields=extracted_fields,
            missing_fields=missing_fields,
            action=action,
            warning_message=warning,
        )

    def assess_completeness(self, text: str) -> tuple[int, list[str], DegradationAction]:
        """
        快速评估文本完整性，不进行完整解析。

        Args:
            text: 输入文本

        Returns:
            (完整性评分, 缺失字段列表, 建议动作)
        """
        score, missing = 0.0, []

        for field_name, weight in self.FIELD_WEIGHTS.items():
            field = self._extract_field(text, field_name)
            if field is None or field.confidence < 0.3:
                missing.append(field_name)
            else:
                score += weight * 100 * field.confidence

        score = min(100, round(score))
        action, _ = self._determine_action(score, missing)
        return score, missing, action

    # ----------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------

    def _extract_field(self, text: str, field_name: str) -> Optional[ExtractedField]:
        """
        从文本中提取指定字段，返回 ExtractedField 或 None。
        """
        patterns = _FIELD_PATTERNS.get(field_name, [])
        match_count = 0
        matched_texts: list[str] = []

        for pattern in patterns:
            matches = re.findall(pattern, text)
            if matches:
                match_count += len(matches)
                matched_texts.extend(matches)

        if match_count == 0:
            return None

        # 置信度计算：匹配1个词=0.3，2个=0.5，3个+=0.7~1.0
        confidence = min(1.0, 0.3 + match_count * 0.15)
        value = ", ".join(set(matched_texts))[:100]

        return ExtractedField(value=value, confidence=round(confidence, 2))

    def _compute_completeness_score(
        self, fields: dict[str, Optional[ExtractedField]]
    ) -> int:
        """
        根据各字段的提取置信度计算完整性评分（0-100）。
        """
        total = 0.0
        for field_name, weight in self.FIELD_WEIGHTS.items():
            field = fields.get(field_name)
            if field is not None:
                total += weight * 100 * field.confidence
        return min(100, round(total))

    def _determine_action(
        self, score: int, missing: list[str]
    ) -> tuple[DegradationAction, Optional[str]]:
        """
        根据完整性评分决定下一步动作。

        规则:
            >= 60 → proceed
            40-59 → proceed_with_warning
            < 40  → ask_for_more
        """
        if score >= 60:
            if missing:
                return (
                    DegradationAction.PROCEED_WITH_WARNING,
                    f"提案基本完整，但以下字段信息较弱：{'、'.join(missing)}",
                )
            return DegradationAction.PROCEED, None

        if score >= 40:
            return (
                DegradationAction.PROCEED_WITH_WARNING,
                f"提案信息不够完整（评分 {score}/100），"
                f"缺失/薄弱字段：{'、'.join(missing)}。分析结果可能不够准确。",
            )

        return (
            DegradationAction.ASK_FOR_MORE,
            f"提案信息严重不足（评分 {score}/100），"
            f"请补充以下内容后再提交：{'、'.join(missing)}",
        )

    def _empty_proposal(self, text: str) -> ParsedProposal:
        """返回一个空的降级提案。"""
        return ParsedProposal(
            raw_text=text,
            completeness_score=0,
            extracted_fields={name: None for name in self.FIELD_WEIGHTS},
            missing_fields=list(self.FIELD_WEIGHTS.keys()),
            action=DegradationAction.ASK_FOR_MORE,
            warning_message="输入文本为空，请提供提案内容。",
        )


def extract_jewelry_category(text: str) -> Optional[str]:
    """
    从文本中提取珠宝品类。

    Args:
        text: 输入文本

    Returns:
        品类名称或 None
    """
    for category, patterns in _CATEGORY_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, text):
                return category
    return None


def extract_price_range(text: str) -> Optional[str]:
    """
    从文本中提取价格区间。

    Args:
        text: 输入文本

    Returns:
        价格区间字符串或 None
    """
    # 范围匹配
    range_match = re.search(r"(\d[\d,.]*)\s*[~\-至到]\s*(\d[\d,.]*)\s*(?:元|¥|￥)", text)
    if range_match:
        return f"{range_match.group(1)}-{range_match.group(2)}元"

    # 单值匹配
    single_match = re.search(r"(?:价格|定价|售价|单价)[:\s]*(\d[\d,.]*)\s*(?:元|¥|￥)?", text)
    if single_match:
        return f"{single_match.group(1)}元"

    # 模糊匹配
    if re.search(r"千元", text):
        return "千元级"
    if re.search(r"万元", text):
        return "万元级"

    return None


def extract_channel(text: str) -> Optional[str]:
    """
    从文本中提取销售渠道。

    Args:
        text: 输入文本

    Returns:
        渠道名称或 None
    """
    for channel, patterns in _CHANNEL_KEYWORDS.items():
        for pattern in patterns:
            if re.search(pattern, text):
                return channel
    return None


def extract_timeline(text: str) -> Optional[str]:
    """
    从文本中提取时间节点。

    Args:
        text: 输入文本

    Returns:
        时间线描述或 None
    """
    for pattern in _TIMELINE_EXTRACT:
        match = re.search(pattern, text)
        if match:
            return match.group(0)
    return None
