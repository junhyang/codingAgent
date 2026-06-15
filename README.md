# Cognitive Coding Agent v2

**基于认知科学的智能编程助手 — PlanDAG 任务编排 + ToolHub 工具系统 + 能力路由 Reasoner 池 + 五维记忆架构**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 项目简介

独立设计并实现的 AI Coding Agent v2，在 v1 的四维记忆和 Multi-Agent 基础上进行了**架构级重构**：

- **任务分解**从线性 SubTask 列表升级为 **PlanDAG**（类型化步骤 + 显式数据流 + 成本预算 + 条件门 + 并行组）
- **工具系统**从 9 个扁平 Action 升级为 **ToolHub**（6 个 namespace / 20+ 工具 / 版本化 schema / 副作用预算）
- **Agent 编排**从 8 个写死的 SubAgent 升级为 **Reasoner 池**（按能力路由，取代按类型硬编码）
- **推理范式**从 3 种扩展到 **6 种**（新增 Tree-of-Thought / Adversarial Verification / Self-Consistency）
- **可观测性**从仅内存 reasoning_trace 升级为 **OpenTelemetry + CostTracker + AuditLog + SessionReplay**
- **记忆系统**从 4 类扩展到 **5 类**（新增 PersonalMemory）+ compaction 后台压缩

### 核心亮点

| 维度 | v1 | v2 |
|------|----|----|
| 任务分解 | `SubTask(agent_type, depends_on=[int])` | `PlanDAG(typed steps, data flow, cost budget, gates)` |
| SubAgent | 8 个写死的 class | Reasoner 池，按 capabilities 路由 |
| 工具系统 | 9 个独立 Action | ToolHub: 6 namespace / 20+ 工具 / 版本化 / 副作用预算 |
| 文件编辑 | old_string 字符串匹配 | 语义锚点 (`def:Foo.bar`) + snapshot/rollback |
| 命令执行 | 简单 subprocess | 沙箱 + 资源限制 + 后台任务 |
| 推理范式 | 3 种 | 6 种 (+ToT / Adversarial / Self-Consistency) |
| 记忆 | 4 类 | 5 类 (+PersonalMemory) + compaction |
| 可观测性 | reasoning_trace | OTel + CostTracker + AuditLog + Replay |
| Skills | 无 | safe-refactor skill（语义锚点补丁 + 快照回滚） |

