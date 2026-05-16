import random
from core.dice import CheckResult, coc_skill_check, skill_check_with_detail, roll_damage, parse_dice_expression, roll_dice
from core.character import Character


def skill_check(character: Character, skill_name: str, bonus_dice: int = 0, penalty_dice: int = 0) -> str:
    value = character.get_skill_value(skill_name)
    if value == 0:
        return f"角色没有【{skill_name}】技能"
    result = skill_check_with_detail(skill_name, value, bonus_dice, penalty_dice)
    return result.detail


def opposed_check(char1: Character, skill1: str, char2: Character, skill2: str) -> str:
    val1 = char1.get_skill_value(skill1)
    val2 = char2.get_skill_value(skill2)

    roll1, res1 = coc_skill_check(val1)
    roll2, res2 = coc_skill_check(val2)

    order = {
        CheckResult.CRITICAL_SUCCESS: 0,
        CheckResult.EXTREME_SUCCESS: 1,
        CheckResult.HARD_SUCCESS: 2,
        CheckResult.NORMAL_SUCCESS: 3,
        CheckResult.FAILURE: 4,
        CheckResult.FUMBLE: 5,
    }

    result = f"【{char1.name}】{skill1}: 掷出 {roll1} → {res1.value}\n"
    result += f"【{char2.name}】{skill2}: 掷出 {roll2} → {res2.value}\n"

    if order[res1] < order[res2]:
        result += f"→ {char1.name} 胜出！"
    elif order[res1] > order[res2]:
        result += f"→ {char2.name} 胜出！"
    else:
        if roll1 < roll2:
            result += f"→ 平局，{char1.name} 略胜（骰点更低）"
        elif roll2 < roll1:
            result += f"→ 平局，{char2.name} 略胜（骰点更低）"
        else:
            result += "→ 完全平局！"

    return result


def attack_check(character: Character, weapon_skill: str, damage_expr: str, bonus_dice: int = 0, penalty_dice: int = 0) -> str:
    value = character.get_skill_value(weapon_skill)
    result = skill_check_with_detail(weapon_skill, value, bonus_dice, penalty_dice)

    output = result.detail + "\n"
    if result.result in (CheckResult.CRITICAL_SUCCESS, CheckResult.EXTREME_SUCCESS,
                         CheckResult.HARD_SUCCESS, CheckResult.NORMAL_SUCCESS):
        dmg = roll_damage(damage_expr)
        db_str, db_val = get_damage_bonus(character)
        total_dmg = dmg.total + db_val
        if db_val != 0:
            output += f"命中！伤害: {dmg.detail} + {db_val}(DB{db_str}) = {total_dmg}"
        else:
            output += f"命中！伤害: {dmg.detail}"
    else:
        output += "未命中。"

    return output


def apply_damage(character: Character, damage: int, db: int = 0) -> str:
    total_damage = damage + db
    character.modify_hp(-total_damage)
    result = f"受到 {total_damage} 点伤害（含伤害加值{db}），HP: {character.hp}/{character.max_hp}"

    if character.hp <= 0:
        if character.hp <= -(character.max_hp):
            result += "\n**角色死亡**"
        else:
            result += "\n**角色濒死**"
    return result


def san_check(character: Character, san_loss: str) -> str:
    if "d" in san_loss.lower():
        parts = san_loss.lower().split("/")
        if len(parts) == 2:
            success_loss = int(parts[0]) if "d" not in parts[0] else parse_dice_expression(parts[0]).total
            fail_loss = parse_dice_expression(parts[1]).total
        else:
            success_loss = 0
            fail_loss = parse_dice_expression(san_loss).total
    else:
        success_loss = int(san_loss)
        fail_loss = success_loss

    return f"理智检定: 成功失去 {success_loss} SAN，失败失去 {fail_loss} SAN"


def apply_san_loss(character: Character, amount: int) -> str:
    old_san = character.san
    character.modify_san(-amount)
    loss = old_san - character.san

    result = f"SAN -{loss}，当前: {character.san}/{character.max_san}"

    if loss >= 5:
        result += "\n**临时疯狂！**"
    if character.san <= 0:
        result += "\n**永久疯狂！角色已丧失理智**"

    return result


# ========== 理智系统增强 ==========

TEMPORARY_INSANITY_TABLE = {
    1: "失忆症 -- 你无法回忆过去1d10小时内的事情",
    2: "心因性残障 -- 突然失明或失聪，持续1d10轮",
    3: "恐慌逃跑 -- 你能跑多快就跑多快，远离恐惧源，持续1d10轮",
    4: "歇斯底里 -- 尖叫、哭泣或大笑，无法控制自己，持续1d10轮",
    5: "偏执妄想 -- 你深信周围的人都在密谋对付你，持续1d10小时",
    6: "暴力爆发 -- 对最近的人发动暴力攻击，持续1d10轮",
    7: "恐惧症 -- 突然对某物产生强烈恐惧，持续1d10小时",
    8: "狂躁症 -- 对某事物产生强迫性执念，持续1d10小时",
    9: "妄想 -- 坚信某个不真实的事情是真实的，持续1d10小时",
    10: "木僵 -- 你对外界毫无反应，仿佛陷入了昏迷，持续1d10轮",
}


