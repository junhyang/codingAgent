<div align="center">

# Cognitive Coding Agent

**基于认知科学的智能编程助手 — 四维分离记忆架构 + Multi-Agent 编排**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

---

## 项目简介

独立设计并实现了具备深度认知能力的 AI Coding Agent，采用认知科学启发的**四维分离记忆架构**和 Multi-Agent 编排模式，解决大模型在长距离代码依赖和跨文件重构场景下的上下文遗忘问题。

### 核心亮点

- **四维记忆系统** — 工作记忆（TTL 自动清理）、情景记忆（SQLite + Qdrant 向量检索）、语义记忆（Neo4j 知识图谱 + 向量混合检索）、感知记忆（多模态分集合存储），四种记忆子系统通过统一评分机制实现跨记忆检索结果合并
- **Multi-Agent 编排** — Orchestrator + 8 种专业 SubAgent 的异步并行调度系统，基于 `asyncio.Queue` 消息传递实现工具隔离和上下文隔离，避免上下文爆炸
- **三种可切换推理范式** — ReAct（思考-行动-观察循环）、Plan-and-Solve（规划-执行）、Reflection（执行-反思-优化，默认），支持运行时动态切换
- **GSSC 上下文工程** — Gather-Select-Structure-Compress 四阶段管道，基于 tiktoken 精确控制 token 预算，确保 LLM 每次调用获得最优上下文
- **双接口交付** — FastAPI REST API（支持 SSE 流式响应）+ CLI 交互式 REPL，提供完整的对外服务能力
- **优雅降级** — Embedding 三层降级链（DashScope → sentence-transformers → TF-IDF）、记忆子系统故障隔离、Qdrant 不可用时回落 SQLite FTS5

## 系统架构

```
┌──────────────────────────────────────────────────────────────────┐
│                         Interface Layer                          │
│  ┌──────────────────┐              ┌────────────────────────┐   │
│  │  FastAPI Server   │              │      CLI REPL          │   │
│  │ /chat /ingest     │              │ --paradigm /clear /quit│   │
│  └────────┬─────────┘              └───────────┬────────────┘   │
├───────────┼────────────────────────────────────┼────────────────┤
│           ▼                                    ▼                │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                    Agent Engine                           │   │
│  └──────────────────────────┬───────────────────────────────┘   │
│                             ▼                                    │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                     Orchestrator                          │   │
│  │   Task Decomposition → Dispatcher → Reflection           │   │
│  └──────┬───────────────────────────────────────────────────┘   │
│         ▼                                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │           SubAgent Dispatcher (asyncio.Queue)             │   │
│  │   Wave 1: [analyzer]  →  Wave 2: [planner]               │   │
│  │   Wave 3: [coder]     →  Wave 4: [reviewer, tester] ∥    │   │
│  └──────────────────────────────────────────────────────────┘   │
│         ▼                                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │         SubAgents (Isolated Context & Tools)              │   │
│  │  Planner│Coder│Reviewer│Tester│Analyzer│Debugger│Exec│Res│   │
│  └──────────────────────────────────────────────────────────┘   │
├──────────────────────────────────────────────────────────────────┤
│                       Memory Layer                               │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐       │
│  │ Working  │ │ Episodic │ │ Semantic │ │  Perceptual  │       │
│  │ (Dict)   │ │(SQLite+Q)│ │(Neo4j+Q) │ │ (Multimodal) │       │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘       │
├──────────────────────────────────────────────────────────────────┤
│  Embedding: DashScope → LocalTransformer → TF-IDF (降级链)      │
├──────────────────────────────────────────────────────────────────┤
│  LLM: OpenAI / DeepSeek / Qwen / Kimi / Zhipu / Ollama / vLLM  │
└──────────────────────────────────────────────────────────────────┘
```

## 项目结构