## 系统架构

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                           Interface Layer                                     │
│  ┌──────────────────┐              ┌────────────────────────┐                │
│  │  FastAPI Server   │              │      CLI REPL          │                │
│  │ /chat /plan /tools│              │ --paradigm /clear /quit│                │
│  └────────┬─────────┘              └───────────┬────────────┘                │
├───────────┼────────────────────────────────────┼─────────────────────────────┤
│           ▼                                    ▼                              │
│  ┌──────────────────────────────────────────────────────────────────────┐    │
│  │              AgentEngine (统一入口 + v1/v2 双路径)                     │    │
│  └──────────────────────────┬───────────────────────────────────────────┘    │
│                             ▼                                                 │
│  ┌──────────────────────────────────────────────────────────────────────┐    │
│  │               PlanDAGScheduler (v2 主路径)                             │    │
│  │   topological sort → parallel groups → GATE evaluation → retry         │    │
│  └──────┬───────────────────────────────────────────────────────────────┘    │
│         ▼                                                                     │
│  ┌──────────────────────────────────────────────────────────────────────┐    │
│  │               ReasonerRegistry (能力路由)                              │    │
│  │   step.capabilities ⊆ reasoner.capabilities → best match              │    │
│  └──────┬───────────────────────────────────────────────────────────────┘    │
│         ▼                                                                     │
│  ┌──────────────────────────────────────────────────────────────────────┐    │
│  │                      ToolHub (MCP 风格)                               │    │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐   │    │
│  │  │ fs.*     │ │ search.* │ │ shell.*  │ │ git.*    │ │ llm/ui.* │   │    │
│  │  │ 9 tools  │ │ 2 tools  │ │ 2 tools  │ │ 3 tools  │ │ 4 tools  │   │    │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘   │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│                                                                               │
│  ┌──────────────────────────────────────────────────────────────────────┐    │
│  │                    6 Reasoning Paradigms                               │    │
│  │  ReAct | Plan-and-Solve | Reflection | ToT | Adversarial | SC         │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
├──────────────────────────────────────────────────────────────────────────────┤
│                         Memory Layer (v2)                                     │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐          │
│  │ Working  │ │ Episodic │ │ Semantic │ │Perceptual│ │ Personal │          │
│  │+checkpoint│ │+BM25    │ │+RDF风格  │ │+compress │ │ (NEW)    │          │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘          │
│                     MemoryCompactor (后台压缩, NEW)                           │
├──────────────────────────────────────────────────────────────────────────────┤
│                    Cross-cutting (v2 NEW)                                     │
│  CostTracker | AuditLog | SessionReplay | OpenTelemetry                      │
├──────────────────────────────────────────────────────────────────────────────┤
│  Embedding: DashScope → LocalTransformer → TF-IDF (降级链)                   │
│  LLM: OpenAI / DeepSeek / Qwen / Kimi / Zhipu / Ollama / vLLM               │
└──────────────────────────────────────────────────────────────────────────────┘
```

## PlanDAG — 类型化任务图

v2 的核心抽象，替代 v1 的线性 SubTask 列表：

```python
dag = PlanDAG(
    goal="Add POST /webhook with signature verification",
    budget_usd=0.5,
    steps=[
        PlanStep(id="s1", kind=StepKind.RESEARCH, title="Survey existing API",
                 capabilities=["fs.read", "search.grep"],
                 outputs=["existing_routes", "auth_pattern"]),
        PlanStep(id="s2", kind=StepKind.RESEARCH, title="Read webhook provider spec",
                 capabilities=["web.fetch"],
                 outputs=["webhook_contract"]),
        PlanStep(id="s4", kind=StepKind.CODE, title="Implement endpoint",
                 inputs={"design": "s3.endpoint_design"},
                 capabilities=["fs.write"],
                 user_approval_required=True),
        PlanStep(id="g1", kind=StepKind.GATE, title="All tests pass?",
                 gate_predicate="all(r.passed for r in s7.test_results)"),
    ],
    edges=[
        ("s1", "s3", "existing_routes"), ("s4", "g1", "test_results"),
    ],
)
```

关键能力：
- **显式数据流**: 每条边标注 `slot_name`，清楚知道步骤 B 依赖步骤 A 的哪个输出字段
- **条件门 (GATE)**: 布尔谓词决定下游是否执行，测试红了自动阻断部署
- **成本预算**: 每个 step 有 `cost_estimate_usd`，DAG 有总 `budget_usd`，超支自动拒绝
- **并行组**: `parallel_group="code"` 的步骤并发执行
- **用户审批**: `user_approval_required=True` 的步骤在执行前暂停，等待确认
- **重试+降级**: 每个 step 可配置 `max_retries` / `backoff` / `fallback_to`

## ToolHub — MCP 风格工具系统

6 个 namespace，20+ 工具，替代 9 个扁平 Action：

| Namespace | 工具 | 能力标签 |
|-----------|------|---------|
| **fs.*** | `read_file`, `read_range`, `write_file`, `apply_patch`, `glob`, `list_dir`, `stat`, `snapshot_create`, `snapshot_restore` | fs.read / fs.write |
| **search.*** | `grep`, `semantic` | search.grep |
| **shell.*** | `run` (沙箱+后台), `poll` | shell.run |
| **git.*** | `status`, `diff`, `log` | git.read |
| **llm.*** | `call` | llm.call |
| **ui.*** | `ask_user`, `confirm_destructive` | ui.interact |

### 关键新工具

**`fs.apply_patch`** — 语义锚点编辑，替代脆弱的 `old_string` 匹配：

```
anchor: "def:ClassName.method"  →  tree-sitter/AST 精确定位
anchor: "class:Foo"             →  类定义级别锚定
anchor: "import:foo.bar"         →  导入语句定位
anchor: "line:42"               →  行号锚定（不推荐）
anchor: "regex:^def test_"       →  正则锚定
```

**`fs.snapshot_create` / `fs.snapshot_restore`** — 文件系统快照与回滚：

```python
snap = await tool("fs.snapshot_create", {"include": ["src/", "tests/"]})
# ... 执行一系列 fs.apply_patch / shell.run ...
if tests_failed:
    await tool("fs.snapshot_restore", {"id": snap["id"]})
