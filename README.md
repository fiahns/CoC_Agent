# CoC 跑团 Agent

一个基于 LLM Function Calling 的《克苏鲁的呼唤》7 版跑团 Agent。后端由 FastAPI 驱动，前端是轻量 HTML/CSS/JS，支持角色卡、模组导入、文本/PDF 模组管理、存档读档、检定、理智、战斗遭遇追踪和 GM 调试。

项目目标不是替代 Keeper，而是让 AI 扮演一个可被工具约束的 KP：叙事交给模型，规则和状态变化尽量交给后端工具。

## 当前状态

这是一个本地优先的开发版项目，适合个人跑团、功能验证和继续迭代。当前重点能力是：

- 使用 OpenAI 兼容 API 驱动 KP 叙事。
- 用后端工具维护角色、线索、委托、背包、SAN、HP 和战斗状态。
- 用统一 Module Package 管理手写、AI 生成、文本导入和 PDF 导入模组。
- 用规则型 Review 检查模组结构质量，减少开局没有委托、没有入口钩子、线索链断裂等问题。

需要注意：

- 这是单用户本地应用，不是多人在线 VTT。
- 当前 PDF 导入不做 OCR，只能处理有文本层的 PDF。
- LLM 仍可能漏调工具，GM 面板和 Review 机制用于降低这种问题，而不是完全消除。

## 主要功能

- **AI KP 叙事**：通过 OpenAI 兼容 API 调用 LLM，支持流式输出和 Function Calling。
- **CoC 规则工具**：技能检定、属性检定、幸运、SAN、伤害、MP、物品、线索、委托、NPC 状态、技能成长。
- **叙事型战斗遭遇追踪**：支持持续威胁、参战者 HP、DEX 顺序、攻击结算，但不强制把叙事切成机械回合。
- **角色卡管理**：创建、编辑、删除角色，支持随机属性、AI 生成角色、`.st` 字符串导入、背包管理。
- **统一模组包**：所有模组统一存放在 `modules/library/<module_id>/`，包括原文、结构化数据、chunks、entities、secrets、review。
- **文本/PDF 模组导入**：可以粘贴 Markdown/纯文本，也可以上传 PDF 提取文字后导入。
- **模组 Review**：导入/生成后自动生成 `review.json`，前端显示评分、问题数，并支持规则型一键修复。
- **存档和刷新恢复**：支持手动存档/读档；F5 刷新后会从当前后端 session 恢复状态。
- **GM 面板**：查看角色状态、线索、NPC、战斗状态、事件日志，并可注入消息或强制结果。
- **行动建议按钮开关**：默认关闭，避免建议按钮泄露 KP-only 信息；可在设置中手动启用。

## 快速开始

推荐使用已有 conda 环境：

```powershell
conda activate coc_agent
python main.py
```

浏览器访问：

```text
http://localhost:8000
```

如果需要重新安装依赖：

```powershell
pip install -r requirements.txt
```

PDF 导入依赖 `pypdf`，已写入 `requirements.txt`。

如果从零创建环境：

```powershell
conda create -n coc_agent python=3.11 -y
conda activate coc_agent
pip install -r requirements.txt
python main.py
```

启动后如果看到类似下面日志，说明服务已启动：

```text
Uvicorn running on http://127.0.0.1:8000
```

## 配置

复制 `.env.example` 为 `.env`，或在前端“设置”面板里修改：

```env
DEEPSEEK_API_KEY=sk-your-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
ENABLE_ACTION_SUGGESTIONS=false
```

说明：

- `DEEPSEEK_BASE_URL` 可替换为任意 OpenAI 兼容 API 地址。
- `DEEPSEEK_MODEL` 可使用支持工具调用的模型。
- `ENABLE_ACTION_SUGGESTIONS=false` 是推荐默认值，因为建议行动可能泄露隐藏信息。

### 哪些操作会调用 LLM

会调用 LLM：

- 开始游戏和后续对话。
- AI 生成角色。
- AI 生成模组。

不会调用 LLM：

- 文本/PDF 导入本身。
- PDF 文字提取。
- 规则型模组 Review。
- 一键修复 Review 问题。
- 重建索引。