def roll_temporary_insanity() -> tuple[int, str, int]:
    """掷临时疯狂效果表。返回 (掷骰结果, 描述, 持续时间骰)。"""
    roll = roll_dice(10)
    duration = roll_dice(10)
    return roll, TEMPORARY_INSANITY_TABLE[roll], duration


def san_check_full(character: Character, san_loss_expr: str) -> dict:
    """
    解析理智损失表达式，返回成功/失败各自损失量。
    格式: 'success_loss/fail_loss'，如 '1/1d6' 或 '1d3/1d6'
    """
    if "/" in san_loss_expr:
        parts = san_loss_expr.split("/")
        success_expr = parts[0].strip()
        fail_expr = parts[1].strip()
        success_loss = parse_dice_expression(success_expr).total if "d" in success_expr.lower() else int(success_expr)
        fail_loss = parse_dice_expression(fail_expr).total if "d" in fail_expr.lower() else int(fail_expr)
    else:
        val = parse_dice_expression(san_loss_expr).total if "d" in san_loss_expr.lower() else int(san_loss_expr)
        success_loss = fail_loss = val

    return {
        "success_loss": success_loss,
        "fail_loss": fail_loss,
    }


def roll_san_check(character: Character, san_loss_expr: str) -> dict:
    """
    服务端执行理智检定：掷d100与当前SAN比较，判定成功/失败，计算损失。
    返回完整检定结果。
    """
    loss_info = san_check_full(character, san_loss_expr)
    roll = random.randint(1, 100)
    passed = roll <= character.san
    loss = loss_info["success_loss"] if passed else loss_info["fail_loss"]
    result = apply_sanity_loss_full(character, loss)

    return {
        "passed": passed,
        "roll": roll,
        "san_value": character.san,
        "success_loss": loss_info["success_loss"],
        "fail_loss": loss_info["fail_loss"],
        "actual_loss": result["actual_loss"],
        "new_san": result["new_san"],
        "max_san": result["max_san"],
        "insanity": result["insanity"],
        "insanity_detail": result["insanity_detail"],
    }


def apply_sanity_loss_full(character: Character, loss: int) -> dict:
    """
    扣除理智并检查疯狂触发。返回详细结果。
    """
    old_san = character.san
    character.modify_san(-loss)
    actual_loss = old_san - character.san

    result = {
        "actual_loss": actual_loss,
        "new_san": character.san,
        "max_san": character.max_san,
        "insanity": None,
        "insanity_detail": None,
    }

    if actual_loss >= 5:
        roll, desc, duration = roll_temporary_insanity()
        result["insanity"] = "temporary"
        result["insanity_detail"] = f"**临时疯狂！** (d10={roll}) {desc}\n持续时间: 1d10={duration}轮/小时"

    if character.san <= 0:
        result["insanity"] = "indefinite"
        result["insanity_detail"] = "**永久疯狂！** 角色理智归零，陷入无限期疯狂。"

    return result


def recover_sanity(character: Character, amount: int) -> dict:
    """恢复理智（上限为POW）。"""
    old_san = character.san
    character.modify_san(amount)
    actual_gain = character.san - old_san
    return {
        "actual_gain": actual_gain,
        "new_san": character.san,
        "max_san": character.max_san,
    }