```
coding-agent/
├── coding_agents/
│   ├── api/                          # FastAPI HTTP 接口层
│   │   ├── main.py                   # 应用入口 + lifespan 生命周期管理
│   │   ├── routes/
│   │   │   ├── chat.py               # POST /chat (SSE 流式对话)
│   │   │   ├── memory.py            # GET/POST /memory (记忆检索与存储)
│   │   │   ├── ingest.py            # POST /ingest (文档摄入)
│   │   │   └── health.py            # GET /health (健康检查)
│   │   └── schemas/
│   │       └── models.py            # Pydantic 请求/响应模型
│   ├── cli/                          # 命令行交互界面
│   │   ├── main.py                   # Click 入口 (--paradigm 选项)
│   │   └── repl.py                   # 交互式 REPL 循环
│   ├── context/                      # GSSC 上下文工程
│   │   └── builder.py               # Gather-Select-Structure-Compress 管道
│   ├── core/                         # 核心推理引擎
│   │   ├── engine.py                 # AgentEngine 中央执行引擎
│   │   ├── agents/                   # SubAgent 框架
│   │   │   ├── base.py              # BaseSubAgent / SubTask / SubAgentResult
│   │   │   ├── messages.py          # TaskMessage / ResultMessage 消息协议
│   │   │   ├── dispatcher.py        # SubAgentDispatcher (asyncio.Queue 并行调度)
│   │   │   ├── orchestrator.py      # Orchestrator (任务分解 + 路由 + 反思)
│   │   │   ├── planner.py           # PlannerAgent (规划，无工具)
│   │   │   ├── coder.py             # CoderAgent (read_file / write_file / list_directory)
│   │   │   ├── reviewer.py          # ReviewerAgent (read_file / list_directory)
│   │   │   ├── tester.py            # TesterAgent (read_file / execute_command)
│   │   │   ├── analyzer.py          # AnalyzerAgent (read_file / search_code / list_directory)
│   │   │   ├── debugger.py          # DebuggerAgent (read_file / search_code / execute_command)
│   │   │   ├── executor.py          # ExecutorAgent (execute_command / read_file)
│   │   │   └── researcher.py        # ResearcherAgent (search_code / read_file / list_directory)
│   │   ├── paradigms/               # 推理范式
│   │   │   ├── base.py              # BaseParadim ABC / ParadigmResult
│   │   │   ├── react.py             # ReAct (Thought → Action → Observation 循环)
│   │   │   ├── plan_and_solve.py    # Plan-and-Solve (规划 → 执行)
│   │   │   └── reflection.py        # Reflection (执行 → 反思 → 优化，默认)
│   │   └── actions/                  # 工具动作系统 (9 个 Action)
│   │       ├── base.py              # BaseAction / ActionSchema / ActionResult
│   │       ├── registry.py          # ActionRegistry (工具注册表 + 依赖注入)
│   │       ├── read_file.py         # 读取文件
│   │       ├── write_file.py        # 全量写入文件
│   │       ├── edit_file.py         # 精确搜索/替换编辑 (安全局部修改)
│   │       ├── execute_command.py   # 执行命令 (安全沙箱 + 交互检测)
│   │       ├── search_code.py       # 正则代码搜索
│   │       ├── grep_action.py       # 内容模式搜索 (file:line:content 格式)
│   │       ├── glob_action.py       # 文件名模式匹配查找
│   │       ├── list_directory.py    # 列出目录
│   │       └── ask_user.py          # 人机交互确认 (破坏性操作前的安全关口)
│   ├── llm/                          # LLM 客户端抽象
│   │   └── client.py               # 多 Provider 异步客户端 (OpenAI SDK)
│   └── memory/                       # 四维分离记忆系统
│       ├── base.py                   # MemoryItem / BaseMemory / ScoringMixin
│       ├── manager.py               # MemoryManager (统一跨记忆协调器)
│       ├── embedding.py             # EmbeddingService (三级降级链)
│       ├── factory.py               # create_memory_manager / create_memory_system 工厂
│       ├── types/
│       │   ├── working.py           # WorkingMemory (TTL 自动清理，纯内存)
│       │   ├── episodic.py          # EpisodicMemory (SQLite FTS5 + Qdrant 向量)
│       │   ├── semantic.py          # SemanticMemory (Neo4j 知识图谱 + Qdrant 向量混合检索)
│       │   └── perceptual.py        # PerceptualMemory (多模态分集合存储)
│       ├── storage/
│       │   ├── document_store.py    # SQLiteDocumentStore (aiosqlite + FTS5)
│       │   ├── qdrant_store.py      # QdrantVectorStore (异步 Qdrant 客户端)
│       │   └── neo4j_store.py       # Neo4jGraphStore (异步 Neo4j 驱动)
│       └── rag/
│           ├── document.py          # DocumentProcessor (多格式解析 + 分块)
│           └── pipeline.py           # RAGPipeline (摄入 + 多策略检索)
├── tests/                            # 测试套件
│   ├── unit/                         # 单元测试 (mock 外部服务)
│   ├── properties/                   # 属性测试 (Hypothesis)
│   └── integration/                  # 集成测试 (Docker 真实服务)
├── docker-compose.yml                # Qdrant + Neo4j 本地编排
├── pyproject.toml                    # 项目配置和依赖管理
├── .env.example                      # 环境变量模板
└── LICENSE                           # MIT License
```