```

**`shell.run`** — 沙箱命令执行：
- 危险命令黑名单拦截（`rm -rf /` 等）
- 交互式命令检测（`vim`/`python` 等自动拒绝）
- 超时限制 + 输出大小限制（1MB）
- 支持 `working_in_background=True` 后台运行

### 副作用预算

```python
SideEffectBudget(
    file_writes=50, file_deletes=5, command_runs=30,
    background_processes=3, network_calls=20, git_pushes=0  # 0 = 完全禁止
)
```

可按角色配置：read-only agent / local developer / CI bot / autonomous agent。

## Reasoner 池 — 能力路由

替换 8 个写死的 SubAgent，改为按能力匹配：

```python
# 注册 Reasoner
reg = ReasonerRegistry()
reg.register(CodeWriterReasoner(...))   # capabilities: fs.read + fs.write + search.grep
reg.register(TestRunnerReasoner(...))   # capabilities: fs.read + shell.run + search.grep
reg.register(GeneralReasoner(...))      # fallback: 所有能力

# 按 step 所需能力路由
step = PlanStep(capabilities=["fs.write", "shell.run"])
reasoner = reg.find_for_capabilities(step.capabilities)
# → 自动匹配到最合适的 Reasoner
```

## 6 种推理范式

| 范式 | 适用场景 | 核心机制 |
|------|---------|---------|
| **ReAct** | 通用任务 | Thought → Action → Observation 循环 |
| **Plan-and-Solve** | 结构化任务 | 先规划步骤列表，再逐步执行 |
| **Reflection** | 需要质量保证 | 执行 → 反思 → 优化（最多 3 轮，LGTM 早期退出） |
| **Tree-of-Thought** | 设计方案选择 | 生成 K 个候选 → 评分 → 选 top-N → 展开 → 选最优 |
| **Adversarial** | 安全/正确性关键 | 生成 → 攻击者批判 → 修复 → 再次攻击 → 最终修复 |
| **Self-Consistency** | 分类/决策/QA | 采样 N 个答案 → 多数投票 → LLM judge 合成共识 |

## 可观测性

v2 提供 4 个跨切关注点：

```python
# CostTracker — 按 step 和 model 跟踪 LLM 花费
tracker.record(step_id="s4", model="claude-sonnet-4", input_tokens=1200, output_tokens=800)

# AuditLog — 每次 tool call 的完整记录（参数/结果/副作用/耗时）
audit.record(AuditEntry(tool_name="fs.apply_patch", params={...}, ...))

# SessionReplay — 用不同模型或范式重放整个 session
replay.replay(session_id="abc", new_model="claude-opus-4", from_step="s3")

