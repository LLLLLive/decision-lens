"""
core/output_validator.py — 输出校验器
对 LLM 返回的角色分析结果进行多维度校验，确保输出质量。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    RoleConfig,
    ValidationResult,
    ValidationCheck,
)


# ============================================================
# 角色边界关键词定义
# ============================================================

_BOUNDARY_KEYWORDS: dict[str, list[str]] = {
    "marketing": [
        "毛利率", "ROI", "成本核算", "投资回报率", "折旧",
        "现金流", "财务报表", "利润率", "成本分析",
    ],
    "finance": [
        "品牌调性", "KOL", "社媒声量", "品牌传播", "社交媒体",
        "小红书种草", "抖音投放", "品牌联名", "品牌故事",
    ],
    "operations": [
        "原材料", "供应商", "生产周期", "采购成本", "代工厂",
        "原材料价格", "供应商管理", "产能规划", "生产工艺",
    ],
    "supply_chain": [
        "活动策划", "导购培训", "促销方案", "门店陈列",
        "促销活动", "会员营销", "导购话术", "门店运营",
    ],
}

# 必需的 JSON 字段
_REQUIRED_FIELDS = [
    "position",
    "confidence",
    "dimensions",
    "risks",
    "opportunities",
    "missing_info",
    "conflict_hint",
    "one_line_suggestion",
]

# 维度内必需字段
_REQUIRED_DIMENSION_FIELDS = [
    "dimension",
    "score",
    "judgment",
    "detail",
    "confidence",
]


class OutputValidator:
    """
    输出校验器
    对 LLM 输出进行 JSON 完整性、置信度范围、角色越界、内容长度、语言一致性等校验。
    """

    def __init__(
        self,
        min_content_length: int = 5,
        max_content_length: int = 500,
        confidence_range: tuple[int, int] = (0, 100),
    ) -> None:
        """
        初始化输出校验器。

        Args:
            min_content_length: 分析内容最小长度
            max_content_length: 分析内容最大长度
            confidence_range: 置信度合法范围
        """
        # 放宽阈值：单维度 detail 最少5字符（中文5字已是有效信息）
        self.min_content_length = max(min_content_length, 5)
        self.max_content_length = max_content_length
        self.confidence_range = confidence_range

    def validate(self, output: dict[str, Any], role: RoleConfig) -> ValidationResult:
        """
        校验 LLM 输出是否符合要求。

        Args:
            output: LLM 返回的解析字典
            role: 角色配置

        Returns:
            ValidationResult 校验结果
        """
        checks: list[ValidationCheck] = []

        # 1. JSON Schema 完整性校验
        checks.append(self._check_schema_completeness(output))

        # 2. 置信度范围校验
        checks.append(self._check_confidence_range(output))

        # 3. 角色边界越界校验
        checks.append(self._check_boundary_violations(output, role))

        # 4. 内容长度校验
        checks.append(self._check_content_length(output))

        # 5. 语言一致性校验
        checks.append(self._check_language_consistency(output))

        # 汇总结果
        failed_checks = [c.check_name for c in checks if not c.passed]

        return ValidationResult(
            passed=len(failed_checks) == 0,
            checks=checks,
            failed_checks=failed_checks,
        )

    # ----------------------------------------------------------
    # 校验子项
    # ----------------------------------------------------------

    def _check_schema_completeness(self, output: dict[str, Any]) -> ValidationCheck:
        """
        校验 JSON 结构完整性，确保所有必需字段存在。

        Args:
            output: LLM 输出字典

        Returns:
            单项校验结果
        """
        missing_fields = [f for f in _REQUIRED_FIELDS if f not in output]

        # 检查 dimensions 内部结构
        dim_errors: list[str] = []
        dimensions = output.get("dimensions", [])
        if isinstance(dimensions, list):
            for i, dim in enumerate(dimensions):
                if isinstance(dim, dict):
                    for field in _REQUIRED_DIMENSION_FIELDS:
                        if field not in dim:
                            dim_errors.append(f"dimensions[{i}].{field}")

        all_missing = missing_fields + dim_errors

        if all_missing:
            return ValidationCheck(
                check_name="schema_completeness",
                passed=False,
                error_message=f"缺少必需字段: {', '.join(all_missing)}",
            )
        return ValidationCheck(check_name="schema_completeness", passed=True)

    def _check_confidence_range(self, output: dict[str, Any]) -> ValidationCheck:
        """
        校验置信度是否在合法范围内（0-100）。

        Args:
            output: LLM 输出字典

        Returns:
            单项校验结果
        """
        confidence = output.get("confidence")
        if confidence is None:
            return ValidationCheck(
                check_name="confidence_range",
                passed=False,
                error_message="缺少 confidence 字段",
            )

        try:
            conf_val = int(confidence)
        except (ValueError, TypeError):
            return ValidationCheck(
                check_name="confidence_range",
                passed=False,
                error_message=f"confidence 值类型错误: {confidence}",
            )

        low, high = self.confidence_range
        if not (low <= conf_val <= high):
            return ValidationCheck(
                check_name="confidence_range",
                passed=False,
                error_message=f"confidence={conf_val} 超出范围 [{low}, {high}]",
            )

        # 同时校验维度内的置信度
        dimensions = output.get("dimensions", [])
        for i, dim in enumerate(dimensions):
            if isinstance(dim, dict) and "confidence" in dim:
                dim_conf = dim["confidence"]
                try:
                    dim_conf_val = int(dim_conf)
                    if not (low <= dim_conf_val <= high):
                        return ValidationCheck(
                            check_name="confidence_range",
                            passed=False,
                            error_message=f"dimensions[{i}].confidence={dim_conf_val} 超出范围 [{low}, {high}]",
                        )
                except (ValueError, TypeError):
                    pass

        return ValidationCheck(check_name="confidence_range", passed=True)

    def _check_boundary_violations(
        self, output: dict[str, Any], role: RoleConfig
    ) -> ValidationCheck:
        """
        校验角色是否越界发言（检测边界关键词）。

        Args:
            output: LLM 输出字典
            role: 角色配置

        Returns:
            单项校验结果
        """
        # 获取该角色的边界关键词
        boundary_kws = _BOUNDARY_KEYWORDS.get(role.id, [])
        if not boundary_kws:
            return ValidationCheck(check_name="boundary_violations", passed=True)

        # 只检查维度分析的 detail（角色的实际分析内容）
        # 不检查 risks/opportunities/conflict_hint（这些是元数据，提及跨领域术语是正常的）
        text_parts: list[str] = []

        for dim in output.get("dimensions", []):
            if isinstance(dim, dict):
                text_parts.append(str(dim.get("detail", "")))

        full_text = " ".join(text_parts)

        violations = [kw for kw in boundary_kws if kw in full_text]

        if violations:
            return ValidationCheck(
                check_name="boundary_violations",
                passed=False,
                error_message=f"角色 {role.id} 越界发言，包含禁止关键词: {', '.join(violations)}",
            )
        return ValidationCheck(check_name="boundary_violations", passed=True)

    def _check_content_length(self, output: dict[str, Any]) -> ValidationCheck:
        """
        校验分析内容长度是否在合理范围内。

        Args:
            output: LLM 输出字典

        Returns:
            单项校验结果
        """
        dimensions = output.get("dimensions", [])
        if not isinstance(dimensions, list) or len(dimensions) == 0:
            return ValidationCheck(
                check_name="content_length",
                passed=False,
                error_message="dimensions 为空或缺失",
            )

        total_length = 0
        for dim in dimensions:
            if isinstance(dim, dict):
                detail = str(dim.get("detail", ""))
                total_length += len(detail)

                # 单维度详情长度检查
                if len(detail) < self.min_content_length:
                    return ValidationCheck(
                        check_name="content_length",
                        passed=False,
                        error_message=f"维度 '{dim.get('dimension', '?')}' 的 detail 长度不足（{len(detail)} < {self.min_content_length}）",
                    )

        if total_length > self.max_content_length * len(dimensions):
            return ValidationCheck(
                check_name="content_length",
                passed=False,
                error_message=f"总内容长度 {total_length} 超出合理范围",
            )

        return ValidationCheck(check_name="content_length", passed=True)

    def _check_language_consistency(self, output: dict[str, Any]) -> ValidationCheck:
        """
        校验输出语言一致性（中文输出不应包含大量英文段落）。

        Args:
            output: LLM 输出字典

        Returns:
            单项校验结果
        """
        text_parts: list[str] = []

        for dim in output.get("dimensions", []):
            if isinstance(dim, dict):
                text_parts.append(str(dim.get("detail", "")))
        for risk in output.get("risks", []):
            text_parts.append(str(risk))
        for opp in output.get("opportunities", []):
            text_parts.append(str(opp))

        full_text = " ".join(text_parts)

        if not full_text.strip():
            return ValidationCheck(
                check_name="language_consistency",
                passed=False,
                error_message="输出内容为空",
            )

        # 计算中文字符占比
        chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", full_text))
        total_chars = len(full_text.replace(" ", "").replace("\n", ""))

        if total_chars == 0:
            return ValidationCheck(
                check_name="language_consistency",
                passed=False,
                error_message="输出内容实际为空",
            )

        chinese_ratio = chinese_chars / total_chars

        # 如果中文占比低于 30%，认为语言不一致
        if chinese_ratio < 0.3:
            return ValidationCheck(
                check_name="language_consistency",
                passed=False,
                error_message=f"中文字符占比 {chinese_ratio:.1%} 过低，期望中文输出",
            )

        return ValidationCheck(check_name="language_consistency", passed=True)

    def get_boundary_violations(
        self, output: dict[str, Any], role: RoleConfig
    ) -> list[str]:
        """
        获取具体的越界关键词列表。

        Args:
            output: LLM 输出字典
            role: 角色配置

        Returns:
            越界关键词列表
        """
        boundary_kws = _BOUNDARY_KEYWORDS.get(role.id, [])
        if not boundary_kws:
            return []

        text_parts: list[str] = []
        text_parts.append(str(output.get("conflict_hint", "")))
        text_parts.append(str(output.get("one_line_suggestion", "")))

        for risk in output.get("risks", []):
            text_parts.append(str(risk))
        for opp in output.get("opportunities", []):
            text_parts.append(str(opp))
        for info in output.get("missing_info", []):
            text_parts.append(str(info))
        for dim in output.get("dimensions", []):
            if isinstance(dim, dict):
                text_parts.append(str(dim.get("detail", "")))

        full_text = " ".join(text_parts)
        return [kw for kw in boundary_kws if kw in full_text]
