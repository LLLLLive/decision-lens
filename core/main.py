"""
core/main.py — DecisionLens CLI 入口
协调所有核心模块完成完整的决策分析流程。
"""
from __future__ import annotations

import argparse
import html as html_module
import asyncio
import logging
import os
import sys
import time
from pathlib import Path
from typing import Optional

# 确保可以导入项目模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.tree import Tree
from rich import box

from schema import (
    FullAnalysis,
    ParsedProposal,
    RoleAnalysis,
    ConflictMatrix,
    DiscussionPlan,
    ConsensusResult,
    DegradationAction,
    DecisionRecommendation,
    Severity,
    Position,
)

from core.parser import ProposalParser
from core.role_analyzer import RoleAnalyzer, load_roles_config
from core.output_validator import OutputValidator
from core.conflict_detector import ConflictDetector
from core.consensus_engine import ConsensusEngine
from core.degradation import DegradationEngine
from core.snapshot_manager import SnapshotManager

# ============================================================
# 日志配置
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("DecisionLens")

console = Console()


# ============================================================
# CLI 渲染函数
# ============================================================


def render_parsed_proposal(proposal: ParsedProposal) -> None:
    """渲染解析后的提案信息。"""
    console.print()

    # 完整性评分
    score = proposal.completeness_score
    if score >= 60:
        score_style = "green"
        score_label = "✅ 完整"
    elif score >= 40:
        score_style = "yellow"
        score_label = "⚠️ 基本完整"
    else:
        score_style = "red"
        score_label = "❌ 不完整"

    console.print(
        Panel(
            f"[{score_style}]完整性评分: {score}/100 ({score_label})[/{score_style}]",
            title="📋 提案解析结果",
            border_style="blue",
        )
    )

    # 字段提取详情
    field_table = Table(show_header=True, box=box.ROUNDED)
    field_table.add_column("字段", style="cyan", width=15)
    field_table.add_column("提取值", style="white", width=40)
    field_table.add_column("置信度", justify="center", width=10)
    field_table.add_column("状态", justify="center", width=8)

    field_labels = {
        "product_info": "产品信息",
        "decision_reason": "决策原因",
        "data_support": "数据支撑",
        "business_assumption": "商业假设",
        "timeline": "时间线",
    }

    for field_name, label in field_labels.items():
        field = proposal.extracted_fields.get(field_name)
        if field and field.value:
            conf = field.confidence
            conf_color = "green" if conf >= 0.6 else "yellow" if conf >= 0.3 else "red"
            field_table.add_row(
                label,
                field.value[:40],
                f"[{conf_color}]{conf:.0%}[/{conf_color}]",
                "✅" if conf >= 0.3 else "❌",
            )
        else:
            field_table.add_row(label, "[dim]未提取到[/dim]", "[red]0%[/red]", "❌")

    console.print(field_table)

    if proposal.warning_message:
        console.print(f"\n[yellow]⚠️ {proposal.warning_message}[/yellow]")


def render_role_analyses(analyses: list[RoleAnalysis]) -> None:
    """渲染各角色分析结果。"""
    console.print()
    console.print("[bold blue]🎭 角色分析结果[/bold blue]")
    console.print()

    position_colors = {
        "支持": "green",
        "中立": "yellow",
        "反对": "red",
        "信息不足": "dim",
    }

    for ra in analyses:
        pos_color = position_colors.get(ra.position.value, "white")
        degraded_tag = " [dim][降级][/dim]" if ra.is_degraded else ""

        header = (
            f"[bold]{ra.role_name}[/bold]{degraded_tag}  "
            f"立场: [{pos_color}]{ra.position.value}[/{pos_color}]  "
            f"置信度: {ra.confidence}/100"
        )

        # 维度分析
        dim_lines: list[str] = []
        for dim in ra.dimensions:
            score_indicator = "🟢" if dim.score > 0.3 else "🔴" if dim.score < -0.3 else "🟡"
            dim_lines.append(
                f"  {score_indicator} {dim.dimension}: {dim.score:+.2f} - {dim.detail}"
            )

        # 风险和机会
        risk_lines = [f"  ⚠️ {r}" for r in ra.risks[:3]]
        opp_lines = [f"  💡 {o}" for o in ra.opportunities[:3]]

        content_parts = dim_lines
        if risk_lines:
            content_parts.append("  [bold]风险:[/bold]")
            content_parts.extend(risk_lines)
        if opp_lines:
            content_parts.append("  [bold]机会:[/bold]")
            content_parts.extend(opp_lines)
        if ra.missing_info:
            content_parts.append("  [bold]缺失信息:[/bold]")
            for info in ra.missing_info[:3]:
                content_parts.append(f"  📌 {info}")

        content = "\n".join(content_parts)

        console.print(
            Panel(
                content,
                title=header,
                border_style=pos_color,
                padding=(0, 1),
            )
        )