这意味着导入和 Review 可以安全反复执行，不会额外消耗 token。

## 模组系统

### 统一模组包结构

每个模组位于：

```text
modules/library/<module_id>/
```

常见文件：

```text
manifest.json      # 模组元信息
source.md          # 原始导入文本或结构化渲染文本
structured.json    # 结构化字段，如 summary、entry_hook、initial_objectives、scenes
chunks.jsonl       # 运行时检索片段
entities.json      # NPC、地点、线索、怪物等实体
secrets.json       # KP-only 信息提取
review.json        # 模组质量评审结果
```

旧版 `modules/scenarios/*.json` 会在启动时迁移为统一模组包。

### 文本导入

前端路径：

```text
模组 -> 导入文本模组
```

填写模组名称、时代、正文后点击“导入”。系统会：

1. 保存原文为 `source.md`。
2. 生成 `chunks.jsonl`。
3. 抽取 `entities.json`。
4. 生成 `review.json`。

### PDF 导入

前端路径：

```text
模组 -> 导入文本模组 -> 选择 PDF -> 提取 PDF 文字 -> 导入
```

当前 PDF 支持是“文本层提取”，不做 OCR。扫描版 PDF 如果没有可复制文字，会提示无法提取。

后端相关 API：

```text
POST /api/modules/extract-pdf
POST /api/modules/import-pdf
```

前端默认使用“先提取文字，再走文本导入”的方式，这样 PDF、Markdown、纯文本最终都进入同一套 Module Package 流程。

### 模组 Review 和一键修复

Review 是纯规则型，不调用 LLM。它检查：

- 是否缺少 summary。
- 是否缺少 entry_hook。
- 是否缺少 initial_objectives。
- 是否缺少 scenes / NPC / clues。
- 线索是否绑定到场景。
- chunk 数是否太少。

前端模组管理中会显示：

```text
Review 50/100 · 2 个问题
```

“一键修复”只会补结构化字段，例如：

- `entry_hook`
- `initial_objectives`
- `summary`

它不会覆盖 `source.md`，也不会改写原始模组文本。

如果你想要 LLM 深度修复，建议后续做成单独按钮，而不是默认导入流程。

### 推荐模组导入工作流

1. 如果是 PDF，先点击“提取 PDF 文字”，确认正文框里确实有可读文本。
2. 点击“导入”，生成统一模组包。
3. 打开“模组管理”，查看 Review 分数。
4. 如果显示“一键修复”，先应用规则型修复。
5. 再点 Review，确认 `entry_hook` 和 `initial_objectives` 等基础字段已补齐。
6. 开始游戏时选择该模组。

Review 分数不是文学质量评分，而是运行稳定性评分。低分通常表示“Agent 开局或检索时可能缺必要结构”。

## 游戏流程

1. 点击“新游戏”。
2. 选择模组和角色。
3. 点击“开始游戏”。
4. 后端加载模组、注入初始目标、生成开场叙事。
5. 玩家输入自然语言行动。
6. KP 根据叙事需要调用工具更新检定、线索、委托、背包、战斗状态。

如果模组 `structured.json` 有 `initial_objectives`，开局会自动写入右侧“当前委托”面板，不完全依赖 LLM 自觉调用 tool。

## 架构说明

### 消息与工具调用

运行时主要流程：

```text
玩家输入
  -> KeeperAgent 组装 system/state/messages
  -> LLM 返回叙事和 tool_calls
  -> 后端执行工具并更新状态
  -> SSE 推送文本和工具结果到前端
  -> 前端更新聊天、角色卡、委托、线索、背包、战斗状态
```

`core/keeper.py` 是核心文件，包含：

- KP system prompt。
- Function Calling 工具定义。
- 工具执行逻辑。
- 流式对话循环。
- session 状态序列化和恢复。

### 模组运行时检索

模组导入后会生成 `chunks.jsonl`。游戏中，`KeeperAgent` 会根据当前输入和场景通过 `modules/retriever.py` 检索相关片段，把它们放入动态状态提示中。

这比一次性把整个模组塞入上下文更可控，也能降低 token 消耗。