def get_damage_bonus(character: Character) -> tuple[str, int]:
    total = character.str_ + character.siz
    if total <= 64:
        return "-2", -2
    elif total <= 84:
        return "-1", -1
    elif total <= 124:
        return "0", 0
    elif total <= 164:
        result = parse_dice_expression("1d4")
        return "+1d4", result.total
    elif total <= 204:
        result = parse_dice_expression("1d6")
        return "+1d6", result.total
    else:
        num_dice = ((total - 205) // 80) + 2
        result = parse_dice_expression(f"{num_dice}d6")
        return f"+{num_dice}d6", result.total


def get_build(character: Character) -> int:
    total = character.str_ + character.siz
    if total <= 64:
        return -2
    elif total <= 84:
        return -1
    elif total <= 124:
        return 0
    elif total <= 164:
        return 1
    elif total <= 204:
        return 2
    else:
        return ((total - 205) // 80) + 3


def get_move_rate(character: Character) -> int:
    if character.dex > character.str_ and character.dex > character.siz:
        return 9 if character.age < 40 else 8
    elif character.str_ > character.dex and character.siz > character.dex:
        return 7 if character.age < 40 else 6
    else:
        return 8 if character.age < 40 else 7


# ========== 战斗系统 ==========

from dataclasses import dataclass, field


@dataclass
class CombatState:
    """战斗状态追踪"""
    participants: list = field(default_factory=list)
    round_number: int = 0
    current_turn_index: int = 0
    active: bool = False


def calculate_initiative(participants: list[dict]) -> list[dict]:
    """按DEX降序排列先攻顺序。相同DEX时掷d100决胜。"""
    return sorted(participants, key=lambda p: (-p.get("dex", 0), random.randint(1, 100)))


_SUCCESS_ORDER = {
    CheckResult.CRITICAL_SUCCESS: 0,
    CheckResult.EXTREME_SUCCESS: 1,
    CheckResult.HARD_SUCCESS: 2,
    CheckResult.NORMAL_SUCCESS: 3,
    CheckResult.FAILURE: 4,
    CheckResult.FUMBLE: 5,
}


def resolve_attack(attacker_skill: int, defender_skill: int,
                   damage_expr: str, db: int = 0,
                   attacker_bonus: int = 0, attacker_penalty: int = 0,
                   defense_type: str = "dodge") -> dict:
    """
    解析一次攻击。
    defense_type: 'dodge'(闪避) 或 'fight_back'(反击) 或 'none'(无防御)
    返回完整战斗解析结果。
    """
    # 攻击方掷骰
    atk_roll, atk_result = coc_skill_check(attacker_skill, attacker_bonus, attacker_penalty)

    result = {
        "attacker_roll": atk_roll,
        "attacker_result": atk_result.value,
        "defender_roll": 0,
        "defender_result": "",
        "defense_type": defense_type,
        "hit": False,
        "damage": 0,
        "damage_detail": "",
    }

    # 攻击失败直接返回
    if atk_result in (CheckResult.FAILURE, CheckResult.FUMBLE):
        result["hit"] = False
        return result

    # 无防御直接命中
    if defense_type == "none":
        result["hit"] = True
        dmg = parse_dice_expression(damage_expr)
        total_dmg = dmg.total + db
        result["damage"] = total_dmg
        result["damage_detail"] = f"{dmg.detail}+{db}(DB)={total_dmg}" if db else dmg.detail
        return result

    # 防御方掷骰
    def_roll, def_result = coc_skill_check(defender_skill)
    result["defender_roll"] = def_roll
    result["defender_result"] = def_result.value

    atk_level = _SUCCESS_ORDER[atk_result]
    def_level = _SUCCESS_ORDER[def_result]

    # 防御成功且等级 >= 攻击等级 → 攻击被格挡
    if def_level <= atk_level and def_result not in (CheckResult.FAILURE, CheckResult.FUMBLE):
        result["hit"] = False
        return result

    # 攻击命中
    result["hit"] = True
    dmg = parse_dice_expression(damage_expr)
    total_dmg = dmg.total + db
    result["damage"] = total_dmg
    result["damage_detail"] = f"{dmg.detail}+{db}(DB)={total_dmg}" if db else dmg.detail

    return result


# ========== 技能成长 ==========

def attempt_skill_improvement(skill_value: int) -> tuple[bool, int, int]:
    """
    技能成长检定。
    掷d100，若大于当前技能值（或96-100）则+1d10。
    返回 (是否成长, 掷骰结果, 成长量)。
    """
    if skill_value >= 99:
        return False, 0, 0

    roll = roll_dice(100)  # 使用 roll_dice(100) 而非 roll_d100()
    improved = roll > skill_value or roll >= 96

    if improved:
        improvement = roll_dice(10)
        new_value = min(99, skill_value + improvement)
        return True, roll, new_value - skill_value
    return False, roll, 0


# ========== 年龄修正 ==========

def apply_age_modifiers(character: Character) -> str:
    """应用CoC 7版年龄修正。返回修正说明。"""
    age = character.age
    details = []

    if 20 <= age <= 39:
        return "20-39岁，无年龄修正"

    if age < 20:
        character.str_ = max(15, character.str_ - 5)
        character.con = max(15, character.con - 5)
        character.app = max(15, character.app - 5)
        character.edu = max(40, character.edu - 5)
        dex_bonus = roll_dice(10)
        character.dex = min(99, character.dex + dex_bonus)
        details.append(f"青少年修正: STR-5, CON-5, APP-5, EDU-5, DEX+{dex_bonus}")
    elif 40 <= age <= 49:
        details.append("40-49岁: 需选择两项属性分别-5和-1d4，MOVE-5，EDU可进行1次成长检定")
    elif 50 <= age <= 59:
        details.append("50-59岁: 需选择两项属性分别-10和-1d4+1，MOVE-10，EDU可进行2次成长检定")
    elif 60 <= age <= 69:
        details.append("60-69岁: 需选择两项属性分别-20和-1d4+2，MOVE-20，EDU可进行3次成长检定")
    elif 70 <= age <= 79:
        details.append("70-79岁: 需选择两项属性分别-40和-1d4+4，MOVE-30，EDU可进行4次成长检定")
    elif age >= 80:
        details.append("80+岁: 需选择两项属性分别-80和-1d4+8，MOVE-40，EDU可进行5次成长检定")

    character.recalculate()
    return "\n".join(details)


# ========== 闪避 ==========

def get_dodge_value(character: Character) -> int:
    """闪避 = DEX / 2 (CoC 7版规则)。"""
    return character.dex // 2
