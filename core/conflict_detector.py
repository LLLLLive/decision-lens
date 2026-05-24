"""
core/conflict_detector.py — 冲突检测器
检测各角色分析结果之间的冲突，进行分类、严重程度评估和讨论优先级排序。
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    RoleAnalysis,
    Conflict,
    ConflictType,
    Severity,
    ConflictMatrix,
    DiscussionItem,
    DiscussionPlan,
)


# 维度名 → 共识维度映射（与 consensus_engine 共用）
_DIM_TO_CONSENSUS: dict[str, str] = {
    "品牌定位匹配度": "战略一致性", "社媒声量质量": "市场时机", "季节节点匹配": "市场时机",
    "竞品动态": "市场时机", "线上线下渠道策略": "执行可行性", "品牌契合度": "战略一致性",
    "渠道匹配": "执行可行性", "毛利率评估": "财务可行性", "渠道成本": "财务可行性",
    "库存资金占用": "财务可行性", "折扣品牌损耗": "财务可行性", "ROI回收周期": "财务可行性",
    "成本结构": "财务可行性", "投资回收期": "财务可行性", "活动节奏匹配": "执行可行性",
    "门店执行可行性": "执行可行性", "库存调拨": "执行可行性", "导购培训": "执行可行性",
    "线上线下联动": "执行可行性", "资源匹配": "执行可行性", "执行周期": "执行可行性",
    "原材料供给": "供应链就绪度", "生产周期": "供应链就绪度", "安全库存": "供应链就绪度",
    "品控风险": "供应链就绪度", "供应商集中度": "供应链就绪度", "库存风险": "供应链就绪度",
    "质量保障": "供应链就绪度",
    "市场时机": "市场时机", "财务可行性": "财务可行性", "执行可行性": "执行可行性",
    "供应链就绪度": "供应链就绪度", "战略一致性": "战略一致性",
    "价格带穿透力": "市场时机", "客群复购与LTV": "战略一致性",
    "库存周转率": "财务可行性", "金价对冲策略": "财务可行性",
    "会员与私域运营": "执行可行性", "售后与退换货": "执行可行性",
    "证书与合规管理": "供应链就绪度", "物流安保成本": "供应链就绪度",
}


class ConflictDetector:
    """
    冲突检测器
    比较各角色在不同维度上的评分差异，识别冲突并生成讨论优先级方案。
    """

    # 冲突严重程度阈值
    HIGH_THRESHOLD: float = 1.0
    MEDIUM_THRESHOLD: float = 0.5

    # 冲突类型与解决建议映射
    _RESOLUTION_HINTS: dict[ConflictType, str] = {
        ConflictType.INFO_ASYMMETRY: "建议补充缺失信息后重新评估",
        ConflictType.PRIORITY: "建议管理层明确优先级后决策",
        ConflictType.VALUE: "建议进行战略层面讨论，统一长期/短期目标",
    }

    def detect(self, role_analyses: list[RoleAnalysis]) -> ConflictMatrix:
        """
        检测所有角色对之间的冲突。

        Args:
            role_analyses: 各角色分析结果列表

        Returns:
            ConflictMatrix 冲突矩阵
        """
        all_conflicts: list[Conflict] = []
        pairwise_variance: dict[str, float] = {}

        # 为每个角色建立维度得分索引（使用映射后的共识维度名）
        role_dim_scores: dict[str, dict[str, float]] = {}
        for ra in role_analyses:
            dim_map: dict[str, float] = {}
            for dim in ra.dimensions:
                # 将角色专属维度映射到共识维度
                mapped = _DIM_TO_CONSENSUS.get(dim.dimension, dim.dimension)
                dim_map[mapped] = dim.score
            role_dim_scores[ra.role_id] = dim_map

        # 两两比较
        n = len(role_analyses)
        for i in range(n):
            for j in range(i + 1, n):
                ra_a = role_analyses[i]
                ra_b = role_analyses[j]

                # 计算该角色对的总体方差
                pair_variance = self._compute_pair_variance(
                    role_dim_scores[ra_a.role_id],
                    role_dim_scores[ra_b.role_id],
                )
                pair_key = f"{ra_a.role_id}-vs-{ra_b.role_id}"
                pairwise_variance[pair_key] = round(pair_variance, 3)

                # 找出共同维度上的冲突
                common_dims = set(role_dim_scores[ra_a.role_id].keys()) & set(
                    role_dim_scores[ra_b.role_id].keys()
                )

                for dim_name in common_dims:
                    score_a = role_dim_scores[ra_a.role_id][dim_name]
                    score_b = role_dim_scores[ra_b.role_id][dim_name]
                    variance = abs(score_a - score_b)

                    severity = self._classify_severity(variance)
                    if severity is None:
                        continue  # 无显著差异

                    conflict_type = self._classify_conflict_type(
                        ra_a, ra_b, dim_name, score_a, score_b
                    )

                    conflict = Conflict(
                        dimension=dim_name,
                        side_a={
                            "role_id": ra_a.role_id,
                            "role_name": ra_a.role_name,
                            "position": ra_a.position.value,
                            "score": score_a,
                        },
                        side_b={
                            "role_id": ra_b.role_id,
                            "role_name": ra_b.role_name,
                            "position": ra_b.position.value,
                            "score": score_b,
                        },
                        conflict_type=conflict_type,
                        severity=severity,
                        variance=round(variance, 3),
                        resolution_hint=self._RESOLUTION_HINTS[conflict_type],
                    )
                    all_conflicts.append(conflict)

        # 构建冲突矩阵
        high_conflicts = [c for c in all_conflicts if c.severity == Severity.HIGH]

        return ConflictMatrix(
            conflicts=all_conflicts,
            high_conflicts=high_conflicts,
            matrix=pairwise_variance,
        )

    def prioritize(
        self,
        conflicts: ConflictMatrix,
        role_analyses: list[RoleAnalysis],
    ) -> DiscussionPlan:
        """
        基于依赖图和拓扑排序对冲突进行讨论优先级排序。

        Args:
            conflicts: 冲突矩阵
            role_analyses: 角色分析结果列表

        Returns:
            DiscussionPlan 讨论方案
        """
        if not conflicts.conflicts:
            return DiscussionPlan(
                priority_sequence=[],
                blocking_conflicts=[],
                parallel_groups=[],
                deferrable=[],
            )

        # 为每个冲突评分，确定优先级
        scored_conflicts: list[tuple[Conflict, float]] = []
        for conflict in conflicts.conflicts:
            score = self._compute_priority_score(conflict, role_analyses)
            scored_conflicts.append((conflict, score))

        # 按优先级分数降序排列
        scored_conflicts.sort(key=lambda x: x[1], reverse=True)

        # 分类：阻塞性 / 可并行 / 可延迟
        blocking: list[Conflict] = []
        parallel_groups: list[list[Conflict]] = []
        deferrable: list[Conflict] = []

        # 拓扑排序：根据冲突间的维度依赖关系排序
        sorted_conflicts = self._topological_sort(scored_conflicts)

        priority_items: list[DiscussionItem] = []
        current_group: list[Conflict] = []

        for idx, (conflict, _) in enumerate(sorted_conflicts):
            priority_num = idx + 1

            if conflict.severity == Severity.HIGH:
                # 高危冲突：阻塞性
                level = "🔴阻塞性"
                reason = f"高危冲突（方差 {conflict.variance:.2f}），需优先解决"
                blocking.append(conflict)

                # 如果当前有并行组，先结束
                if current_group:
                    parallel_groups.append(current_group)
                    current_group = []

            elif conflict.severity == Severity.MEDIUM:
                # 中等冲突：可并行讨论
                level = "🟡并行可讨论"
                reason = f"中等冲突（方差 {conflict.variance:.2f}），可与其他议题并行讨论"
                current_group.append(conflict)

            else:
                # 低冲突：可延迟
                level = "🟢可延迟"
                reason = f"低冲突（方差 {conflict.variance:.2f}），不影响主决策流程"
                deferrable.append(conflict)

                # 如果当前有并行组，先结束
                if current_group:
                    parallel_groups.append(current_group)
                    current_group = []

            suggestion = self._generate_discussion_suggestion(conflict)

            priority_items.append(
                DiscussionItem(
                    priority=priority_num,
                    level=level,
                    conflict=conflict,
                    reason=reason,
                    suggestion=suggestion,
                )
            )

        # 结束最后一个并行组
        if current_group:
            parallel_groups.append(current_group)

        return DiscussionPlan(
            priority_sequence=priority_items,
            blocking_conflicts=blocking,
            parallel_groups=parallel_groups,
            deferrable=deferrable,
        )

    # ----------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------

    def _compute_pair_variance(
        self, scores_a: dict[str, float], scores_b: dict[str, float]
    ) -> float:
        """
        计算两个角色在共同维度上的平均方差。

        Args:
            scores_a: 角色A的维度得分映射
            scores_b: 角色B的维度得分映射

        Returns:
            平均方差
        """
        common = set(scores_a.keys()) & set(scores_b.keys())
        if not common:
            return 0.0

        total_var = sum(abs(scores_a[d] - scores_b[d]) for d in common)
        return total_var / len(common)

    def _classify_severity(self, variance: float) -> Optional[Severity]:
        """
        根据方差值分类冲突严重程度。

        Args:
            variance: 维度得分方差

        Returns:
            Severity 或 None（无显著冲突）
        """
        if variance > self.HIGH_THRESHOLD:
            return Severity.HIGH
        elif variance >= self.MEDIUM_THRESHOLD:
            return Severity.MEDIUM
        elif variance >= 0.1:  # 低于0.1认为无显著冲突
            return Severity.LOW
        return None

    def _classify_conflict_type(
        self,
        ra_a: RoleAnalysis,
        ra_b: RoleAnalysis,
        dim_name: str,
        score_a: float,
        score_b: float,
    ) -> ConflictType:
        """
        分类冲突类型。

        规则:
        - 一方信息不足 → INFO_ASYMMETRY
        - 双方立场相反（一正一负）→ VALUE
        - 其他差异 → PRIORITY

        Args:
            ra_a: 角色A分析
            ra_b: 角色B分析
            dim_name: 冲突维度
            score_a: 角色A的维度得分
            score_b: 角色B的维度得分

        Returns:
            ConflictType 冲突类型
        """
        # 信息不对称：一方置信度很低或信息不足
        if (
            ra_a.position.value == "信息不足"
            or ra_b.position.value == "信息不足"
        ):
            return ConflictType.INFO_ASYMMETRY

        # 一方缺失该维度（使用映射后的共识维度名比较）
        a_has_dim = any(_DIM_TO_CONSENSUS.get(d.dimension, d.dimension) == dim_name for d in ra_a.dimensions)
        b_has_dim = any(_DIM_TO_CONSENSUS.get(d.dimension, d.dimension) == dim_name for d in ra_b.dimensions)
        if not a_has_dim or not b_has_dim:
            return ConflictType.INFO_ASYMMETRY

        # 价值观冲突：一正一负
        if (score_a > 0 and score_b < 0) or (score_a < 0 and score_b > 0):
            return ConflictType.VALUE

        # 优先级冲突：方向一致但程度不同
        return ConflictType.PRIORITY

    def _compute_priority_score(
        self,
        conflict: Conflict,
        role_analyses: list[RoleAnalysis],
    ) -> float:
        """
        计算冲突的讨论优先级分数。

        分数越高，越需要优先讨论。

        Args:
            conflict: 冲突对象
            role_analyses: 角色分析列表

        Returns:
            优先级分数
        """
        score = 0.0

        # 严重程度权重
        severity_weights = {
            Severity.HIGH: 10.0,
            Severity.MEDIUM: 5.0,
            Severity.LOW: 2.0,
        }
        score += severity_weights.get(conflict.severity, 0)

        # 冲突类型权重
        type_weights = {
            ConflictType.VALUE: 5.0,  # 价值观冲突最难调和
            ConflictType.PRIORITY: 3.0,
            ConflictType.INFO_ASYMMETRY: 1.0,  # 信息不对称最容易解决
        }
        score += type_weights.get(conflict.conflict_type, 0)

        # 方差贡献
        score += conflict.variance * 3

        return score

    def _topological_sort(
        self,
        scored_conflicts: list[tuple[Conflict, float]],
    ) -> list[tuple[Conflict, float]]:
        """
        基于冲突间的依赖关系进行拓扑排序。

        依赖规则:
        - INFO_ASYMMETRY 类型的冲突应优先于同一维度的 VALUE/PRIORITY 冲突
        - 高严重程度优先

        Args:
            scored_conflicts: 带评分的冲突列表

        Returns:
            排序后的冲突列表
        """
        if not scored_conflicts:
            return []

        # 按类型分组
        info_conflicts: list[tuple[Conflict, float]] = []
        other_conflicts: list[tuple[Conflict, float]] = []

        for item in scored_conflicts:
            if item[0].conflict_type == ConflictType.INFO_ASYMMETRY:
                info_conflicts.append(item)
            else:
                other_conflicts.append(item)

        # 信息不对称类型的冲突优先（补信息能解决后续冲突）
        # 同类型内部按原始分数排序
        info_conflicts.sort(key=lambda x: x[1], reverse=True)
        other_conflicts.sort(key=lambda x: x[1], reverse=True)

        return info_conflicts + other_conflicts

    def _generate_discussion_suggestion(self, conflict: Conflict) -> str:
        """
        根据冲突类型和维度生成讨论建议。

        Args:
            conflict: 冲突对象

        Returns:
            讨论建议文本
        """
        dim = conflict.dimension
        a_name = conflict.side_a.get("role_name", "角色A")
        b_name = conflict.side_b.get("role_name", "角色B")

        if conflict.conflict_type == ConflictType.INFO_ASYMMETRY:
            return f"建议在「{dim}」维度上补充数据，消除 {a_name} 与 {b_name} 之间的信息差"

        if conflict.conflict_type == ConflictType.VALUE:
            return (
                f"「{dim}」上 {a_name}（{conflict.side_a.get('score', 0):+.1f}）"
                f"与 {b_name}（{conflict.side_b.get('score', 0):+.1f}）存在根本性分歧，"
                f"需战略层讨论统一方向"
            )

        # PRIORITY
        return (
            f"「{dim}」上 {a_name} 与 {b_name} 方向一致但优先级不同，"
            f"建议明确该维度的权重后统一结论"
        )