# OpenTelemetry — 导出 trace 到 Jaeger/Tempo/Honeycomb
```

## 记忆系统 V2

| 记忆类型 | v1 | v2 升级 |
|----------|----|----|
| **Working** | TTL dict | + session checkpoint（可序列化 + 可恢复） |
| **Episodic** | SQLite + Qdrant | + hybrid BM25 + vector 检索 |
| **Semantic** | Neo4j + Qdrant flat | → RDF 风格 property graph + 推理规则 |
| **Perceptual** | 3 个 Qdrant collection | + per-modal compression |
| **Personal** (NEW) | — | 用户偏好 + 代码风格画像 + 痛点追踪 |

**MemoryCompactor** (NEW): 定期将 30 天前的 episodic items 按相似度聚类并压缩为 summary，防止记忆无限膨胀。

## 项目结构

```
coding-agent/
├── coding_agents/
│   ├── api/                          # FastAPI HTTP 接口层
│   │   ├── main.py                   # 应用入口 + lifespan + ToolHub/Reasoner/Audit 初始化
│   │   ├── routes/
│   │   │   ├── chat.py               # POST /chat (SSE 流式，输出 cost_usd/trace_id)
│   │   │   ├── memory.py            # GET/POST /memory (记忆检索与存储)
│   │   │   ├── ingest.py            # POST /ingest (文档摄入)
│   │   │   └── health.py            # GET /health (健康检查)
│   │   └── schemas/
│   │       └── models.py            # Pydantic 请求/响应模型
│   ├── cli/                          # 命令行交互界面
│   │   ├── main.py                   # Click 入口 (--paradigm)
│   │   └── repl.py                   # 交互式 REPL
│   ├── context/                      # GSSC 上下文工程
│   │   └── builder.py               # Gather-Select-Structure-Compress 管道
│   ├── core/                         # 核心引擎
│   │   ├── engine.py                 # AgentEngine (v1/v2 双路径 + run_plan)
│   │   ├── plan/                     # PlanDAG (NEW)
│   │   │   ├── dag.py               # PlanStep / PlanDAG / StepKind 定义
│   │   │   ├── validator.py         # 环检测 + 输入满足 + 预算校验
│   │   │   ├── scheduler.py         # PlanDAGScheduler (拓扑执行)
│   │   │   └── visualizer.py        # render_mermaid / render_json
│   │   ├── reasoner/                 # Reasoner 池 (NEW)
│   │   │   ├── base.py              # ReasonerCapabilities / Reasoner / StepResult
│   │   │   └── registry.py          # ReasonerRegistry (能力路由)
│   │   ├── toolhub/                  # ToolHub (NEW)
│   │   │   ├── base.py              # Tool / ToolSchema / ToolHub / SideEffectBudget
│   │   │   ├── fs/                   # fs.read_file / write_file / apply_patch / snapshot_*
│   │   │   ├── search/              # search.grep / search.semantic
│   │   │   ├── shell/               # shell.run (沙箱+后台)
│   │   │   ├── git/                 # git.status / diff / log
│   │   │   ├── llm/                 # llm.call
│   │   │   └── ui/                  # ui.ask_user / confirm_destructive
│   │   ├── agents/                   # v1 SubAgent 框架（向后兼容）
│   │   │   ├── base.py              # BaseSubAgent / SubTask / SubAgentResult
│   │   │   ├── dispatcher.py        # SubAgentDispatcher (依赖波并行)
│   │   │   ├── orchestrator.py      # Orchestrator (+ decompose_to_dag v2 方法)
│   │   │   └── [planner|coder|reviewer|tester|analyzer|debugger|executor|researcher].py
│   │   ├── paradigms/               # 推理范式 (3 → 6)
│   │   │   ├── base.py              # BaseParadigm ABC / ParadigmResult
│   │   │   ├── react.py             # ReAct
│   │   │   ├── plan_and_solve.py    # Plan-and-Solve
│   │   │   ├── reflection.py        # Reflection (默认)
│   │   │   └── advanced.py          # ToT / Adversarial / Self-Consistency (NEW)
│   │   └── actions/                  # v1 Action 系统（向后兼容）
│   │       ├── base.py / registry.py
│   │       └── [read_file|write_file|edit_file|execute_command|...].py
│   ├── llm/                          # LLM 客户端
│   │   └── client.py               # 多 Provider 异步客户端 (10+ providers)
│   ├── memory/                       # 记忆系统
│   │   ├── base.py / manager.py / embedding.py / factory.py
│   │   ├── types/
│   │   │   ├── working.py           # 工作记忆 + checkpoint
│   │   │   ├── episodic.py          # 情景记忆 (SQLite + Qdrant)
│   │   │   ├── semantic.py          # 语义记忆 (Neo4j + Qdrant)
│   │   │   ├── perceptual.py        # 感知记忆 (多模态)
│   │   │   └── personal.py          # 个人记忆 (NEW)
│   │   ├── compaction.py            # MemoryCompactor (NEW)
│   │   ├── storage/                  # SQLite / Qdrant / Neo4j 驱动
│   │   └── rag/                      # RAG 管道
│   └── observability/               # 可观测性 (NEW)
│       └── __init__.py              # CostTracker / AuditLog / SessionReplay
├── SKILL.md                          # safe-refactor Skill 定义
├── cognitive-coding-agent-v2-proposal.md  # v2 架构方案
├── tests/                            # 测试套件
│   ├── unit/ / properties/ / integration/
├── docker-compose.yml                # Qdrant + Neo4j
├── pyproject.toml                    # 项目配置 (含 OpenTelemetry)
├── .env.example                      # 环境变量模板
└── LICENSE                           # MIT
```

## 快速开始

### 1. 环境准备

```bash
git clone https://github.com/junhyang/codingAgent.git
cd coding-agent-main

