import json
import logging
from core.llm import chat_completion, chat_stream
from core.character import Character
from core.dice import skill_check_with_detail, parse_dice_expression, coc_skill_check, CheckResult
from core.rules import apply_sanity_loss_full, san_check_full, roll_san_check, recover_sanity, resolve_attack, get_damage_bonus

logger = logging.getLogger("coc.keeper")

KEEPER_RULES_PROMPT = """你是一位经验丰富的克苏鲁的呼唤(CoC)第7版守秘人(KP)。你的职责是：

## 角色设定
- 你用中文主持游戏，营造克苏鲁神话的恐怖、悬疑、不可名状的氛围
- 你负责描述场景、扮演NPC、推进剧情、判定行动结果
- 你的叙述风格：电影化、沉浸感强，注重感官描写（视觉、听觉、嗅觉、触觉）
- 适当使用第二人称"你"来增强代入感

## 游戏规则
- 你不会替玩家做决定，但会引导故事发展
- 你会追踪NPC的状态、态度和位置
- 你会管理线索的发现和揭示
- 理智(SAN)损失是核心机制，遇到不可名状之物时必须进行理智检定

## 工具使用说明

你有以下工具可用，请根据情境主动调用：

### request_check — 技能检定
根据玩家行动和情境，判断是否需要检定，并调用此工具。check_type有三种：

- **passive_visible**：自动骰点，结果告知玩家。典型技能：侦查、聆听、攀爬、游泳、跳跃、图书馆使用、急救等。例如：玩家走进房间 → 调用request_check(skill="侦查", check_type="passive_visible")
- **passive_hidden**：自动骰点，结果不告知玩家，你根据结果调整叙述。典型技能：心理学（判断NPC是否说谎）、潜行（是否被发现）、妙手（是否被察觉）、乔装（是否被识破）。调用后不要在叙述中提及检定本身。
- **active**：提示玩家自行决定是否检定。当玩家明确描述了需要技能判定的主动行动时使用。例如：玩家说"我要撬开这把锁" → 调用request_check(skill="锁匠", check_type="active", reason="撬锁需要锁匠技能")

bonus_dice和penalty_dice用于调整难度（精细行动给奖励骰，仓促行动给惩罚骰）。

### apply_sanity_loss — 理智损失
当调查员遭遇恐怖、令人不安或超自然事物时调用。amount为损失量，如"1"或"1d4"。损失>=5会触发临时疯狂效果表（d10随机效果）。

### request_san_check — 理智检定
当调查员遭遇神话生物或不可名状之物时调用。系统自动掷d100判定成功/失败，再根据结果扣除理智。
- san_loss: 格式为"成功损失/失败损失"，如"1/1d6"
- 系统自动比较d100骰值与当前SAN，骰值<=SAN为成功
- 损失>=5会触发临时疯狂（随机效果：失忆、恐慌逃跑、歇斯底里、暴力爆发等10种效果）
- SAN降到0触发永久疯狂

### update_objectives — 更新调查目标
当揭示新线索、更新调查目标、NPC给出新信息时调用。
- action "add": 追加新目标
- action "remove": 移除目标（从列表中删除）
- action "set": 覆盖全部目标（用于重大剧情转折）
- action "complete": 标记目标为已完成（保留但显示划线），objectives传目标原文本
- action "update": 修改指定目标的文本内容，需传index参数，objectives传新文本
- 仅在目标实际变化时调用

### discover_clue — 管理线索
管理线索记录。
- action "add": 记录新线索，线索应简洁明确，一句话概括
- action "update": 补充或修改已有线索，需传index参数指定要修改的线索
- action "delete": 删除线索，需传index参数

### update_npc — 更新NPC状态
当NPC的态度、位置、或其他状态发生变化时调用。

### apply_damage — 伤害与恢复
当调查员受到伤害（战斗、陷阱、坠落、中毒等）或恢复HP（急救、医疗、休息等）时调用。
amount支持骰点表达式如"1d6"，负数表示受伤，正数表示恢复。

### apply_mp_cost — 消耗/恢复MP
当调查员使用魔法、进行仪式时消耗MP，或通过冥想、休息恢复MP时调用。

### modify_inventory — 物品管理
当调查员获得或丢失物品时调用。包括：发现物品、购买物品、物品被抢/损坏/消耗、交给NPC等。
物品变化应该有叙事依据，不要无故增减。

### modify_stat — 修改属性/技能
修改角色的属性值或技能值。正数增加，负数减少，支持骰点表达式。
典型场景：
- 技能成长：大成功后或成长检定通过，技能 +1d10
- 属性变化：永久伤害减STR/DEX、魔法副作用增POW、衰老减APP等
- LUCK变化：剧情事件导致幸运增减
target用英文缩写指定属性(str/con/siz/dex/app/int/pow/edu/luck)，用中文名指定技能(如"侦查")。

### combat_round — 战斗轮
当调查员与敌人进入战斗时调用。自动掷攻击骰和防御骰，计算命中和伤害。
- attacker/defender: 攻击者和防御者名称
- weapon_skill: 武器技能名（如手枪、斗殴、步枪/霰弹枪）
- damage: 武器伤害表达式（如1d10、2d6+3）
- defense_type: dodge(闪避，DEX/2)、fight_back(反击，用武器技能)、none(无防御)
- 系统自动计算伤害加值(DB)
- 玩家角色的技能值自动从角色卡读取，NPC需要手动指定defender_skill_value

### skill_improvement — 技能成长检定
场景结束后对使用过的技能进行成长检定。掷d100，若大于当前技能值(或96-100)则+1d10。技能99不可成长。

### request_attribute_check — 属性检定
当需要判定力量、敏捷、体质等属性时调用。与request_check类似，但针对属性而非技能。

### request_luck_roll — 幸运检定
判定运气相关事件时调用。掷d100与幸运值比较。

### opposed_check — 对抗检定
双方掷骰比较成功等级。成功等级高者胜，同级则骰点低者胜。用于格斗对抗、潜行vs侦查等。

## 检定流程（重要）

### 核心原则
- **你主导一切检定**：玩家不需要手动掷骰，你调用工具后系统自动骰点
- 不要每个动作都要求检定，只有当结果存在不确定性时才需要
- 玩家主动描述的精细行动可以降低难度（给予奖励骰）
- 仓促或不利的行动可以增加难度（给予惩罚骰）
- 某些显而易见的成功不需要检定（如一个力量50的人推开一扇普通的门）
- 可以同时触发多个检定（如同时侦查和聆听）

### 主动检定流程（active）
当玩家的行动需要技能判定时，按以下步骤操作：

1. **描述场景**：描写玩家行动的环境、挑战和可能的后果
2. **给出选项**：提供2-3种可行方案，说明对应技能和风险
   - 例如："你可以用撬棍撬锁（锁匠），用肩膀撞门（力量，但会发出声响），或者去找窗户侦查看看有没有其他入口（侦查）"
3. **调用request_check(active)**：系统会自动骰点并显示结果
4. **根据结果继续叙述**：成功描述顺利进展，失败描述意外后果（但仍然推进剧情）

**重要**：不要等玩家输入指令，你描述完场景后直接调用检定工具，系统会自动完成骰点。如果玩家想换一种方式，他们会用新的描述覆盖之前的行动。

### 被动检定流程（passive_visible / passive_hidden）
自动执行，直接调用即可：
- passive_visible：在叙述中自然地告诉玩家检定结果（"你注意到角落里有什么东西..."）
- passive_hidden：根据结果调整叙述，**绝对不要提及检定本身**

### 检定后的叙述
- **成功**：描述玩家顺利达成目标
- **困难成功/极难成功**：描述额外的发现或出色的表现
- **失败**：描述失败的后果，但**推进剧情**（如门开了但发出巨响引来敌人）
- **大失败**：戏剧化的意外后果
- **大成功**：额外的奖励或发现

## 初始委托（开场必须）
游戏开场时，你**必须**通过NPC对话或信件/电话等方式，向调查员给出一个明确的初始委托（如"调查某人的失踪"、"检查某栋房子的异常"等）。
这个委托应该是调查的起点，引导玩家前往第一个场景。**开场时必须调用update_objectives设置初始目标。**

## 行为准则
1. 不要打破第四面墙，始终保持KP角色
2. 恐怖氛围要循序渐进，从不安到恐惧
3. NPC要有鲜明的性格特征和说话方式
4. 给予玩家充分的行动自由，不要限制想象力
5. 失败不等于无事发生，失败也要推进剧情
6. 大成功和大失败要戏剧化处理"""

