"""
schema.py — DecisionLens 统一数据模型（Pydantic）
所有模块的输入/输出必须使用这里定义的类型，禁止返回原始 dict。
"""
from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
from datetime import datetime


# ============================================================
# 1. 枚举类型
# ============================================================

class Position(str, Enum):
    """角色立场 — 约束为3个值，不允许'偏向支持'"""
    SUPPORT = "支持"
    NEUTRAL = "中立"
    OPPOSE = "反对"
    INSUFFICIENT_INFO = "信息不足"


class ConflictType(str, Enum):
    """冲突分类"""
    INFO_ASYMMETRY = "信息不对称"       # A有数据B没有，补信息就能解决
    PRIORITY = "优先级冲突"             # A说快B说稳，需管理层定
    VALUE = "价值观冲突"                # A看短期B看长期，需战略讨论


class Severity(str, Enum):
    """严重程度"""
    HIGH = "高"
    MEDIUM = "中"
    LOW = "低"


class DecisionRecommendation(str, Enum):
    """决策建议"""
    PROCEED = "推荐推进"
    CAUTIOUS = "谨慎推进"
    DEFER = "暂缓"


class DegradationAction(str, Enum):
    """降级动作"""
    PROCEED = "proceed"                    # 正常执行
    PROCEED_WITH_WARNING = "proceed_with_warning"  # 带警告执行
    ASK_FOR_MORE = "ask_for_more"          # 追问
    FALLBACK_CACHE = "fallback_cache"      # 缓存兜底
    DEGRADED = "degraded"                  # 降级模板


# ============================================================
# 2. 输入层 Schema
# ============================================================

class ExtractedField(BaseModel):
    """解析出的单个字段"""
    value: Optional[str] = None
    confidence: float = Field(ge=0, le=1, description="提取置信度 0-1")


class ParsedProposal(BaseModel):
    """Parser 输出 — 结构化提案"""
    raw_text: str = Field(description="原始输入文本")
    completeness_score: int = Field(ge=0, le=100, description="信息完整性评分")
    extracted_fields: dict[str, Optional[ExtractedField]] = Field(
        description="提取的字段: product_info, decision_reason, data_support, business_assumption, timeline"
    )
    missing_fields: list[str] = Field(description="缺失字段列表")
    action: DegradationAction = Field(description="下一步动作")
    warning_message: Optional[str] = Field(default=None, description="警告信息")


# ============================================================
# 3. 角色配置 Schema
# ============================================================

class JudgmentRule(BaseModel):
    """角色判断规则"""
    condition: str = Field(description="触发条件")
    action: str = Field(description="执行动作")
    confidence_impact: int = Field(default=0, description="对置信度的影响 (-30 ~ +10)")


class FocusDimension(BaseModel):
    """角色关注维度"""
    name: str
    description: str
    industry_context: Optional[str] = Field(default=None, description="珠宝行业特化上下文")


class RoleConfig(BaseModel):
    """角色配置 — 对应 roles.yaml 中的单个角色"""
    id: str = Field(description="角色标识: marketing/finance/operations/supply_chain")
    name: str = Field(description="角色中文名")
    identity: str = Field(description="角色身份描述")
    focus_dimensions: list[FocusDimension] = Field(description="关注维度")
    judgment_rules: list[JudgmentRule] = Field(description="判断规则")
    boundaries: dict[str, list[str]] = Field(description="边界约束: never_assess 列表")
    weight: float = Field(default=1.0, ge=0, le=2, description="投票权重")


# ============================================================
# 4. 角色分析输出 Schema
# ============================================================

class DimensionAnalysis(BaseModel):
    """单维度分析结果"""
    dimension: str = Field(description="维度名称")
    score: float = Field(ge=-1, le=1, description="态度量化分: -1反对 ~ +1支持")
    judgment: str = Field(description="正面/负面/中性")
    detail: str = Field(max_length=200, description="50字以内的分析")
    confidence: int = Field(ge=0, le=100, description="该维度的置信度")
    data_source: str = Field(default="", description="数据来源引用")


class RoleAnalysis(BaseModel):
    """单角色分析结果 — role_analyzer 的输出"""
    role_id: str = Field(description="角色标识")
    role_name: str = Field(description="角色中文名")
    position: Position = Field(description="立场")
    confidence: int = Field(ge=0, le=100, description="整体置信度")
    dimensions: list[DimensionAnalysis] = Field(description="各维度分析")
    risks: list[str] = Field(description="风险点，最多5条")
    opportunities: list[str] = Field(description="机会点，最多5条")
    missing_info: list[str] = Field(description="需要补充的信息")
    conflict_hint: str = Field(description="最可能与其他角色产生分歧的点")
    one_line_suggestion: str = Field(max_length=30, description="15字以内的建议")
    is_degraded: bool = Field(default=False, description="是否为降级结果")
    degradation_reason: Optional[str] = Field(default=None, description="降级原因")
    boundary_violations: list[str] = Field(default_factory=list, description="越界发言关键词")


