# Cognitive Coding Agent v2 — 架构改造方案

> **目标**：把现版本（`Orchestrator + 8 固定 SubAgent + 9 个 Action + 4 类记忆`）改造成一套**完全不同的设计**，重点解决三个问题：
>
> 1. **任务分解太线性**——`SubTask(depends_on=[int])` 只能表达"先后"，不能表达"分支 / 条件门 / 数据流 / 重试降级 / 成本预算"
> 2. **工具调用太脆**——`edit_file` 用 `old_string` 字符串匹配，多文件重构几乎一定断；`execute_command` 没有沙箱 / 预算 / 后台运行能力；没有 `快照 / 回滚` 机制
> 3. **没有可观测性**——任务跑完只看到最终答案，看不到工具调用链、成本、副作用、回放路径
>
> 这份文档是**怎么改**的路线图，不是从零开始造一个新项目。代码层面我会标注"对应原文件 / 替换为 X / 新增 Y"，方便直接落地。

---

## 0. 一图概览

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                        NEW: Cognitive Coding Agent v2                         │
│                                                                                │
│   ┌────────────┐   ┌────────────┐   ┌────────────┐   ┌────────────┐          │
│   │ /chat (SSE)│   │   /plan    │   │  /tools/*  │   │  /traces/* │          │
│   └─────┬──────┘   └─────┬──────┘   └─────┬──────┘   └─────┬──────┘          │
│         └────────────────┴─────────────────┴────────────────┘                │
│                                  ▼                                            │
│   ┌────────────────────────────────────────────────────────────────────┐     │
│   │  Plan DAG Scheduler (NEW: replaces SubAgentDispatcher)            │     │
│   │  - typed steps (research/plan/code/test/review/gate/ask_user)     │     │
│   │  - explicit data flow on edges                                    │     │
│   │  - cost budget, retry policy, parallel groups                     │     │
│   │  - user-approval gates                                            │     │
│   └────────────────────────────┬───────────────────────────────────────┘     │
│                                ▼                                              │
│   ┌────────────────────────────────────────────────────────────────────┐     │
│   │  Reasoner Pool (NEW: replaces 8 hard-coded SubAgents)             │     │
│   │  - capability-based routing (publishes "needs tools {X, Y, Z}")   │     │
│   │  - isolated context per step (not per SubAgent class)             │     │
│   │  - supports ToT, Adversarial Verification, Self-Consistency       │     │
│   └────────────────────────────┬───────────────────────────────────────┘     │
│                                ▼                                              │
│   ┌────────────────────────────────────────────────────────────────────┐     │
│   │  Tool Hub (NEW: replaces 9 hard-coded actions)                    │     │
│   │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐│     │
│   │  │ fs.*     │ │ search.* │ │ shell.*  │ │ git.*    │ │ llm.*    ││     │
│   │  │ 13 tools │ │ 5 tools  │ │ 6 tools  │ │ 8 tools  │ │ 3 tools  ││     │
│   │  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘│     │
│   │  - semantic-anchored patches (replaces old edit_file)             │     │
│   │  - snapshot/restore (NEW)                                        │     │
│   │  - background/persistent tasks (NEW)                             │     │
│   │  - side-effect budget + permission tiers (NEW)                   │     │
│   │  - idempotency keys (NEW)                                        │     │
│   └────────────────────────────────────────────────────────────────────┘     │
│                                ▼                                              │
│   ┌────────────────────────────────────────────────────────────────────┐     │
│   │  Memory v2 (UPGRADED: replaces 4 standalone types)                │     │
│   │  - hybrid BM25 + vector search (replaces vector-only)            │     │
│   │  - RDF-style knowledge graph (replaces flat Neo4j nodes)         │     │
│   │  - session checkpoints with replay (NEW)                         │     │
│   │  - personal-style profile (NEW)                                  │     │
│   │  - background compaction (NEW)                                   │     │
│   └────────────────────────────────────────────────────────────────────┘     │
│                                                                                │
│   ┌────────────────────────────────────────────────────────────────────┐     │
│   │  Cross-cutting (NEW)                                              │     │
│   │  - OpenTelemetry trace export                                    │     │
│   │  - cost tracker (USD per session / per step)                      │     │
│   │  - audit log (every tool call recorded, replayable)              │     │
│   │  - policy engine (declarative deny / require-approval rules)     │     │
│   └────────────────────────────────────────────────────────────────────┘     │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 1. 核心抽象：5 个改造支柱

| 支柱 | 原版抽象 | v2 抽象 | 关键变化 |
|------|---------|---------|---------|
| **P1 任务分解** | `SubTask(agent_type, depends_on=[int])` | `PlanDAG(typed steps, data flow, cost budget)` | 不再"先做什么后做什么"，而是"做什么、用什么数据、谁批准、多少钱" |
| **P2 调度模型** | 8 个写死的 `*Agent` 类 | `Reasoner` 池 + 能力路由 | 不再有"coder / tester / reviewer"，只有"一个能写代码的 Reasoner"，按 `capability_required` 路由 |
| **P3 工具系统** | 9 个独立 `Action` 类 | Tool Hub（MCP 风格） | 工具按命名空间分组（`fs.*`, `git.*`, `search.*`），有版本、有 schema、有副作用声明 |
| **P4 推理范式** | ReAct / Plan-and-Solve / Reflection | + Tree-of-Thought / Adversarial Verification / Self-Consistency | 新增可并行的范式，不只是"循环" |
| **P5 可观测性** | 只有最终 `reasoning_trace` | OpenTelemetry + 成本 + 审计 + 回放 | 跑完一个任务可以"重放到第 N 步用别的模型重跑" |

下面逐支柱讲怎么改。

---

## 2. P1 — 任务分解：Plan DAG 取代线性 SubTask 列表

### 2.1 现状问题

原版 `Orchestrator._decompose_task`（`coding_agents/core/agents/orchestrator.py`）让 LLM 输出一段 JSON：

```json
[
  {"description": "...", "agent_type": "analyzer", "depends_on": []},
  {"description": "...", "agent_type": "coder", "depends_on": [0]}
]
```

这种"列表 + 索引依赖"有四个根本问题：

1. **不能表达数据流**——步骤 B 依赖步骤 A 的"输出中的某个字段"还是"全部输出"？根本分不清
2. **没有条件分支**——A 失败要不要继续？测试红了要不要重写代码？没有 `gate`
3. **没有成本控制**——一个长任务可能花掉 $5，没有 budget 概念
4. **没有用户审批**——所有步骤自动跑，破坏性操作（删文件、跑测试）没有 gate

### 2.2 新设计：PlanDAG

```python
# coding_agents/core/plan/dag.py (NEW)
from dataclasses import dataclass
from enum import Enum
from typing import Literal

class StepKind(str, Enum):
    RESEARCH = "research"        # 只读：收集信息
    PLAN = "plan"                # 纯推理：产出一个子方案
    CODE = "code"                # 变更：编辑文件
    TEST = "test"                # 跑测试
    REVIEW = "review"            # 评审代码（只读 + 反馈）
    OBSERVE = "observe"          # 读环境（git status, file diff）
    ASK_USER = "ask_user"        # 暂停，向用户问
    GATE = "gate"                # 布尔谓词，决定下游是否执行

@dataclass
class PlanStep:
    id: str
    kind: StepKind
    title: str
    description: str
    inputs: dict[str, str]              # slot_name → "step_id.output_field"
    outputs: list[str]                  # 该步骤产出的 slot 名
    capabilities: list[str]             # 所需能力（"fs.write", "shell.run"）
    cost_estimate_usd: float
    max_retries: int = 2
    backoff: Literal["exponential", "linear", "none"] = "exponential"
    fallback_to: str | None = None      # 永久失败时调用的 step
    parallel_group: str | None = None   # 同 group 内并行
    gate_predicate: str | None = None   # 仅 GATE 用，Python 表达式
    user_approval_required: bool = False

@dataclass
class PlanDAG:
    goal: str
    steps: list[PlanStep]
    edges: list[tuple[str, str, str]]   # (from_id, to_id, slot_name)
    budget_usd: float
    estimated_runtime_s: float
    risks: list[str]
    approval_required: bool = False
    fingerprint: str                    # 用于增量复用
```

### 2.3 关键改造点

| 原文件 | 改造 |
|--------|------|
| `core/agents/orchestrator.py`（`_decompose_task`） | 删除 JSON-decompose 的 hard-coded 8 类，改成产出 `PlanDAG` |
| `core/agents/orchestrator.py`（`_parse_subtasks_json`） | 替换为 `plan_dag_validator.validate(dag)`：查环、查未满足的 input、查 budget |
| `core/agents/dispatcher.py`（`SubAgentDispatcher.dispatch`） | 替换为 `PlanDAGScheduler.execute(dag)`：按 `parallel_group` 并发、按 `gate_predicate` 短路、按 `cost_estimate_usd` 累加预算 |
| `core/agents/base.py`（`AGENT_MAP` 8 个固定类） | 替换为 `ReasonerRegistry`（见 P2） |
| `core/paradigms/react.py` | 保留为 `Reasoner` 的默认执行循环（不是替换） |

### 2.4 一个真实例子

用户说："在我的 FastAPI 项目加一个 `/webhook` 端点，要签名验证。"

**原版产出**（典型）：
```json
[
  {"description": "分析项目", "agent_type": "analyzer", "depends_on": []},
  {"description": "读 webhook 文档", "agent_type": "researcher", "depends_on": []},
  {"description": "实现", "agent_type": "coder", "depends_on": [0, 1]},
  {"description": "测试", "agent_type": "tester", "depends_on": [2]},
  {"description": "review", "agent_type": "reviewer", "depends_on": [2]}
]
```

**v2 产出**（Plan DAG）：
```python
PlanDAG(
    goal="Add POST /webhook with signature verification",
    budget_usd=0.5,
    steps=[
        PlanStep(id="s1", kind=RESEARCH, title="Survey existing API",
                 capabilities=["fs.read_file", "search.grep"],
                 outputs=["existing_routes", "auth_pattern"]),
        PlanStep(id="s2", kind=RESEARCH, title="Read webhook provider spec",
                 capabilities=["web.fetch"],
                 outputs=["webhook_contract"]),
        PlanStep(id="s3", kind=PLAN, title="Design endpoint",
                 inputs={"existing_routes": "s1.existing_routes",
                         "auth_pattern": "s1.auth_pattern",
                         "webhook_contract": "s2.webhook_contract"},
                 capabilities=["llm.call"],
                 outputs=["endpoint_design"]),
        PlanStep(id="s4", kind=CODE, title="Implement endpoint",
                 inputs={"endpoint_design": "s3.endpoint_design"},
                 capabilities=["fs.write_file"],
                 user_approval_required=True),
        PlanStep(id="s5", kind=CODE, title="Add signature verification",
                 parallel_group="code",
                 capabilities=["fs.write_file"]),
        PlanStep(id="s6", kind=TEST, title="Write unit tests",
                 parallel_group="code",
                 capabilities=["fs.write_file", "shell.run"]),
        PlanStep(id="g1", kind=GATE, title="All tests pass?",
                 inputs={"test_results": "s7.test_results"},
                 gate_predicate="all(r.passed for r in s7.test_results)"),
        PlanStep(id="s7", kind=REVIEW, title="Self-review",
                 capabilities=["llm.call"]),
    ],
    edges=[
        ("s1", "s3", "existing_routes"), ("s1", "s3", "auth_pattern"),
        ("s2", "s3", "webhook_contract"), ("s3", "s4", "endpoint_design"),
        ("s4", "s5", "files_modified"), ("s4", "s6", "files_modified"),
        ("s6", "s7", "test_files"), ("s7", "g1", "test_results"),
    ],
)
```

差异：能看到每个步骤的**花费估算**、**需要的工具能力**、**是否需要用户确认**、**并行组**、**失败重试策略**。

### 2.5 落地：3 个新增模块

```
coding_agents/core/plan/
├── __init__.py
├── dag.py            # PlanStep, PlanDAG, StepKind 定义
├── validator.py      # validate_no_cycles / validate_inputs_satisfied / validate_within_budget
├── scheduler.py      # PlanDAGScheduler.execute（按 topological order + parallel groups）
├── visualizer.py     # render_mermaid(dag) / render_json(dag)
└── templates/        # 常用模板（"加 endpoint" / "修 bug" / "加测试" / "重构 X 为 Y"）
    ├── add_endpoint.yaml
    ├── fix_bug.yaml
    └── add_tests.yaml
```

---

## 3. P2 — Reasoner 池：8 个固定 SubAgent → 能力路由

### 3.1 现状问题

`core/agents/` 里有 8 个**写死的** SubAgent：`AnalyzerAgent`, `CoderAgent`, `ReviewerAgent`, `TesterAgent`, `DebuggerAgent`, `ExecutorAgent`, `ResearcherAgent`, `PlannerAgent`。

每个都有自己的 `DEFAULT_CONFIG.allowed_tools`。问题：

1. **"能改文件"和"能跑命令"是两个独立权限维度**，但被绑死成 8 个 class
2. **新增一种 SubAgent 要写新文件**——加个 "DatabaseAgent" 要新加一个 class
3. **能力组合的笛卡尔积要写很多 class**——"能读 + 能 grep + 能跑测试"和"能读 + 能 grep"是不同 class

### 3.2 新设计：Reasoner 池

```python
# coding_agents/core/reasoner/base.py (NEW)
@dataclass
class ReasonerCapabilities:
    can_read_files: bool = False
    can_write_files: bool = False
    can_execute_commands: bool = False
    can_search_code: bool = False
    can_use_network: bool = False
    can_modify_git: bool = False
    max_context_tokens: int = 8000
    allowed_paths: list[str] = field(default_factory=list)  # glob 限制
    denied_paths: list[str] = field(default_factory=list)

@dataclass
class ReasonerSpec:
    name: str                          # "general", "code-writer", "test-runner" ...
    capabilities: ReasonerCapabilities
    system_prompt_template: str
    default_paradigm: str              # "react" / "tot" / "adversarial" / ...

class Reasoner(ABC):
    """执行一个 step 的最小单元。context 完全隔离。"""

    def __init__(self, spec: ReasonerSpec, llm: LLMClient, tool_hub: ToolHub):
        self.spec = spec
        self.llm = llm
        self.tools = tool_hub.bind(spec.capabilities)

    @abstractmethod
    async def execute(self, step: PlanStep, context: dict) -> StepResult: ...


class ReasonerRegistry:
    """能力 → Reasoner 的注册表。"""

    def __init__(self):
        self._registry: dict[str, Reasoner] = {}

    def register(self, name: str, reasoner: Reasoner) -> None: ...

    def find_for_step(self, step: PlanStep) -> Reasoner:
        """找一个能完成 step 的 Reasoner。
        匹配规则：step.capabilities ⊆ reasoner.capabilities
        """
        for r in self._registry.values():
            if step.capabilities.issubset(r.spec.capabilities):
                return r
        raise NoReasonerError(f"No reasoner can satisfy {step.capabilities}")


# 默认注册
def default_registry(tool_hub: ToolHub, llm: LLMClient) -> ReasonerRegistry:
    reg = ReasonerRegistry()
    reg.register("researcher", ResearcherReasoner(tool_hub, llm))
    reg.register("code-writer", CodeWriterReasoner(tool_hub, llm))
    reg.register("test-runner", TestRunnerReasoner(tool_hub, llm))
    reg.register("reviewer", ReviewerReasoner(tool_hub, llm))
    reg.register("general", GeneralReasoner(tool_hub, llm))  # fallback
    return reg
```

### 3.3 关键改造点

| 原文件 | 改造 |
|--------|------|
| `core/agents/coder.py` 等 8 个文件 | **删除**，替换为单一 `CodeWriterReasoner(spec=...)` 模式 |
| `core/agents/base.py`（`BaseSubAgent`, `SubAgentConfig`） | 保留为兼容层；新代码用 `Reasoner` |
| `core/agents/dispatcher.py`（`AGENT_MAP`） | 替换为 `ReasonerRegistry.find_for_step` |
| `core/agents/messages.py`（`TaskMessage`, `ResultMessage`） | 替换为 `PlanStep` + `StepResult` |
| `core/agents/messages.py`（slots=True, frozen=True） | 沿用，扩展 `StepResult.metadata: dict` |

### 3.4 5 个内置 Reasoner（替换原 8 个）

| v1 SubAgent | v2 Reasoner | 能力集 |
|-------------|------------|--------|
| PlannerAgent | (消失) — Plan DAG 由专门的 Planner 模块生成 | — |
| CoderAgent | `CodeWriterReasoner` | read + write + edit + search |
| ReviewerAgent | `ReviewerReasoner` | read + search（**只读**） |
| TesterAgent | `TestRunnerReasoner` | read + shell（限定子命令）+ search |
| AnalyzerAgent | `ResearcherReasoner` | read + search |
| DebuggerAgent | (删除) — 由 `debug-incident` skill 覆盖 | — |
| ExecutorAgent | (合并入 TestRunnerReasoner) | — |
| ResearcherAgent | `ResearcherReasoner` | read + search |
| (新增) | `GeneralReasoner` | 所有权限，仅作 fallback（带警告） |

### 3.5 Reasoner 的核心执行循环

```python
# coding_agents/core/reasoner/executor.py (NEW)
class ReasonerExecutor:
    """执行一个 PlanStep 的核心循环。"""

    def __init__(self, reasoner: Reasoner, paradigm: str):
        self.reasoner = reasoner
        self.paradigm = paradigm  # "react" | "tot" | "adversarial"

    async def execute(self, step: PlanStep, inputs: dict) -> StepResult:
        # 1. 准备 system prompt（模板 + 能力声明 + 当前 step 上下文）
        # 2. 准备 tools（只 bind 这个 step 需要的能力）
        # 3. 根据 paradigm 选择执行循环：
        #    - "react" → 标准 ReAct（用现有 react.py）
        #    - "tot" → 生成 K 个候选路径，选最优
        #    - "adversarial" → 生成方案 + 攻击者批判 + 修复
        # 4. 返回 StepResult(answer, files_modified, cost_usd, trace)
        ...
```

---

## 4. P3 — 工具系统：Tool Hub（MCP 风格）取代 9 个 Action

### 4.1 现状问题

`core/actions/` 下 9 个文件：`read_file`, `write_file`, `edit_file`, `execute_command`, `search_code`, `grep_action`, `glob_action`, `list_directory`, `ask_user`。

问题：

1. **没有版本**——改了 schema 就是 breaking change
2. **没有副作用分级**——`ask_user` 和 `rm -rf` 都被注册成普通 action
3. **没有 namespace**——`grep_action` 和 `search_code` 名字含义重叠
4. **`edit_file` 用 `old_string` 字符串匹配**——多文件重构（rename class）几乎一定断
5. **`execute_command` 没有沙箱 / 预算**——agent 可以无限跑命令
6. **没有后台任务**——`pytest` 跑 5 分钟是 blocking
7. **没有 snapshot / rollback**——改坏了只能靠 git

### 4.2 新设计：Tool Hub

```python
# coding_agents/core/toolhub/base.py (NEW)
@dataclass
class ToolVersion:
    major: int
    minor: int

@dataclass
class ToolSchema:
    name: str                         # "fs.write_file"
    version: ToolVersion
    description: str
    parameters: dict                  # JSON schema
    side_effect: Literal["none", "read", "write", "destructive"]
    idempotent: bool
    requires_approval: bool
    budget_cost: int                  # 1-100，影响 side_effect budget

@dataclass
class ToolResult:
    success: bool
    output: Any
    error: str | None = None
    side_effects: list[SideEffect] = field(default_factory=list)
    duration_ms: int = 0

@dataclass
class SideEffect:
    kind: Literal["file_write", "file_delete", "command_run", "network_call", "git_op"]
    target: str
    before_hash: str | None           # 用于 rollback
    after_hash: str | None
    reversible: bool

class Tool(ABC):
    @property
    @abstractmethod
    def schema(self) -> ToolSchema: ...

    @abstractmethod
    async def execute(self, params: dict, context: ToolContext) -> ToolResult: ...


class ToolHub:
    """工具中心：按 namespace 管理工具，提供能力路由。"""

    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._by_capability: dict[str, set[str]] = defaultdict(set)

    def register(self, tool: Tool) -> None:
        self._tools[tool.schema.name] = tool
        for cap in tool.schema.capabilities:
            self._by_capability[cap].add(tool.schema.name)

    def list_for_capabilities(self, capabilities: list[str]) -> list[ToolSchema]:
        """返回满足指定能力的工具 schemas。"""
        names = set()
        for cap in capabilities:
            names.update(self._by_capability.get(cap, []))
        return [self._tools[n].schema for n in names]
```

### 4.3 5 个 namespace（替换原 9 个扁平 action）

| Namespace | 工具 | 替换原 |
|-----------|------|--------|
| **fs.*** | `fs.read_file`, `fs.read_range`, `fs.write_file`, `fs.edit_semantic`, `fs.apply_patch`, `fs.glob`, `fs.list_dir`, `fs.mkdir`, `fs.delete`, `fs.stat`, `fs.walk`, `fs.snapshot_create`, `fs.snapshot_restore` | `read_file`, `write_file`, `edit_file`, `list_directory`, `glob_action` + **新增** |
| **search.*** | `search.regex`, `search.ripgrep`, `search.semantic`, `search.symbol`, `search.callers` | `grep_action`, `search_code` + **新增**（semantic 检索） |
| **shell.*** | `shell.run` (沙箱), `shell.run_async` (后台), `shell.poll`, `shell.kill`, `shell.list_processes`, `shell.read_output` | `execute_command`（重写） + **新增** |
| **git.*** | `git.status`, `git.diff`, `git.log`, `git.blame`, `git.show`, `git.stash`, `git.apply`, `git.commit` | **新增** |
| **llm.*** | `llm.call`, `llm.embed`, `llm.stream` | **新增**（统一 LLM 接口） |
| **ui.*** | `ui.ask_user`, `ui.confirm_destructive`, `ui.show_diff` | `ask_user`（重写） + **新增** |

合计 **34 个工具**（vs 原 9 个），但通过 namespace 清晰分组，按能力路由。

### 4.4 关键新工具（重点讲 3 个）

#### 4.4.1 `fs.apply_patch` — 取代 `edit_file`

**原版 `edit_file` 的问题**（`core/actions/edit_file.py`）：
- 用 `old_string` 字符串匹配，多文件重构时 `old_string` 重复多次会 fail
- 没有语义锚点，缩进变了就 fail
- 一次只能改一个文件

**新版 `fs.apply_patch`**：
```python
@dataclass
class Patch:
    file: str
    anchor: str                       # "def:Foo.bar" / "class:Foo" / "import:foo.bar" / "line:42"
    before_hint: str | None           # 模糊匹配时的备选
    after: str
    idempotency_key: str              # hash(file + anchor + before_hash)

class ApplyPatchTool(Tool):
    schema = ToolSchema(
        name="fs.apply_patch",
        version=ToolVersion(1, 0),
        side_effect="write",
        idempotent=True,
        budget_cost=5,
    )

    async def execute(self, params: dict, ctx: ToolContext) -> ToolResult:
        # 1. 用 tree-sitter / ast 解析文件
        # 2. 找到 anchor 对应的 AST node
        # 3. 检查 idempotency_key：已应用过则 skip
        # 4. 替换 node，保持缩进一致
        # 5. 写回，记录 side_effect 用于 rollback
        # 6. 返回新内容 + diff
        ...
```

**支持的 anchor 类型**：
- `def:ClassName.method_name` — Python 函数
- `class:Foo` — 类定义
- `import:foo.bar` — 导入语句
- `line:42` — 第 42 行（不推荐，脆）
- `regex:^def test_` — 正则锚定

#### 4.4.2 `fs.snapshot_*` — 文件系统快照与回滚

```python
class SnapshotCreateTool(Tool):
    schema = ToolSchema(name="fs.snapshot_create", side_effect="none", idempotent=True, budget_cost=10)

    async def execute(self, params, ctx):
        snapshot_id = f"snap_{uuid4().hex[:8]}"
        # 1. 记录 path → content_hash
        # 2. 持久化到 .cognitive_snapshots/<id>/
        # 3. 关联到当前 session
        return ToolResult(success=True, output={"id": snapshot_id, "files": [...]})

class SnapshotRestoreTool(Tool):
    schema = ToolSchema(name="fs.snapshot_restore", side_effect="write", idempotent=True,
                        requires_approval=True, budget_cost=20)

    async def execute(self, params, ctx):
        # 1. 读 snapshot 内容
        # 2. 写入原文件位置
        # 3. 返回被恢复的文件列表
        ...
```

**用法**（在 skill / reasoner 中）：
```python
snap = await tool("fs.snapshot_create", {"include": ["src/", "tests/"]})
# ... 执行一堆 fs.apply_patch / shell.run ...
if tests_failed:
    await tool("fs.snapshot_restore", {"id": snap["id"]})
```

#### 4.4.3 `shell.run` + `shell.run_async` — 沙箱 + 后台

**原版 `execute_command` 的问题**（`core/actions/execute_command.py`）：
- 只在黑名单里查危险命令
- 没有 syscall 级别的隔离
- 没有资源限制（CPU / 内存 / 时间）
- 长任务会卡住 agent
- 没有输出流

**新版**：
```python
@dataclass
class ShellRunParams:
    command: str
    cwd: str | None = None
    timeout_s: int = 60
    max_memory_mb: int = 512
    max_cpu_pct: int = 50
    allow_network: bool = False        # 沙箱默认断网
    working_in_background: bool = False  # 后台运行

class ShellRunTool(Tool):
    """用 bubblewrap / firejail 做沙箱；后台任务返回 process_id。"""
    async def execute(self, params, ctx):
        if params.working_in_background:
            # 启动后台任务，返回 process_id
            proc = await start_sandboxed_subprocess(...)
            self._bg_tasks[proc.id] = proc
            return ToolResult(success=True, output={"process_id": proc.id})
        else:
            # 前台执行（带超时 + 资源限制）
            ...
```

**`shell.poll` / `shell.read_output`**：查后台任务状态 / 读部分输出。

### 4.5 Side-Effect Budget（新增）

每个 session 有一个 `SideEffectBudget`：

```python
@dataclass
class SideEffectBudget:
    file_writes: int = 50
    file_deletes: int = 5
    command_runs: int = 30
    background_processes: int = 3
    network_calls: int = 20
    git_pushes: int = 0                # 0 = 完全禁止

# 每个 tool 的 schema 里有 budget_cost，session 累加超了就拒绝
```

可以按用户角色配置：
- **read-only agent**（reviewer）—— 所有 write 工具不挂载
- **local developer** —— 默认 budget
- **CI bot** —— 禁用 `git push`、禁止 `shell.run(allow_network=True)`
- **autonomous agent** —— 更高的 budget，但需要 user approval 升级

### 4.6 关键改造点

| 原文件 | 改造 |
|--------|------|
| `core/actions/registry.py` | 保留为兼容层；新代码用 `ToolHub` |
| `core/actions/base.py` | `BaseAction` → `Tool` 抽象（向上兼容） |
| `core/actions/edit_file.py` | 替换为 `tools/fs/apply_patch.py`（用 tree-sitter） |
| `core/actions/execute_command.py` | 替换为 `tools/shell/run.py`（用 bubblewrap + 资源限制） |
| `core/actions/read_file.py` 等 | 移到 `tools/fs/` namespace |
| `core/actions/registry.py`（`AGENT_MAP` 里的 8 个） | 替换为 `ToolHub.list_for_capabilities(step.capabilities)` |

---

## 5. P4 — 推理范式：3 个新范式

### 5.1 原版 3 个范式

- `react.py`（`_MAX_ITERATIONS = 20`）— 思考-行动-观察循环
- `plan_and_solve.py` — 规划再执行
- `reflection.py`（`_MAX_REFLECTION_ITERATIONS = 3`）— 执行-反思-优化（默认）

### 5.2 新增 3 个范式

#### 5.2.1 Tree-of-Thought（ToT）

适用：需要尝试多种解法的设计类问题（"这个 API 怎么设计更好"）。

```python
class TreeOfThoughtParadigm(BaseParadigm):
    """生成 K 个候选方案 → 评分 → 选 top-N → 展开 → 重复 → 选最优。"""

    async def run(self, task: str, context: str) -> ParadigmResult:
        # 1. 生成 K=5 个候选（每个 1 次 LLM call，并行）
        candidates = await asyncio.gather(*[
            self._llm.invoke(thought_prompt) for _ in range(5)
        ])
        # 2. 对每个候选打分（1 次 LLM call，并行）
        scores = await asyncio.gather(*[
            self._llm.invoke(score_prompt.format(c=c)) for c in candidates
        ])
        # 3. 取 top-2
        top = sorted(zip(candidates, scores), key=lambda x: -x[1])[:2]
        # 4. 对 top-2 各展开 3 个 next-step（并行）
        expansions = await asyncio.gather(*[
            self._expand(c, context) for c, _ in top
        ])
        # 5. 选最优的
        return ParadigmResult(answer=best)
```

#### 5.2.2 Adversarial Verification

适用：代码生成、SQL 生成、安全相关任务。

```python
class AdversarialVerificationParadigm(BaseParadigm):
    """生成方案 → 攻击者批判 → 修复 → 重新批判。"""

    async def run(self, task: str, context: str) -> ParadigmResult:
        # 1. 生成方案
        draft = await self._llm.invoke(generate_prompt(task, context))
        # 2. 攻击者找问题（"假设你是 attacker，你怎么破坏这个方案？"）
        attack = await self._llm.invoke(attack_prompt(draft))
        # 3. 修复
        fixed = await self._llm.invoke(fix_prompt(draft, attack))
        # 4. 再次攻击
        attack2 = await self._llm.invoke(attack_prompt(fixed))
        # 5. 修复（final）
        ...
```

#### 5.2.3 Self-Consistency

适用：问答、分类、决策类问题（有标准答案的任务）。

```python
class SelfConsistencyParadigm(BaseParadigm):
    """采样 N 个答案 → 多数投票。"""

    async def run(self, task: str, context: str) -> ParadigmResult:
        # temperature=0.7，采样 7 个
        samples = await asyncio.gather(*[
            self._llm.invoke(task_prompt, temperature=0.7) for _ in range(7)
        ])
        # 多数投票（用 LLM judge 来判等）
        return ParadigmResult(answer=majority_vote(samples))
```

### 5.3 范式注册

```python
# coding_agents/core/paradigms/registry.py (NEW)
class ParadigmRegistry:
    _paradigms = {
        "react": ReActParadigm,
        "plan_and_solve": PlanAndSolveParadigm,
        "reflection": ReflectionParadigm,
        "tot": TreeOfThoughtParadigm,
        "adversarial": AdversarialVerificationParadigm,
        "self_consistency": SelfConsistencyParadigm,
    }
    @classmethod
    def get(cls, name: str) -> type[BaseParadigm]: ...
```

### 5.4 关键改造点

| 原文件 | 改造 |
|--------|------|
| `core/paradigms/react.py` | 保留，作为 `Reasoner` 的默认循环 |
| `core/paradigms/plan_and_solve.py` | 保留 |
| `core/paradigms/reflection.py` | 保留，作为默认反思机制 |
| `core/paradigms/base.py` | 保留 `BaseParadigm` 抽象 |
| `core/paradigms/__init__.py`（`ParadigmFactory`） | 替换为 `ParadigmRegistry` |
| (新增) `core/paradigms/tot.py` | Tree-of-Thought |
| (新增) `core/paradigms/adversarial.py` | Adversarial Verification |
| (新增) `core/paradigms/self_consistency.py` | Self-Consistency |

---

## 6. P5 — 可观测性：OTel + 成本 + 审计 + 回放

### 6.1 原版有什么

只有 `reasoning_trace: list[dict]`，跑完一次后只能在内存里看。

### 6.2 新增 4 个跨切关注点

#### 6.2.1 OpenTelemetry Trace Export

```python
# coding_agents/observability/tracing.py (NEW)
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.exporter.otlp import OTLPSpanExporter

class TracedReasoner:
    """把每次 Reasoner.execute 包成 OTel span。"""
    def __init__(self, inner: Reasoner, tracer: trace.Tracer):
        self.inner = inner
        self.tracer = tracer

    async def execute(self, step: PlanStep, context: dict) -> StepResult:
        with self.tracer.start_as_current_span(
            f"reasoner.{self.inner.spec.name}",
            attributes={
                "step.id": step.id,
                "step.kind": step.kind.value,
                "step.cost_estimate_usd": step.cost_estimate_usd,
                "llm.model": "...",
            }
        ) as span:
            result = await self.inner.execute(step, context)
            span.set_attribute("step.actual_cost_usd", result.cost_usd)
            span.set_attribute("step.files_modified", len(result.files_modified))
            return result
```

支持导出到 Jaeger / Tempo / Honeycomb，用户能在 UI 里看到完整的工具调用链。

#### 6.2.2 Cost Tracker

```python
# coding_agents/observability/cost.py (NEW)
@dataclass
class CostRecord:
    step_id: str
    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float

class CostTracker:
    def __init__(self, pricing: dict[str, tuple[float, float]]):
        # pricing[model] = (input_per_1k, output_per_1k)
        self.records: list[CostRecord] = []
        self.total_usd: float = 0.0

    def record(self, step_id: str, model: str, in_tok: int, out_tok: int):
        in_rate, out_rate = self.pricing.get(model, (0.003, 0.015))
        cost = (in_tok / 1000) * in_rate + (out_tok / 1000) * out_rate
        self.records.append(CostRecord(...))
        self.total_usd += cost
```

挂到 `PlanDAG` 上，超过 `budget_usd` 就拒绝执行下一个 step。

#### 6.2.3 Audit Log

```python
# coding_agents/observability/audit.py (NEW)
@dataclass
class AuditEntry:
    timestamp: datetime
    session_id: str
    step_id: str
    tool_name: str
    tool_version: str
    params: dict
    result: dict
    side_effects: list[SideEffect]
    duration_ms: int
    llm_model: str | None

class AuditLog:
    """Append-only log，存到 SQLite（和 episodic memory 共享 DB）。"""

    async def record(self, entry: AuditEntry):
        await self._db.execute(
            "INSERT INTO audit_log (...) VALUES (...)",
            ...
        )

    async def replay(self, session_id: str) -> list[AuditEntry]:
        """取出整个 session 的审计记录。"""
        ...
```

#### 6.2.4 Replay（Time Travel）

```python
# coding_agents/observability/replay.py (NEW)
class SessionReplay:
    """重放一个 session，可以用不同的模型 / 不同的 paradigm。"""

    async def replay(self, session_id: str, *,
                     new_model: str | None = None,
                     new_paradigm: str | None = None,
                     from_step: str | None = None) -> SessionResult:
        # 1. 加载 audit log
        entries = await self._audit.replay(session_id)
        # 2. 找到 from_step 之后的所有 step
        # 3. 用新配置重跑（前面的 step 直接用缓存的 output）
        ...
```

### 6.3 关键改造点

| 原文件 | 改造 |
|--------|------|
| `core/engine.py`（`AgentResponse`） | 加 `cost_usd`, `trace_id`, `session_id` 字段 |
| `core/agents/orchestrator.py`（`memory_updates`） | 改成写 audit_log 表 |
| `api/main.py`（`lifespan`） | 启动时初始化 OTel provider + CostTracker + AuditLog |
| `api/routes/chat.py`（`_stream_response`） | 每个 reasoning_step 事件加 `cost_so_far` 字段 |
| (新增) `coding_agents/observability/` | 新目录，4 个模块 |
| `pyproject.toml` | 加 `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp` |

---

## 7. 记忆系统 V2：4 个原版的升级

### 7.1 升级点

| 原版 | v2 升级 |
|------|--------|
| `working.py` (TTL dict) | + **session checkpoint**（可序列化 + 可恢复）+ **structured state markers**（key-value 状态，不是 free text）|
| `episodic.py` (SQLite + Qdrant) | + **hybrid BM25 + vector** 检索（不只是 vector） |
| `semantic.py` (Neo4j + Qdrant flat) | → **真正的 RDF 风格知识图谱**（类型化 property graph + 推理规则）|
| `perceptual.py` (3 个 Qdrant collection) | + **per-modal compression**（图片 / 音频的预描述存储） |

### 7.2 新增：`personal` 记忆

```python
# coding_agents/memory/types/personal.py (NEW)
class PersonalMemory(BaseMemory):
    """用户偏好和代码风格画像。

    存储：用户偏好的命名风格、注释风格、测试偏好、IDE 习惯等。
    检索：直接读，写只在显式 '记住' / '别再用 X' 时触发。
    """
```

### 7.3 新增：Memory Compaction

```python
# coding_agents/memory/compaction.py (NEW)
class MemoryCompactor:
    """定期压缩旧记忆：把 100 条相似 episodic 合并成 1 条 summary。"""

    async def compact_episodic(self, threshold_days: int = 30):
        # 1. 找出 30 天前的 episodic items
        # 2. 按相似度聚类
        # 3. 每簇生成 summary（1 次 LLM call）
        # 4. 删原始，加 summary
        ...
```

### 7.4 关键改造点

| 原文件 | 改造 |
|--------|------|
| `memory/types/working.py` | 加 `checkpoint()` / `restore()` 方法 |
| `memory/types/episodic.py` | 加 BM25 fallback（用 `rank_bm25`） |
| `memory/types/semantic.py` | 重构为 RDF 风格（节点 + 边 + 类型化 property） |
| `memory/types/perceptual.py` | 保留，加 per-modal compression |
| `memory/manager.py` | 加 `compact_all()` 方法（后台任务） |
| (新增) `memory/types/personal.py` | 新增 |
| (新增) `memory/compaction.py` | 新增 |

---

## 8. 落地路线图（建议分 5 个 PR）

### Phase 1：地基（1-2 周）
- [ ] 引入 `PlanDAG` 数据结构 + `validator`（不改 dispatcher，先并行存在）
- [ ] 引入 `ToolHub` + 5 个 namespace 的目录结构（每个 namespace 一个空文件）
- [ ] 加 OpenTelemetry SDK 依赖，初始化但不接入业务
- 不破坏原 API；`/chat` 还走原路径

### Phase 2：Tool Hub 落地（2-3 周）
- [ ] 把原 9 个 action 包装成 ToolHub 的 tool
- [ ] 实现 `fs.apply_patch`（用 tree-sitter）
- [ ] 实现 `fs.snapshot_create` / `fs.snapshot_restore`
- [ ] 实现 `shell.run` 的沙箱（bubblewrap / firejail）
- [ ] 实现 `shell.run_async` / `shell.poll`
- [ ] 加 `SideEffectBudget`
- 原 9 个 action 保留为兼容层，标记 deprecated

### Phase 3：Plan DAG 接入（2 周）
- [ ] 实现 `PlanDAGScheduler`
- [ ] 实现 `Reasoner` + `ReasonerRegistry`
- [ ] 把原 8 个 SubAgent 改成 5 个 Reasoner
- [ ] 接入 3 个新范式（ToT / Adversarial / Self-Consistency）
- [ ] `/chat` 切换到新路径，但保留 `/chat?legacy=true` 走老路径

### Phase 4：可观测性（1 周）
- [ ] OTel 接入 Reasoner.execute
- [ ] CostTracker 接入 LLMClient
- [ ] AuditLog 落地（SQLite 表）
- [ ] `/traces/<session_id>` API 返回审计 + trace
- [ ] SessionReplay

### Phase 5：记忆 v2 + skills 接入（2 周）
- [ ] BM25 hybrid search
- [ ] Memory compaction
- [ ] 6 个 skill 接入（`code-review`, `debug-incident`, `safe-refactor`, `repo-onboard`, `test-gen`, `planning`）
- [ ] 删兼容层

### 风险

- **tree-sitter 多语言支持**：先只支持 Python + TypeScript，其他语言用 regex 兜底
- **bubblewrap 在 macOS / Windows 不可用**：用 OS 沙箱（macOS sandbox-exec / Windows job objects），或降级到纯 timeout + 资源限制
- **性能**：OTel / Audit log 可能让单次任务慢 5-10%，要可关
- **向后兼容**：原 `/chat` 协议不变；新功能走 `/plan` / `/traces/*` / `/tools/*`

---

## 9. 配套的 Skills（已创建在 `.skills/`）

新架构下，**Skills 是 Plan DAG 的高级封装**——一个 skill 就是一组预定义的 Plan DAG 模板 + 工具声明 + 输出格式。已经为新架构写了 6 个 skill：

| Skill | 路径 | 适用场景 | 关键 Plan DAG |
|-------|------|---------|--------------|
| `planning` | `.skills/planning-skill/SKILL.md` | 任何"先做什么后做什么" | 8-step DAG，cost budget，user approval gates |
| `code-review` | `.skills/code-review-skill/SKILL.md` | PR 评审 / 代码审计 | 4 个 critic 并行（correctness / security / perf / style）+ 交叉验证 + 合成 |
| `debug-incident` | `.skills/debug-incident-skill/SKILL.md` | 失败测试 / stack trace | 4 个假设并行验证 + Bayesian 排序 + 修复提议 |
| `safe-refactor` | `.skills/safe-refactor-skill/SKILL.md` | 重构 / rename / 抽类 | snapshot + call graph + 原子 patch + 验证 |
| `test-gen` | `.skills/test-gen-skill/SKILL.md` | 写测试 / 补覆盖率 | 静态分析 + 边界挖掘 + TestCritic 自评 + 跑测试 |
| `repo-onboard` | `.skills/repo-onboard-skill/SKILL.md` | 新项目熟悉 | FS / AST / Git / CI 4 个 mapper 并行 + 增量 fingerprint |

**为什么这 6 个 skill 离不开新架构**：
- `planning` 需要 Plan DAG 的 `gate` / `parallel_group` / `cost_usd`
- `code-review` 需要 4 个 critic 并行（plan DAG 的 `parallel_group`）
- `debug-incident` 需要 K 个假设并行验证 + 共享 verifier tool 集
- `safe-refactor` 需要 `fs.snapshot_*` + `fs.apply_patch`（语义锚点）
- `test-gen` 需要 `fs.apply_patch` + 自动跑测试
- `repo-onboard` 需要 `fs.walk` + 持久化 ProjectModel 到 semantic memory

如果还沿用 v1 的 `Orchestrator + 8 SubAgent` 抽象，写不出这些 skill。

---

## 10. 兼容性 / 不变的东西

为了减少改动，下面这些**保持不变**：

| 不变 | 原因 |
|------|------|
| `llm/client.py`（`LLMClient`） | 多 provider 抽象已经很好 |
| `memory/embedding.py`（`EmbeddingService` + 3 级降级链） | 优雅降级是核心 |
| `context/builder.py`（`ContextBuilder` / GSSC 4 阶段） | 思路对，但接到 `PlanStep.inputs` 即可 |
| `memory/storage/`（SQLite / Qdrant / Neo4j） | 底层存储不动 |
| FastAPI 路由结构 | URL 兼容 |
| `pyproject.toml` 的 LLM 依赖 | 不动 |
| 测试用 `pytest` + `hypothesis` | 不动 |

---

## 11. 总结：原版 vs v2 对照表

| 维度 | 原版 | v2 |
|------|------|----|
| 任务分解 | `SubTask(agent_type, depends_on=[int])` | `PlanDAG(typed steps, data flow, cost budget, gates)` |
| SubAgent | 8 个写死的 class | 5 个 `Reasoner`，按 `capabilities` 路由 |
| 工具 | 9 个独立 `Action` | 34 个工具，分 6 个 namespace（`fs` / `search` / `shell` / `git` / `llm` / `ui`）|
| 工具调用 | 字符串匹配 (`old_string`) | 语义锚点 (`def:Foo.bar`) + unified diff |
| 文件修改 | 无 rollback | snapshot + restore |
| 命令执行 | 简单 subprocess | bubblewrap 沙箱 + 资源限制 + 后台任务 |
| 副作用控制 | 无 | side-effect budget + permission tiers |
| 推理范式 | 3 个（ReAct / Plan-and-Solve / Reflection） | 6 个（+ ToT / Adversarial / Self-Consistency）|
| 记忆 | 4 类平铺 | 5 类（+ Personal）+ compaction + hybrid BM25+vector |
| 可观测性 | 只有 `reasoning_trace` | OTel + 成本追踪 + 审计日志 + 回放 |
| Skills | 无 | 6 个 skill 配套新架构 |
| 改造工程量 | — | 5 个 phase，约 8-10 周 |

---

## 12. 关键文件改动清单（速查）

### 新增（建议 18 个文件）
```
coding_agents/core/plan/dag.py
coding_agents/core/plan/validator.py
coding_agents/core/plan/scheduler.py
coding_agents/core/plan/visualizer.py
coding_agents/core/reasoner/base.py
coding_agents/core/reasoner/executor.py
coding_agents/core/reasoner/registry.py
coding_agents/core/paradigms/tot.py
coding_agents/core/paradigms/adversarial.py
coding_agents/core/paradigms/self_consistency.py
coding_agents/core/toolhub/base.py
coding_agents/core/toolhub/registry.py
coding_agents/core/toolhub/fs/{read_file,read_range,write_file,apply_patch,glob,list_dir,mkdir,delete,stat,walk,snapshot_create,snapshot_restore}.py
coding_agents/core/toolhub/search/{regex,ripgrep,semantic,symbol,callers}.py
coding_agents/core/toolhub/shell/{run,run_async,poll,kill,list_processes,read_output}.py
coding_agents/core/toolhub/git/{status,diff,log,blame,show,stash,apply,commit}.py
coding_agents/core/toolhub/llm/{call,embed,stream}.py
coding_agents/core/toolhub/ui/{ask_user,confirm_destructive,show_diff}.py
coding_agents/observability/{tracing,cost,audit,replay}.py
coding_agents/memory/types/personal.py
coding_agents/memory/compaction.py
.skills/{planning,code-review,debug-incident,safe-refactor,test-gen,repo-onboard}-skill/SKILL.md
```

### 修改（约 10 个文件）
```
coding_agents/core/agents/orchestrator.py      # 改用 PlanDAG 替代 SubTask 列表
coding_agents/core/agents/dispatcher.py        # 改用 PlanDAGScheduler
coding_agents/core/agents/base.py              # 加 Reasoner 兼容层
coding_agents/core/agents/messages.py          # 扩 StepResult
coding_agents/core/engine.py                   # 加 cost / trace_id 字段
coding_agents/core/paradigms/__init__.py       # 替换 ParadigmFactory → ParadigmRegistry
coding_agents/api/main.py                      # 初始化 OTel + CostTracker + AuditLog
coding_agents/api/routes/chat.py               # SSE 加 cost_so_far 字段
coding_agents/memory/manager.py                # 加 compact_all
coding_agents/memory/types/{working,episodic,semantic,perceptual}.py
```

### 删除（约 8 个文件）
```
coding_agents/core/agents/{analyzer,coder,reviewer,tester,debugger,executor,researcher,planner}.py
coding_agents/core/actions/{read_file,write_file,edit_file,execute_command,search_code,grep_action,glob_action,list_directory,ask_user}.py
```

（删除前用 `git mv` 保留 git 历史，或者用兼容层过渡 1-2 个版本。）

---

> **下一步建议**：先做 Phase 1（PlanDAG 数据结构 + 验证器），跑通后再推进 Phase 2（Tool Hub）。在 Phase 1 阶段，原 `/chat` 接口和 8 个 SubAgent 仍然可以工作——可以**逐步**切换，不要一次性替换。如果你想让我直接出 Phase 1 的代码实现，告诉我，我接着写。