def render_conflicts(matrix: ConflictMatrix) -> None:
    """渲染冲突矩阵。"""
    console.print()
    console.print("[bold blue]⚡ 冲突检测结果[/bold blue]")

    if not matrix.conflicts:
        console.print("[green]✅ 未检测到显著冲突[/green]")
        return

    # 冲突统计
    high_count = len([c for c in matrix.conflicts if c.severity == Severity.HIGH])
    med_count = len([c for c in matrix.conflicts if c.severity == Severity.MEDIUM])
    low_count = len([c for c in matrix.conflicts if c.severity == Severity.LOW])

    console.print(
        f"  🔴 高危: {high_count}  🟡 中等: {med_count}  🟢 低: {low_count}"
    )

    # 冲突详情
    for conflict in matrix.conflicts:
        severity_icon = {
            Severity.HIGH: "🔴",
            Severity.MEDIUM: "🟡",
            Severity.LOW: "🟢",
        }.get(conflict.severity, "⚪")

        side_a_name = conflict.side_a.get("role_name", "?")
        side_b_name = conflict.side_b.get("role_name", "?")
        side_a_score = conflict.side_a.get("score", 0)
        side_b_score = conflict.side_b.get("score", 0)

        console.print(
            f"  {severity_icon} [{conflict.dimension}] "
            f"{side_a_name}({side_a_score:+.1f}) vs {side_b_name}({side_b_score:+.1f})  "
            f"类型: {conflict.conflict_type.value}  方差: {conflict.variance:.2f}"
        )


def render_discussion_plan(plan: DiscussionPlan) -> None:
    """渲染讨论方案。"""
    console.print()
    console.print("[bold blue]📝 讨论优先级方案[/bold blue]")

    if not plan.priority_sequence:
        console.print("[green]✅ 无需讨论[/green]")
        return

    for item in plan.priority_sequence:
        console.print(
            f"  {item.level} #{item.priority}  "
            f"[{item.conflict.dimension}] {item.reason}"
        )
        console.print(f"    → {item.suggestion}")


def render_consensus(consensus: ConsensusResult) -> None:
    """渲染共识评分结果。"""
    console.print()

    # 决策建议颜色
    rec_colors = {
        DecisionRecommendation.PROCEED: "green",
        DecisionRecommendation.CAUTIOUS: "yellow",
        DecisionRecommendation.DEFER: "red",
    }
    rec_color = rec_colors.get(consensus.recommendation, "white")

    # 总分面板
    console.print(
        Panel(
            f"[bold {rec_color}]{consensus.total_score}/100  "
            f"{consensus.recommendation.value}[/bold {rec_color}]",
            title="🎯 共识评分",
            border_style=rec_color,
        )
    )

    # 五维雷达（文本版）
    dim_table = Table(show_header=True, box=box.ROUNDED)
    dim_table.add_column("维度", style="cyan", width=15)
    dim_table.add_column("得分", justify="center", width=10)
    dim_table.add_column("柱状图", width=30)
    dim_table.add_column("贡献角色", width=20)

    for dim in consensus.dimension_scores:
        bar_len = int(dim.score / 5)
        bar = "█" * bar_len + "░" * (20 - bar_len)
        if dim.score >= 75:
            bar_style = "green"
        elif dim.score >= 50:
            bar_style = "yellow"
        else:
            bar_style = "red"

        dim_table.add_row(
            dim.dimension,
            f"[{bar_style}]{dim.score:.0f}[/{bar_style}]",
            f"[{bar_style}]{bar}[/{bar_style}]",
            ", ".join(dim.contributing_roles[:2]),
        )

    console.print(dim_table)

    # 扣分详情
    if consensus.conflict_penalty > 0 or consensus.info_gap_penalty > 0:
        console.print(
            f"\n  [dim]冲突扣分: -{consensus.conflict_penalty}  "
            f"信息缺失扣分: -{consensus.info_gap_penalty}[/dim]"
        )

    # 建议文案
    console.print(f"\n[bold]{consensus.recommendation_text}[/bold]")


