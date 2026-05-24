"""
core/degradation.py — 降级引擎
处理输入质量不足、API 调用失败、输出校验失败等异常场景，
提供安全的降级兜底策略。
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    ParsedProposal,
    RoleAnalysis,
    RoleConfig,
    ValidationResult,
    DegradationAction,
    FullAnalysis,
    Position,
    DimensionAnalysis,
)

logger = logging.getLogger(__name__)

# 缓存目录
_CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"
_CACHE_FILE = _CACHE_DIR / "last_analysis.json"


class DegradationEngine:
    """
    降级引擎
    在系统各环节出现异常时提供安全的降级处理策略。
    """

    def handle_input_degradation(
        self, parsed: ParsedProposal
    ) -> DegradationAction:
        """
        处理输入质量不足的降级决策。

        Args:
            parsed: 解析后的提案

        Returns:
            DegradationAction 降级动作
        """
        score = parsed.completeness_score

        # 直接使用 Parser 已计算的 action
        if score >= 60:
            logger.info(f"输入完整性评分 {score}，正常执行")
            return DegradationAction.PROCEED

        if score >= 40:
            logger.warning(f"输入完整性评分 {score}，带警告执行")
            return DegradationAction.PROCEED_WITH_WARNING

        # 低质量输入 → 要求补充信息（不自动用缓存兜底）
        logger.warning(f"输入质量不足（评分 {score}），请补充信息")
        return DegradationAction.ASK_FOR_MORE

    def handle_call_failure(
        self, role_id: str, exception: Exception
    ) -> RoleAnalysis:
        """
        处理 LLM API 调用失败，返回降级的角色分析结果。

        Args:
            role_id: 角色标识
            exception: 异常对象

        Returns:
            降级的 RoleAnalysis
        """
        error_type = type(exception).__name__
        error_msg = str(exception)[:200]

        logger.error(f"角色 {role_id} API 调用失败: {error_type}: {error_msg}")

        # 角色名称映射
        role_names = {
            "marketing": "营销总监",
            "finance": "财务总监",
            "operations": "运营总监",
            "supply_chain": "供应链总监",
        }

        # 为每个默认维度生成降级分析
        default_dimensions = {
            "marketing": ["市场时机", "品牌契合度", "渠道匹配"],
            "finance": ["财务可行性", "成本结构", "投资回收期"],
            "operations": ["执行可行性", "资源匹配", "执行周期"],
            "supply_chain": ["供应链就绪度", "库存风险", "质量保障"],
        }

        dims = default_dimensions.get(role_id, ["未知维度"])
        dimensions = [
            DimensionAnalysis(
                dimension=d,
                score=0.0,
                judgment="中性",
                detail=f"因 API 调用失败（{error_type}），无法分析。",
                confidence=0,
            )
            for d in dims
        ]

        return RoleAnalysis(
            role_id=role_id,
            role_name=role_names.get(role_id, role_id),
            position=Position.INSUFFICIENT_INFO,
            confidence=0,
            dimensions=dimensions,
            risks=[f"{role_names.get(role_id, role_id)}分析降级，风险评估不可靠"],
            opportunities=[],
            missing_info=["API 调用失败，全部信息缺失"],
            conflict_hint="降级结果无法判断冲突",
            one_line_suggestion="建议重试",
            is_degraded=True,
            degradation_reason=f"API 调用失败: {error_type} - {error_msg}",
            boundary_violations=[],
        )

    def handle_validation_failure(
        self,
        output: dict[str, Any],
        role: RoleConfig,
        validation: ValidationResult,
    ) -> RoleAnalysis:
        """
        处理输出校验失败，尝试从部分有效输出构建降级结果。

        Args:
            output: 原始 LLM 输出字典
            role: 角色配置
            validation: 校验结果

        Returns:
            降级或部分降级的 RoleAnalysis
        """
        logger.warning(
            f"角色 {role.id} 输出校验失败: {', '.join(validation.failed_checks)}"
        )

        # 尝试从部分有效输出中提取可用数据
        position_map = {
            "支持": Position.SUPPORT,
            "中立": Position.NEUTRAL,
            "反对": Position.OPPOSE,
            "信息不足": Position.INSUFFICIENT_INFO,
        }

        position = position_map.get(
            output.get("position", ""), Position.INSUFFICIENT_INFO
        )

        try:
            confidence = max(0, min(100, int(output.get("confidence", 0))))
        except (ValueError, TypeError):
            confidence = 0

        # 尝试提取有效的维度分析
        dimensions: list[DimensionAnalysis] = []
        for dim_data in output.get("dimensions", []):
            if isinstance(dim_data, dict) and "dimension" in dim_data:
                try:
                    dimensions.append(
                        DimensionAnalysis(
                            dimension=str(dim_data["dimension"]),
                            score=max(-1.0, min(1.0, float(dim_data.get("score", 0)))),
                            judgment=str(dim_data.get("judgment", "中性")),
                            detail=str(dim_data.get("detail", "校验失败，数据可能不完整"))[:200],
                            confidence=max(0, min(100, int(dim_data.get("confidence", 0)))),
                        )
                    )
                except (ValueError, TypeError):
                    continue

        # 如果没有有效维度，生成占位维度
        if not dimensions:
            for focus_dim in role.focus_dimensions:
                dimensions.append(
                    DimensionAnalysis(
                        dimension=focus_dim.name,
                        score=0.0,
                        judgment="中性",
                        detail="输出校验失败，维度分析不可靠。",
                        confidence=0,
                    )
                )

        return RoleAnalysis(
            role_id=role.id,
            role_name=role.name,
            position=position,
            confidence=confidence,
            dimensions=dimensions,
            risks=list(output.get("risks", []))[:5] or ["输出校验失败，风险评估可能不完整"],
            opportunities=list(output.get("opportunities", []))[:5],
            missing_info=list(output.get("missing_info", [])),
            conflict_hint=str(output.get("conflict_hint", "校验失败")),
            one_line_suggestion=str(output.get("one_line_suggestion", "数据不可靠"))[:30],
            is_degraded=True,
            degradation_reason=f"输出校验失败: {', '.join(validation.failed_checks)}",
            boundary_violations=[],
        )

    def load_cache_fallback(self) -> Optional[FullAnalysis]:
        """
        从缓存加载最近一次成功的完整分析结果。

        Returns:
            FullAnalysis 或 None
        """
        if not _CACHE_FILE.exists():
            logger.info("缓存文件不存在，无法使用缓存兜底")
            return None

        try:
            with open(_CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            result = FullAnalysis.model_validate(data)
            logger.info(f"成功加载缓存分析结果，快照ID: {result.snapshot_id}")
            return result

        except Exception as e:
            logger.warning(f"缓存文件读取失败: {e}")
            return None

    def save_to_cache(self, result: FullAnalysis) -> None:
        """
        将完整的分析结果保存到缓存。

        Args:
            result: 完整分析结果
        """
        try:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)

            with open(_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    result.model_dump(mode="json"),
                    f,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )

            logger.info(f"分析结果已缓存，快照ID: {result.snapshot_id}")

        except Exception as e:
            logger.warning(f"缓存保存失败: {e}")
