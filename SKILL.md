---
name: safe-refactor
description: Cross-file refactoring with semantic safety checks. Use when the user says "重构", "refactor this", "rename across the project", "extract this class", "把 X 抽出来", "统一改成", "去掉重复代码". Builds a call graph, plans the rename/move/extract, then applies changes atomically with a snapshot + diff + dry-run + verification cycle. Triggers on any refactor intent: rename, move, extract class/function, replace API, or eliminate duplication.
---

# Safe Refactor Skill

## What this skill does

Performs cross-file refactors with **semantic safety guarantees**: a snapshot is taken, a call graph is built, the change is planned as a series of atomic edits, each edit is verified (does it still compile / pass tests), and the user can `rollback` at any point.

Unlike the original `edit_file` action that requires manual `old_string` matching, this skill uses a **structured-patch format** (unified diff with semantic anchors like `def ClassName.method` or `import:foo.bar`) and a **snapshot system** that allows one-line rollback.

## When to invoke

Trigger when the user says:
- "rename `X` to `Y`" / "把 X 改名成 Y" / "重命名"
- "extract `X` into a class" / "把 X 抽成一个类"
- "this code is duplicated, dedupe it" / "这段代码重复了，合并一下"
- "move `X` from file A to file B" / "把 X 从 A 挪到 B"
- "replace API `X` with `Y`" / "把 X API 换成 Y"
- "refactor for readability" / "代码太乱了，整理一下"

Do NOT trigger for:
- "fix this bug" (use `debug-incident` skill)
- "review this code" (use `code-review` skill)

## Plan DAG

```
                  ┌────────────────────┐
                  │   Ingest Request   │  ("rename X to Y in src/")
                  └─────────┬──────────┘
                            │
                            ▼
                  ┌────────────────────┐
                  │  Snapshot Manager  │  (capture files + git state)
                  └─────────┬──────────┘
                            │
                            ▼
                  ┌────────────────────┐
                  │ Call-Graph Builder │  (find every reference to X)
                  └─────────┬──────────┘
                            │
                            ▼
                  ┌────────────────────┐
                  │ Refactor Planner   │  (sequence of atomic patches)
                  └─────────┬──────────┘
                            │
                            ▼
                  ┌────────────────────┐
                  │  Dry-Run Verifier  │  (apply patches in memory, run tests)
                  └─────────┬──────────┘
                            │ (if green)
                            ▼
                  ┌────────────────────┐
                  │   Apply Patches    │  (write to disk, one file at a time)
                  └─────────┬──────────┘
                            │
                            ▼
                  ┌────────────────────┐
                  │  Post-Refactor     │  (run lint, type check, tests)
                  │  Verification      │
                  └─────────┬──────────┘
                            │
              ┌─────────────┴──────────────┐
              ▼                            ▼
       ┌────────────┐              ┌────────────┐
       │  Success   │              │  Failure   │
       │            │              │  → Rollback│
       └────────────┘              └────────────┘
```

## Implementation outline

```python
@dataclass
class RefactorOp:
    kind: Literal["rename_symbol", "move_symbol", "extract_function",
                  "extract_class", "replace_api", "inline"]
    target: str                # symbol selector, e.g. "class:Foo" or "function:bar"
    new_name: str | None = None
    destination: str | None = None
    file_filter: str | None = None

@dataclass
class AtomicPatch:
    file: str
    semantic_anchor: str       # "def ClassName.method" / "import:foo"
    before: str
    after: str
    confidence: float          # 0.0..1.0 from the planner

@dataclass
class RefactorPlan:
    op: RefactorOp
    patches: list[AtomicPatch]
    affected_files: list[str]
    estimated_test_runtime_s: float
    risks: list[str]           # e.g. "third-party imports re-export X"
```

## Key abstractions (different from original `edit_file`)

### 1. Semantic anchors
Old: `edit_file(path, edits=[{old_string, new_string}])` — fragile, breaks if indentation differs.
New: every patch carries a `semantic_anchor` (e.g., `def:Foo.bar`) and the patcher uses tree-sitter / `ast` to locate the exact node, then applies the change. Indentation and whitespace are normalized automatically.

### 2. Idempotency keys
Each patch has an `idempotency_key` derived from `hash(file + anchor + before_hash)`. Re-running the same refactor is a no-op.

### 3. Snapshot & Rollback
Before any patch, the skill takes a snapshot:
```python
snapshot = await tool("snapshot.create", {
    "label": "refactor:rename_X_to_Y",
    "include": ["src/", "tests/"]
})
# ... patches applied ...
if failure:
    await tool("snapshot.restore", {"id": snapshot.id})
```

### 4. Side-effect budget
Refactors are limited to N file edits per run. If exceeded, the skill asks the user to confirm splitting into a series of smaller refactors.

## Tools the skill uses

- `snapshot.create`, `snapshot.restore`, `snapshot.diff` — file system state
- `fs.read_file`, `fs.write_file` — atomic file I/O
- `search.semantic_grep` — find references semantically (not just textually)
- `graph.call_graph` — build a call graph over the project
- `git.status`, `git.diff`, `git.apply` — git-aware patches
- `shell.run` — run formatters, linters, tests (with budget)
- `test.run` — run specific test files
- `llm.call` — plan, verify, explain

## Output format

```markdown
# Refactor Plan

**Operation:** rename_symbol `UserService` → `AccountService`
**Scope:** `src/**/*.py` (excluding `migrations/`)
**Files affected:** 12
**Estimated patches:** 47 (atomic, semantic-anchored)

## Plan summary

| Step | File | Anchor | Before → After |
|------|------|--------|----------------|
| 1 | `src/services/__init__.py` | `class:UserService` | class name + import |
| 2 | `src/api/users.py` | `from:UserService` | import statement |
| 3 | `src/services/user.py` | `def:UserService.create` | method definition |
| ... | ... | ... | ... |

## Risks
- `src/legacy/compat.py` re-exports `UserService` for backward compatibility — do you want to keep the alias?
- `migrations/` uses the old name in raw SQL — these are skipped by default

## Snapshot
- ID: `snap_abc123`
- Label: `refactor:rename_X_to_Y`
- Restore: `snapshot.restore(snap_abc123)`

## Verification plan
1. `mypy src/ tests/` — must pass
2. `ruff check src/ tests/` — must pass
3. `pytest tests/ -x` — must pass with no new failures
```

## Failure modes the skill handles

- **Partial apply**: any failed patch triggers an automatic rollback to the snapshot
- **Test regression**: the skill does NOT auto-rollback tests; it reports which tests failed and asks the user
- **Conflicting concurrent edit**: detects via `git.status` and aborts
- **Huge refactor (>1000 patches)**: chunks into phases; the user must confirm each phase
- **Symbol has no callers**: the skill flags it as a potential dead-code removal opportunity

## Hooks

- Pre-skill: ask for scope confirmation if more than 50 files would be touched
- Post-skill: store the RefactorPlan in **semantic** memory as a `refactor_pattern` so similar refactors in the same project start from a known-good state