def render_full_analysis(analysis: FullAnalysis) -> None:
    """渲染完整的分析结果。"""
    console.print()
    console.rule("[bold blue]DecisionLens 决策分析报告[/bold blue]")
    console.print()

    render_parsed_proposal(analysis.proposal)

    if analysis.proposal.action == DegradationAction.ASK_FOR_MORE:
        console.print(
            "\n[red]⛔ 提案信息不足，无法进行深度分析。请补充信息后重新提交。[/red]"
        )
        return

    render_role_analyses(analysis.role_analyses)
    render_conflicts(analysis.conflict_matrix)
    render_discussion_plan(analysis.discussion_plan)
    render_consensus(analysis.consensus)

    # 底部信息
    console.print()
    console.print(
        f"[dim]快照ID: {analysis.snapshot_id}  "
        f"耗时: {analysis.execution_time_seconds:.1f}s  "
        f"降级角色: {sum(1 for r in analysis.role_analyses if r.is_degraded)}/{len(analysis.role_analyses)}[/dim]"
    )

    if analysis.warnings:
        for w in analysis.warnings:
            console.print(f"[yellow]⚠️ {w}[/yellow]")

    console.rule()


# ============================================================
# HTML 输出渲染
# ============================================================


def render_html(analysis: FullAnalysis) -> str:
    """
    将分析结果渲染为 HTML 报告。

    Args:
        analysis: 完整分析结果

    Returns:
        HTML 字符串
    """
    position_colors = {
        "支持": "#22c55e",
        "中立": "#eab308",
        "反对": "#ef4444",
        "信息不足": "#6b7280",
    }

    rec_colors = {
        "推荐推进": "#22c55e",
        "谨慎推进": "#eab308",
        "暂缓": "#ef4444",
    }

    html_parts: list[str] = [
        "<!DOCTYPE html>",
        "<html><head><meta charset='utf-8'>",
        "<title>DecisionLens 决策分析报告</title>",
        "<style>",
        "body { font-family: 'Segoe UI', sans-serif; max-width: 900px; margin: 0 auto; padding: 20px; background: #f8fafc; }",
        ".card { background: white; border-radius: 12px; padding: 20px; margin: 16px 0; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }",
        ".score { font-size: 48px; font-weight: bold; text-align: center; }",
        ".dim-bar { display: flex; align-items: center; gap: 10px; margin: 8px 0; }",
        ".bar-bg { flex: 1; height: 20px; background: #e5e7eb; border-radius: 10px; overflow: hidden; }",
        ".bar-fill { height: 100%; border-radius: 10px; transition: width 0.5s; }",
        "h1 { color: #1e40af; } h2 { color: #3b82f6; }",
        ".position { display: inline-block; padding: 4px 12px; border-radius: 20px; color: white; font-weight: bold; }",
        ".conflict { padding: 8px 12px; border-left: 4px solid; margin: 8px 0; background: #f9fafb; }",
        "</style></head><body>",
    ]

    # 标题
    html_parts.append("<h1>🎯 DecisionLens 决策分析报告</h1>")

    # 共识评分
    score = analysis.consensus.total_score
    rec = analysis.consensus.recommendation.value
    color = rec_colors.get(rec, "#6b7280")
    html_parts.append(f"<div class='card'><div class='score' style='color:{color}'>{score}/100</div>")
    html_parts.append(f"<div style='text-align:center;color:{color};font-size:24px'>{rec}</div>")
    html_parts.append(f"<p style='text-align:center'>{html_module.escape(analysis.consensus.recommendation_text)}</p></div>")

    # 维度评分
    html_parts.append("<div class='card'><h2>📊 五维评估</h2>")
    for dim in analysis.consensus.dimension_scores:
        bar_color = "#22c55e" if dim.score >= 75 else "#eab308" if dim.score >= 50 else "#ef4444"
        html_parts.append(
            f"<div class='dim-bar'><span style='width:100px'>{dim.dimension}</span>"
            f"<div class='bar-bg'><div class='bar-fill' style='width:{dim.score}%;background:{bar_color}'></div></div>"
            f"<span>{dim.score:.0f}</span></div>"
        )
    html_parts.append("</div>")

    # 角色分析
    html_parts.append("<div class='card'><h2>🎭 角色分析</h2>")
    for ra in analysis.role_analyses:
        pos_color = position_colors.get(ra.position.value, "#6b7280")
        degraded = " [降级]" if ra.is_degraded else ""
        html_parts.append(
            f"<h3>{ra.role_name}{degraded} "
            f"<span class='position' style='background:{pos_color}'>{ra.position.value}</span>"
            f" 置信度: {ra.confidence}/100</h3>"
        )
        for dim in ra.dimensions:
            score_icon = "🟢" if dim.score > 0.3 else "🔴" if dim.score < -0.3 else "🟡"
            html_parts.append(f"<p>{score_icon} {html_module.escape(dim.dimension)}: {dim.score:+.2f} - {html_module.escape(dim.detail)}</p>")
    html_parts.append("</div>")

    # 冲突
    if analysis.conflict_matrix.conflicts:
        html_parts.append("<div class='card'><h2>⚡ 冲突</h2>")
        for c in analysis.conflict_matrix.conflicts:
            border = {"高": "#ef4444", "中": "#eab308", "低": "#22c55e"}.get(c.severity.value, "#6b7280")
            html_parts.append(
                f"<div class='conflict' style='border-color:{border}'>"
                f"<b>[{html_module.escape(c.dimension)}</b> "
                f"{html_module.escape(c.side_a.get('role_name','?'))} vs {html_module.escape(c.side_b.get('role_name','?'))} "
                f"({c.conflict_type.value}, 方差 {c.variance:.2f})</div>"
            )
        html_parts.append("</div>")

    html_parts.append(f"<p style='text-align:center;color:#9ca3af'>快照ID: {analysis.snapshot_id} | 耗时: {analysis.execution_time_seconds:.1f}s</p>")
    html_parts.append("</body></html>")

    return "\n".join(html_parts)