conda create -n coding_agent python=3.12 -y
conda activate coding_agent

pip install -e ".[dev]"
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

关键配置项：

```env
LLM_API_KEY=your-api-key
LLM_MODEL_ID=your-model-name
LLM_BASE_URL=https://api.openai.com/v1

# Embedding (可选，不配则自动降级 TF-IDF)
DASHSCOPE_API_KEY=your-dashscope-key

# 持久化存储 (可选，不启用则纯内存模式)
QDRANT_HOST=localhost
QDRANT_PORT=6333
NEO4J_URI=bolt://localhost:7687
```

### 3. 启动存储服务（可选）

```bash
docker-compose up -d
```

### 4. 启动 CLI

```bash
python -m coding_agents.cli.main --paradigm reflection
```

### 5. 启动 FastAPI 服务

```bash
uvicorn coding_agents.api.main:app --reload --port 8000
```

浏览器打开 `http://localhost:8000/docs` 查看交互式 API 文档。

## CLI 使用示例

```
🧠 Cognitive Coding Agent v2 REPL
   Paradigm: reflection | Type /quit to exit

You> 给我的 FastAPI 项目加一个 /webhook 端点
  [PlanDAG] goal="Add /webhook endpoint" steps=7 budget=$0.50
  [s1] ✓ Survey existing API routes
  [s2] ✓ Read webhook provider spec
  [s3] ✓ Design endpoint structure
  [s4] ✓ Implement endpoint (user approved)
  [g1] ✓ All tests passed → downstream enabled
  [s7] ✓ Final review complete

Agent> 已添加 /webhook 端点，包含签名验证和单元测试。

You> /paradigm tot
  ✓ Paradigm switched to: tot

You> /memory
  Memory Statistics:
    working:     active
    episodic:    active (125 items)
    semantic:    active (graph: 47 nodes)
    perceptual:  degraded
    personal:    active (12 preferences)

You> /quit
  Goodbye!
```

## API 使用示例

```bash
# 对话
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "写一个快速排序", "paradigm": "reflection"}'

# 流式对话 (SSE, 含 cost_usd 和 trace_id)
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "解释递归", "stream": true}'

# 搜索记忆
curl "http://localhost:8000/memory/search?query=排序算法&top_k=5"

# 摄入文档到 RAG
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"file_path": "./README.md", "chunk_size": 1000}'

# 健康检查 (含子系统状态)
curl http://localhost:8000/health
```

