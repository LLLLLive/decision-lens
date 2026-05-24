import sys
sys.path.insert(0, '.')
from schema import *

from jinja2 import Environment, select_autoescape


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DecisionLens 分析报告</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    background: #0f172a;
    color: #e2e8f0;
    font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    line-height: 1.6;
    padding: 24px;
}
.container { max-width: 1200px; margin: 0 auto; }
.header {
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border: 1px solid #334155;
    border-radius: 16px;
    padding: 32px;
    margin-bottom: 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 20px;
}
.proposal-info { flex: 1; min-width: 280px; }
.proposal-info h1 {
    font-size: 24px;
    color: #f8fafc;
    margin-bottom: 12px;
}
.proposal-meta {
    color: #94a3b8;
    font-size: 14px;
    line-height: 1.8;
}
.proposal-meta span {
    display: inline-block;
    background: #1e293b;
    padding: 2px 10px;
    border-radius: 6px;
    margin-right: 8px;
    margin-bottom: 4px;
}
.score-box {
    text-align: center;
    min-width: 160px;
}
.score-box .score-label {
    font-size: 14px;
    color: #94a3b8;
    margin-bottom: 4px;
}
.score-box .score-value {
    font-size: 56px;
    font-weight: 700;
    line-height: 1;
}
.score-box .score-recommendation {
    font-size: 14px;
    margin-top: 8px;
    padding: 4px 14px;
    border-radius: 20px;
    display: inline-block;
    font-weight: 500;
}
.score-high { color: #34d399; }
.score-mid { color: #fbbf24; }
.score-low { color: #f87171; }
.badge-proceed { background: rgba(52, 211, 153, 0.15); color: #34d399; }
.badge-cautious { background: rgba(251, 191, 36, 0.15); color: #fbbf24; }
.badge-defer { background: rgba(248, 113, 113, 0.15); color: #f87171; }

.section-title {
    font-size: 18px;
    color: #f8fafc;
    margin: 32px 0 16px;
    padding-left: 12px;
    border-left: 4px solid #3b82f6;
}

.cards-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 16px;
}
.role-card {
    background: #1e293b;
    border-radius: 12px;
    padding: 20px;
    border-left: 4px solid;
    transition: transform 0.2s;
}
.role-card:hover { transform: translateY(-2px); }
.role-card.support { border-left-color: #34d399; }
.role-card.neutral { border-left-color: #fbbf24; }
.role-card.oppose { border-left-color: #f87171; }
.role-card.insufficient { border-left-color: #94a3b8; }

.role-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 12px;
}
.role-name {
    font-size: 16px;
    font-weight: 600;
    color: #f8fafc;
}
.role-position {
    font-size: 12px;
    padding: 3px 10px;
    border-radius: 12px;
    font-weight: 500;
}
.pos-support { background: rgba(52, 211, 153, 0.12); color: #34d399; }
.pos-neutral { background: rgba(251, 191, 36, 0.12); color: #fbbf24; }
.pos-oppose { background: rgba(248, 113, 113, 0.12); color: #f87171; }
.pos-insufficient { background: rgba(148, 163, 184, 0.12); color: #94a3b8; }

.role-confidence {
    font-size: 13px;
    color: #94a3b8;
    margin-bottom: 10px;
}
.role-detail {
    font-size: 13px;
    color: #cbd5e1;
    margin-bottom: 12px;
    min-height: 40px;
}
.role-suggestion {
    font-size: 12px;
    color: #60a5fa;
    background: rgba(96, 165, 250, 0.08);
    padding: 6px 10px;
    border-radius: 6px;
}
.role-risks, .role-opportunities {
    margin-top: 10px;
    font-size: 12px;
}
.role-risks li { color: #f87171; }
.role-opportunities li { color: #34d399; }
.role-card ul { padding-left: 16px; }
.role-card ul li { margin-bottom: 3px; }

.table-container {
    background: #1e293b;
    border-radius: 12px;
    overflow: hidden;
    border: 1px solid #334155;
}
table {
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
}
th, td {
    padding: 14px 16px;
    text-align: left;
}
.thead {
    background: #0f172a;
    color: #94a3b8;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}
tbody tr { border-top: 1px solid #334155; }
tbody tr:hover { background: #253449; }
.severity-high { color: #f87171; font-weight: 600; }
.severity-medium { color: #fbbf24; }
.severity-low { color: #34d399; }
.type-info { color: #60a5fa; }
.type-priority { color: #fbbf24; }
.type-value { color: #a78bfa; }

.discussion-list {
    display: flex;
    flex-direction: column;
    gap: 12px;
}
.discussion-item {
    background: #1e293b;
    border-radius: 12px;
    padding: 20px;
    border: 1px solid #334155;
    display: flex;
    gap: 16px;
    align-items: flex-start;
}
.discussion-priority {
    min-width: 48px;
    height: 48px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
    font-weight: 700;
    color: #fff;
    flex-shrink: 0;
}
.pri-1 { background: #ef4444; }
.pri-2 { background: #f97316; }
.pri-3 { background: #eab308; }
.pri-4 { background: #3b82f6; }
.pri-5 { background: #6366f1; }
.pri-other { background: #64748b; }
.discussion-content { flex: 1; }
.discussion-level {
    font-size: 12px;
    margin-bottom: 6px;
}
.discussion-dimension {
    font-size: 15px;
    font-weight: 600;
    color: #f8fafc;
    margin-bottom: 6px;
}
.discussion-reason {
    font-size: 13px;
    color: #94a3b8;
    margin-bottom: 8px;
}
.discussion-suggestion {
    font-size: 13px;
    color: #cbd5e1;
    background: #0f172a;
    padding: 10px 14px;
    border-radius: 8px;
    border-left: 3px solid #3b82f6;
}
.discussion-roles {
    font-size: 12px;
    color: #64748b;
    margin-top: 8px;
}

.footer {
    margin-top: 40px;
    text-align: center;
    color: #475569;
    font-size: 12px;
}

.matrix-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
    margin-top: 8px;
}
.matrix-cell {
    background: #1e293b;
    border-radius: 10px;
    padding: 16px;
    border: 1px solid #334155;
    text-align: center;
}
.matrix-cell-label {
    font-size: 12px;
    color: #94a3b8;
    margin-bottom: 6px;
}
.matrix-cell-value {
    font-size: 22px;
    font-weight: 700;
}
.matrix-cell-value.high { color: #f87171; }
.matrix-cell-value.medium { color: #fbbf24; }
.matrix-cell-value.low { color: #34d399; }
</style>
</head>
<body>
<div class="container">

<div class="header">
    <div class="proposal-info">
        <h1>DecisionLens 分析报告</h1>
        <div class="proposal-meta">
            <p><strong>提案摘要：</strong>{{ proposal.raw_text[:120] }}{% if proposal.raw_text|length > 120 %}...{% endif %}</p>
            <p style="margin-top:8px;">
                <span>完整度: {{ proposal.completeness_score }}%</span>
                <span>缺失字段: {{ proposal.missing_fields|length }} 项</span>
                <span>动作: {{ proposal.action.value }}</span>
                {% if proposal.warning_message %}
                <span style="color:#fbbf24;">⚠ {{ proposal.warning_message }}</span>
                {% endif %}
            </p>
        </div>
    </div>
    <div class="score-box">
        <div class="score-label">共识评分</div>
        <div class="score-value {% if consensus.total_score >= 70 %}score-high{% elif consensus.total_score >= 40 %}score-mid{% else %}score-low{% endif %}">
            {{ consensus.total_score }}
        </div>
        <div class="score-recommendation badge-{{ consensus.recommendation.value }}">
            {{ consensus.recommendation.value }}
        </div>
    </div>
</div>

<div class="section-title">角色分析</div>
<div class="cards-grid">
    {% for role in role_analyses %}
    <div class="role-card {{ role.position.value }}">
        <div class="role-header">
            <span class="role-name">{{ role.role_name }}</span>
            <span class="role-position pos-{{ role.position.value }}">{{ role.position.value }}</span>
        </div>
        <div class="role-confidence">置信度: {{ role.confidence }}%</div>
        <div class="role-detail">
            {% for d in role.dimensions %}
                <strong>{{ d.dimension }}</strong>: {{ d.detail }}<br>
            {% endfor %}
        </div>
        {% if role.risks %}
        <div class="role-risks">
            <div style="color:#94a3b8;font-size:11px;margin-bottom:3px;">风险点</div>
            <ul>{% for r in role.risks %}<li>{{ r }}</li>{% endfor %}</ul>
        </div>
        {% endif %}
        {% if role.opportunities %}
        <div class="role-opportunities">
            <div style="color:#94a3b8;font-size:11px;margin-bottom:3px;">机会点</div>
            <ul>{% for o in role.opportunities %}<li>{{ o }}</li>{% endfor %}</ul>
        </div>
        {% endif %}
        {% if role.one_line_suggestion %}
        <div class="role-suggestion">💡 {{ role.one_line_suggestion }}</div>
        {% endif %}
        {% if role.is_degraded %}
        <div style="color:#fbbf24;font-size:11px;margin-top:8px;">⚠ 降级结果: {{ role.degradation_reason or "" }}</div>
        {% endif %}
    </div>
    {% endfor %}
</div>

<div class="section-title">冲突矩阵</div>
<div class="table-container">
    <table>
        <thead class="thead">
            <tr>
                <th>冲突维度</th>
                <th>角色 A</th>
                <th>角色 B</th>
                <th>冲突类型</th>
                <th>严重程度</th>
                <th>方差</th>
                <th>解决建议</th>
            </tr>
        </thead>
        <tbody>
            {% for c in conflict_matrix.conflicts %}
            <tr>
                <td>{{ c.dimension }}</td>
                <td>{{ c.side_a.role_name }} ({{ c.side_a.position }})</td>
                <td>{{ c.side_b.role_name }} ({{ c.side_b.position }})</td>
                <td class="
                    {% if c.conflict_type.value == '信息不对称' %}type-info
                    {% elif c.conflict_type.value == '优先级冲突' %}type-priority
                    {% else %}type-value{% endif %}
                ">{{ c.conflict_type.value }}</td>
                <td class="
                    {% if c.severity.value == '高' %}severity-high
                    {% elif c.severity.value == '中' %}severity-medium
                    {% else %}severity-low{% endif %}
                ">{{ c.severity.value }}</td>
                <td>{{ "%.2f"|format(c.variance) }}</td>
                <td>{{ c.resolution_hint }}</td>
            </tr>
            {% else %}
            <tr><td colspan="7" style="text-align:center;color:#64748b;">未检测到冲突</td></tr>
            {% endfor %}
        </tbody>
    </table>
</div>

{% if conflict_matrix.matrix %}
<div class="section-title">两两方差概览</div>
<div class="matrix-grid">
    {% for key, val in conflict_matrix.matrix.items() %}
    <div class="matrix-cell">
        <div class="matrix-cell-label">{{ key }}</div>
        <div class="matrix-cell-value {% if val > 1.0 %}high{% elif val > 0.5 %}medium{% else %}low{% endif %}">{{ "%.2f"|format(val) }}</div>
    </div>
    {% endfor %}
</div>
{% endif %}

<div class="section-title">讨论优先级</div>
<div class="discussion-list">
    {% for item in discussion_plan.priority_sequence %}
    <div class="discussion-item">
        <div class="discussion-priority pri-{% if item.priority <= 5 %}{{ item.priority }}{% else %}other{% endif %}">{{ item.priority }}</div>
        <div class="discussion-content">
            <div class="discussion-level">{{ item.level }}</div>
            <div class="discussion-dimension">{{ item.conflict.dimension }}</div>
            <div class="discussion-reason">{{ item.reason }}</div>
            <div class="discussion-suggestion">{{ item.suggestion }}</div>
            <div class="discussion-roles">
                {{ item.conflict.side_a.role_name }} vs {{ item.conflict.side_b.role_name }}
                | 方差 {{ "%.2f"|format(item.conflict.variance) }}
                | {{ item.conflict.conflict_type.value }}
            </div>
        </div>
    </div>
    {% else %}
    <div style="text-align:center;color:#64748b;padding:24px;">暂无讨论项</div>
    {% endfor %}
</div>

{% if consensus.dimension_scores %}
<div class="section-title">共识维度评分</div>
<div class="matrix-grid">
    {% for ds in consensus.dimension_scores %}
    <div class="matrix-cell">
        <div class="matrix-cell-label">{{ ds.dimension }}</div>
        <div class="matrix-cell-value {% if ds.score >= 70 %}low{% elif ds.score >= 40 %}medium{% else %}high{% endif %}">{{ "%.0f"|format(ds.score) }}</div>
        <div style="font-size:11px;color:#64748b;margin-top:4px;">{{ ds.contributing_roles|join(", ") }}</div>
    </div>
    {% endfor %}
</div>
{% endif %}

{% if consensus.conflict_penalty or consensus.info_gap_penalty %}
<div class="section-title">扣分详情</div>
<div class="matrix-grid">
    <div class="matrix-cell">
        <div class="matrix-cell-label">冲突扣分</div>
        <div class="matrix-cell-value high">-{{ consensus.conflict_penalty }}</div>
    </div>
    <div class="matrix-cell">
        <div class="matrix-cell-label">信息缺失扣分</div>
        <div class="matrix-cell-value high">-{{ consensus.info_gap_penalty }}</div>
    </div>
</div>
{% endif %}

<div class="footer">
    快照ID: {{ snapshot_id }} | 执行耗时: {{ "%.2f"|format(execution_time_seconds) }}s
    {% if warnings %}
    <br><span style="color:#fbbf24;">⚠ {{ warnings|join("; ") }}</span>
    {% endif %}
</div>

</div>
</body>
</html>
"""


class HTMLRenderer:
    def render(self, analysis: FullAnalysis) -> str:
        data = analysis.model_dump()
        env = Environment(autoescape=select_autoescape(["html"]))
        template = env.from_string(HTML_TEMPLATE)
        return template.render(**data)

    def save(self, analysis: FullAnalysis, path: str) -> None:
        html = self.render(analysis)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