# ============================================================
# 主流程编排
# ============================================================


async def run_analysis(
    proposal_text: str,
    offline: bool = False,
) -> FullAnalysis:
    """
    执行完整的决策分析流程。

    流程: parse → analyze → validate → detect conflicts → prioritize → consensus

    Args:
        proposal_text: 提案文本
        offline: 是否离线模式（使用缓存）

    Returns:
        FullAnalysis 完整分析结果
    """
    start_time = time.time()
    warnings: list[str] = []

    # 0. 初始化组件
    parser = ProposalParser()
    degradation = DegradationEngine()
    validator = OutputValidator()
    conflict_detector = ConflictDetector()
    consensus_engine = ConsensusEngine()
    snapshot_mgr = SnapshotManager()

    # 1. 解析提案
    console.print("[bold]📋 Step 1/6: 解析提案...[/bold]")
    proposal = parser.parse(proposal_text)
    render_parsed_proposal(proposal)

    # 检查输入质量
    degradation_action = degradation.handle_input_degradation(proposal)

    if degradation_action == DegradationAction.ASK_FOR_MORE:
        console.print(f"\n[red]⛔ {proposal.warning_message}[/red]")
        # 返回一个包含提示的最小结果
        elapsed = time.time() - start_time
        return FullAnalysis(
            proposal=proposal,
            role_analyses=[],
            conflict_matrix=ConflictMatrix(conflicts=[], high_conflicts=[], matrix={}),
            discussion_plan=DiscussionPlan(
                priority_sequence=[], blocking_conflicts=[], parallel_groups=[], deferrable=[]
            ),
            consensus=consensus_engine.calculate([], ConflictMatrix(conflicts=[], high_conflicts=[], matrix={})),
            snapshot_id="incomplete",
            execution_time_seconds=round(elapsed, 2),
            warnings=[proposal.warning_message or "提案信息不足"],
        )

    if degradation_action == DegradationAction.FALLBACK_CACHE:
        console.print("[yellow]⚠️ 输入质量不足，尝试使用缓存兜底...[/yellow]")
        cached = degradation.load_cache_fallback()
        if cached:
            cached.warnings.append("使用了缓存结果（输入质量不足）")
            return cached
        warnings.append("缓存不可用，将使用当前输入继续分析")

    if degradation_action == DegradationAction.PROCEED_WITH_WARNING:
        warnings.append(proposal.warning_message or "提案信息不够完整")

    # 2. 加载角色配置并执行分析
    console.print("\n[bold]🎭 Step 2/6: 并行角色分析...[/bold]")
    roles = load_roles_config()

    if offline:
        console.print("[yellow]⚠️ 离线模式，使用模拟数据[/yellow]")
        role_analyses = _generate_mock_analyses(roles)
    else:
        analyzer = RoleAnalyzer()
        role_analyses = await analyzer.analyze(proposal, roles)

    render_role_analyses(role_analyses)

    # 3. 输出校验
    console.print("\n[bold]✅ Step 3/6: 输出校验...[/bold]")
    degraded_count = 0
    for ra in role_analyses:
        if ra.is_degraded:
            degraded_count += 1
            continue

        # 找到对应的 RoleConfig
        role_config = next((r for r in roles if r.id == ra.role_id), None)
        if role_config is None:
            continue

        # 校验（使用 LLM 原始输出的字典形式进行校验）
        output_dict = ra.model_dump()
        validation = validator.validate(output_dict, role_config)

        if not validation.passed:
            console.print(
                f"  [yellow]⚠️ {ra.role_name} 校验失败: {', '.join(validation.failed_checks)}[/yellow]"
            )
            # 使用降级引擎处理校验失败
            ra = degradation.handle_validation_failure(output_dict, role_config, validation)
            # 替换原结果
            idx = role_analyses.index(next(r for r in role_analyses if r.role_id == ra.role_id))
            role_analyses[idx] = ra
            degraded_count += 1

            # 获取越界关键词
            violations = validator.get_boundary_violations(output_dict, role_config)
            if violations:
                ra.boundary_violations = violations

    console.print(f"  校验完成: {len(role_analyses) - degraded_count}/{len(role_analyses)} 通过")

    # 4. 冲突检测
    console.print("\n[bold]⚡ Step 4/6: 冲突检测...[/bold]")
    conflict_matrix = conflict_detector.detect(role_analyses)
    render_conflicts(conflict_matrix)

    # 5. 讨论优先级排序
    console.print("\n[bold]📝 Step 5/6: 讨论优先级排序...[/bold]")
    discussion_plan = conflict_detector.prioritize(conflict_matrix, role_analyses)
    render_discussion_plan(discussion_plan)

    # 6. 共识评分
    console.print("\n[bold]🎯 Step 6/6: 共识评分...[/bold]")
    consensus = consensus_engine.calculate(role_analyses, conflict_matrix)
    render_consensus(consensus)

    # 构建完整结果
    elapsed = time.time() - start_time

    from core.snapshot_manager import SnapshotManager as _SM
    snapshot_id = SnapshotManager()._generate_id()

    analysis = FullAnalysis(
        proposal=proposal,
        role_analyses=role_analyses,
        conflict_matrix=conflict_matrix,
        discussion_plan=discussion_plan,
        consensus=consensus,
        snapshot_id=snapshot_id,
        execution_time_seconds=round(elapsed, 2),
        warnings=warnings,
    )

    # 保存快照和缓存
    snapshot_mgr.save(analysis)
    degradation.save_to_cache(analysis)

    return analysis


