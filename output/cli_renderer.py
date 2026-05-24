import sys; sys.path.insert(0, '.')
from schema import *

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.columns import Columns


class CLIRenderer:
    """基于 Rich 的命令行分析结果渲染器"""

    POSITION_COLORS = {
        Position.SUPPORT: "green",
        Position.NEUTRAL: "yellow",
        Position.OPPOSE: "red",
        Position.INSUFFICIENT_INFO: "dim",
    }

    SEVERITY_COLORS = {
        Severity.HIGH: "red",
        Severity.MEDIUM: "yellow",
        Severity.LOW: "green",
    }

    LEVEL_COLORS = {
        "🔴阻塞性": "red",
        "🟡并行可讨论": "yellow",
        "🟢可延迟": "green",
    }

    def __init__(self):
        self.console = Console()

    def render(self, analysis: FullAnalysis) -> None:
        self._render_proposal(analysis.proposal)
        self._render_roles(analysis.role_analyses)
        self._render_conflicts(analysis.conflict_matrix)
        self._render_discussion(analysis.discussion_plan)
        self._render_consensus(analysis.consensus)

    def _render_proposal(self, proposal: ParsedProposal) -> None:
        self.console.print(Panel.fit(
            f"[bold]完整性评分:[/bold] {proposal.completeness_score}/100\n"
            f"[bold]缺失字段:[/bold] {', '.join(proposal.missing_fields) or '无'}\n"
            f"[bold]动作:[/bold] {proposal.action.value}\n"
            f"[bold]原始文本:[/bold] {proposal.raw_text[:200]}...",
            title="📋 提案摘要",
            border_style="blue"
        ))

    def _render_roles(self, role_analyses: list[RoleAnalysis]) -> None:
        table = Table(title="🎭 角色分析", show_header=True, header_style="bold magenta")
        table.add_column("角色", style="cyan", no_wrap=True)
        table.add_column("立场", style="bold")
        table.add_column("置信度", justify="right")
        table.add_column("风险", style="red")
        table.add_column("建议", style="green")

        for ra in role_analyses:
            color = self.POSITION_COLORS.get(ra.position, "white")
            risks = "\n".join(ra.risks[:3]) if ra.risks else "-"
            table.add_row(
                ra.role_name,
                f"[{color}]{ra.position.value}[/{color}]",
                f"{ra.confidence}%",
                risks,
                ra.one_line_suggestion or "-"
            )

        self.console.print(table)

    def _render_conflicts(self, conflict_matrix: ConflictMatrix) -> None:
        if not conflict_matrix.conflicts:
            self.console.print(Panel("暂无冲突", title="⚔️ 冲突矩阵", border_style="green"))
            return

        table = Table(title="⚔️ 冲突矩阵", show_header=True, header_style="bold magenta")
        table.add_column("维度", style="cyan")
        table.add_column("角色 A", style="green")
        table.add_column("角色 B", style="green")
        table.add_column("类型", style="yellow")
        table.add_column("严重度", style="bold")
        table.add_column("方差", justify="right")
        table.add_column("解决建议", style="dim")

        for c in conflict_matrix.conflicts:
            sev_color = self.SEVERITY_COLORS.get(c.severity, "white")
            table.add_row(
                c.dimension,
                f"{c.side_a.get('role_name', c.side_a.get('role_id', '?'))} ({c.side_a.get('position', '?')})",
                f"{c.side_b.get('role_name', c.side_b.get('role_id', '?'))} ({c.side_b.get('position', '?')})",
                c.conflict_type.value,
                f"[{sev_color}]{c.severity.value}[/{sev_color}]",
                f"{c.variance:.2f}",
                c.resolution_hint
            )

        self.console.print(table)

    def _render_discussion(self, discussion_plan: DiscussionPlan) -> None:
        if not discussion_plan.priority_sequence:
            self.console.print(Panel("暂无讨论项", title="📊 讨论优先级", border_style="green"))
            return

        table = Table(title="📊 讨论优先级", show_header=True, header_style="bold magenta")
        table.add_column("优先级", justify="right", style="bold")
        table.add_column("级别", style="bold")
        table.add_column("冲突维度", style="cyan")
        table.add_column("原因", style="dim")
        table.add_column("建议", style="green")

        for item in discussion_plan.priority_sequence:
            level_color = self.LEVEL_COLORS.get(item.level, "white")
            table.add_row(
                str(item.priority),
                f"[{level_color}]{item.level}[/{level_color}]",
                item.conflict.dimension,
                item.reason,
                item.suggestion
            )

        self.console.print(table)

    def _render_consensus(self, consensus: ConsensusResult) -> None:
        rec_color = {
            DecisionRecommendation.PROCEED: "green",
            DecisionRecommendation.CAUTIOUS: "yellow",
            DecisionRecommendation.DEFER: "red",
        }.get(consensus.recommendation, "white")

        dim_table = Table(show_header=True, header_style="bold magenta")
        dim_table.add_column("维度", style="cyan")
        dim_table.add_column("得分", justify="right", style="bold")
        dim_table.add_column("贡献角色", style="dim")

        for ds in consensus.dimension_scores:
            dim_table.add_row(ds.dimension, f"{ds.score:.1f}", ", ".join(ds.contributing_roles))

        panels = [
            Panel.fit(
                f"[bold]总共识分:[/bold] {consensus.total_score}/100\n"
                f"[bold]决策建议:[/bold] [{rec_color}]{consensus.recommendation.value}[/{rec_color}]\n"
                f"[bold]冲突扣分:[/bold] -{consensus.conflict_penalty}\n"
                f"[bold]信息缺失扣分:[/bold] -{consensus.info_gap_penalty}\n"
                f"[bold]建议文案:[/bold] {consensus.recommendation_text}",
                title="🤝 共识评分",
                border_style="blue"
            ),
            Panel.fit(dim_table, title="维度得分", border_style="cyan")
        ]

        self.console.print(Columns(panels))
