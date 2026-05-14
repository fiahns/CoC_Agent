# CoC跑团Agent

基于AI的克苏鲁的呼唤(Call of Cthulhu)第7版跑团Agent。AI扮演KP（守秘人/主持人），通过Function Calling机制驱动游戏逻辑，支持完整的CoC规则、模组加载、存档读档和角色卡管理。

## 技术栈

- **后端**: Python 3.11 + FastAPI
- **前端**: HTML/CSS/JS (暗色克苏鲁风格) + marked.js (Markdown渲染)
- **LLM**: DeepSeek API (通过 `openai` 包调用，兼容OpenAI格式，支持Function Calling和thinking模型)
- **数据库**: SQLite
- **环境管理**: Conda

## 功能特性

### 核心系统

- **KP Agent** — AI扮演守秘人，通过Function Calling调用工具驱动游戏逻辑
- **9个游戏工具** — 检定、伤害、SAN损失、MP消耗、物品管理、属性/技能修改、目标/线索/NPC管理
- **KP主导检定** — 所有检定由KP自动骰点，玩家只需描述行动，KP描述场景+给选项+自动骰点+继续叙述
- **流式输出 + 工具调用循环** — SSE实时显示KP回复，工具调用在后端自动执行，支持多轮工具调用
- **工具通知** — 检定结果、理智损失、物品变化、线索发现、目标更新等通过紧凑的内联通知显示
- **运行日志** — 完整的运行日志记录到文件，支持 `/log` 命令查看

### 角色与规则

- **角色卡管理** — 创建/编辑调查员，自动计算HP/MP/SAN，支持掷骰随机属性
- **AI生成角色** — 输入自然语言描述，LLM自动生成完整角色卡（属性/技能/物品/背景故事）
- **角色卡导入** — 支持 `.st` 格式字符串快速导入属性和技能
- **CoC 7版规则** — 技能检定（普通/困难/极难）、战斗系统、理智系统、伤害加值、技能成长
- **物品背包** — 侧边栏物品管理，KP可通过工具自动增减物品
- **骰子系统** — d100/d20/d10/d6，支持自定义表达式（如`2d6+3`）

### 模组与剧情

- **模组支持** — JSON格式模组，包含场景/NPC/线索/怪物，可动态加载
- **随机模组生成** — 选择主题/时代/地点/难度，LLM自动生成完整模组
- **委托面板** — 侧边栏显示当前调查目标，KP通过工具自动更新
- **线索面板** — 侧边栏记录已发现线索，带编号显示

### 调试与管理

- **GM控制台** — 角色状态编辑、游戏状态查看、快捷操作
- **GM命令** — `/sethp` `/setattr` `/setskill` `/heal` `/inject` `/log` 等调试命令
- **存档读档** — SQLite持久化，多个存档槽位

## 快速开始

### 1. 创建Conda环境

```bash
cd CoCAgent
conda env create -f environment.yml
conda activate coc_agent
```

### 2. 配置API Key

编辑 `.env` 文件，填入你的DeepSeek API Key：

```env
DEEPSEEK_API_KEY=sk-your-api-key-here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

如果使用其他兼容OpenAI格式的API（如OpenAI、硅基流动、本地Ollama等），修改 `DEEPSEEK_BASE_URL` 和 `DEEPSEEK_MODEL` 即可。

支持thinking/reasoning模型（如`deepseek-reasoner`），系统会自动处理`reasoning_content`字段的回传。

### 3. 启动服务

```bash
conda activate coc_agent
python main.py
```

浏览器访问 `http://localhost:8000`

---

## 项目结构