### 玩家可见状态

前端面板只根据后端状态显示：

- `keeper.objectives`
- `keeper.discovered_clues`
- `keeper.character.inventory`
- `keeper.npc_states`
- `keeper.combat`

如果 LLM 只在叙事里写“你发现了线索”，但没有调用工具，面板不会自动变化。这是有意设计：状态以工具结果为准。

## 常用命令

游戏中可在输入框使用：

| 命令 | 作用 |
| --- | --- |
| `/help` | 查看命令 |
| `/dice 2d6+3` | 自由骰点 |
| `/roll 侦查` | 技能检定 |
| `/attr dex` | 属性检定 |
| `/luck` | 幸运检定 |
| `/san 1d4` | 扣除 SAN |
| `/hp -3` | 修改 HP |
| `/attack 斗殴 1d6` | 攻击检定 |
| `/inv` | 查看背包 |
| `/get 手电筒 1` | 获得物品 |
| `/drop 手电筒 1` | 丢弃物品 |
| `/clue 内容` | 手动记录线索 |
| `/save 名称` | 快速存档 |
| `/debug` | 查看调试摘要 |

GM 相关命令包括 `/sethp`、`/setmp`、`/setsan`、`/setattr`、`/setskill`、`/heal`、`/inject`、`/log` 等。

## API 概览

### 角色

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/characters` | 列出角色 |
| POST | `/api/characters` | 创建角色 |
| GET | `/api/characters/{id}` | 获取角色 |
| PUT | `/api/characters/{id}` | 更新角色 |
| DELETE | `/api/characters/{id}` | 删除角色 |
| POST | `/api/characters/roll` | 随机属性 |
| POST | `/api/characters/generate` | AI 生成角色 |
| POST | `/api/characters/{id}/inventory` | 添加物品 |
| DELETE | `/api/characters/{id}/inventory/{name}` | 删除物品 |

### 模组

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/modules` | 列出模组 |
| GET | `/api/modules/{id}` | 获取模组详情 |
| DELETE | `/api/modules/{id}` | 删除模组 |
| POST | `/api/modules/import-text` | 导入文本模组 |
| POST | `/api/modules/extract-pdf` | 从 PDF 提取文字 |
| POST | `/api/modules/import-pdf` | 直接导入 PDF |
| GET | `/api/modules/{id}/source` | 查看原文 |
| GET | `/api/modules/{id}/structured` | 查看结构化数据 |
| GET | `/api/modules/{id}/entities` | 查看实体和 chunks |
| POST | `/api/modules/{id}/reindex` | 重建索引 |
| GET | `/api/modules/{id}/review` | 获取 Review |
| POST | `/api/modules/{id}/review` | 重新生成 Review |
| POST | `/api/modules/{id}/apply-review-fixes` | 应用规则型自动修复 |

兼容旧接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/scenarios` | 列出模组 |
| GET | `/api/scenarios/{id}` | 获取模组 |
| POST | `/api/scenarios/generate` | AI 生成模组 |
| DELETE | `/api/scenarios/{id}` | 删除模组 |

### 会话

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/session/start` | 开始游戏 |
| POST | `/api/session/message` | 发送消息，SSE 流式返回 |
| GET | `/api/session/state` | 获取当前 session 状态 |
| GET | `/api/session/quest` | 获取委托和线索 |
| POST | `/api/session/save` | 保存 session |
| POST | `/api/session/load` | 读取 session |
| GET | `/api/sessions` | 列出存档 |
| DELETE | `/api/sessions/{id}` | 删除存档 |

### 战斗与 GM

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/combat/state` | 获取战斗状态 |
| POST | `/api/combat/end` | 结束战斗遭遇 |
| GET | `/api/gm/state` | 获取 GM 调试状态 |
| POST | `/api/gm/set-stats` | 修改角色数值 |
| POST | `/api/session/dice-result` | 注入骰点结果 |

### 配置与骰点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/config` | 获取配置 |
| POST | `/api/config` | 保存配置到 `.env` |
| POST | `/api/dice/roll` | 自由骰点 |
| POST | `/api/dice/check` | 技能检定 |
| POST | `/api/command` | 执行控制台命令 |