def _generate_mock_analyses(roles: list) -> list[RoleAnalysis]:
    """
    生成离线模拟的角色分析数据（用于开发和演示）。

    Args:
        roles: 角色配置列表

    Returns:
        模拟的 RoleAnalysis 列表
    """
    from schema import DimensionAnalysis, Position

    mock_data = {
        "marketing": {
            "position": Position.SUPPORT,
            "confidence": 72,
            "dimensions": [
                {"dimension": "品牌定位匹配度", "score": 0.6, "judgment": "正面", "detail": "经典传承系列与品牌高端定位高度契合，目标客群25-45岁主力消费人群", "confidence": 75, "data_source": "周大福2025年报·品牌战略章节"},
                {"dimension": "社媒声量质量", "score": 0.5, "judgment": "正面", "detail": "小红书自然UGC增长180%，非付费种草占比高，声量可持续性强", "confidence": 70, "data_source": "小红书商业数据平台·珠宝品类月报"},
                {"dimension": "季节节点匹配", "score": 0.7, "judgment": "正面", "detail": "618大促为年中黄金节点，与黄金饰品消费旺季重合", "confidence": 80, "data_source": "天猫珠宝行业618战报"},
                {"dimension": "价格带穿透力", "score": 0.4, "judgment": "正面", "detail": "800-3000元处于冲动消费到轻奢决策的过渡区间，转化链路短", "confidence": 65, "data_source": "天猫珠宝价格带分析·2025Q1"},
            ],
            "risks": ["竞品六福同期推同类黄金手镯", "线上种草到线下转化链路长"],
            "opportunities": ["节日窗口叠加平台流量", "社媒红利可低成本获客"],
            "conflict_hint": "与财务在投放预算和ROI预期上可能有分歧",
        },
        "finance": {
            "position": Position.OPPOSE,
            "confidence": 65,
            "dimensions": [
                {"dimension": "毛利率评估", "score": -0.5, "judgment": "负面", "detail": "黄金品类毛利率仅8-15%，远低于钻石和翡翠，主推该品类拉低整体毛利结构", "confidence": 80, "data_source": "周大福2025年报·分品类毛利率"},
                {"dimension": "渠道成本", "score": -0.3, "judgment": "负面", "detail": "天猫618坑位费+投放预算预计占销售额12-18%，压缩利润空间", "confidence": 68, "data_source": "天猫珠宝行业运营白皮书"},
                {"dimension": "库存周转率", "score": -0.2, "judgment": "负面", "detail": "黄金饰品周转天数30-60天，618集中备货会阶段性拉长至75天以上", "confidence": 70, "data_source": "中国黄金协会·行业库存周转基准"},
                {"dimension": "金价对冲策略", "score": -0.2, "judgment": "负面", "detail": "近期金价波动较大，未锁价部分面临0.5-1.5%的日波动风险", "confidence": 60, "data_source": "上海黄金交易所·Au99.99实时行情"},
            ],
            "risks": ["黄金毛利偏低可能ROI为负", "金价近期波动增加成本不确定性"],
            "opportunities": ["规模效应可降低单位成本", "带动高毛利配件销售"],
            "conflict_hint": "与市场在主推品类选择上有根本分歧——市场看声量，财务看毛利",
        },
        "operations": {
            "position": Position.NEUTRAL,
            "confidence": 70,
            "dimensions": [
                {"dimension": "活动节奏匹配", "score": 0.4, "judgment": "正面", "detail": "已报名天猫主会场，活动节奏匹配度高，但需要提前2周完成备货和页面上线", "confidence": 72, "data_source": "天猫618商家运营日历"},
                {"dimension": "门店执行可行性", "score": -0.2, "judgment": "负面", "detail": "TOP500门店陈列调整需区域经理审批，三级传达至少需要10个工作日", "confidence": 65, "data_source": "周大福门店运营SOP手册"},
                {"dimension": "会员与私域运营", "score": 0.3, "judgment": "正面", "detail": "经典传承系列适合会员专属推荐，可激活沉默会员复购", "confidence": 68, "data_source": "周大福会员体系数据·2025Q1"},
                {"dimension": "售后与退换货", "score": 0.1, "judgment": "中性", "detail": "常规款退换率约3%，附带NGTC证书可简化鉴定流程", "confidence": 60, "data_source": "珠宝行业售后白皮书·退换率基准"},
            ],
            "risks": ["门店执行时间紧张", "导购培训覆盖不足可能影响转化"],
            "opportunities": ["VIP客户定向邀约可提前锁客", "会员专属折扣可提升复购"],
            "conflict_hint": "与供应链在备货量和交期上有分歧——运营要确定库存，供应链要确认产能",
        },
        "supply_chain": {
            "position": Position.NEUTRAL,
            "confidence": 68,
            "dimensions": [
                {"dimension": "安全库存", "score": -0.3, "judgment": "负面", "detail": "当前经典传承系列库存仅能支撑预估销量的1.2倍，低于1.5倍安全线", "confidence": 75, "data_source": "ERP库存系统·实时数据"},
                {"dimension": "生产周期", "score": -0.2, "judgment": "负面", "detail": "常规款生产7-15天，但完整补货周期（含原料采购+质检+入库）需4-6周", "confidence": 70, "data_source": "供应链管理系统·历史交付数据"},
                {"dimension": "品控风险", "score": 0.3, "judgment": "正面", "detail": "品控体系完善，该系列为成熟产品线，品控风险低", "confidence": 80, "data_source": "NGTC质检报告·近12个月合格率"},
                {"dimension": "证书与合规管理", "score": 0.2, "judgment": "正面", "detail": "该系列已有NGTC鉴定证书，合规无风险", "confidence": 75, "data_source": "国标GB/T 11887·贵金属标识规范"},
            ],
            "risks": ["库存水位不足可能断货", "加急生产可能影响交期稳定性"],
            "opportunities": ["柔性供应链可小批量快反", "与供应商协商锁价降低成本波动"],
            "conflict_hint": "与运营在备货量上有分歧——供应链建议保守备货，运营希望充足库存保销售",
        },
    }

    analyses: list[RoleAnalysis] = []
    for role in roles:
        data = mock_data.get(role.id, {})
        analyses.append(
            RoleAnalysis(
                role_id=role.id,
                role_name=role.name,
                position=data.get("position", Position.NEUTRAL),
                confidence=data.get("confidence", 50),
                dimensions=[
                    DimensionAnalysis(**d) for d in data.get("dimensions", [])
                ],
                risks=data.get("risks", []),
                opportunities=data.get("opportunities", []),
                missing_info=[],
                conflict_hint=data.get("conflict_hint", ""),
                one_line_suggestion="模拟数据",
                is_degraded=False,
                degradation_reason=None,
                boundary_violations=[],
            )
        )

    return analyses