## 快速开始

### 1. 环境准备

```bash
# 克隆项目
git clone https://github.com/Guo-jixiang/cognitive-coding-agent.git
cd cognitive-coding-agent

# 创建 conda 环境
conda create -n coding_agent python=3.12 -y
conda activate coding_agent

# 安装依赖
pip install -e ".[dev]"
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入你的 API Key 和服务配置
```

`.env` 关键配置项：

```env
# LLM Provider (按需选择)
LLM_API_KEY=your-api-key
LLM_MODEL_ID=your-model-name
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_TIMEOUT=60

# Embedding 配置
DASHSCOPE_API_KEY=your-dashscope-key
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DASHSCOPE_MODEL=text-embedding-v3

# 持久化存储 (可选，不启用则自动降级为纯内存模式)
QDRANT_HOST=localhost
QDRANT_PORT=6333
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=coding-agent-password
```

### 3. 启动存储服务（可选）

```bash
docker-compose up -d
```

不启动 Docker 时，系统会自动降级：Qdrant/Neo4j 不可用时回落到 SQLite + TF-IDF，确保核心功能不受影响。

### 4. 启动 CLI

```bash
python -m coding_agents.cli.main --paradigm reflection
```

### 5. 启动 FastAPI 服务

```bash
uvicorn coding_agents.api.main:app --reload --port 8000
```

启动后可访问 `http://localhost:8000/docs` 查看交互式 API 文档。

## CLI 使用示例

```
🧠 Cognitive Coding Agent REPL
   Paradigm: reflection | Type /quit to exit

You> 帮我写一个快速排序函数
  Thinking...
  [Plan] Decomposed into 3 sub-tasks: [analyzer], [coder], [reviewer]
  [Observation] [analyzer] ✓: 分析了项目结构
  [Observation] [coder] ✓: 编写了快速排序实现
  [Observation] [reviewer] ✓: 代码审查通过
  [Reflection] Synthesized final answer from sub-agent results.

Agent> 已为你编写了快速排序函数...

You> /paradigm react
  ✓ Paradigm switched to: react

You> /memory
  Memory Statistics:
    working: active
    episodic: active

You> /clear
  ✓ Conversation history cleared.

You> /quit
  Goodbye!
```

## API 使用示例

```bash
# 对话
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "写一个冒泡排序", "paradigm": "reflection"}'

# 流式对话 (SSE)
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "解释递归", "stream": true}'

# 搜索记忆
curl "http://localhost:8000/memory/search?query=排序算法&top_k=5"

# 存储记忆
curl -X POST http://localhost:8000/memory/store \
  -H "Content-Type: application/json" \
  -d '{"content": "用户偏好Python", "memory_type": "episodic", "importance": 0.8}'

# 摄入文档到 RAG
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"file_path": "./README.md", "chunk_size": 1000}'

# 健康检查
curl http://localhost:8000/health

# 交互式 API 文档
# 浏览器打开: http://localhost:8000/docs
```