## ToolHub 工具一览

| 命名空间 | 工具 | 副作用 | 说明 |
|----------|------|--------|------|
| **fs** | `read_file` | none | 读取完整文件 |
| | `read_range` | none | 按行号范围读取 |
| | `write_file` | write | 全量写入（创建父目录） |
| | `apply_patch` | write | **语义锚点编辑**（替代 edit_file） |
| | `glob` | none | Glob 模式匹配文件 |
| | `list_dir` | none | 列出目录内容 |
| | `stat` | none | 获取文件元数据 |
| | `snapshot_create` | none | 创建文件系统快照 |
| | `snapshot_restore` | write | 回滚到快照状态（需审批） |
| **search** | `grep` | none | 正则搜索代码 |
| | `semantic` | none | 语义搜索（embedding + keyword fallback） |
| **shell** | `run` | write | 沙箱执行命令（含后台模式） |
| | `poll` | none | 查后台任务状态 |
| **git** | `status` | none | 工作区状态 |
| | `diff` | none | 查看变更 |
| | `log` | none | 提交历史 |
| **llm** | `call` | none | LLM 子任务调用 |
| **ui** | `ask_user` | none | 向用户提问 |
| | `confirm_destructive` | none | 破坏性操作确认 |

## CLI 特殊命令

| 命令 | 说明 |
|------|------|
| `/paradigm <name>` | 切换推理范式: `react` / `plan_and_solve` / `reflection` / `tot` / `adversarial` / `self_consistency` |
| `/memory` | 显示各记忆子系统状态 |
| `/clear` | 清除对话历史与工作记忆 |
| `/quit` | 退出 REPL |

## 测试

```bash
# 单元测试 + 属性测试
pytest tests/unit/ tests/properties/ -v

# 类型检查 (strict mode)
mypy coding_agents --strict

# 代码风格检查
ruff check coding_agents

# 集成测试 (需要 Docker)
docker-compose up -d
pytest tests/integration/ -v -m integration
```

## 技术栈

| 层级 | 技术 |
|------|------|
| 语言 | Python 3.12+ |
| LLM SDK | OpenAI SDK，支持 10+ Provider 自动检测 |
| 向量数据库 | Qdrant |
| 图数据库 | Neo4j |
| 文档存储 | SQLite (aiosqlite + FTS5) |
| Embedding | DashScope → sentence-transformers → TF-IDF 三级降级 |
| Web 框架 | FastAPI + Uvicorn + SSE-Starlette |
| CLI | Click |
| 可观测性 | OpenTelemetry (tracing + export) |
| 上下文控制 | tiktoken (cl100k_base) |
| 测试 | pytest + pytest-asyncio + Hypothesis |
| 类型检查 | mypy (strict mode) |
| 代码风格 | Ruff |

## 优雅降级

系统在所有关键路径实现了多层降级：

- **Embedding**: DashScope API → sentence-transformers → TF-IDF（本地兜底）
- **向量检索**: Qdrant → SQLite FTS5 全文搜索
- **知识图谱**: Neo4j → 内存字典（功能子集）
- **记忆子系统**: 单个故障不影响其余类型，标记为 degraded 后自动跳过
- **LLM**: 网络失败自动重试，最终 fallback 为本地规则响应
- **沙箱**: bubblewrap/firejail → 纯 timeout + 资源限制

## Skills

v2 配套 `safe-refactor` skill（[SKILL.md](SKILL.md)）：

- 语义锚点补丁（`def:Foo.bar` / `class:Foo`），替代 old_string 匹配
- 重构前自动 `snapshot_create`，失败后 `snapshot_restore` 一键回滚
- idempotency key：重复执行同一重构是 no-op
- 副作用预算限制：单次重构最多 N 个文件编辑

## License

[MIT](LICENSE)
