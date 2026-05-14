import json
import random
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class CharacterSkill:
    name: str
    base: int
    occupation: int = 0
    interest: int = 0

    @property
    def total(self) -> int:
        return self.base + self.occupation + self.interest


@dataclass
class InventoryItem:
    name: str
    quantity: int = 1
    description: str = ""
    category: str = "其他"  # 武器/防具/工具/文献/消耗品/其他
    armor_value: int = 0  # 护甲值（仅防具类别有效）

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "InventoryItem":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


DEFAULT_SKILLS = {
    "会计": 5, "人类学": 1, "估价": 5, "考古学": 1, "取悦": 15, "攀爬": 20,
    "计算机使用": 5, "信用评级": 0, "乔装": 5, "汽车驾驶": 20, "电气维修": 10,
    "电子学": 1, "话术": 5, "急救": 30, "历史": 5, "恐吓": 15, "跳跃": 20,
    "法律": 5, "图书馆使用": 20, "聆听": 20, "锁匠": 1, "机械维修": 10,
    "医学": 1, "博物学": 10, "领航": 10, "神秘学": 5, "操作重型机械": 1,
    "说服": 10, "精神分析": 1, "心理学": 10, "骑术": 5, "妙手": 10,
    "侦查": 25, "潜行": 20, "生存": 10, "游泳": 20, "投掷": 20,
    "追踪": 10, "潜水": 1, "爆破": 1, "读唇": 1, "催眠": 1,
    "炮术": 1, "斗殴": 25, "手枪": 20, "步枪/霰弹枪": 25, "冲锋枪": 15,
    "弓术": 15, "链锯": 10, "鞭": 5, "剑": 20, "矛": 20,
}