## SubAgent 工具权限

| SubAgent | 允许的工具 | 职责 |
|----------|-----------|------|
| Planner | _(无)_ | 任务规划和分解 |
| Coder | read_file, write_file, **edit_file**, list_directory, **glob**, **grep** | 代码编写和精确修改 |
| Reviewer | read_file, list_directory, **glob**, **grep** | 代码审查与反馈 |
| Tester | read_file, execute_command, **glob**, **grep** | 运行测试 |
| Analyzer | read_file, search_code, list_directory, **glob**, **grep** | 代码结构分析 |
| Debugger | read_file, search_code, execute_command, **glob**, **grep** | 问题排查与定位 |
| Executor | execute_command, read_file, list_directory, **glob** | 命令执行 |
| Researcher | search_code, read_file, list_directory, **glob**, **grep** | 代码库检索 |

每个 SubAgent 拥有**独立的工具注册表和消息上下文**，通过 `asyncio.Queue` 消息传递实现隔离，避免单个 Agent 的上下文污染影响其他 Agent。

### 工具调用架构

工具调用系统采用 **OpenAI Function Calling 原生协议**（而非提示词 JSON 解析），确保 LLM 返回结构化的工具调用请求：

```
用户请求 → Orchestrator 分解任务 → SubAgent(ReAct循环) → LLM 返回 tool_calls
                                                          ↓
                                              ActionRegistry 查找并执行
                                                          ↓
                                              Observation 回传 LLM 继续推理
```

关键设计决策：
- **edit_file > write_file**: 对已有文件的修改优先使用精确搜索/替换，避免全量覆写导致意外丢失
- **execute_command 安全沙箱**: 拦截危险命令（`rm -rf /` 等）、检测交互式命令（`vim`/`python` 等）防止挂起、输出大小限制（1MB）
- **ask_user 人机交互**: Agent 可在执行破坏性操作前暂停并向用户确认

## 记忆系统评分公式

| 记忆类型 | 评分公式 | 存储后端 |
|----------|---------|---------|
| Working | `(tfidf_sim × time_decay) × (0.8 + importance × 0.4)` | Python dict (内存) |
| Episodic | `(vec_sim × 0.8 + time × 0.2) × (0.8 + importance × 0.4)` | SQLite FTS5 + Qdrant |
| Semantic | `(vec_sim × 0.7 + graph_sim × 0.3) × (0.8 + importance × 0.4)` | Neo4j + Qdrant |
| Perceptual | `(vec_sim × 0.8 + time × 0.2) × (0.8 + importance × 0.4)` | SQLite + Qdrant |

- 时间衰减函数: `exp(-ln(2)/86400 × elapsed_seconds)` → 24 小时衰减 50%
- Qdrant 不可用时，Episodic/Semantic/Perceptual 自动回落到各自的本地检索方案
- Embedding 降级链: DashScope API → sentence-transformers → TF-IDF

## CLI 特殊命令

| 命令 | 说明 |
|------|------|
| `/paradigm <name>` | 切换推理范式: `react` / `plan_and_solve` / `reflection` |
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

# 集成测试 (需要 Docker 服务运行)
docker-compose up -d
pytest tests/integration/ -v -m integration
```

## 技术栈

| 层级 | 技术 |
|------|------|
| 语言 | Python 3.12+ |
| LLM SDK | OpenAI (AsyncOpenAI)，支持 10+ Provider 自动检测 |
| 向量数据库 | Qdrant |
| 图数据库 | Neo4j |
| 文档存储 | SQLite (aiosqlite + FTS5) |
| Embedding | DashScope / sentence-transformers / TF-IDF 三级降级 |
| Web 框架 | FastAPI + Uvicorn + SSE-Starlette |
| CLI | Click |
| 上下文控制 | tiktoken (cl100k_base) |
| 测试 | pytest + pytest-asyncio + Hypothesis |
| 类型检查 | mypy (strict mode) |
| 代码风格 | Ruff |

## License

[MIT](LICENSE)