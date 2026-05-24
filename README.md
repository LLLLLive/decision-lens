# DecisionLens — 跨角色选品决策协作 Agent

> 把选品提案丢进去，5秒生成多角色分析 + 冲突矩阵 + 讨论优先级

## 它解决什么问题？

**Before：** 运营发起"推A款项链" → 群里@市场@财务@供应链 → 3天、12条消息、2次会议才勉强对齐，最后发现财务根本没算过ROI，供应链说产能不够。

**After：** 运营输入提案 → 5秒自动分析 → 市场说"声量存疑"、财务说"ROI数据缺失"、运营说"时间紧"、供应链说"库存够" → 冲突矩阵一目了然 → 告诉你先讨论什么、再讨论什么。**1次会议15分钟收敛。**

## 30秒快速体验

```bash
# 安装
pip install -r requirements.txt

# 设置 API Key（支持多种 LLM 提供商）
# 方式1：Xiaomi MiMo
export XIAOMI_API_KEY="your-key"
export XIAOMI_BASE_URL="https://token-plan-cn.xiaomimimo.com/v1"

# 方式2：OpenAI 兼容接口
export OPENAI_API_KEY="your-key"

# 启动 Web 演示
python web/server.py
# 浏览器打开 http://localhost:8080，点击「一键示例」即可体验
```

## 核心功能

**1. 多角色结构化分析** — 市场/财务/运营/供应链 4个角色并行分析，每个角色输出立场、置信度、风险点、机会点

**2. 冲突矩阵 + 讨论优先级** — 不只列出谁和谁意见不同，还告诉你先讨论什么（阻塞性冲突优先）、什么可以并行讨论、什么可以延后

**3. 共识评分（0-100）** — 不是简单投票，是加权算法：角色置信度加权平均 - 冲突扣分 - 信息缺失扣分。≥75推荐推进，50-74谨慎，<50暂缓

**4. 完整的降级与人工接管机制** — 5道防线覆盖全链路：输入不足追问、API超时降级、输出校验重试、缓存兜底、人工修正+回滚

## 架构概览

```
用户输入（提案文本）
    │
    ▼
 Parser（输入守卫）── 信息完整性检测，不足则追问
    │
    ▼
 Role Analyzer（并行调度）── asyncio 并发 4 角色分析
    │                        ┌──────┬──────┬──────┐
    │                        │ 市场 │ 财务 │ 运营 │ 供应链 │
    │                        └──┬───┴──┬───┴──┬───┴──┬───┘
    ▼                           ▼      ▼      ▼      ▼
 Output Validator ── JSON校验 / 角色越界检测 / 重试
    │
    ▼
 Conflict Detector ── 方差矩阵 / 冲突分类 / 依赖图 / 讨论优先级
    │
    ▼
 Consensus Engine ── 加权共识分 / 5维度雷达 / 决策建议
    │
    ▼
 Snapshot Manager ── 版本存储 / 对比 / 回滚
    │
    ▼
 Output Renderer ── CLI彩色 / HTML单页 / 飞书卡片
```

## 降级与安全机制

| 防线 | 异常场景 | 降级行为 | 用户可见提示 |
|------|---------|---------|------------|
| 输入守卫 | 文本<10字 | 追问，给引导模板 | "建议补充：品类、理由、渠道、时间" |
| 输入守卫 | 信息不完整 | 低置信模式运行 | "⚠️ 信息不足，分析仅供参考" |
| 调用保护 | 单角色超时15s | 返回降级模板 | "XX角色分析未完成（网络超时）" |
| 调用保护 | API全部失败 | 加载本地缓存 | "📦 离线模式，展示最近一次结果" |
| 输出校验 | JSON格式错误 | 重试1次→降级 | "该角色结果格式异常，已降级处理" |
| 输出校验 | 角色越界发言 | 标记+置信度扣分 | "⚠️ 该角色分析可能超出职责范围" |
| 结果兜底 | 共识分<40 | 建议人工介入 | "🔴 分歧较大，建议决策者介入" |
| 人工接管 | 用户不满意 | 修正→重算→回滚 | "已更新，共识分从45→72" |

## 安装与使用

### 环境要求
- Python 3.11+
- 网络连接（调用 LLM API）

### 安装
```bash
cd collab-agent
pip install -r requirements.txt
```

### 配置
编辑 `config/model.yaml`：
```yaml
model:
  provider: "openai"
  model_name: "gpt-4o"
  temperature: 0
```

支持任何 OpenAI 兼容接口（Claude、DeepSeek、本地模型等），只需修改 `base_url`。

### Web UI 用法（推荐演示方式）
```bash
# 启动 Web 服务
python web/server.py

# 浏览器访问
# http://localhost:8080
```

Web UI 提供：
- 4 个品类选择（手链/耳环/项链/配饰）
- **一键示例**按钮，自动填入标准提案并实时分析
- 离线模式开关（无 API Key 时使用模拟数据）
- 角色分析卡片 + 共识仪表盘 + 冲突矩阵 + 讨论优先级

### 命令行用法
```bash
# 基础分析
python core/main.py "你的选品提案文本"

# 指定输出格式
python core/main.py "提案文本" --output html

# 人工修正某个角色
python core/main.py --modify marketing --position "支持" --note "已确认品牌匹配"

# 回滚到上一版本
python core/main.py --rollback v1

# 离线模式（使用缓存）
python core/main.py "提案文本" --offline
```

## 角色扩展指南

新增角色只需 3 步：

1. 在 `config/roles.yaml` 添加角色定义
2. 无需改任何代码
3. 重新运行即可

```yaml
# 示例：新增设计师角色
- id: designer
  name: 设计师角色
  identity: "首席珠宝设计师，10年设计经验"
  focus_dimensions:
    - name: 设计美学
      description: "评估商品的审美价值和创新性"
  judgment_rules:
    - condition: "商品为市场上常见的爆款复刻"
      action: "标记：设计同质化"
      confidence_impact: -10
  boundaries:
    never_assess: ["定价", "库存", "营销"]
```

## 技术栈

- **Python 3.11+** — 主语言
- **Pydantic** — 数据模型与校验
- **asyncio + httpx** — 并行 API 调用
- **Rich** — CLI 彩色输出
- **Jinja2** — HTML 报告渲染
- **OpenAI 兼容 API** — LLM 接口（不绑定供应商）

## 提交物说明

| 提交物 | 说明 |
|--------|------|
| 代码仓 | 本仓库，含完整源码和测试 |
| 演示材料 | `docs/demo_script.md` + HTML 报告 |
| 文档 | README（本文件）+ `docs/` 目录 |
