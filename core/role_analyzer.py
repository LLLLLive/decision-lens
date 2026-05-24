"""
core/role_analyzer.py — 角色分析器
并行调用 LLM 让 4 个角色分别分析提案，返回统一的 RoleAnalysis 结果。
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
import yaml

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    ParsedProposal,
    RoleConfig,
    RoleAnalysis,
    DimensionAnalysis,
    Position,
)

logger = logging.getLogger(__name__)

# 配置文件路径
_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_MODEL_CONFIG: dict[str, Any] = {}

# ============================================================
# 配置加载
# ============================================================


def _load_model_config() -> dict[str, Any]:
    """加载模型配置文件。"""
    global _MODEL_CONFIG
    if _MODEL_CONFIG:
        return _MODEL_CONFIG
    config_path = _CONFIG_DIR / "model.yaml"
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            _MODEL_CONFIG = yaml.safe_load(f) or {}
    return _MODEL_CONFIG


def load_roles_config() -> list[RoleConfig]:
    """
    从 config/roles.yaml 加载角色配置列表。

    Returns:
        RoleConfig 列表
    """
    roles_path = _CONFIG_DIR / "roles.yaml"
    if not roles_path.exists():
        raise FileNotFoundError(f"角色配置文件不存在: {roles_path}")

    with open(roles_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    roles: list[RoleConfig] = []
    for role_data in data.get("roles", []):
        # 构造 FocusDimension 和 JudgmentRule 对象
        from schema import FocusDimension, JudgmentRule

        focus_dims = [
            FocusDimension(**dim) for dim in role_data.get("focus_dimensions", [])
        ]
        judgment_rules = [
            JudgmentRule(**rule) for rule in role_data.get("judgment_rules", [])
        ]

        roles.append(
            RoleConfig(
                id=role_data["id"],
                name=role_data["name"],
                identity=role_data["identity"].strip(),
                focus_dimensions=focus_dims,
                judgment_rules=judgment_rules,
                boundaries=role_data.get("boundaries", {"never_assess": []}),
                weight=role_data.get("weight", 1.0),
            )
        )
    return roles


# ============================================================
# 系统提示词构建
# ============================================================

_SYSTEM_PROMPT_TEMPLATE = """你是 {name}。
{identity}

## 分析任务
请从你的专业角度分析以下珠宝行业提案，输出严格的 JSON 格式结果。

## 关注维度
{dimensions_text}

## 判断规则
{rules_text}

## 边界约束
以下领域不在你的评估范围，请绝对避免发言：
{boundaries_text}

## 输出格式要求
禁止输出推理过程、内心独白或解释。严格只输出以下 JSON 结构，不要包含任何其他文字：
```json
{{
  "position": "支持/中立/反对/信息不足",
  "confidence": 0-100的整数,
  "dimensions": [
    {{
      "dimension": "维度名称",
      "score": -1.0到1.0之间的数值,
      "judgment": "正面/负面/中性",
      "detail": "50字以内的分析",
      "confidence": 0-100的整数,
      "data_source": "数据来源引用，如'周大福2025年报'、'小红书商业数据平台'、'天猫珠宝行业报告'等"
    }}
  ],
  "risks": ["风险点1", "风险点2"],
  "opportunities": ["机会点1", "机会点2"],
  "missing_info": ["需要补充的信息1"],
  "conflict_hint": "最可能与其他角色产生分歧的点",
  "one_line_suggestion": "15字以内的建议"
}}
```