@dataclass
class Character:
    id: Optional[int] = None
    name: str = ""
    age: int = 25
    gender: str = ""
    occupation: str = ""
    birthplace: str = ""
    residence: str = ""
    appearance: str = ""
    backstory: str = ""

    # 属性
    str_: int = 50  # 力量
    con: int = 50  # 体质
    siz: int = 50  # 体型
    dex: int = 50  # 敏捷
    app: int = 50  # 外貌
    int_: int = 50  # 智力
    pow: int = 50  # 意志
    edu: int = 50  # 教育

    # 状态
    hp: int = 0
    max_hp: int = 0
    mp: int = 0
    max_mp: int = 0
    san: int = 0
    max_san: int = 0
    luck: int = 50

    # 技能
    skills: dict[str, CharacterSkill] = field(default_factory=dict)

    # 物品背包
    inventory: list[InventoryItem] = field(default_factory=list)

    def __post_init__(self):
        if not self.skills:
            self._init_default_skills()
        self.recalculate()

    def _init_default_skills(self):
        for name, base in DEFAULT_SKILLS.items():
            self.skills[name] = CharacterSkill(name=name, base=base)

    def recalculate(self):
        self.max_hp = (self.str_ + self.siz) // 10
        self.max_mp = self.pow // 5
        self.max_san = self.pow
        if self.hp == 0:
            self.hp = self.max_hp
        if self.mp == 0:
            self.mp = self.max_mp
        if self.san == 0:
            self.san = self.max_san

    @staticmethod
    def roll_attribute() -> int:
        """掷3d6*5"""
        return sum(random.randint(1, 6) for _ in range(3)) * 5

    @staticmethod
    def roll_edu() -> int:
        """掷(2d6+6)*5"""
        return (sum(random.randint(1, 6) for _ in range(2)) + 6) * 5

    def roll_attributes(self):
        self.str_ = self.roll_attribute()
        self.con = self.roll_attribute()
        self.siz = (sum(random.randint(1, 6) for _ in range(2)) + 6) * 5
        self.dex = self.roll_attribute()
        self.app = self.roll_attribute()
        self.int_ = (sum(random.randint(1, 6) for _ in range(2)) + 6) * 5
        self.pow = self.roll_attribute()
        self.edu = self.roll_edu()
        self.luck = self.roll_attribute()
        self.recalculate()

    def get_skill(self, name: str) -> Optional[CharacterSkill]:
        return self.skills.get(name)

    def get_skill_value(self, name: str) -> int:
        skill = self.skills.get(name)
        return skill.total if skill else 0

    def get_dodge_value(self) -> int:
        """闪避 = DEX / 2 (CoC 7版规则)。"""
        return self.dex // 2

    def get_total_armor(self) -> int:
        """获取护甲总值（所有防具类物品的护甲值之和）。"""
        return sum(item.armor_value for item in self.inventory if item.category == "防具")

    def modify_hp(self, amount: int):
        self.hp = max(0, min(self.max_hp, self.hp + amount))

    def modify_mp(self, amount: int):
        self.mp = max(0, min(self.max_mp, self.mp + amount))

    def modify_san(self, amount: int):
        self.san = max(0, min(self.max_san, self.san + amount))

    def modify_luck(self, amount: int):
        self.luck = max(0, min(99, self.luck + amount))

    def set_stat(self, name: str, value: int):
        attr_map = {
            "str": "str_", "con": "con", "siz": "siz", "dex": "dex",
            "app": "app", "int": "int_", "pow": "pow", "edu": "edu",
        }
        key = attr_map.get(name.lower())
        if key:
            setattr(self, key, max(15, min(99, value)))
            self.recalculate()

    def set_skill_value(self, name: str, value: int):
        skill = self.skills.get(name)
        if skill:
            skill.occupation = max(0, value - skill.base)
        else:
            base = DEFAULT_SKILLS.get(name, 0)
            self.skills[name] = CharacterSkill(name=name, base=base, occupation=max(0, value - base))

    def full_heal(self):
        self.hp = self.max_hp
        self.mp = self.max_mp
        self.san = self.max_san

    def to_dict(self) -> dict:
        d = asdict(self)
        d["skills"] = {k: asdict(v) for k, v in self.skills.items()}
        d["inventory"] = [item.to_dict() for item in self.inventory]
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Character":
        skills_data = data.pop("skills", {})
        inventory_data = data.pop("inventory", [])
        char = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        char.skills = {}
        for name, skill_data in skills_data.items():
            char.skills[name] = CharacterSkill(**skill_data)
        char.inventory = [InventoryItem.from_dict(item) for item in inventory_data]
        return char

    def add_item(self, name: str, quantity: int = 1, description: str = "", category: str = "其他"):
        for item in self.inventory:
            if item.name == name and item.category == category:
                item.quantity += quantity
                return
        self.inventory.append(InventoryItem(name=name, quantity=quantity, description=description, category=category))

    def remove_item(self, name: str, quantity: int = 1) -> bool:
        for item in self.inventory:
            if item.name == name:
                item.quantity -= quantity
                if item.quantity <= 0:
                    self.inventory.remove(item)
                return True
        return False

    def get_inventory_summary(self) -> str:
        if not self.inventory:
            return "背包为空"
        categories = {}
        for item in self.inventory:
            categories.setdefault(item.category, []).append(item)
        lines = []
        for cat, items in categories.items():
            lines.append(f"[{cat}]")
            for item in items:
                qty = f" x{item.quantity}" if item.quantity > 1 else ""
                desc = f" - {item.description}" if item.description else ""
                lines.append(f"  {item.name}{qty}{desc}")
        return "\n".join(lines)

    def get_status_summary(self) -> str:
        summary = (
            f"【{self.name}】 {self.occupation}\n"
            f"HP: {self.hp}/{self.max_hp} | MP: {self.mp}/{self.max_mp} | "
            f"SAN: {self.san}/{self.max_san} | LUCK: {self.luck}\n"
            f"STR:{self.str_} CON:{self.con} SIZ:{self.siz} DEX:{self.dex} "
            f"APP:{self.app} INT:{self.int_} POW:{self.pow} EDU:{self.edu}"
        )
        if self.inventory:
            summary += f"\n\n--- 携带物品 ---\n{self.get_inventory_summary()}"
        return summary
