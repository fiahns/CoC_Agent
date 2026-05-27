from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from core.rules import get_damage_bonus, resolve_attack


@dataclass
class Combatant:
    id: str
    name: str
    side: str = "enemy"
    hp: int = 10
    max_hp: int = 10
    dex: int = 50
    build: int = 0
    armor: int = 0
    skills: dict[str, int] = field(default_factory=dict)
    attacks: list[dict[str, Any]] = field(default_factory=list)
    status: list[str] = field(default_factory=list)
    is_player: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Combatant":
        cid = data.get("id") or uuid4().hex
        max_hp = int(data.get("max_hp", data.get("hp", 10)))
        hp = int(data.get("hp", max_hp))
        return cls(
            id=cid,
            name=data.get("name", cid),
            side=data.get("side", "enemy"),
            hp=hp,
            max_hp=max_hp,
            dex=int(data.get("dex", 50)),
            build=int(data.get("build", 0)),
            armor=int(data.get("armor", 0)),
            skills=dict(data.get("skills", {})),
            attacks=list(data.get("attacks", [])),
            status=list(data.get("status", [])),
            is_player=bool(data.get("is_player", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "side": self.side,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "dex": self.dex,
            "build": self.build,
            "armor": self.armor,
            "skills": self.skills,
            "attacks": self.attacks,
            "status": self.status,
            "is_player": self.is_player,
        }

    def skill_value(self, skill: str, default: int = 50) -> int:
        return int(self.skills.get(skill, default))


@dataclass
class CombatEncounter:
    id: str = field(default_factory=lambda: uuid4().hex)
    active: bool = False
    round_number: int = 1
    turn_index: int = 0
    combatants: list[Combatant] = field(default_factory=list)
    log: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "active": self.active,
            "round_number": self.round_number,
            "turn_index": self.turn_index,
            "current_turn": self.current_turn().to_dict() if self.current_turn() else None,
            "combatants": [c.to_dict() for c in self.combatants],
            "log": self.log,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "CombatEncounter":
        if not data:
            return cls()
        return cls(
            id=data.get("id") or uuid4().hex,
            active=bool(data.get("active", False)),
            round_number=int(data.get("round_number", 1)),
            turn_index=int(data.get("turn_index", 0)),
            combatants=[Combatant.from_dict(c) for c in data.get("combatants", [])],
            log=list(data.get("log", [])),
        )

    def start(self, participants: list[dict[str, Any]]) -> dict[str, Any]:
        self.id = uuid4().hex
        self.active = True
        self.round_number = 1
        self.turn_index = 0
        self.combatants = sorted(
            [Combatant.from_dict(p) for p in participants],
            key=lambda c: (-c.dex, c.name),
        )
        self.log = []
        entry = {"type": "combat.started", "order": [c.name for c in self.combatants]}
        self.log.append(entry)
        return entry

    def end(self, reason: str = "") -> dict[str, Any]:
        self.active = False
        entry = {"type": "combat.ended", "reason": reason}
        self.log.append(entry)
        return entry

    def current_turn(self) -> Combatant | None:
        living = self.living_combatants()
        if not self.active or not living:
            return None
        if self.turn_index >= len(self.combatants):
            self.turn_index = 0
        return self.combatants[self.turn_index] if self.combatants else None

    def living_combatants(self) -> list[Combatant]:
        return [c for c in self.combatants if c.hp > 0 and "dead" not in c.status]

    def find(self, name_or_id: str) -> Combatant | None:
        for combatant in self.combatants:
            if combatant.id == name_or_id or combatant.name == name_or_id:
                return combatant
        return None

    def next_turn(self) -> dict[str, Any]:
        if not self.active or not self.combatants:
            return {"type": "combat.no_active_turn"}
        for _ in range(len(self.combatants)):
            self.turn_index += 1
            if self.turn_index >= len(self.combatants):
                self.turn_index = 0
                self.round_number += 1
            current = self.combatants[self.turn_index]
            if current.hp > 0 and "dead" not in current.status:
                entry = {"type": "combat.turn", "round": self.round_number, "combatant": current.name}
                self.log.append(entry)
                return entry
        return {"type": "combat.no_living_combatants"}

    def apply_damage(self, target: str, amount: int, reason: str = "") -> dict[str, Any]:
        combatant = self.find(target)
        if not combatant:
            return {"ok": False, "error": f"参战者不存在: {target}"}
        old_hp = combatant.hp
        actual = max(0, amount - combatant.armor) if amount > 0 else amount
        combatant.hp = max(0, min(combatant.max_hp, combatant.hp - actual))
        if combatant.hp <= 0 and "down" not in combatant.status:
            combatant.status.append("down")
        entry = {
            "type": "combat.damage",
            "target": combatant.name,
            "amount": actual,
            "old_hp": old_hp,
            "new_hp": combatant.hp,
            "reason": reason,
        }
        self.log.append(entry)
        return {"ok": True, **entry}

    def resolve_attack(
        self,
        attacker: str,
        defender: str,
        weapon_skill: str,
        damage: str,
        defense_type: str = "dodge",
        attacker_skill_value: int | None = None,
        defender_skill_value: int | None = None,
        bonus_dice: int = 0,
        penalty_dice: int = 0,
        damage_bonus: int = 0,
    ) -> dict[str, Any]:
        atk = self.find(attacker)
        dfn = self.find(defender)
        if not atk:
            return {"ok": False, "error": f"攻击者不存在: {attacker}"}
        if not dfn:
            return {"ok": False, "error": f"防御者不存在: {defender}"}

        atk_skill = attacker_skill_value if attacker_skill_value is not None else atk.skill_value(weapon_skill)
        if defender_skill_value is not None:
            def_skill = defender_skill_value
        elif defense_type == "dodge":
            def_skill = dfn.skill_value("闪避", max(1, dfn.dex // 2))
        else:
            def_skill = dfn.skill_value(weapon_skill)

        result = resolve_attack(atk_skill, def_skill, damage, damage_bonus, bonus_dice, penalty_dice, defense_type)
        applied = None
        if result["hit"] and result["damage"] > 0:
            applied = self.apply_damage(dfn.id, result["damage"], f"{atk.name} {weapon_skill}")

        entry = {
            "type": "combat.attack",
            "attacker": atk.name,
            "defender": dfn.name,
            "weapon_skill": weapon_skill,
            "defense_type": defense_type,
            "result": result,
            "applied_damage": applied,
        }
        self.log.append(entry)
        return {"ok": True, **entry}


def character_to_combatant(character) -> dict[str, Any]:
    _, db = get_damage_bonus(character)
    return {
        "id": f"character:{character.id or character.name}",
        "name": character.name,
        "side": "player",
        "hp": character.hp,
        "max_hp": character.max_hp,
        "dex": character.dex,
        "build": 0,
        "skills": {name: skill.total for name, skill in character.skills.items()},
        "is_player": True,
        "damage_bonus": db,
    }

