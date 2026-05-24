# 架构说明 — DecisionLens

## 系统架构图

```
┌─────────────────────────────────────────────────────────────┐
│                    DecisionLens 系统架构                      │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌───────────┐                                              │
│  │ 用户输入   │  提案文本（CLI / API / 飞书）                  │
│  └─────┬─────┘                                              │
│        │                                                    │
│        ▼                                                    │
│  ┌─────────────────────────────────────────┐                │
│  │ Layer 1: Parser（输入守卫）               │                │
│  │  · 信息完整性检测（5字段评分）             │                │
│  │  · 珠宝品类/价格/渠道/时间提取             │                │
│  │  · 不足则追问，给出结构化引导              │                │
│  └───────┬─────────────────────────────────┘                │
│          │ ParsedProposal (Pydantic)                        │
│          ▼                                                  │
│  ┌─────────────────────────────────────────────────────┐    │
│  │ Layer 2: Role Analyzer（并行调度器）                   │    │
│  │                                                      │    │
│  │  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐        │    │
│  │  │📢 市场 │ │💰 财务 │ │🏪 运营 │ │🔗 供应 │        │    │
│  │  │        │ │        │ │        │ │  链    │        │    │
│  │  └───┬────┘ └───┬────┘ └───┬────┘ └───┬────┘        │    │
│  │      │asyncio并发，单角色超时15s        │              │    │
│  │      └──────────┼──────────┼──────────┘              │    │
│  │                 ▼                                      │    │
│  │  ┌──────────────────────────────────────┐             │    │
│  │  │ Output Validator（输出校验）           │             │    │
│  │  │  · JSON Schema 校验                   │             │    │
│  │  │  · 角色越界检测（关键词匹配）           │             │    │
│  │  │  · 失败则重试1次，仍失败则降级          │             │    │
│  │  └──────────────────────────────────────┘             │    │
│  └──────────────────────┬────────────────────────────────┘    │
│                         │ list[RoleAnalysis]                  │
│                         ▼                                     │
│  ┌─────────────────────────────────────────┐                  │
│  │ Layer 3: Conflict Detector（冲突引擎）    │                  │
│  │  · 两两角色维度方差计算                    │                  │
│  │  · 方差>1.0 = 高危冲突                    │                  │
│  │  · 冲突分类：信息不对称/优先级/价值观       │                  │
│  │  · 依赖图 + 拓扑排序 → 讨论优先级          │                  │
│  └───────┬─────────────────────────────────┘                  │
│          │ ConflictMatrix + DiscussionPlan                    │
│          ▼                                                    │
│  ┌─────────────────────────────────────────┐                  │
│  │ Layer 4: Consensus Engine（共识引擎）     │                  │
│  │  · 加权共识分 = 置信度均值 - 冲突扣分 - 信息缺失扣分 │         │
│  │  · 5维度雷达图数据                        │                  │
│  │  · 决策建议：推荐/谨慎/暂缓               │                  │
│  └───────┬─────────────────────────────────┘                  │
│          │ ConsensusResult                                   │
│          ▼                                                    │
│  ┌─────────────────────────────────────────┐                  │
│  │ Layer 5: Snapshot Manager（快照管理）     │                  │
│  │  · 每次分析自动存快照                      │                  │
│  │  · 支持版本对比和回滚                      │                  │
│  └───────┬─────────────────────────────────┘                  │
│          │                                                    │
│          ▼                                                    │
│  ┌─────────────────────────────────────────┐                  │
│  │ Layer 6: Output Renderer（输出渲染）      │                  │
│  │  · CLI 彩色终端（开发调试）               │                  │
│  │  · HTML 单页报告（Demo主力）              │                  │
│  │  · 飞书交互卡片（生产环境）               │                  │
│  └─────────────────────────────────────────┘                  │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

## 模块职责表

| 模块 | 文件 | 职责 | 输入 | 输出 |
|------|------|------|------|------|
| Parser | parser.py | 输入解析+完整性检测 | 原始文本 | ParsedProposal |
| Role Analyzer | role_analyzer.py | 并行角色分析 | ParsedProposal + RoleConfig[] | RoleAnalysis[] |
| Output Validator | output_validator.py | 输出校验+越界检测 | dict + RoleConfig | ValidationResult |
| Conflict Detector | conflict_detector.py | 冲突矩阵+优先级 | RoleAnalysis[] | ConflictMatrix + DiscussionPlan |
| Consensus Engine | consensus_engine.py | 共识评分 | RoleAnalysis[] + ConflictMatrix | ConsensusResult |
| Degradation | degradation.py | 降级策略 | 各种异常场景 | 降级结果 |
| Snapshot Manager | snapshot_manager.py | 快照管理 | FullAnalysis | snapshot_id / Diff |
| Renderer | *_renderer.py | 输出渲染 | FullAnalysis | CLI/HTML/飞书 |

## 数据流

所有模块间传递的数据类型定义在 `schema.py` 中，使用 Pydantic 模型强制校验：

```
str → ParsedProposal → RoleAnalysis[] → ConflictMatrix → ConsensusResult → FullAnalysis
                                                          ↑
                                                     DecisionSnapshot（快照）
```

## 技术选型

| 选型 | 方案 | 理由 |
|------|------|------|
| 并发模型 | asyncio | 4角色并行，串行12-20s→并发3-5s |
| 数据校验 | Pydantic v2 | 强类型，自动校验，IDE友好 |
| HTTP客户端 | httpx | 原生async支持，OpenAI兼容 |
| 配置管理 | YAML | 人类可读，非技术人员也能编辑 |
| 模板引擎 | Jinja2 | HTML报告渲染 |
| CLI美化 | Rich | 彩色输出，表格，进度条 |
