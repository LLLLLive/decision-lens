"""
core/consensus_engine.py — 共识引擎
综合各角色分析和冲突检测结果，计算共识评分和决策建议。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    RoleAnalysis,
    ConflictMatrix,
    ConsensusResult,
    DimensionScore,
    DecisionRecommendation,
    Severity,
)


# ============================================================
# 5 个共识维度定义
# ============================================================

_CONSENSUS_DIMENSIONS: list[str] = [
    "市场时机",
    "财务可行性",
    "执行可行性",
    "供应链就绪度",
    "战略一致性",
]

# 角色专属维度 → 共识维度的映射别名
# 解决 roles.yaml 维度名和共识维度名不匹配的问题
_DIMENSION_ALIASES: dict[str, str] = {
    # === 市场角色维度 ===
    # roles.yaml 定义
    "品牌定位匹配度": "战略一致性",
    "社媒声量质量": "市场时机",
    "季节节点匹配": "市场时机",
    "竞品动态": "市场时机",
    "线上线下渠道策略": "执行可行性",
    # mock 数据维度
    "品牌契合度": "战略一致性",
    "渠道匹配": "执行可行性",
    # === 财务角色维度 ===
    # roles.yaml 定义
    "毛利率评估": "财务可行性",
    "渠道成本": "财务可行性",
    "库存资金占用": "财务可行性",
    "折扣品牌损耗": "财务可行性",
    "ROI回收周期": "财务可行性",
    # mock 数据维度
    "成本结构": "财务可行性",
    "投资回收期": "财务可行性",
    # === 运营角色维度 ===
    # roles.yaml 定义
    "活动节奏匹配": "执行可行性",
    "门店执行可行性": "执行可行性",
    "库存调拨": "执行可行性",
    "导购培训": "执行可行性",
    "线上线下联动": "执行可行性",
    # mock 数据维度
    "资源匹配": "执行可行性",
    "执行周期": "执行可行性",
    # === 供应链角色维度 ===
    # roles.yaml 定义
    "原材料供给": "供应链就绪度",
    "生产周期": "供应链就绪度",
    "安全库存": "供应链就绪度",
    "品控风险": "供应链就绪度",
    "供应商集中度": "供应链就绪度",
    # mock 数据维度
    "库存风险": "供应链就绪度",
    "质量保障": "供应链就绪度",
    # === 共识维度名直通（mock 数据直接用了共识名）===
    "市场时机": "市场时机",
    "财务可行性": "财务可行性",
    "执行可行性": "执行可行性",
    "供应链就绪度": "供应链就绪度",
    "战略一致性": "战略一致性",
    # === 新增维度 ===
    "价格带穿透力": "市场时机",
    "客群复购与LTV": "战略一致性",
    "库存周转率": "财务可行性",
    "金价对冲策略": "财务可行性",
    "会员与私域运营": "执行可行性",
    "售后与退换货": "执行可行性",
    "证书与合规管理": "供应链就绪度",
    "物流安保成本": "供应链就绪度",
}

# 冲突严重程度扣分
_SEVERITY_PENALTIES: dict[Severity, int] = {
    Severity.HIGH: 20,
    Severity.MEDIUM: 10,
    Severity.LOW: 5,
}

# 维度名称到角色的映射关系
# 用于确定哪些角色贡献哪些维度的评分
_DIMENSION_ROLE_MAPPING: dict[str, list[str]] = {
    "市场时机": ["marketing"],
    "财务可行性": ["finance"],
    "执行可行性": ["operations"],
    "供应链就绪度": ["supply_chain"],
    "战略一致性": ["marketing", "finance"],  # 多角色贡献
}


class ConsensusEngine:
    """
    共识引擎
    计算多角色分析的共识评分，给出决策建议。
    """

    # 共识分阈值
    PROCEED_THRESHOLD: int = 75
    CAUTIOUS_THRESHOLD: int = 50

    def calculate(
        self,
        role_analyses: list[RoleAnalysis],
        conflicts: ConflictMatrix,
    ) -> ConsensusResult:
        """
        计算共识评分结果。

        评分规则:
        1. 基础分 = 角色置信度的加权平均（按 role weight）
        2. 冲突扣分: HIGH -20, MEDIUM -10, LOW -5
        3. 信息缺失扣分: 每个 missing_info 项 -3
        4. 总分 = 基础分 - 冲突扣分 - 信息缺失扣分

        Args:
            role_analyses: 各角色分析结果
            conflicts: 冲突矩阵

        Returns:
            ConsensusResult 共识评分结果
        """
        if not role_analyses:
            return self._empty_consensus()

        # 1. 计算基础分（加权平均置信度）
        base_score = self._compute_base_score(role_analyses)

        # 2. 计算冲突扣分
        conflict_penalty = self._compute_conflict_penalty(conflicts)

        # 3. 计算信息缺失扣分
        info_gap_penalty = self._compute_info_gap_penalty(role_analyses)

        # 4. 计算总分
        total_score = max(0, min(100, base_score - conflict_penalty - info_gap_penalty))

        # 5. 计算各维度评分
        dimension_scores = self._compute_dimension_scores(role_analyses, conflicts)

        # 6. 确定决策建议
        recommendation = self._determine_recommendation(total_score)

        # 7. 生成建议文案
        recommendation_text = self._generate_recommendation_text(
            total_score, recommendation, conflict_penalty, info_gap_penalty
        )

        return ConsensusResult(
            total_score=total_score,
            recommendation=recommendation,
            dimension_scores=dimension_scores,
            conflict_penalty=conflict_penalty,
            info_gap_penalty=info_gap_penalty,
            recommendation_text=recommendation_text,
        )

    # ----------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------

    def _compute_base_score(self, role_analyses: list[RoleAnalysis]) -> int:
        """
        计算基础分：角色置信度的加权平均。

        Args:
            role_analyses: 角色分析列表

        Returns:
            基础分（0-100）
        """
        total_weight = 0.0
        weighted_sum = 0.0

        # 默认权重映射（当 RoleAnalysis 不直接包含 weight 时使用）
        default_weights = {
            "marketing": 1.0,
            "finance": 1.0,
            "operations": 1.0,
            "supply_chain": 1.0,
        }

        # 立场 → 支持度系数：支持=1.0, 中立=0.5, 反对=0.0, 信息不足=0.3
        _POSITION_SUPPORT = {
            "支持": 1.0,
            "中立": 0.5,
            "反对": 0.0,
            "信息不足": 0.3,
        }

        for ra in role_analyses:
            if ra.is_degraded:
                # 降级结果权重降低但不排除（保证雷达图有数据）
                weight = default_weights.get(ra.role_id, 1.0) * 0.3
            else:
                weight = default_weights.get(ra.role_id, 1.0)

            support = _POSITION_SUPPORT.get(ra.position.value, 0.5)
            # 基础分 = 置信度 × 支持度（置信度高但反对 → 不加分）
            effective_score = ra.confidence * support
            weighted_sum += effective_score * weight
            total_weight += weight

        if total_weight == 0:
            return 0

        return min(100, round(weighted_sum / total_weight))

    def _compute_conflict_penalty(self, conflicts: ConflictMatrix) -> int:
        """
        计算冲突扣分。

        Args:
            conflicts: 冲突矩阵

        Returns:
            总冲突扣分
        """
        penalty = 0
        for conflict in conflicts.conflicts:
            penalty += _SEVERITY_PENALTIES.get(conflict.severity, 0)
        return penalty

    def _compute_info_gap_penalty(self, role_analyses: list[RoleAnalysis]) -> int:
        """
        计算信息缺失扣分（每项 -3）。

        Args:
            role_analyses: 角色分析列表

        Returns:
            总信息缺失扣分
        """
        total_missing = sum(len(ra.missing_info) for ra in role_analyses)
        return total_missing * 3

    def _compute_dimension_scores(
        self,
        role_analyses: list[RoleAnalysis],
        conflicts: ConflictMatrix,
    ) -> list[DimensionScore]:
        """
        计算 5 个共识维度的评分。

        Args:
            role_analyses: 角色分析列表
            conflicts: 冲突矩阵

        Returns:
            DimensionScore 列表
        """
        # 建立 role_id → RoleAnalysis 映射
        role_map = {ra.role_id: ra for ra in role_analyses}

        dimension_scores: list[DimensionScore] = []

        for dim_name in _CONSENSUS_DIMENSIONS:
            # 检查所有角色是否有映射到此共识维度的子维度（不限于 _DIMENSION_ROLE_MAPPING）
            contributing_roles: list[str] = []
            scores: list[float] = []

            for ra in role_analyses:
                if ra is None:
                    continue

                # 从角色维度中查找对应维度的评分（支持别名映射）
                for dim_analysis in ra.dimensions:
                    mapped = _DIMENSION_ALIASES.get(dim_analysis.dimension, dim_analysis.dimension)
                    if mapped == dim_name:
                        # 将 -1~1 的分数转换为 0~100
                        normalized = (dim_analysis.score + 1) * 50
                        scores.append(normalized)
                        contributing_roles.append(ra.role_name)
                        break

            # 计算该维度的平均分
            if scores:
                dim_score = round(sum(scores) / len(scores), 1)
            else:
                # 无数据时给中性分
                dim_score = 50.0

            # 扣除该维度上的冲突影响
            dim_conflict_penalty = self._get_dimension_conflict_penalty(
                dim_name, conflicts
            )
            dim_score = max(0, min(100, dim_score - dim_conflict_penalty))

            dimension_scores.append(
                DimensionScore(
                    dimension=dim_name,
                    score=round(dim_score, 1),
                    contributing_roles=contributing_roles
                    or ["无角色覆盖"],
                )
            )

        return dimension_scores

    def _get_dimension_conflict_penalty(
        self, dimension: str, conflicts: ConflictMatrix
    ) -> float:
        """
        获取特定维度上的冲突扣分。

        Args:
            dimension: 维度名称
            conflicts: 冲突矩阵

        Returns:
            该维度的冲突扣分
        """
        penalty = 0.0
        for conflict in conflicts.conflicts:
            if conflict.dimension == dimension:
                if conflict.severity == Severity.HIGH:
                    penalty += 5.0
                elif conflict.severity == Severity.MEDIUM:
                    penalty += 2.5
                else:
                    penalty += 1.0
        return penalty

    def _determine_recommendation(self, total_score: int) -> DecisionRecommendation:
        """
        根据总分确定决策建议。

        Args:
            total_score: 共识总分

        Returns:
            DecisionRecommendation 决策建议
        """
        if total_score >= self.PROCEED_THRESHOLD:
            return DecisionRecommendation.PROCEED
        elif total_score >= self.CAUTIOUS_THRESHOLD:
            return DecisionRecommendation.CAUTIOUS
        else:
            return DecisionRecommendation.DEFER

    def _generate_recommendation_text(
        self,
        total_score: int,
        recommendation: DecisionRecommendation,
        conflict_penalty: int,
        info_gap_penalty: int,
    ) -> str:
        """
        生成建议文案。

        Args:
            total_score: 共识总分
            recommendation: 决策建议
            conflict_penalty: 冲突扣分
            info_gap_penalty: 信息缺失扣分

        Returns:
            建议文案
        """
        if recommendation == DecisionRecommendation.PROCEED:
            tone = "各角色意见高度一致"
            action = "建议积极推进该提案"
        elif recommendation == DecisionRecommendation.CAUTIOUS:
            tone = "存在需要关注的分歧"
            action = "建议先解决关键分歧后再推进"
        else:
            tone = "角色间分歧较大"
            action = "建议暂缓决策，补充关键信息后重新评估"

        details: list[str] = []
        if conflict_penalty > 0:
            details.append(f"冲突扣分 {conflict_penalty} 分")
        if info_gap_penalty > 0:
            details.append(f"信息缺失扣分 {info_gap_penalty} 分")

        detail_text = f"（{', '.join(details)}）" if details else ""

        return f"共识评分 {total_score}/100，{tone}{detail_text}。{action}。"

    def _empty_consensus(self) -> ConsensusResult:
        """
        返回空的共识结果（无角色分析时使用）。

        Returns:
            空 ConsensusResult
        """
        return ConsensusResult(
            total_score=0,
            recommendation=DecisionRecommendation.DEFER,
            dimension_scores=[
                DimensionScore(
                    dimension=dim, score=0.0, contributing_roles=[]
                )
                for dim in _CONSENSUS_DIMENSIONS
            ],
            conflict_penalty=0,
            info_gap_penalty=0,
            recommendation_text="无可用的角色分析结果，无法给出决策建议。",
        )