```
CoCAgent/
├── main.py              # FastAPI主应用入口，所有API端点（22个）
├── config.py            # 配置管理（读取.env）
├── .env                 # API Key配置
├── environment.yml      # Conda环境配置
├── requirements.txt     # Python依赖
├── coc_agent.log        # 运行日志（自动生成）
├── core/
│   ├── llm.py           # LLM调用封装，支持Function Calling、流式tool_calls、reasoning_content
│   ├── keeper.py        # KP Agent核心：9个工具定义、System Prompt、工具执行、对话管理
│   ├── character.py     # 角色卡模型（属性/技能/状态/物品）
│   ├── dice.py          # 骰子系统（d100/d10/d6, CoC技能检定）
│   ├── rules.py         # CoC规则引擎（战斗/理智/伤害加值）
│   └── session.py       # 会话管理（SQLite存档/读档）
├── modules/
│   ├── loader.py        # 模组加载器 + 保存器
│   └── scenarios/       # 模组目录（JSON格式）
│       ├── haunting.json
│       ├── boston_whisper.json
│       └── mirror_of_sorrow.json
├── static/
│   ├── css/style.css    # 暗色克苏鲁风格样式 + Markdown渲染 + 工具通知样式
│   └── js/app.js        # 前端交互逻辑（SSE/命令/GM面板/AI生成）
└── templates/
    └── index.html       # Web主页面（含GM控制台弹窗）
```

---

## 架构

### Function Calling

KP通过LLM原生的Function Calling机制驱动游戏逻辑：

```
玩家输入 → LLM(含tools定义) → 叙述文本 + tool_calls
                                    ↓
                              后端执行工具（骰点/扣SAN/改属性等）
                                    ↓
                              工具结果反馈给LLM → 继续叙述
                                    ↓
                              前端通过SSE事件接收结果并更新UI
```

### KP工具列表（9个）

| 工具 | 功能 | 触发场景 |
|------|------|----------|
| `request_check` | 技能检定（自动骰点） | 玩家行动存在不确定性时 |
| `apply_sanity_loss` | 理智损失 | 遭遇恐怖/超自然事物 |
| `apply_damage` | HP伤害/恢复 | 战斗、陷阱、坠落、急救 |
| `apply_mp_cost` | MP消耗/恢复 | 施法、仪式、冥想 |
| `modify_inventory` | 物品增减 | 发现/获得/丢失物品 |
| `modify_stat` | 属性/技能修改 | 技能成长、永久伤害、魔法效果 |
| `update_objectives` | 委托目标管理 | 目标变化时 |
| `discover_clue` | 线索记录 | 发现新信息/证据 |
| `update_npc` | NPC状态更新 | NPC态度/位置变化 |

### 检定系统

所有检定由KP主导，系统自动骰点：

| 类型 | 说明 | 触发场景 |
|------|------|----------|
| `active` | 玩家主动行动，KP描述场景+给选项后自动骰点 | "我要撬开这扇门"、"我试图说服NPC" |
| `passive_visible` | 环境触发的检定，自动骰点结果告知玩家 | 走进房间（侦查）、攀爬墙壁（攀爬） |
| `passive_hidden` | 秘密检定，结果不告知玩家 | 与NPC对话（心理学）、潜行接近敌人 |

**KP主动检定流程**：
1. 玩家描述行动
2. KP描述场景，给出2-3种可行方案（对应不同技能和风险）
3. KP调用 `request_check(active)` → 系统自动骰点
4. KP根据结果继续叙述（成功/失败都要推进剧情）

### SSE事件协议

后端通过SSE向前端推送以下事件：

| 事件 | 说明 | 前端行为 |
|------|------|----------|
| `content` | 文本块 | 追加到KP消息，Markdown渲染 |
| `dice_result` | 骰点结果 | 金色文字显示 |
| `san_loss` | 理智损失 | 显示SAN变化 |
| `damage` | HP变化 | 显示HP变化，更新侧边栏 |
| `mp_cost` | MP变化 | 显示MP变化，更新侧边栏 |
| `inventory` | 物品变化 | 显示物品增减信息 |
| `stat_change` | 属性/技能变化 | 显示新旧值对比 |
| `clue_found` | 线索发现 | 绿色通知 + 线索面板刷新 |
| `objective_update` | 目标更新 | 蓝色通知 + 委托面板刷新 |
| `done` | 流结束 | 刷新所有面板 |
| `error` | 错误 | 显示错误信息 |