## 开发与验证

常用检查命令：

```powershell
conda run -n coc_agent python -m compileall main.py core modules config.py
node --check static\js\app.js
```

检查 PDF 依赖：

```powershell
conda run -n coc_agent python -c "import pypdf; print(pypdf.__version__)"
```

查看当前模组 Review 分数：

```powershell
conda run -n coc_agent python -c "from modules.repository import ModuleRepository; print([(m['id'], m.get('review', {}).get('score')) for m in ModuleRepository().list_modules()])"
```

### 维护建议

- 不要新增第二套模组格式；PDF、文本、AI 生成都应进入 Module Package。
- 不要把 LLM Review 放进默认导入流程；如果要做，建议作为手动“AI 深度修复”按钮。
- 状态变化优先通过工具完成，不建议前端直接猜测或改写后端状态。
- 新增前端动态 HTML 时要使用 `escapeHtml` 或 DOM API，避免 XSS。
- 修改 CSS 后可更新 `templates/index.html` 中的 `style.css?v=...` 避免浏览器缓存。

## 项目结构

```text
CoCAgent/
├── main.py
├── config.py
├── requirements.txt
├── environment.yml
├── core/
│   ├── keeper.py          # KP Agent、工具定义、消息状态
│   ├── character.py       # 角色卡模型
│   ├── dice.py            # 骰点和检定
│   ├── rules.py           # CoC 规则
│   ├── combat.py          # 叙事型战斗遭遇追踪
│   ├── event_log.py       # 运行时事件日志
│   ├── llm.py             # OpenAI 兼容 LLM 封装
│   └── session.py         # SQLite 存档
├── modules/
│   ├── loader.py
│   ├── repository.py      # Module Package 读写
│   ├── retriever.py       # 运行时 chunk 检索
│   ├── reviewer.py        # 规则型模组 Review
│   ├── pdf_importer.py    # PDF 文字提取
│   ├── text_importer.py   # 文本分块和实体抽取
│   └── library/           # 统一模组包目录
├── static/
│   ├── css/style.css
│   └── js/app.js
├── templates/
│   └── index.html
└── data/
    └── db/
```

## 已知限制

- PDF 导入只支持可提取文本的 PDF，不支持扫描版 OCR。
- 规则型 Review 只检查结构完整性，不会理解复杂剧情质量。
- LLM 仍可能漏调工具；当前通过 prompt 约束、结构化初始目标和前端状态刷新降低影响。
- 行动建议按钮默认关闭，因为可能泄露隐藏信息。
- 如果后端进程关闭，F5 恢复不会保留内存 session，需要使用存档读档。

## 常见问题

### PowerShell 里 README 中文乱码

通常是终端编码问题，不代表文件损坏。README 使用 UTF-8 编码。可以用 VS Code、浏览器或支持 UTF-8 的终端查看。

### PDF 提取失败

常见原因：

- PDF 是扫描版，没有文本层。
- PDF 加密或损坏。
- 没有安装 `pypdf`。

解决：

```powershell
conda activate coc_agent
pip install -r requirements.txt
```

如果是扫描版 PDF，需要先用 OCR 工具转换为可复制文本，再导入。

### 模组 Review 分数低

这通常表示缺少运行必要结构，不代表模组故事不好。优先检查：

- 是否有 `entry_hook`。
- 是否有 `initial_objectives`。
- 是否有场景、NPC、线索。
- 线索是否绑定到具体场景。

可以先点“一键修复”，再重新 Review。

### 右侧线索或委托没有变化

面板状态来自后端工具调用。如果 LLM 只叙事，没有调用 `discover_clue` 或 `update_objectives`，面板不会变。可以：

- 使用 GM 面板查看状态。
- 用 `/clue 内容` 手动补一条线索。
- 在后续提示中明确要求 KP 记录该线索或更新目标。

### 行动建议按钮为什么默认关闭

行动建议可能把 KP-only 信息转成玩家可点击选项，造成剧透。因此默认关闭。需要时可在“设置”里启用。

## License

MIT
