import random
import re
from enum import Enum
from dataclasses import dataclass


class CheckResult(Enum):
    CRITICAL_SUCCESS = "大成功"
    EXTREME_SUCCESS = "极难成功"
    HARD_SUCCESS = "困难成功"
    NORMAL_SUCCESS = "普通成功"
    FAILURE = "失败"
    FUMBLE = "大失败"


@dataclass
class DiceResult:
    expression: str
    rolls: list[int]
    total: int
    detail: str


@dataclass
class CheckRollResult:
    skill_name: str
    skill_value: int
    roll: int
    result: CheckResult
    hard_value: int
    extreme_value: int
    detail: str


def roll_dice(sides: int) -> int:
    return random.randint(1, sides)


def roll_d100() -> int:
    return roll_dice(100)


def roll_d10() -> int:
    return roll_dice(10)


def roll_d6() -> int:
    return roll_dice(6)


def parse_dice_expression(expr: str) -> DiceResult:
    expr = expr.strip().lower()
    match = re.match(r"(\d*)d(\d+)([+-]\d+)?", expr)
    if not match:
        raise ValueError(f"Invalid dice expression: {expr}")

    num_dice = int(match.group(1)) if match.group(1) else 1
    sides = int(match.group(2))
    modifier = int(match.group(3)) if match.group(3) else 0

    rolls = [roll_dice(sides) for _ in range(num_dice)]
    total = sum(rolls) + modifier

    roll_str = "+".join(str(r) for r in rolls)
    if modifier > 0:
        detail = f"({roll_str})+{modifier} = {total}"
    elif modifier < 0:
        detail = f"({roll_str}){modifier} = {total}"
    else:
        detail = f"{roll_str} = {total}"

    return DiceResult(expression=expr, rolls=rolls, total=total, detail=detail)


def coc_skill_check(skill_value: int, bonus_dice: int = 0, penalty_dice: int = 0) -> tuple[int, CheckResult]:
    """
    CoC 7版技能检定
    bonus_dice: 奖励骰数量 (正数)
    penalty_dice: 惩罚骰数量 (正数)
    返回: (掷骰结果, 检定结果)
    """
    tens = roll_dice(10) - 1  # 0-9
    ones = roll_dice(10) - 1  # 0-9

    if bonus_dice > 0 or penalty_dice > 0:
        extra_tens = [roll_dice(10) - 1 for _ in range(abs(bonus_dice - penalty_dice))]
        if bonus_dice > penalty_dice:
            tens = min([tens] + extra_tens)
        else:
            tens = max([tens] + extra_tens)

    roll = tens * 10 + ones
    if roll == 0:
        roll = 100

    result = _evaluate_check(roll, skill_value)
    return roll, result


def _evaluate_check(roll: int, skill_value: int) -> CheckResult:
    hard_value = skill_value // 2
    extreme_value = skill_value // 5

    if roll == 1:
        return CheckResult.CRITICAL_SUCCESS
    if roll == 100:
        return CheckResult.FUMBLE
    if roll <= extreme_value:
        return CheckResult.EXTREME_SUCCESS
    if roll <= hard_value:
        return CheckResult.HARD_SUCCESS
    if roll <= skill_value:
        return CheckResult.NORMAL_SUCCESS
    return CheckResult.FAILURE


def skill_check_with_detail(skill_name: str, skill_value: int, bonus_dice: int = 0, penalty_dice: int = 0) -> CheckRollResult:
    roll, result = coc_skill_check(skill_value, bonus_dice, penalty_dice)
    hard_value = skill_value // 2
    extreme_value = skill_value // 5

    dice_info = ""
    if bonus_dice > 0:
        dice_info = f" (奖励骰x{bonus_dice})"
    elif penalty_dice > 0:
        dice_info = f" (惩罚骰x{penalty_dice})"

    detail = f"【{skill_name}】检定: 掷出 {roll}{dice_info}，目标值 {skill_value}(困难{hard_value}/极难{extreme_value}) → {result.value}"

    return CheckRollResult(
        skill_name=skill_name,
        skill_value=skill_value,
        roll=roll,
        result=result,
        hard_value=hard_value,
        extreme_value=extreme_value,
        detail=detail,
    )


def roll_damage(expr: str) -> DiceResult:
    return parse_dice_expression(expr)