### System Prompt分层

System prompt拆为两层，优化上下文管理：

- **messages[0] — 静态规则层**：KP角色设定、游戏规则、检定流程、工具使用说明（不变，可被prompt cache命中）
- **messages[1] — 动态状态层**：角色属性、已发现线索、当前目标、NPC状态（每次调用前重建）

### 对话管理

- 消息裁剪：保留最近40条消息（含system[0]+system[1]）
- 工具调用消息（tool_call + tool response）可安全裁剪，信息已融入后续assistant回复
- 支持thinking模型的 `reasoning_content` 字段回传

---

## 使用说明

### 开始游戏

1. 点击顶部 **新游戏** 按钮
2. 选择模组（或自由模式），也可以点击 **随机生成模组** 自动生成
3. 选择已有角色，或点击 **创建新角色**
4. 点击 **开始游戏**

### 游戏中操作

- 在底部输入框描述你的行动，按回车发送
- KP自动判断是否需要检定、造成伤害、增减物品等
- 骰点结果以金色文字显示，理智损失/伤害会自动更新侧边栏
- 左侧面板实时显示角色状态（HP/MP/SAN）、当前委托、已发现线索
- 线索/委托变更时，聊天窗口会显示紧凑的内联通知

### 创建角色

#### 手动创建

1. 点击顶部 **角色卡** 按钮，或在 **新游戏** 弹窗中点击 **创建新角色**
2. 填写基本信息：姓名、年龄、性别、职业、出生地、居住地、外貌描述、背景故事
3. 设置属性值：点击 **掷骰随机** 或手动输入
4. 编辑技能（可选）：点击 **展开编辑** 或使用 **快速导入**
5. 点击 **保存角色**

#### AI自动生成

1. 在角色创建页面找到 **AI 生成角色** 区域
2. 输入角色描述，例如："一个1920年代的私家侦探，擅长格斗和侦查，性格愤世嫉俗"
3. 点击 **AI 生成**，等待10-30秒
4. 自动生成：姓名、年龄、性别、职业、属性、技能分配、初始物品、背景故事
5. 检查生成结果，可手动修改后点击 **保存角色**

#### .st格式导入

支持从国内CoC跑团工具导入角色数据。在角色创建页面粘贴 `.st` 字符串，点击 **解析导入**。

```
.st Charles Ponzi-力量45str45敏捷70dex70意志50pow50体质50con50外貌80app80教育80edu80体型50siz50智力60int60侦查25图书馆使用20聆听80心理学80...
```

### 随机模组生成

1. 在 **新游戏** 弹窗中点击 **随机生成模组**
2. 选择参数：主题（恐怖/调查/冒险/悬疑）、时代、地点、难度
3. 点击 **生成模组**，等待约30-60秒
4. 生成的模组自动保存并出现在模组列表中

### GM控制台

点击顶部 **GM** 按钮打开控制台：

- **角色状态** — 直接编辑HP/MP/SAN/LUCK/属性/技能，支持满血回复
- **游戏状态** — 查看线索列表（可删除）、NPC状态、对话统计
- **快捷操作** — 注入系统消息、强制骰点结果、清空对话历史

### 存档与读档

- **存档**: 点击顶部 **存档** 按钮，输入存档名称
- **读档**: 点击顶部 **读档** 按钮，选择存档恢复

---

## 控制台命令

输入以 `/` 开头的命令可以快速执行操作。输入 `/help` 查看所有可用命令。

### 游戏命令