## 提案内容
{proposal_text}
"""


def _build_system_prompt(role: RoleConfig, proposal: ParsedProposal) -> str:
    """
    根据角色配置和提案内容构建系统提示词。

    Args:
        role: 角色配置
        proposal: 解析后的提案

    Returns:
        完整的系统提示词
    """
    # 维度描述
    dimensions_text = "\n".join(
        f"- **{dim.name}**: {dim.description}"
        + (f"（{dim.industry_context}）" if dim.industry_context else "")
        for dim in role.focus_dimensions
    )

    # 判断规则
    rules_text = "\n".join(
        f"- 当 {rule.condition} 时 → {rule.action}（置信度影响: {rule.confidence_impact:+d}）"
        for rule in role.judgment_rules
    )

    # 边界约束
    never_assess = role.boundaries.get("never_assess", [])
    boundaries_text = "\n".join(f"- ❌ {kw}" for kw in never_assess) if never_assess else "无特殊限制"

    return _SYSTEM_PROMPT_TEMPLATE.format(
        name=role.name,
        identity=role.identity,
        dimensions_text=dimensions_text,
        rules_text=rules_text,
        boundaries_text=boundaries_text,
        proposal_text=proposal.raw_text,
    )


# ============================================================
# 角色分析器
# ============================================================


class RoleAnalyzer:
    """
    角色分析器
    并行调用 LLM 让各角色独立分析提案，返回 RoleAnalysis 列表。
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model_name: Optional[str] = None,
        timeout: float = 15.0,
    ) -> None:
        """
        初始化角色分析器。

        Args:
            api_key: API 密钥（可选，默认从环境变量读取）
            base_url: API 基础地址
            model_name: 模型名称
            timeout: 单角色超时时间（秒）
        """
        config = _load_model_config()
        model_cfg = config.get("model", {})

        import os
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = base_url or "https://api.openai.com/v1"
        self.model_name = model_name or model_cfg.get("model_name", "gpt-4o")
        self.temperature = model_cfg.get("temperature", 0)
        self.max_tokens = model_cfg.get("max_tokens", 2000)
        self.timeout = timeout or model_cfg.get("timeout_seconds", 15)

        # 并发配置
        concurrency_cfg = config.get("concurrency", {})
        self.max_parallel = concurrency_cfg.get("max_parallel_roles", 4)
        self.single_role_timeout = max(
            self.timeout, concurrency_cfg.get("single_role_timeout", 15)
        )
        self.max_retries = concurrency_cfg.get("max_retries", 1)

    async def analyze(
        self, proposal: ParsedProposal, roles: list[RoleConfig]
    ) -> list[RoleAnalysis]:
        """
        并行分析提案，每个角色独立调用 LLM。

        Args:
            proposal: 解析后的提案
            roles: 角色配置列表

        Returns:
            RoleAnalysis 列表（与 roles 顺序对应）
        """
        logger.info(f"开始并行分析，共 {len(roles)} 个角色")

        # 使用信号量控制并发
        semaphore = asyncio.Semaphore(self.max_parallel)

        async def _analyze_with_semaphore(
            role: RoleConfig,
        ) -> RoleAnalysis:
            async with semaphore:
                return await self._analyze_single_role(proposal, role)

        tasks = [_analyze_with_semaphore(role) for role in roles]
        results = await asyncio.gather(*tasks, return_exceptions=False)

        logger.info(f"分析完成，成功 {sum(1 for r in results if not r.is_degraded)} / {len(results)}")
        return results

    async def _analyze_single_role(
        self, proposal: ParsedProposal, role: RoleConfig
    ) -> RoleAnalysis:
        """
        对单个角色执行 LLM 调用分析。

        Args:
            proposal: 解析后的提案
            role: 角色配置

        Returns:
            RoleAnalysis 结果（失败时返回降级结果）
        """
        system_prompt = _build_system_prompt(role, proposal)

        for attempt in range(self.max_retries + 1):
            try:
                raw_output = await asyncio.wait_for(self._call_llm(system_prompt), timeout=self.single_role_timeout)
                parsed = self._parse_llm_output(raw_output)
                # 先校验原始 LLM 输出（在构建 RoleAnalysis 之前）
                from core.output_validator import OutputValidator
                validation = OutputValidator().validate(parsed, role)
                if not validation.passed:
                    logger.warning(f"角色 {role.id} 原始输出校验失败: {validation.failed_checks}")
                    if attempt < self.max_retries:
                        continue  # 重试
                    return self._build_degraded_analysis(role, f"输出校验失败: {validation.failed_checks}")
                return self._build_role_analysis(role, parsed)

            except asyncio.TimeoutError:
                logger.warning(f"角色 {role.id} 调用超时（第 {attempt + 1} 次）")
                if attempt == self.max_retries:
                    return self._build_degraded_analysis(
                        role, f"LLM 调用超时（{self.timeout}s），已重试 {self.max_retries} 次"
                    )

            except Exception as e:
                logger.warning(f"角色 {role.id} 调用失败: {e}（第 {attempt + 1} 次）")
                if attempt == self.max_retries:
                    return self._build_degraded_analysis(role, f"LLM 调用失败: {str(e)[:100]}")

        # 理论上不会走到这里
        return self._build_degraded_analysis(role, "未知错误")

    async def _call_llm(self, system_prompt: str) -> str:
        """
        调用 OpenAI 兼容 API。

        Args:
            system_prompt: 系统提示词

        Returns:
            LLM 原始响应文本

        Raises:
            asyncio.TimeoutError: 调用超时
            httpx.HTTPStatusError: HTTP 错误
        """
        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model_name,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": "请分析这个提案并输出 JSON 结果。"},
            ],
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()

        data = response.json()
        content = data["choices"][0]["message"]["content"]

        # 尝试从可能包含 markdown 代码块的响应中提取 JSON
        return self._extract_json_text(content)

    def _extract_json_text(self, text: str) -> str:
        """
        从 LLM 响应中提取 JSON 文本（处理 markdown 代码块包裹）。

        Args:
            text: LLM 原始输出

        Returns:
            纯 JSON 文本
        """
        # 尝试去掉 markdown 代码块
        import re
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if json_match:
            return json_match.group(1).strip()

        # 尝试直接找 JSON 对象
        json_match = re.search(r"\{.*\}", text, re.DOTALL)
        if json_match:
            return json_match.group(0).strip()

        return text.strip()

    def _parse_llm_output(self, raw: str) -> dict[str, Any]:
        """
        解析 LLM 输出的 JSON 字符串，带自动修复。

        Args:
            raw: JSON 文本

        Returns:
            解析后的字典

        Raises:
            json.JSONDecodeError: JSON 解析失败（修复后仍无法解析）
        """
        import re
        # 先抽一次纯 JSON，防止模型给多余文字
        cleaned = self._extract_json_text(raw)

        # 第一次直接解析
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # 修复常见问题
        fixed = cleaned
        # 0. 模型偶尔返回代码块注释或尾部解释，再取一次最大 JSON 块
        brace_match = re.search(r"\{.*\}", fixed, re.DOTALL)
        if brace_match:
            fixed = brace_match.group(0)
        # 1. 去掉尾逗号  },  ]  前的逗号
        fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
        # 2. 补缺失的逗号：行尾非标点 + 下一行开头引号
        fixed = re.sub(r"([0-9\"'truefalsenull])\s*\n\s*\"", r'\1,\n"', fixed)
        # 3. 单引号→双引号（简单场景）
        if "'" in fixed and '"' not in fixed:
            fixed = fixed.replace("'", '"')

        return json.loads(fixed)

    def _build_role_analysis(
        self, role: RoleConfig, parsed: dict[str, Any]
    ) -> RoleAnalysis:
        """
        将 LLM 解析结果构建为 RoleAnalysis 对象。

        Args:
            role: 角色配置
            parsed: LLM 输出的解析字典

        Returns:
            RoleAnalysis 对象
        """
        # 解析立场
        position_str = parsed.get("position", "中立")
        position_map = {
            "支持": Position.SUPPORT,
            "中立": Position.NEUTRAL,
            "反对": Position.OPPOSE,
            "信息不足": Position.INSUFFICIENT_INFO,
        }
        position = position_map.get(position_str, Position.NEUTRAL)

        # 解析维度分析
        dimensions: list[DimensionAnalysis] = []
        for dim_data in parsed.get("dimensions", []):
            dimensions.append(
                DimensionAnalysis(
                    dimension=dim_data.get("dimension", "未知"),
                    score=max(-1.0, min(1.0, float(dim_data.get("score", 0)))),
                    judgment=dim_data.get("judgment", "中性"),
                    detail=dim_data.get("detail", "")[:200],
                    confidence=max(0, min(100, int(dim_data.get("confidence", 50)))),
                    data_source=dim_data.get("data_source", ""),
                )
            )

        # 确保置信度在合法范围内
        confidence = max(0, min(100, int(parsed.get("confidence", 50))))

        # 限制列表长度
        risks = list(parsed.get("risks", []))[:5]
        opportunities = list(parsed.get("opportunities", []))[:5]

        return RoleAnalysis(
            role_id=role.id,
            role_name=role.name,
            position=position,
            confidence=confidence,
            dimensions=dimensions,
            risks=risks,
            opportunities=opportunities,
            missing_info=list(parsed.get("missing_info", [])),
            conflict_hint=parsed.get("conflict_hint", ""),
            one_line_suggestion=parsed.get("one_line_suggestion", "")[:30],
            is_degraded=False,
            degradation_reason=None,
            boundary_violations=[],
        )

    def _build_degraded_analysis(
        self, role: RoleConfig, reason: str
    ) -> RoleAnalysis:
        """
        构建降级的角色分析结果。

        Args:
            role: 角色配置
            reason: 降级原因

        Returns:
            降级的 RoleAnalysis 对象
        """
        # 为每个关注维度生成降级的维度分析
        dimensions = [
            DimensionAnalysis(
                dimension=dim.name,
                score=0.0,
                judgment="中性",
                detail=f"因 LLM 调用失败，无法分析此维度。",
                confidence=0,
            )
            for dim in role.focus_dimensions
        ]

        return RoleAnalysis(
            role_id=role.id,
            role_name=role.name,
            position=Position.INSUFFICIENT_INFO,
            confidence=0,
            dimensions=dimensions,
            risks=[f"{role.name}分析降级，可能遗漏风险点"],
            opportunities=[],
            missing_info=["LLM 调用失败，全部信息缺失"],
            conflict_hint="降级结果无法可靠判断冲突",
            one_line_suggestion="数据不足，建议重试",
            is_degraded=True,
            degradation_reason=reason,
            boundary_violations=[],
        )