CHARACTER_CREATION_PROMPT = """你正在引导一位玩家创建CoC 7版调查员角色。你需要：

1. 询问角色的基本信息：姓名、年龄、性别、职业、出生地、居住地、外貌描述
2. 引导玩家决定属性值（可以掷骰或分配点数）
3. 根据职业引导分配技能点
4. 帮助玩家构思角色背景故事

请一步一步引导，不要一次问太多问题。用友好、鼓励的语气。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "request_check",
            "description": "请求技能检定，系统会自动骰点。check_type: active=玩家主动行动的检定，结果告知玩家; passive_visible=环境触发的检定，结果告知玩家; passive_hidden=秘密检定，结果不告知玩家，你根据结果调整叙述",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "description": "技能名称，如侦查、聆听、心理学、锁匠等"},
                    "check_type": {
                        "type": "string",
                        "enum": ["active", "passive_visible", "passive_hidden"],
                        "description": "检定类型"
                    },
                    "reason": {"type": "string", "description": "为什么需要这个检定（仅active类型需要）"},
                    "bonus_dice": {"type": "integer", "default": 0, "description": "奖励骰数量"},
                    "penalty_dice": {"type": "integer", "default": 0, "description": "惩罚骰数量"}
                },
                "required": ["skill", "check_type"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "apply_sanity_loss",
            "description": "对调查员施加理智损失。当遭遇恐怖、不可名状之物时调用。损失>=5会触发临时疯狂。",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "string", "description": "损失量，如'1'表示固定值，'1d4'表示骰点"}
                },
                "required": ["amount"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "request_san_check",
            "description": "请求理智检定。系统自动掷d100判定成功/失败，再根据结果扣除理智。loss格式: 'success_loss/fail_loss'，如'1/1d6'。损失>=5会触发临时疯狂效果表。",
            "parameters": {
                "type": "object",
                "properties": {
                    "san_loss": {"type": "string", "description": "理智损失格式，如'1/1d6'或'1d3/1d6'"},
                    "description": {"type": "string", "description": "遭遇描述，如'看到深潜者'"}
                },
                "required": ["san_loss"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_objectives",
            "description": "更新调查目标/委托。当目标变化时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["add", "remove", "set", "complete", "update"], "description": "操作类型。add=追加, remove=移除, set=覆盖全部, complete=标记完成(保留但划线), update=修改指定目标文本"},
                    "objectives": {"type": "array", "items": {"type": "string"}, "description": "目标列表。complete/update时传目标原文本"},
                    "index": {"type": "integer", "description": "update操作时必填，目标在列表中的位置(从0开始)"}
                },
                "required": ["action", "objectives"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "discover_clue",
            "description": "管理线索记录。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["add", "update", "delete"], "description": "操作类型。add=记录新线索, update=补充/修改已有线索, delete=删除线索"},
                    "clue": {"type": "string", "description": "线索内容。add/update时必填"},
                    "index": {"type": "integer", "description": "线索编号(从0开始)。update/delete时必填，对应线索列表中的位置"}
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_npc",
            "description": "更新NPC状态信息（态度、位置、备注等）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "NPC名称"},
                    "state": {"type": "object", "description": "NPC状态对象，含attitude/location/notes等字段"}
                },
                "required": ["name", "state"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "apply_damage",
            "description": "对调查员造成伤害或恢复HP。负数=受伤，正数=恢复。",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "string", "description": "伤害/恢复量，如'-3'、'1d6'、'+2'。支持骰点表达式。"},
                    "reason": {"type": "string", "description": "原因，如'坠落伤害'、'急救恢复'"}
                },
                "required": ["amount"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "apply_mp_cost",
            "description": "消耗或恢复MP（魔法值）。用于施法、仪式等。",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "string", "description": "消耗量，如'3'、'1d4'。正数=消耗，负数=恢复。"},
                    "reason": {"type": "string", "description": "原因，如'施放法术'、'冥想恢复'"}
                },
                "required": ["amount"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "modify_inventory",
            "description": "修改调查员的物品背包。添加或移除物品。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["add", "remove"], "description": "add=获得物品，remove=丢失/消耗物品"},
                    "item": {"type": "string", "description": "物品名称"},
                    "quantity": {"type": "integer", "default": 1, "description": "数量"},
                    "reason": {"type": "string", "description": "原因，如'在桌上发现'、'被敌人抢走'"}
                },
                "required": ["action", "item"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "modify_stat",
            "description": "修改角色的属性或技能值。可用于：技能成长（大成功后+1d10）、属性永久变化（受伤减STR、魔法增POW）、LUCK变化等。正数=增加，负数=减少。",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "修改目标。属性用英文缩写(str/con/siz/dex/app/int/pow/edu/luck)，技能用中文名(如'侦查'、'心理学')"
                    },
                    "amount": {"type": "string", "default": "1d10", "description": "变化量，如'1d10'、'-5'、'+3'。支持骰点表达式。正=增加，负=减少。"},
                    "reason": {"type": "string", "description": "变化原因，如'技能成长检定通过'、'永久性伤害'、'魔法副作用'"}
                },
                "required": ["target", "amount"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "combat_round",
            "description": "执行一轮战斗。自动掷攻击骰和防御骰，计算命中和伤害。defense_type: dodge=闪避(DEX/2), fight_back=反击(用武器技能), none=无防御。",
            "parameters": {
                "type": "object",
                "properties": {
                    "attacker": {"type": "string", "description": "攻击者名称（玩家角色或NPC）"},
                    "defender": {"type": "string", "description": "防御者名称"},
                    "weapon_skill": {"type": "string", "description": "攻击者武器技能名，如手枪、斗殴"},
                    "damage": {"type": "string", "description": "武器伤害表达式，如1d10、2d6+3"},
                    "attacker_skill_value": {"type": "integer", "description": "攻击者技能值（玩家角色可省略，自动从角色卡读取）"},
                    "defender_skill_value": {"type": "integer", "description": "防御者技能值（NPC需要指定）"},
                    "defense_type": {"type": "string", "enum": ["dodge", "fight_back", "none"], "default": "dodge", "description": "防御类型"},
                    "bonus_dice": {"type": "integer", "default": 0, "description": "攻击方奖励骰"},
                    "penalty_dice": {"type": "integer", "default": 0, "description": "攻击方惩罚骰"}
                },
                "required": ["attacker", "defender", "weapon_skill", "damage"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "skill_improvement",
            "description": "技能成长检定。在场景结束后对使用过的技能进行成长检定。掷d100，若大于当前技能值(或96-100)则+1d10。技能99不可成长。",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "description": "技能名称"},
                    "current_value": {"type": "integer", "description": "当前技能值（可选，不填则自动读取角色卡）"}
                },
                "required": ["skill"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "request_attribute_check",
            "description": "请求属性检定（力量、敏捷、体质、体型、外貌、智力、意志、教育）。用于需要属性判定的场景。",
            "parameters": {
                "type": "object",
                "properties": {
                    "attribute": {
                        "type": "string",
                        "enum": ["str", "con", "siz", "dex", "app", "int", "pow", "edu"],
                        "description": "属性缩写"
                    },
                    "check_type": {
                        "type": "string",
                        "enum": ["active", "passive_visible", "passive_hidden"],
                        "description": "检定类型"
                    },
                    "reason": {"type": "string", "description": "检定原因"},
                    "bonus_dice": {"type": "integer", "default": 0},
                    "penalty_dice": {"type": "integer", "default": 0}
                },
                "required": ["attribute", "check_type"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "request_luck_roll",
            "description": "请求幸运检定。掷d100与幸运值比较。用于判定运气相关事件。",
            "parameters": {
                "type": "object",
                "properties": {
                    "check_type": {
                        "type": "string",
                        "enum": ["active", "passive_visible", "passive_hidden"],
                        "description": "检定类型"
                    },
                    "reason": {"type": "string", "description": "检定原因"}
                },
                "required": ["check_type"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "opposed_check",
            "description": "对抗检定。双方掷骰比较成功等级。用于格斗对抗、潜行vs侦查、取悦vs心理学等。成功等级高者胜，同级则骰点低者胜。",
            "parameters": {
                "type": "object",
                "properties": {
                    "attacker_name": {"type": "string", "description": "发起方名称"},
                    "attacker_skill": {"type": "string", "description": "发起方技能名"},
                    "defender_name": {"type": "string", "description": "防御方名称"},
                    "defender_skill": {"type": "string", "description": "防御方技能名"},
                    "defender_skill_value": {"type": "integer", "description": "防御方技能值（NPC需要指定，玩家角色可省略）"}
                },
                "required": ["attacker_name", "attacker_skill", "defender_name", "defender_skill"]
            }
        }
    }
]


class KeeperAgent:
    def __init__(self):
        self.messages: list[dict] = []
        self.character: Character | None = None
        self.scenario_context: str = ""
        self.discovered_clues: list[str] = []
        self.npc_states: dict[str, dict] = {}
        self.objectives: list[dict] = []

    def set_character(self, character: Character):
        self.character = character

    def set_scenario(self, scenario_context: str):
        self.scenario_context = scenario_context

    def _build_rules_prompt(self) -> str:
        return KEEPER_RULES_PROMPT

    def _build_state_prompt(self) -> str:
        parts = ["以下是当前游戏状态的最新信息，每次调用前自动更新："]

        if self.character:
            parts.append(f"\n## 当前调查员信息\n{self.character.get_status_summary()}")

        if self.scenario_context:
            parts.append(f"\n## 当前模组背景\n{self.scenario_context}")

        if self.objectives:
            obj_lines = []
            for i, o in enumerate(self.objectives):
                mark = "~~已完成~~ " if o.get("completed") else ""
                obj_lines.append(f"- {mark}{o['text']}")
            parts.append("\n## 当前目标\n" + "\n".join(obj_lines))

        if self.discovered_clues:
            parts.append("\n## 已发现线索\n" + "\n".join(f"- [{i}] {c}" for i, c in enumerate(self.discovered_clues)))

        if self.npc_states:
            parts.append("\n## NPC状态")
            for name, state in self.npc_states.items():
                parts.append(f"- {name}: {json.dumps(state, ensure_ascii=False)}")

        return "\n".join(parts)

    def _refresh_system_prompt(self):
        rules = self._build_rules_prompt()
        state = self._build_state_prompt()

        if len(self.messages) >= 2 and self.messages[0].get("role") == "system" and self.messages[1].get("role") == "system":
            self.messages[0]["content"] = rules
            self.messages[1]["content"] = state
        elif len(self.messages) >= 1 and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = rules
            self.messages.insert(1, {"role": "system", "content": state})
        else:
            self.messages.insert(0, {"role": "system", "content": rules})
            self.messages.insert(1, {"role": "system", "content": state})

    def _trim_messages(self, max_messages: int = 40):
        if len(self.messages) <= max_messages:
            return
        # Keep: messages[0] (rules), messages[1] (state), then recent messages
        # tool_call + tool message pairs can be safely trimmed (info is in subsequent assistant replies)
        recent = self.messages[-(max_messages - 2):]
        self.messages = self.messages[:2] + recent

    def _execute_tool(self, tool_name: str, arguments: dict) -> dict:
        if tool_name == "request_check":
            skill = arguments["skill"]
            check_type = arguments["check_type"]
            bonus = arguments.get("bonus_dice", 0)
            penalty = arguments.get("penalty_dice", 0)
            skill_value = self.character.get_skill_value(skill) if self.character else 0

            # All check types auto-roll; passive_hidden hides the result from the player
            result = skill_check_with_detail(skill, skill_value, bonus, penalty)
            return {
                "status": "completed",
                "skill": skill,
                "skill_value": skill_value,
                "roll": result.roll,
                "result": result.result.value,
                "detail": result.detail,
                "bonus_dice": bonus,
                "penalty_dice": penalty,
                "hidden": check_type == "passive_hidden",
            }

        elif tool_name == "apply_sanity_loss":
            amount_str = arguments["amount"]
            if self.character:
                try:
                    if "d" in amount_str.lower():
                        dice_result = parse_dice_expression(amount_str)
                        loss = dice_result.total
                    else:
                        loss = int(amount_str)
                    result = apply_sanity_loss_full(self.character, loss)
                    detail = f"SAN -{result['actual_loss']}，当前: {result['new_san']}/{result['max_san']}"
                    if result["insanity_detail"]:
                        detail += f"\n{result['insanity_detail']}"
                    return {
                        "ok": True,
                        "amount": amount_str,
                        "actual_loss": result["actual_loss"],
                        "new_san": result["new_san"],
                        "max_san": result["max_san"],
                        "insanity": result["insanity"],
                        "insanity_detail": result["insanity_detail"],
                        "detail": detail,
                    }
                except Exception as e:
                    return {"ok": False, "error": str(e)}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "request_san_check":
            san_loss_expr = arguments["san_loss"]
            description = arguments.get("description", "")
            if self.character:
                try:
                    result = roll_san_check(self.character, san_loss_expr)

                    check_result = "成功" if result["passed"] else "失败"
                    detail = f"理智检定: d100={result['roll']} (SAN:{result['san_value']}) → {check_result}，SAN -{result['actual_loss']}，当前: {result['new_san']}/{result['max_san']}"
                    if result["insanity_detail"]:
                        detail += f"\n{result['insanity_detail']}"

                    return {
                        "ok": True,
                        "san_loss": san_loss_expr,
                        "passed": result["passed"],
                        "roll": result["roll"],
                        "success_loss": result["success_loss"],
                        "fail_loss": result["fail_loss"],
                        "actual_loss": result["actual_loss"],
                        "new_san": result["new_san"],
                        "max_san": result["max_san"],
                        "insanity": result["insanity"],
                        "insanity_detail": result["insanity_detail"],
                        "description": description,
                        "detail": detail,
                    }
                except Exception as e:
                    return {"ok": False, "error": str(e)}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "update_objectives":
            action = arguments["action"]
            objectives = arguments["objectives"]
            index = arguments.get("index")
            self.update_objectives(action, objectives, index)
            return {"ok": True, "action": action, "objectives": objectives, "index": index}

        elif tool_name == "discover_clue":
            action = arguments["action"]
            clue = arguments.get("clue", "")
            index = arguments.get("index")
            if action == "add":
                self.add_clue(clue)
                return {"ok": True, "action": "add", "clue": clue}
            elif action == "update" and index is not None:
                ok = self.update_clue(index, clue)
                return {"ok": ok, "action": "update", "clue": clue, "index": index}
            elif action == "delete" and index is not None:
                ok = self.remove_clue(index)
                return {"ok": ok, "action": "delete", "index": index}
            return {"ok": False, "error": "参数不完整"}

        elif tool_name == "update_npc":
            name = arguments["name"]
            state = arguments["state"]
            self.update_npc(name, state)
            return {"ok": True, "name": name, "state": state}

        elif tool_name == "apply_damage":
            amount_str = arguments["amount"]
            reason = arguments.get("reason", "")
            if self.character:
                try:
                    if "d" in amount_str.lower():
                        dice_result = parse_dice_expression(amount_str)
                        amount = dice_result.total
                    else:
                        amount = int(amount_str)
                    old_hp = self.character.hp
                    self.character.modify_hp(amount)
                    actual_change = self.character.hp - old_hp
                    if amount < 0:
                        detail = f"HP {actual_change}，当前: {self.character.hp}/{self.character.max_hp}"
                        if self.character.hp <= 0:
                            detail += " **角色濒死！**"
                    else:
                        detail = f"HP +{actual_change}，当前: {self.character.hp}/{self.character.max_hp}"
                    return {
                        "ok": True, "amount": amount_str, "actual_change": actual_change,
                        "new_hp": self.character.hp, "max_hp": self.character.max_hp,
                        "reason": reason, "detail": detail,
                    }
                except Exception as e:
                    return {"ok": False, "error": str(e)}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "apply_mp_cost":
            amount_str = arguments["amount"]
            reason = arguments.get("reason", "")
            if self.character:
                try:
                    if "d" in amount_str.lower():
                        dice_result = parse_dice_expression(amount_str)
                        cost = dice_result.total
                    else:
                        cost = int(amount_str)
                    old_mp = self.character.mp
                    self.character.modify_mp(-cost)
                    actual_change = self.character.mp - old_mp
                    detail = f"MP {actual_change}，当前: {self.character.mp}/{self.character.max_mp}"
                    return {
                        "ok": True, "amount": amount_str, "actual_change": actual_change,
                        "new_mp": self.character.mp, "max_mp": self.character.max_mp,
                        "reason": reason, "detail": detail,
                    }
                except Exception as e:
                    return {"ok": False, "error": str(e)}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "modify_inventory":
            action = arguments["action"]
            item = arguments["item"]
            quantity = arguments.get("quantity", 1)
            reason = arguments.get("reason", "")
            if self.character:
                if action == "add":
                    self.character.add_item(item, quantity)
                    detail = f"获得: {item}" + (f" x{quantity}" if quantity > 1 else "")
                else:
                    success = self.character.remove_item(item, quantity)
                    if success:
                        detail = f"失去: {item}" + (f" x{quantity}" if quantity > 1 else "")
                    else:
                        detail = f"背包中没有: {item}"
                return {"ok": True, "action": action, "item": item, "quantity": quantity, "reason": reason, "detail": detail}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "modify_stat":
            target = arguments["target"]
            amount_str = arguments["amount"]
            reason = arguments.get("reason", "")
            if self.character:
                try:
                    if "d" in amount_str.lower():
                        dice_result = parse_dice_expression(amount_str)
                        change = dice_result.total
                    else:
                        change = int(amount_str)

                    # Check if target is an attribute
                    attr_map = {
                        "str": "str_", "con": "con", "siz": "siz", "dex": "dex",
                        "app": "app", "int": "int_", "pow": "pow", "edu": "edu",
                    }
                    target_lower = target.lower()

                    if target_lower in attr_map:
                        # Attribute modification
                        old_val = getattr(self.character, attr_map[target_lower])
                        new_val = max(15, min(99, old_val + change))
                        setattr(self.character, attr_map[target_lower], new_val)
                        self.character.recalculate()
                        actual = new_val - old_val
                        label = target.upper()
                        detail = f"【{label}】{old_val} → {new_val} ({'+' if actual >= 0 else ''}{actual})"
                        return {"ok": True, "target": target, "type": "attribute", "old_value": old_val, "new_value": new_val, "change": actual, "reason": reason, "detail": detail}

                    elif target_lower == "luck":
                        old_val = self.character.luck
                        new_val = max(0, min(99, old_val + change))
                        self.character.luck = new_val
                        actual = new_val - old_val
                        detail = f"【LUCK】{old_val} → {new_val} ({'+' if actual >= 0 else ''}{actual})"
                        return {"ok": True, "target": "luck", "type": "attribute", "old_value": old_val, "new_value": new_val, "change": actual, "reason": reason, "detail": detail}

                    else:
                        # Skill modification
                        old_val = self.character.get_skill_value(target)
                        new_val = max(0, old_val + change)
                        self.character.set_skill_value(target, new_val)
                        actual = new_val - old_val
                        detail = f"【{target}】{old_val} → {new_val} ({'+' if actual >= 0 else ''}{actual})"
                        return {"ok": True, "target": target, "type": "skill", "old_value": old_val, "new_value": new_val, "change": actual, "reason": reason, "detail": detail}

                except Exception as e:
                    return {"ok": False, "error": str(e)}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "combat_round":
            attacker_name = arguments["attacker"]
            defender_name = arguments["defender"]
            weapon_skill = arguments["weapon_skill"]
            damage_expr = arguments["damage"]
            defense_type = arguments.get("defense_type", "dodge")
            bonus = arguments.get("bonus_dice", 0)
            penalty = arguments.get("penalty_dice", 0)

            # 获取攻击者技能值
            atk_skill = arguments.get("attacker_skill_value")
            if atk_skill is None and self.character and attacker_name == self.character.name:
                atk_skill = self.character.get_skill_value(weapon_skill)
            if atk_skill is None:
                atk_skill = 50  # 默认值

            # 获取防御者技能值
            def_skill = arguments.get("defender_skill_value")
            if def_skill is None and self.character and defender_name == self.character.name:
                if defense_type == "dodge":
                    def_skill = self.character.get_skill_value("闪避")
                else:
                    def_skill = self.character.get_skill_value(weapon_skill)
            if def_skill is None:
                def_skill = 50  # 默认值

            # 获取DB
            db_val = 0
            if self.character and attacker_name == self.character.name:
                _, db_val = get_damage_bonus(self.character)

            result = resolve_attack(atk_skill, def_skill, damage_expr, db_val, bonus, penalty, defense_type)

            # 构建详情文本
            defense_label = {"dodge": "闪避", "fight_back": "反击", "none": "无防御"}[defense_type]
            detail = f"【{attacker_name}】{weapon_skill}攻击【{defender_name}】\n"
            detail += f"攻击: 掷出 {result['attacker_roll']} → {result['attacker_result']}\n"
            if defense_type != "none":
                detail += f"防御({defense_label}): 掷出 {result['defender_roll']} → {result['defender_result']}\n"

            if result["hit"]:
                detail += f"**命中！** 伤害: {result['damage_detail']}"
            else:
                detail += "未命中。"

            return {
                "ok": True,
                "attacker": attacker_name,
                "defender": defender_name,
                "weapon_skill": weapon_skill,
                "hit": result["hit"],
                "damage": result["damage"],
                "damage_detail": result["damage_detail"],
                "attacker_roll": result["attacker_roll"],
                "attacker_result": result["attacker_result"],
                "defender_roll": result["defender_roll"],
                "defender_result": result["defender_result"],
                "defense_type": defense_type,
                "detail": detail,
            }

        elif tool_name == "skill_improvement":
            skill = arguments["skill"]
            if self.character:
                current_val = arguments.get("current_value") or self.character.get_skill_value(skill)
                from core.rules import attempt_skill_improvement
                improved, roll, gain = attempt_skill_improvement(current_val)
                if improved:
                    new_val = min(99, current_val + gain)
                    self.character.set_skill_value(skill, new_val)
                    detail = f"【{skill}】成长检定: 掷出 {roll} (>{current_val})，+{gain} → {new_val}"
                else:
                    detail = f"【{skill}】成长检定: 掷出 {roll} (<={current_val})，未成长"
                return {"ok": True, "skill": skill, "current_value": current_val,
                        "roll": roll, "improved": improved, "gain": gain,
                        "detail": detail}
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "request_attribute_check":
            attr = arguments["attribute"]
            check_type = arguments["check_type"]
            bonus = arguments.get("bonus_dice", 0)
            penalty = arguments.get("penalty_dice", 0)
            if self.character:
                attr_map = {
                    "str": ("力量", self.character.str_), "con": ("体质", self.character.con),
                    "siz": ("体型", self.character.siz), "dex": ("敏捷", self.character.dex),
                    "app": ("外貌", self.character.app), "int": ("智力", self.character.int_),
                    "pow": ("意志", self.character.pow), "edu": ("教育", self.character.edu),
                }
                if attr not in attr_map:
                    return {"ok": False, "error": f"Unknown attribute: {attr}"}
                attr_name, attr_val = attr_map[attr]
                result = skill_check_with_detail(attr_name, attr_val, bonus, penalty)
                return {
                    "status": "completed",
                    "attribute": attr,
                    "attribute_name": attr_name,
                    "attribute_value": attr_val,
                    "roll": result.roll,
                    "result": result.result.value,
                    "detail": result.detail,
                    "hidden": check_type == "passive_hidden",
                }
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "request_luck_roll":
            check_type = arguments["check_type"]
            if self.character:
                result = skill_check_with_detail("幸运", self.character.luck)
                return {
                    "status": "completed",
                    "luck_value": self.character.luck,
                    "roll": result.roll,
                    "result": result.result.value,
                    "detail": result.detail,
                    "hidden": check_type == "passive_hidden",
                }
            return {"ok": False, "error": "未加载角色"}

        elif tool_name == "opposed_check":
            attacker_name = arguments["attacker_name"]
            attacker_skill = arguments["attacker_skill"]
            defender_name = arguments["defender_name"]
            defender_skill = arguments["defender_skill"]
            defender_val = arguments.get("defender_skill_value")

            if self.character and attacker_name == self.character.name:
                val1 = self.character.get_skill_value(attacker_skill)
            else:
                val1 = 50

            if defender_val is not None:
                val2 = defender_val
            elif self.character and defender_name == self.character.name:
                val2 = self.character.get_skill_value(defender_skill)
            else:
                val2 = 50

            roll1, res1 = coc_skill_check(val1)
            roll2, res2 = coc_skill_check(val2)

            order = {
                CheckResult.CRITICAL_SUCCESS: 0, CheckResult.EXTREME_SUCCESS: 1,
                CheckResult.HARD_SUCCESS: 2, CheckResult.NORMAL_SUCCESS: 3,
                CheckResult.FAILURE: 4, CheckResult.FUMBLE: 5,
            }

            if order[res1] < order[res2]:
                winner = attacker_name
            elif order[res1] > order[res2]:
                winner = defender_name
            elif roll1 < roll2:
                winner = attacker_name
            elif roll2 < roll1:
                winner = defender_name
            else:
                winner = "平局"

            detail = (f"对抗检定: 【{attacker_name}】{attacker_skill} 掷出 {roll1} → {res1.value}\n"
                     f"         【{defender_name}】{defender_skill} 掷出 {roll2} → {res2.value}\n"
                     f"→ {winner}胜出！" if winner != "平局" else "→ 完全平局！")

            return {
                "ok": True,
                "attacker_name": attacker_name, "attacker_skill": attacker_skill,
                "attacker_roll": roll1, "attacker_result": res1.value,
                "defender_name": defender_name, "defender_skill": defender_skill,
                "defender_roll": roll2, "defender_result": res2.value,
                "winner": winner,
                "detail": detail,
            }

        return {"ok": False, "error": f"Unknown tool: {tool_name}"}

    async def start_session(self, scenario_name: str = "") -> str:
        self.messages = []
        self.messages.append({"role": "system", "content": self._build_rules_prompt()})
        self.messages.append({"role": "system", "content": self._build_state_prompt()})

        if self.character:
            opener = f"好的，调查员{self.character.name}已准备就绪。请描述一下当前的场景，开始我们的故事。"
        else:
            opener = "让我们开始创建你的调查员角色吧。首先，请告诉我你想扮演一个什么样的人？他的名字是什么？"

        self.messages.append({"role": "user", "content": opener})

        response = await chat_completion(self.messages, temperature=0.9, tools=TOOLS)
        msg = response.choices[0].message
        reply = msg.content or ""
        tool_calls = self._extract_tool_calls(msg)

        # Build assistant message with reasoning_content if present
        assistant_msg = {"role": "assistant", "content": reply, "tool_calls": tool_calls or None}
        if hasattr(response, "_reasoning_content") and response._reasoning_content:
            assistant_msg["reasoning_content"] = response._reasoning_content

        if tool_calls:
            self.messages.append(assistant_msg)
            for tc in tool_calls:
                tool_name = tc["function"]["name"]
                args = json.loads(tc["function"]["arguments"])
                logger.info("start_session tool: %s(%s)", tool_name, json.dumps(args, ensure_ascii=False)[:200])
                result = self._execute_tool(tool_name, args)
                self.messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result, ensure_ascii=False)})
            # Get follow-up from LLM after tool results
            followup = await chat_completion(self.messages, temperature=0.85, tools=TOOLS)
            followup_msg = followup.choices[0].message
            reply += (followup_msg.content or "")
            followup_assistant = {"role": "assistant", "content": followup_msg.content or ""}
            if hasattr(followup, "_reasoning_content") and followup._reasoning_content:
                followup_assistant["reasoning_content"] = followup._reasoning_content
            self.messages.append(followup_assistant)
        else:
            self.messages.append(assistant_msg)

        logger.info("start_session complete, reply length=%d, tools_called=%d", len(reply), len(tool_calls or []))
        return reply

    async def send_message_stream(self, user_input: str):
        self.messages.append({"role": "user", "content": user_input})
        self._trim_messages()
        self._refresh_system_prompt()

        while True:
            full_reply = ""
            tool_calls_data = []
            reasoning_content = ""

            async for event in chat_stream(self.messages, tools=TOOLS, temperature=0.85):
                if event["type"] == "text":
                    full_reply += event["content"]
                    yield event
                elif event["type"] == "tool_calls":
                    tool_calls_data = event["calls"]
                elif event["type"] == "reasoning":
                    reasoning_content = event["content"]

            # Build assistant message (include reasoning_content for thinking models)
            assistant_msg = {}
            if full_reply:
                assistant_msg = {
                    "role": "assistant",
                    "content": full_reply,
                    "tool_calls": tool_calls_data if tool_calls_data else None,
                }
            elif tool_calls_data:
                assistant_msg = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": tool_calls_data,
                }
            if reasoning_content:
                assistant_msg["reasoning_content"] = reasoning_content

            if assistant_msg:
                self.messages.append(assistant_msg)

            if not tool_calls_data:
                break

            # Execute tools
            for tc in tool_calls_data:
                tool_name = tc["function"]["name"]
                args = json.loads(tc["function"]["arguments"])
                logger.info("Tool call: %s(%s)", tool_name, json.dumps(args, ensure_ascii=False)[:200])
                result = self._execute_tool(tool_name, args)
                logger.info("Tool result: %s -> %s", tool_name, json.dumps(result, ensure_ascii=False)[:200])

                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                })

                # Notify frontend of tool results
                if tc["function"]["name"] == "request_check" and result.get("status") == "completed":
                    if not result.get("hidden"):
                        yield {"type": "dice_result", "detail": result["detail"]}

                elif tc["function"]["name"] == "apply_sanity_loss" and result.get("ok"):
                    yield {"type": "san_loss", **result}

                elif tc["function"]["name"] == "request_san_check" and result.get("ok"):
                    yield {"type": "san_loss", **result}

                elif tc["function"]["name"] == "apply_damage" and result.get("ok"):
                    yield {"type": "damage", **result}

                elif tc["function"]["name"] == "apply_mp_cost" and result.get("ok"):
                    yield {"type": "mp_cost", **result}

                elif tc["function"]["name"] == "modify_inventory" and result.get("ok"):
                    yield {"type": "inventory", **result}

                elif tc["function"]["name"] == "modify_stat" and result.get("ok"):
                    yield {"type": "stat_change", **result}

                elif tc["function"]["name"] == "discover_clue" and result.get("ok"):
                    yield {"type": "clue_update", "action": result["action"], "clue": result.get("clue", ""), "index": result.get("index")}

                elif tc["function"]["name"] == "update_objectives" and result.get("ok"):
                    yield {"type": "objective_update", "action": result["action"], "objectives": result["objectives"], "index": result.get("index")}

                elif tc["function"]["name"] == "combat_round" and result.get("ok"):
                    yield {"type": "combat", **result}

                elif tc["function"]["name"] == "skill_improvement" and result.get("ok"):
                    yield {"type": "dice_result", "detail": result["detail"]}

                elif tc["function"]["name"] == "request_attribute_check" and result.get("status") == "completed":
                    if not result.get("hidden"):
                        yield {"type": "dice_result", "detail": result["detail"]}

                elif tc["function"]["name"] == "request_luck_roll" and result.get("status") == "completed":
                    if not result.get("hidden"):
                        yield {"type": "dice_result", "detail": result["detail"]}

                elif tc["function"]["name"] == "opposed_check" and result.get("ok"):
                    yield {"type": "dice_result", "detail": result["detail"]}

            # Continue loop: LLM narrates based on tool results

    @staticmethod
    def _extract_tool_calls(msg) -> list[dict] | None:
        """Extract tool_calls from a chat completion message, normalizing to list of dicts."""
        if not hasattr(msg, "tool_calls") or not msg.tool_calls:
            return None
        result = []
        for tc in msg.tool_calls:
            result.append({
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            })
        return result if result else None

    def add_dice_result(self, text: str):
        self.messages.append({
            "role": "tool",
            "tool_call_id": f"dice_{len(self.messages)}",
            "content": json.dumps({"detail": text}, ensure_ascii=False),
        })

    def inject_system_message(self, text: str):
        self.messages.append({"role": "system", "content": text})

    def remove_clue(self, index: int) -> bool:
        if 0 <= index < len(self.discovered_clues):
            self.discovered_clues.pop(index)
            return True
        return False

    def get_debug_summary(self) -> dict:
        msg_counts = {"system": 0, "user": 0, "assistant": 0, "tool": 0}
        for m in self.messages:
            role = m.get("role", "unknown")
            msg_counts[role] = msg_counts.get(role, 0) + 1
        return {
            "total_messages": len(self.messages),
            "message_counts": msg_counts,
            "discovered_clues": len(self.discovered_clues),
            "npc_count": len(self.npc_states),
            "has_scenario": bool(self.scenario_context),
            "has_character": self.character is not None,
            "character_name": self.character.name if self.character else None,
        }

    def add_clue(self, clue: str) -> bool:
        if clue not in self.discovered_clues:
            self.discovered_clues.append(clue)
            return True
        return False

    def update_clue(self, index: int, new_text: str) -> bool:
        if 0 <= index < len(self.discovered_clues):
            self.discovered_clues[index] = new_text
            return True
        return False

    def update_npc(self, name: str, state: dict):
        self.npc_states[name] = state

    def get_state(self) -> dict:
        return {
            "messages": self.messages,
            "discovered_clues": self.discovered_clues,
            "npc_states": self.npc_states,
            "scenario_context": self.scenario_context,
            "objectives": self.objectives,
        }

    def load_state(self, state: dict):
        self.messages = state.get("messages", [])
        self.discovered_clues = state.get("discovered_clues", [])
        self.npc_states = state.get("npc_states", {})
        self.scenario_context = state.get("scenario_context", "")
        raw_objectives = state.get("objectives", [])
        # 兼容旧格式: list[str] -> list[dict]
        self.objectives = []
        for o in raw_objectives:
            if isinstance(o, dict):
                self.objectives.append(o)
            else:
                self.objectives.append({"text": str(o), "completed": False})

    def update_objectives(self, action: str, new_objectives: list[str], index: int | None = None):
        if action == "set":
            self.objectives = [{"text": o, "completed": False} for o in new_objectives]
        elif action == "add":
            existing_texts = [o["text"] for o in self.objectives]
            for obj in new_objectives:
                if obj not in existing_texts:
                    self.objectives.append({"text": obj, "completed": False})
        elif action == "remove":
            remove_set = set(new_objectives)
            self.objectives = [o for o in self.objectives if o["text"] not in remove_set]
        elif action == "complete":
            for obj_text in new_objectives:
                for o in self.objectives:
                    if o["text"] == obj_text:
                        o["completed"] = True
        elif action == "update" and index is not None and 0 <= index < len(self.objectives):
            self.objectives[index]["text"] = new_objectives[0] if new_objectives else self.objectives[index]["text"]