| 命令 | 用法 | 说明 |
|------|------|------|
| `/help` | `/help [命令名]` | 显示所有命令或查看指定命令用法 |
| `/dice` | `/dice 2d6+3` | 自由骰点，支持任意NdS+M表达式 |
| `/roll` | `/roll 侦查 [奖励骰] [惩罚骰]` | 使用角色技能值进行技能检定 |
| `/attr` | `/attr dex` | 属性检定，缩写: str/con/siz/dex/app/int/pow/edu |
| `/luck` | `/luck` | 幸运检定（d100 vs 幸运值） |
| `/san` | `/san 5` | 扣除指定数量的理智值 |
| `/hp` | `/hp -3` 或 `/hp +2` | 修改HP（负数受伤，正数恢复） |
| `/attack` | `/attack 手枪 1d10` | 攻击检定+伤害骰，命中后自动骰伤害 |
| `/inv` | `/inv` | 查看背包物品列表 |
| `/get` | `/get 手电筒 1` | 获得物品（加入背包） |
| `/drop` | `/drop 旧报纸` | 丢弃物品（从背包移除） |
| `/char` | `/char` | 查看当前角色卡完整信息 |
| `/skill` | `/skill 侦查` | 查看指定技能的详细数值 |
| `/db` | `/db` | 查看伤害加值、体格、移动率 |
| `/clue` | `/clue 发现了日记` | 记录一条已发现的线索 |
| `/clues` | `/clues` | 查看所有已记录的线索 |
| `/npc` | `/npc` | 查看NPC状态列表 |
| `/scenario` | `/scenario` | 查看当前模组背景信息 |
| `/save` | `/save 存档名` | 快速存档 |
| `/clear` | `/clear` | 清空聊天记录 |

### GM调试命令

| 命令 | 用法 | 说明 |
|------|------|------|
| `/sethp` | `/sethp 10` | 直接设置HP为指定值 |
| `/setmp` | `/setmp 10` | 直接设置MP为指定值 |
| `/setsan` | `/setsan 50` | 直接设置SAN为指定值 |
| `/setluck` | `/setluck 65` | 直接设置LUCK为指定值 |
| `/setattr` | `/setattr str 80` | 设置属性值 |
| `/setskill` | `/setskill 侦查 50` | 设置技能总值 |
| `/heal` | `/heal` | HP/MP/SAN全回复满 |
| `/insanity` | `/insanity` | 直接触发临时疯狂 |
| `/rmclue` | `/rmclue 1` | 按编号删除线索 |
| `/debug` | `/debug` | 查看keeper内部状态 |
| `/inject` | `/inject 你听到远处传来低沉的钟声` | 注入系统消息 |
| `/log` | `/log [行数]` | 查看运行日志（默认30行，最多200行） |

### 使用示例

```
/dice 2d6+3          → 自由骰点: (4+2)+3 = 9
/roll 侦查            → 技能检定: 掷出 32，目标值 25 → 失败
/roll 手枪 1 -1      → 手枪检定(奖励骰1, 惩罚骰1)
/attr dex             → 敏捷属性检定
/san 5                → SAN -5
/hp -3                → 受伤 3 点HP
/attack 斗殴 1d3+1d4  → 斗殴攻击，伤害1d3+1d4
/get 手电筒           → 获得手电筒
/skill 侦查           → 查看技能详情
/sethp 1              → HP直接设为1（GM调试）
/heal                 → 全回复（GM调试）
/debug                → 查看内部状态
/log 50               → 查看最近50条运行日志
```

---

## 角色卡

### 属性说明

| 缩写 | 名称 | 计算方式 |
|------|------|----------|
| STR | 力量 | 3d6×5 |
| CON | 体质 | 3d6×5 |
| SIZ | 体型 | (2d6+6)×5 |
| DEX | 敏捷 | 3d6×5 |
| APP | 外貌 | 3d6×5 |
| INT | 智力 | (2d6+6)×5 |
| POW | 意志 | 3d6×5 |
| EDU | 教育 | (2d6+6)×5 |

衍生属性：HP = (STR+SIZ)/10, MP = POW/5, SAN = POW, LUCK = 3d6×5

### 数据模型