# ============================================================
# 命令行入口
# ============================================================


def build_parser() -> argparse.ArgumentParser:
    """
    构建命令行参数解析器。

    Returns:
        ArgumentParser 对象
    """
    parser = argparse.ArgumentParser(
        prog="decisionlens",
        description="DecisionLens — 珠宝行业多角色协作决策分析系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m core.main "计划在Q3推出18K金钻石项链系列，目标客群25-35岁..."
  python -m core.main "提案文本" --output html --offline
  python -m core.main --rollback snap_20240101_120000_abcd
        """,
    )

    parser.add_argument(
        "proposal",
        nargs="?",
        default=None,
        help="提案文本（支持直接传入或从文件读取，文件路径以 @ 开头）",
    )
    parser.add_argument(
        "--modify",
        type=str,
        default=None,
        help="修改指定快照的提案内容并重新分析",
    )
    parser.add_argument(
        "--position",
        type=str,
        default=None,
        help="指定角色立场（格式: role_id=立场，如 finance=支持）",
    )
    parser.add_argument(
        "--rollback",
        type=str,
        default=None,
        help="回滚到指定快照 ID",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="离线模式，使用模拟数据（开发/演示用）",
    )
    parser.add_argument(
        "--output",
        choices=["cli", "html"],
        default="cli",
        help="输出格式: cli（终端彩色）或 html（HTML 报告）",
    )
    parser.add_argument(
        "--list-snapshots",
        action="store_true",
        help="列出所有可用快照",
    )

    return parser


def main() -> None:
    """CLI 主入口。"""
    arg_parser = build_parser()
    args = arg_parser.parse_args()

    # 列出快照
    if args.list_snapshots:
        snapshot_mgr = SnapshotManager()
        snapshots = snapshot_mgr.list_snapshots()
        if not snapshots:
            console.print("[yellow]没有可用的快照[/yellow]")
        else:
            console.print("[bold]📸 可用快照:[/bold]")
            for sid in snapshots:
                console.print(f"  • {sid}")
        return

    # 回滚
    if args.rollback:
        try:
            snapshot_mgr = SnapshotManager()
            snapshot = snapshot_mgr.rollback(args.rollback)
            console.print(f"[green]✅ 已回滚到快照 {args.rollback}[/green]")
            console.print(f"  新快照 ID: {snapshot.snapshot_id}")
            # 渲染回滚后的结果
            analysis = FullAnalysis(
                proposal=snapshot.proposal,
                role_analyses=snapshot.role_analyses,
                conflict_matrix=snapshot.conflict_matrix,
                discussion_plan=snapshot.discussion_plan,
                consensus=snapshot.consensus,
                snapshot_id=snapshot.snapshot_id,
                execution_time_seconds=0,
                warnings=["回滚操作"],
            )
            if args.output == "html":
                html = render_html(analysis)
                output_path = Path("output/report.html")
                output_path.parent.mkdir(parents=True, exist_ok=True)
                with open(output_path, "w", encoding="utf-8") as f:
                    f.write(html)
                console.print(f"[green]HTML 报告已保存: {output_path}[/green]")
            else:
                render_full_analysis(analysis)
        except FileNotFoundError as e:
            console.print(f"[red]❌ {e}[/red]")
        return

    # 获取提案文本
    proposal_text = args.proposal
    if proposal_text is None:
        console.print("[red]❌ 请提供提案文本[/red]")
        arg_parser.print_help()
        return

    # 支持 @file 语法
    if proposal_text.startswith("@"):
        file_path = proposal_text[1:]
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                proposal_text = f.read()
        except FileNotFoundError:
            console.print(f"[red]❌ 文件不存在: {file_path}[/red]")
            return

    # 处理 --modify 参数
    if args.modify:
        try:
            snapshot_mgr = SnapshotManager()
            original = snapshot_mgr.load(args.modify)
            console.print(f"[blue]基于快照 {args.modify} 的提案进行修改重新分析[/blue]")
        except FileNotFoundError:
            console.print(f"[yellow]⚠️ 快照 {args.modify} 不存在，将使用新提案分析[/yellow]")

    # 运行分析
    try:
        analysis = asyncio.run(
            run_analysis(
                proposal_text=proposal_text,
                offline=args.offline,
            )
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]⚠️ 用户中断[/yellow]")
        return
    except Exception as e:
        console.print(f"\n[red]❌ 分析失败: {e}[/red]")
        logger.exception("分析过程中发生异常")
        return

    # 输出
    if args.output == "html":
        html = render_html(analysis)
        output_path = Path("output/report.html")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        console.print(f"\n[green]✅ HTML 报告已保存: {output_path}[/green]")
    else:
        # CLI 输出已在流程中完成
        render_full_analysis(analysis)


if __name__ == "__main__":
    main()