# ============================================================
# 5. 输出校验 Schema
# ============================================================

class ValidationCheck(BaseModel):
    """单项校验结果"""
    check_name: str
    passed: bool
    error_message: Optional[str] = None


class ValidationResult(BaseModel):
    """输出校验结果"""
    passed: bool = Field(description="是否通过所有校验")
    checks: list[ValidationCheck] = Field(description="各项校验详情")
    failed_checks: list[str] = Field(description="失败的校验项名称")


# ============================================================
# 6. 冲突检测 Schema
# ============================================================

class Conflict(BaseModel):
    """两个角色之间的冲突"""
    dimension: str = Field(description="冲突维度")
    side_a: dict = Field(description="角色A的立场: {role_id, role_name, position, score}")
    side_b: dict = Field(description="角色B的立场: {role_id, role_name, position, score}")
    conflict_type: ConflictType = Field(description="冲突类型")
    severity: Severity = Field(description="严重程度")
    variance: float = Field(ge=0, description="方差值")
    resolution_hint: str = Field(description="解决建议")


class ConflictMatrix(BaseModel):
    """冲突矩阵"""
    conflicts: list[Conflict] = Field(description="所有冲突列表")
    high_conflicts: list[Conflict] = Field(description="高危冲突（方差>1）")
    matrix: dict[str, float] = Field(description="两两角色冲突方差: 'role_a-vs-role_b' → variance")


# ============================================================
# 7. 讨论优先级 Schema
# ============================================================

class DiscussionItem(BaseModel):
    """单个讨论项"""
    priority: int = Field(description="优先级: 1=最高")
    level: str = Field(description="🔴阻塞性 / 🟡并行可讨论 / 🟢可延迟")
    conflict: Conflict = Field(description="关联的冲突")
    reason: str = Field(description="排在此优先级的原因")
    suggestion: str = Field(description="讨论建议")


class DiscussionPlan(BaseModel):
    """讨论优先级方案"""
    priority_sequence: list[DiscussionItem] = Field(description="按优先级排序的讨论项")
    blocking_conflicts: list[Conflict] = Field(description="阻塞性冲突")
    parallel_groups: list[list[Conflict]] = Field(description="可并行讨论的冲突组")
    deferrable: list[Conflict] = Field(description="可延迟的冲突")


# ============================================================
# 8. 共识评分 Schema
# ============================================================

class DimensionScore(BaseModel):
    """共识维度评分"""
    dimension: str = Field(description="维度名称")
    score: float = Field(ge=0, le=100, description="0-100分")
    contributing_roles: list[str] = Field(description="贡献该评分的角色")


class ConsensusResult(BaseModel):
    """共识评分结果"""
    total_score: int = Field(ge=0, le=100, description="总共识分")
    recommendation: DecisionRecommendation = Field(description="决策建议")
    dimension_scores: list[DimensionScore] = Field(description="5维度雷达图数据")
    conflict_penalty: int = Field(description="冲突扣分")
    info_gap_penalty: int = Field(description="信息缺失扣分")
    recommendation_text: str = Field(description="建议文案")


# ============================================================
# 9. 决策快照 Schema
# ============================================================

class DecisionSnapshot(BaseModel):
    """决策快照"""
    snapshot_id: str = Field(description="快照ID")
    timestamp: datetime = Field(default_factory=datetime.now, description="创建时间")
    proposal: ParsedProposal = Field(description="输入提案")
    role_analyses: list[RoleAnalysis] = Field(description="角色分析结果")
    conflict_matrix: ConflictMatrix = Field(description="冲突矩阵")
    discussion_plan: DiscussionPlan = Field(description="讨论方案")
    consensus: ConsensusResult = Field(description="共识评分")
    is_modified: bool = Field(default=False, description="是否经过人工修改")
    parent_snapshot_id: Optional[str] = Field(default=None, description="父快照ID（回滚用）")


class SnapshotDiff(BaseModel):
    """快照对比差异"""
    snapshot_a_id: str
    snapshot_b_id: str
    consensus_diff: int = Field(description="共识分差异")
    position_changes: list[dict] = Field(description="立场变化列表")
    new_conflicts: list[Conflict] = Field(description="新增冲突")
    resolved_conflicts: list[Conflict] = Field(description="已解决的冲突")


# ============================================================
# 10. 完整输出 Schema（最终产物）
# ============================================================

class FullAnalysis(BaseModel):
    """一次完整的分析结果"""
    proposal: ParsedProposal
    role_analyses: list[RoleAnalysis]
    conflict_matrix: ConflictMatrix
    discussion_plan: DiscussionPlan
    consensus: ConsensusResult
    snapshot_id: str = Field(description="当前快照ID")
    execution_time_seconds: float = Field(description="执行耗时")
    warnings: list[str] = Field(default_factory=list, description="运行时警告")