```
Character
├── 基本信息: name, age, gender, occupation, birthplace, residence, appearance, backstory
├── 属性: str_, con, siz, dex, app, int_, pow, edu
├── 状态: hp/max_hp, mp/max_mp, san/max_san, luck
├── 技能: dict[str, CharacterSkill]  (base + occupation + interest = total)
└── 物品: list[InventoryItem]  (name, quantity, description, category)
```

---

## 模组管理

### 使用预置模组

项目自带示例模组（`modules/scenarios/`目录）。在 **新游戏** 弹窗中选择即可。

### 添加自定义模组

在 `modules/scenarios/` 目录下创建JSON文件，重启服务后自动识别。

### 模组JSON格式

```json
{
    "id": "my_scenario",
    "name": "模组名称",
    "era": "1920s",
    "location": "美国，波士顿",
    "summary": "一句话简介",
    "background": "完整背景故事和真相",
    "npcs": [
        {
            "name": "NPC姓名",
            "description": "外貌和性格描述",
            "attitude": "友好/中立/敌对/恐惧",
            "location": "所在位置",
            "secrets": "隐藏的秘密"
        }
    ],
    "scenes": [
        {
            "name": "场景名称",
            "description": "详细场景描写（含感官细节）",
            "clues": ["可发现的线索"],
            "connections": ["相连的场景名"],
            "events": ["可能触发的事件"]
        }
    ],
    "clues": [{"name": "线索名称", "description": "线索内容"}],
    "monsters": [
        {
            "name": "怪物名称",
            "type": "类型",
            "hp": 30,
            "san_loss": "1/1d6",
            "abilities": ["特殊能力"],
            "weakness": "弱点"
        }
    ],
    "notes": "给KP的备注"
}
```

---

## API端点

### 角色卡

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/characters` | 列出所有角色 |
| POST | `/api/characters` | 创建角色 |
| GET | `/api/characters/{id}` | 获取角色 |
| PUT | `/api/characters/{id}` | 更新角色 |
| DELETE | `/api/characters/{id}` | 删除角色 |
| POST | `/api/characters/roll` | 掷骰随机属性 |
| POST | `/api/characters/generate` | AI生成角色（接收`description`字段） |
| POST | `/api/characters/{id}/inventory` | 添加物品 |
| DELETE | `/api/characters/{id}/inventory/{name}` | 删除物品 |

### 模组

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/scenarios` | 列出所有模组 |
| GET | `/api/scenarios/{id}` | 获取模组详情 |
| POST | `/api/scenarios/generate` | AI生成模组 |

### 游戏会话

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/session/start` | 开始游戏会话 |
| POST | `/api/session/message` | 发送消息（SSE流式响应） |
| GET | `/api/session/state` | 获取当前状态 |
| GET | `/api/session/quest` | 获取委托和线索 |
| POST | `/api/session/dice-result` | 注入骰点结果 |
| POST | `/api/session/save` | 保存会话 |
| POST | `/api/session/load` | 加载会话 |
| GET | `/api/sessions` | 列出所有存档 |
| DELETE | `/api/sessions/{id}` | 删除存档 |

### 其他

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/dice/roll` | 骰点（任意表达式） |
| POST | `/api/dice/check` | 技能检定 |
| POST | `/api/command` | 执行斜杠命令 |
| GET | `/api/gm/state` | GM状态 |
| POST | `/api/gm/set-stats` | GM修改属性 |

---

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DEEPSEEK_API_KEY` | API密钥 | 无（必填） |
| `DEEPSEEK_BASE_URL` | API地址 | `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | 模型名称 | `deepseek-chat` |

## 数据库

SQLite数据库位于 `data/db/coc_agent.db`，包含两张表：

- **characters** — 角色卡（id, name, data[JSON], created_at, updated_at）
- **sessions** — 存档（id, name, character_id, keeper_state[JSON], created_at, updated_at）

## 依赖

- `fastapi` — Web框架
- `uvicorn` — ASGI服务器
- `openai` — LLM API客户端（兼容DeepSeek）
- `python-dotenv` — 环境变量管理
- `aiosqlite` — 异步SQLite
- `jinja2` — 模板引擎
