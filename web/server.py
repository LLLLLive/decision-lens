"""
web/server.py — DecisionLens Web 服务
Flask 后端，包装 core 模块，提供 REST API
"""
import sys
import os
import json
import time
from pathlib import Path

# 确保可以导入项目模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def _load_project_env():
    try:
        from dotenv import load_dotenv
        project_env = Path(__file__).resolve().parent.parent / ".env"
        if project_env.exists():
            load_dotenv(project_env, override=False)
        home_env = Path.home() / ".hermes" / ".env"
        if home_env.exists():
            load_dotenv(home_env, override=False)
    except Exception:
        pass

_load_project_env()

from flask import Flask, request, jsonify, send_file
from core.parser import ProposalParser
from core.role_analyzer import RoleAnalyzer, load_roles_config
from core.output_validator import OutputValidator
from core.conflict_detector import ConflictDetector
from core.consensus_engine import ConsensusEngine
from core.degradation import DegradationEngine
from core.snapshot_manager import SnapshotManager
from output.html_renderer import HTMLRenderer

app = Flask(__name__)

def _run_async(coro):
    """在同步上下文中运行异步代码"""
    import asyncio
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)

# 初始化组件
parser = ProposalParser()
validator = OutputValidator()
conflict_detector = ConflictDetector()
consensus_engine = ConsensusEngine()
degradation = DegradationEngine()
snapshot_manager = SnapshotManager()
html_renderer = HTMLRenderer()


def _get_analyzer():
    """获取角色分析器 — MiMo (小米)"""
    return RoleAnalyzer(
        api_key=os.environ.get("MIMO_API_KEY") or os.environ.get("XIAOMI_API_KEY") or os.environ.get("OPENAI_API_KEY", ""),
        base_url=os.environ.get("MIMO_BASE_URL") or os.environ.get("XIAOMI_BASE_URL") or "https://open.bigmodel.cn/api/paas/v4",
        model_name=os.environ.get("MIMO_MODEL") or os.environ.get("XIAOMI_MODEL") or "mimo-v2.5-pro",
        timeout=90.0,
    )

@app.route("/")
def index():
    """主页"""
    return send_file(Path(__file__).parent / "index.html")

@app.route("/examples.json")
def examples_json():
    """示例提案数据"""
    return send_file(Path(__file__).parent / "examples.json")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """
    分析选品提案
    
    请求体: {"proposal": "提案文本"}
    返回: FullAnalysis 的 JSON 表示
    """
    try:
        data = request.get_json()
        proposal_text = data.get("proposal", "").strip()
        category = data.get("category", "")
        
        if not proposal_text:
            return jsonify({"error": "请输入选品提案"}), 400
        
        # Step 1: 解析提案
        parsed = parser.parse(proposal_text)
        
        # 检查是否需要追问
        if parsed.action.value == "ask_for_more":
            return jsonify({
                "status": "need_more_info",
                "completeness_score": parsed.completeness_score,
                "missing_fields": parsed.missing_fields,
                "warning": parsed.warning_message or "提案信息不足，请补充以下内容",
            })
        
        # Step 2: 角色分析
        roles = load_roles_config()
        
        # 检查是否离线模式
        offline = data.get("offline", False)
        if offline:
            from core.main import _generate_mock_analyses
            role_analyses = _generate_mock_analyses(roles)
        else:
            analyzer = _get_analyzer()
            role_analyses = _run_async(analyzer.analyze(parsed, roles))
        
        # Step 3: 输出校验
        for ra in role_analyses:
            if ra.is_degraded:
                continue
            role_config = next((r for r in roles if r.id == ra.role_id), None)
            if role_config:
                validation = validator.validate(ra.model_dump(), role_config)
                if not validation.passed:
                    ra = degradation.handle_validation_failure(
                        ra.model_dump(), role_config, validation
                    )
        
        # Step 4: 冲突检测
        conflict_matrix = conflict_detector.detect(role_analyses)
        
        # Step 5: 讨论优先级
        discussion_plan = conflict_detector.prioritize(conflict_matrix, role_analyses)
        
        # Step 6: 共识评分
        consensus = consensus_engine.calculate(role_analyses, conflict_matrix)
        
        # 组装结果
        from schema import FullAnalysis
        import time as _time
        analysis = FullAnalysis(
            proposal=parsed,
            role_analyses=role_analyses,
            conflict_matrix=conflict_matrix,
            discussion_plan=discussion_plan,
            consensus=consensus,
            snapshot_id=f"web_{int(_time.time())}",
            execution_time_seconds=0.0,
            warnings=[],
        )
        
        # 保存快照
        snapshot_manager.save(analysis)
        
        # 返回 JSON
        return jsonify({
            "status": "ok",
            "analysis": json.loads(analysis.model_dump_json()),
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "version": "1.0.0"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"\n🎯 DecisionLens Web 服务启动")
    print(f"📍 访问 http://localhost:{port}")
    print(f"📍 API: POST /api/analyze\n")
    app.run(host="0.0.0.0", port=port, debug=False)

# 品类维度映射
CATEGORY_DIMS = {
    "手链": {"weight_adj": {"品牌定位匹配度": 0.05, "价格带穿透力": 0.03}, "note": "手链品类：日常佩戴频率高，复购率优于项链"},
    "耳环": {"weight_adj": {"社媒声量质量": 0.08, "季节节点匹配": 0.05}, "note": "耳环品类：小红书种草转化率最高，适合社媒驱动"},
    "项链": {"weight_adj": {"品牌定位匹配度": 0.03, "毛利率评估": -0.05}, "note": "项链品类：客单价高但毛利空间被压缩"},
    "配饰": {"weight_adj": {"价格带穿透力": 0.10, "库存周转率": 0.05}, "note": "配饰品类：低客单高周转，适合走量"},
}
