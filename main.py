import os
import json
import re
import logging
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager

# Configure logging
LOG_FILE = os.path.join(os.path.dirname(__file__), "coc_agent.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("coc")

from config import DEEPSEEK_API_KEY
from core.session import init_db, save_character, load_character, list_characters, delete_character, save_session, load_session, list_sessions, delete_session
from core.character import Character, DEFAULT_SKILLS
from core.keeper import KeeperAgent
from core.llm import chat_completion
from core.dice import parse_dice_expression, skill_check_with_detail, coc_skill_check
from core.rules import (skill_check, attack_check, san_check, apply_damage, apply_san_loss,
                         get_damage_bonus, get_build, get_move_rate, opposed_check,
                         san_check_full, apply_sanity_loss_full, recover_sanity,
                         attempt_skill_improvement, apply_age_modifiers, get_dodge_value)
from modules.loader import load_scenario, list_scenarios, save_scenario, delete_scenario, migrate_legacy_scenarios
from modules.repository import ModuleRepository
from modules.repository import entities_from_structured
from modules.text_importer import chunk_text, extract_entities_rule_based
from modules.pdf_importer import extract_pdf_text_from_base64


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    migrated = migrate_legacy_scenarios()
    if migrated:
        logger.info("Migrated %d legacy scenarios into module packages", migrated)
    yield


app = FastAPI(title="CoC跑团Agent", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

keeper = KeeperAgent()


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# ========== 角色卡 API ==========

@app.get("/api/characters")
async def api_list_characters():
    return await list_characters()


@app.post("/api/characters")
async def api_create_character(request: Request):
    data = await request.json()
    character = Character.from_dict(data)
    character.recalculate()
    char_id = await save_character(character)
    character.id = char_id
    return {"id": char_id, "character": character.to_dict()}


@app.get("/api/characters/{char_id}")
async def api_get_character(char_id: int):
    char = await load_character(char_id)
    if not char:
        return JSONResponse({"error": "角色不存在"}, status_code=404)
    return char.to_dict()


@app.put("/api/characters/{char_id}")
async def api_update_character(char_id: int, request: Request):
    data = await request.json()
    character = Character.from_dict(data)
    character.id = char_id
    character.recalculate()
    await save_character(character)
    return {"id": char_id, "character": character.to_dict()}


@app.delete("/api/characters/{char_id}")
async def api_delete_character(char_id: int):
    await delete_character(char_id)
    return {"ok": True}


@app.post("/api/characters/roll")
async def api_roll_attributes():
    char = Character()
    char.roll_attributes()
    return char.to_dict()


CHAR_GENERATE_PROMPT = """你是克苏鲁的呼唤(CoC)第7版角色生成器。根据用户描述生成完整的调查员角色卡。只输出纯JSON，不要包含任何其他文字。

## 属性规则
- STR(力量)/CON(体质)/DEX(敏捷)/APP(外貌)/POW(意志): 3d6×5，范围15-90
- SIZ(体型)/INT(智力)/EDU(教育): (2d6+6)×5，范围40-90
- LUCK(幸运): 3d6×5，范围15-90
- 属性值应反映角色特点（如侦探DEX和INT偏高，拳击手STR和CON偏高）

## 技能点分配（必填，至少列出15个技能）
- 职业技能点：根据职业选择合适的属性公式（如学者EDU×4，侦探EDU×2+DEX×2，运动员STR×2+DEX×2）
- 个人兴趣技能点：INT×2
- 技能值=基础值+分配的点数，总值不超过99
- 列出所有分配了点数的技能（总值>基础值的），至少15个

## 基础技能列表（技能名:基础值）
会计:5, 人类学:1, 估价:5, 考古学:1, 取悦:15, 攀爬:20, 计算机使用:5, 信用评级:0, 乔装:5, 汽车驾驶:20, 电气维修:10, 电子学:1, 话术:5, 急救:30, 历史:5, 恐吓:15, 跳跃:20, 法律:5, 图书馆使用:20, 聆听:20, 锁匠:1, 机械维修:10, 医学:1, 博物学:10, 领航:10, 神秘学:5, 操作重型机械:1, 说服:10, 精神分析:1, 心理学:10, 骑术:5, 妙手:10, 侦查:25, 潜行:20, 生存:10, 游泳:20, 投掷:20, 追踪:10, 潜水:1, 爆破:1, 读唇:1, 催眠:1, 炮术:1, 斗殴:25, 手枪:20, 步枪/霰弹枪:25, 冲锋枪:15, 弓术:15, 链锯:10, 鞭:5, 剑:20, 矛:20
另外可使用：闪避(DEX的一半), 母语(EDU), 克苏鲁神话(0)

## 物品生成
根据职业和信用评级生成初始装备。类别：武器/防具/工具/文献/消耗品/其他
包含：日常随身物品、职业相关工具、可能的武器、现金和值钱物品

## 调查员背景表（CoC 7版标准）
生成以下背景信息，每项1-2句话，要具体、有故事感：
- beliefs: 信念/意识形态（角色信奉什么）
- significant_people: 重要之人（对角色最重要的人是谁）
- meaningful_locations: 意义非凡之地（对角色有特殊意义的地方）
- treasured_possessions: 珍贵之物（角色最珍视的物品）
- traits: 特质（性格特点、习惯、口头禅）
- phobias_manias: 恐惧症/狂躁症（角色已有的恐惧或执念）
- injuries_scars: 伤疤/伤痕（身体或心理上的伤痕）
- arcane_tomes: 神秘学典籍（研读过的禁忌书籍，没有则空字符串）
- encounters_strange: 与奇异存在的接触（与超自然的遭遇，没有则空字符串）
- fellow_investigators: 同行调查员（其他调查员同伴，没有则空字符串）
- cash_on_hand: 手头现金（如"$50"）
- assets: 资产（房产、投资等）

## 输出JSON格式
{
    "name": "角色姓名",
    "age": 25,
    "gender": "男/女",
    "occupation": "职业名称",
    "birthplace": "出生地",
    "residence": "居住地",
    "appearance": "外貌描写（2-3句）",
    "backstory": "背景故事（2-4段）",
    "beliefs": "信念",
    "significant_people": "重要之人",
    "meaningful_locations": "意义非凡之地",
    "treasured_possessions": "珍贵之物",
    "traits": "特质",
    "phobias_manias": "恐惧/狂躁",
    "injuries_scars": "伤疤",
    "arcane_tomes": "",
    "encounters_strange": "",
    "fellow_investigators": "",
    "cash_on_hand": "$50",
    "assets": "",
    "str_": 50,
    "con": 50,
    "siz": 50,
    "dex": 50,
    "app": 50,
    "int_": 50,
    "pow": 50,
    "edu": 50,
    "luck": 50,
    "skills": {"侦查": 55, "聆听": 45, "心理学": 40, "图书馆使用": 40, "话术": 35, "法律": 30, "乔装": 25, "潜行": 30, "闪避": 40, "手枪": 30, "急救": 40, "汽车驾驶": 30, "母语": 60},
    "inventory": [{"name": "物品名", "quantity": 1, "description": "描述", "category": "类别"}]
}"""


def _validate_generated_character(data: dict) -> dict:
    """校验并修正LLM生成的角色数据"""
    # 文本字段
    if not data.get("name", "").strip():
        data["name"] = "未命名调查员"
    data["age"] = max(15, min(90, int(data.get("age", 25))))

    # 属性范围校验
    attr_ranges = {
        "str_": (15, 90), "con": (15, 90), "dex": (15, 90),
        "app": (15, 90), "pow": (15, 90), "luck": (15, 90),
        "siz": (40, 90), "int_": (40, 90), "edu": (40, 90),
    }
    for attr, (lo, hi) in attr_ranges.items():
        if attr in data:
            data[attr] = max(lo, min(hi, int(data[attr])))

    # 技能校验和格式转换
    raw_skills = data.get("skills", {})
    validated_skills = {}
    for skill_name, total in raw_skills.items():
        if isinstance(total, dict):
            total = int(total.get("value", total.get("base", 0)))
        else:
            total = int(total)
        base = DEFAULT_SKILLS.get(skill_name, 0)
        total = max(base, min(99, total))
        occupation = max(0, total - base)
        validated_skills[skill_name] = {"base": base, "occupation": occupation, "interest": 0}
    # If skills empty or too few, fill with defaults
    if len(validated_skills) < 5:
        occupation = data.get("occupation", "")
        edu = int(data.get("edu", 50))
        int_ = int(data.get("int_", 50))
        dex = int(data.get("dex", 50))
        # Common defaults based on typical occupation
        defaults = {
            "侦查": 45, "聆听": 40, "图书馆使用": 35, "闪避": dex // 2,
            "急救": 40, "潜行": 30, "心理学": 30, "母语": edu,
            "话术": 30, "汽车驾驶": 30, "手枪": 25, "斗殴": 30,
        }
        for k, v in defaults.items():
            base = DEFAULT_SKILLS.get(k, 0)
            v = max(base, min(99, v))
            validated_skills[k] = {"base": base, "occupation": max(0, v - base), "interest": 0}
    data["skills"] = validated_skills

    # 物品校验
    valid_categories = {"武器", "防具", "工具", "文献", "消耗品", "其他"}
    validated_items = []
    for item in data.get("inventory", []):
        if not item.get("name", "").strip():
            continue
        item["quantity"] = max(1, int(item.get("quantity", 1)))
        if item.get("category") not in valid_categories:
            item["category"] = "其他"
        validated_items.append(item)
    data["inventory"] = validated_items

    # 确保所有字段存在
    text_fields = (
        "gender", "occupation", "birthplace", "residence", "appearance", "backstory",
        "beliefs", "significant_people", "meaningful_locations", "treasured_possessions",
        "traits", "phobias_manias", "injuries_scars", "arcane_tomes",
        "encounters_strange", "fellow_investigators", "cash_on_hand", "assets",
    )
    for f in text_fields:
        data.setdefault(f, "")

    return data


@app.post("/api/characters/generate")
async def api_generate_character(request: Request):
    data = await request.json()
    description = data.get("description", "").strip()
    if not description:
        return JSONResponse({"error": "请输入角色描述"}, status_code=400)

    try:
        messages = [
            {"role": "system", "content": CHAR_GENERATE_PROMPT},
            {"role": "user", "content": f"根据以下描述生成一个完整的CoC 7版调查员角色卡：\n\n{description}"},
        ]
        response = await chat_completion(messages, temperature=0.7, max_tokens=4096)
        raw = response.choices[0].message.content.strip()

        # Extract JSON (handle markdown code blocks)
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw)
        if json_match:
            raw = json_match.group(1).strip()
        elif not raw.startswith('{'):
            brace_match = re.search(r'\{[\s\S]*\}', raw)
            if brace_match:
                raw = brace_match.group(0)

        char_data = json.loads(raw)
        char_data = _validate_generated_character(char_data)

        # 构建Character对象以计算衍生属性
        character = Character.from_dict(char_data)
        character.recalculate()

        return {"character": character.to_dict()}
    except json.JSONDecodeError as e:
        logger.warning("Character generate JSON parse error: %s", e)
        return JSONResponse({"error": "AI返回的数据格式无效，请重试"}, status_code=500)
    except Exception as e:
        logger.error("Character generate failed: %s", e, exc_info=True)
        return JSONResponse({"error": f"生成失败: {str(e)}"}, status_code=500)


@app.post("/api/characters/{char_id}/inventory")
async def api_add_inventory_item(char_id: int, request: Request):
    char = await load_character(char_id)
    if not char:
        return JSONResponse({"error": "角色不存在"}, status_code=404)
    data = await request.json()
    char.add_item(
        name=data.get("name", ""),
        quantity=data.get("quantity", 1),
        description=data.get("description", ""),
        category=data.get("category", "其他"),
    )
    await save_character(char)
    return {"ok": True, "inventory": [item.to_dict() for item in char.inventory]}


@app.delete("/api/characters/{char_id}/inventory/{item_name}")
async def api_remove_inventory_item(char_id: int, item_name: str, request: Request):
    char = await load_character(char_id)
    if not char:
        return JSONResponse({"error": "角色不存在"}, status_code=404)
    data = await request.json() if request.headers.get("content-type") == "application/json" else {}
    quantity = data.get("quantity", 1)
    char.remove_item(item_name, quantity)
    await save_character(char)
    return {"ok": True, "inventory": [item.to_dict() for item in char.inventory]}


# ========== 模组 API ==========

@app.get("/api/scenarios")
async def api_list_scenarios():
    return list_scenarios()


@app.get("/api/scenarios/{scenario_id}")
async def api_get_scenario(scenario_id: str):
    scenario = load_scenario(scenario_id)
    if not scenario:
        return JSONResponse({"error": "模组不存在"}, status_code=404)
    return {
        "id": scenario.id,
        "name": scenario.name,
        "era": scenario.era,
        "location": scenario.location,
        "summary": scenario.summary,
        "background": scenario.background,
        "npcs": [{"name": n.name, "description": n.description} for n in scenario.npcs],
        "scenes": [{"name": s.name, "description": s.description} for s in scenario.scenes],
    }


@app.post("/api/modules/import-text")
async def api_import_text_module(request: Request):
    data = await request.json()
    name = data.get("name", "").strip()
    source_text = data.get("source_text", "").strip()
    era = data.get("era", "1920s")
    language = data.get("language", "zh")
    if not name:
        return JSONResponse({"error": "模组名称不能为空"}, status_code=400)
    if not source_text:
        return JSONResponse({"error": "模组文本不能为空"}, status_code=400)

    repo = ModuleRepository()
    manifest = repo.create_text_module(name, source_text, era=era, language=language)
    chunks = repo.read_chunks(manifest["id"])
    entities = repo.read_json(manifest["id"], "entities.json", {})
    review = repo.read_json(manifest["id"], "review.json", {})
    return {"ok": True, "module": manifest, "chunk_count": len(chunks), "entities": entities, "review": review}


@app.post("/api/modules/extract-pdf")
async def api_extract_pdf_module_text(request: Request):
    data = await request.json()
    pdf_base64 = data.get("pdf_base64", "")
    if not pdf_base64:
        return JSONResponse({"error": "PDF内容不能为空"}, status_code=400)
    try:
        text = extract_pdf_text_from_base64(pdf_base64)
    except Exception as e:
        return JSONResponse({"error": f"PDF文字提取失败: {str(e)}"}, status_code=400)
    if not text:
        return JSONResponse({"error": "未能从PDF中提取文字；扫描版PDF暂不支持OCR"}, status_code=400)
    return {"ok": True, "source_text": text, "char_count": len(text)}


@app.post("/api/modules/import-pdf")
async def api_import_pdf_module(request: Request):
    data = await request.json()
    name = data.get("name", "").strip()
    era = data.get("era", "1920s")
    language = data.get("language", "zh")
    pdf_base64 = data.get("pdf_base64", "")
    if not name:
        return JSONResponse({"error": "模组名称不能为空"}, status_code=400)
    if not pdf_base64:
        return JSONResponse({"error": "PDF内容不能为空"}, status_code=400)
    try:
        source_text = extract_pdf_text_from_base64(pdf_base64)
    except Exception as e:
        return JSONResponse({"error": f"PDF文字提取失败: {str(e)}"}, status_code=400)
    if not source_text:
        return JSONResponse({"error": "未能从PDF中提取文字；扫描版PDF暂不支持OCR"}, status_code=400)

    repo = ModuleRepository()
    manifest = repo.create_text_module(name, source_text, era=era, language=language)
    chunks = repo.read_chunks(manifest["id"])
    entities = repo.read_json(manifest["id"], "entities.json", {})
    review = repo.read_json(manifest["id"], "review.json", {})
    return {"ok": True, "module": manifest, "chunk_count": len(chunks), "entities": entities, "review": review}


@app.get("/api/modules")
async def api_list_modules():
    return list_scenarios()


@app.get("/api/modules/{module_id}")
async def api_get_module(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "模组不存在"}, status_code=404)
    return {
        "manifest": repo.read_json(module_id, "manifest.json", {}),
        "structured": repo.read_json(module_id, "structured.json", {}),
        "entities": repo.read_json(module_id, "entities.json", {}),
        "review": repo.read_json(module_id, "review.json", {}),
        "chunk_count": len(repo.read_chunks(module_id)),
    }


@app.delete("/api/modules/{module_id}")
async def api_delete_module(module_id: str):
    ok = delete_scenario(module_id)
    if ok:
        return {"ok": True}
    return JSONResponse({"error": "模组不存在"}, status_code=404)


@app.get("/api/modules/{module_id}/source")
async def api_get_module_source(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "文本模组不存在"}, status_code=404)
    return {"module_id": module_id, "source_text": repo.read_source(module_id)}


@app.get("/api/modules/{module_id}/entities")
async def api_get_module_entities(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "文本模组不存在"}, status_code=404)
    return {
        "module_id": module_id,
        "manifest": repo.read_json(module_id, "manifest.json", {}),
        "structured": repo.read_json(module_id, "structured.json", {}),
        "entities": repo.read_json(module_id, "entities.json", {}),
        "chunks": repo.read_chunks(module_id),
    }


@app.get("/api/modules/{module_id}/structured")
async def api_get_module_structured(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "文本模组不存在"}, status_code=404)
    return {"module_id": module_id, "structured": repo.read_json(module_id, "structured.json", {})}


@app.post("/api/modules/{module_id}/reindex")
async def api_reindex_text_module(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "文本模组不存在"}, status_code=404)
    source_text = repo.read_source(module_id)
    chunks = chunk_text(source_text)
    structured = repo.read_json(module_id, "structured.json", {}) or {}
    entities = entities_from_structured(structured)
    if not any(entities.values()):
        entities = extract_entities_rule_based(chunks)
    repo.write_chunks(module_id, chunks)
    repo.write_json(module_id, "entities.json", entities)
    review = repo.review(module_id)
    return {"ok": True, "chunk_count": len(chunks), "entities": entities, "review": review}


@app.get("/api/modules/{module_id}/review")
async def api_get_module_review(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "模组不存在"}, status_code=404)
    review = repo.read_json(module_id, "review.json", {}) or repo.review(module_id)
    return {"module_id": module_id, "review": review}


@app.post("/api/modules/{module_id}/review")
async def api_refresh_module_review(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "模组不存在"}, status_code=404)
    return {"ok": True, "review": repo.review(module_id)}


@app.post("/api/modules/{module_id}/apply-review-fixes")
async def api_apply_module_review_fixes(module_id: str):
    repo = ModuleRepository()
    if not repo.exists(module_id):
        return JSONResponse({"error": "模组不存在"}, status_code=404)
    return {"ok": True, "review": repo.apply_review_fixes(module_id)}


@app.delete("/api/scenarios/{scenario_id}")
async def api_delete_scenario(scenario_id: str):
    ok = delete_scenario(scenario_id)
    if ok:
        return {"ok": True}
    return JSONResponse({"error": "模组不存在"}, status_code=404)


@app.post("/api/scenarios/generate")
async def api_generate_scenario(request: Request):
    data = await request.json()
    theme = data.get("theme", "恐怖")
    era = data.get("era", "1920s")
    location = data.get("location", "")
    difficulty = data.get("difficulty", "标准")
    description = data.get("description", "")

    gen_prompt = f"""你是一个CoC模组生成器。请根据以下参数生成一个完整的克苏鲁的呼唤模组。

参数：
- 主题: {theme}
- 时代: {era}
- 地点: {location}
- 难度: {difficulty}
- 补充描述: {description or "无"}

请严格按照以下JSON格式输出，不要输出任何其他内容：
{{
    "id": "英文标识符（小写字母和下划线）",
    "name": "模组中文名称",
    "era": "{era}",
    "location": "具体地点描述",
    "summary": "一句话简介（30字以内）",
    "background": "完整的背景故事和真相（200-400字）",
    "npcs": [
        {{
            "name": "NPC姓名",
            "description": "外貌和性格描述",
            "attitude": "友好/中立/敌对/恐惧",
            "location": "所在位置",
            "secrets": "隐藏的秘密"
        }}
    ],
    "scenes": [
        {{
            "name": "场景名称",
            "description": "详细的场景描写（包含感官细节）",
            "clues": ["可发现的线索"],
            "connections": ["相连的场景名"],
            "events": ["可能触发的事件"]
        }}
    ],
    "clues": [
        {{
            "name": "线索名称",
            "description": "线索内容和获取方式"
        }}
    ],
    "monsters": [
        {{
            "name": "怪物名称",
            "type": "类型",
            "hp": 30,
            "san_loss": "1/1d6",
            "abilities": ["特殊能力"],
            "weakness": "弱点"
        }}
    ],
    "notes": "给KP的备注（建议时长、难度调整、关键剧情节点）"
}}

要求：
- 至少3个NPC，至少4个场景，至少3条线索
- 背景故事要有克苏鲁神话元素
- 场景之间要有合理的空间关系
- 线索要能串联起整个故事"""

    try:
        messages = [
            {"role": "system", "content": "你是一个专业的CoC模组生成器，只输出JSON格式的模组数据。"},
            {"role": "user", "content": gen_prompt},
        ]
        response = await chat_completion(messages, temperature=0.9, max_tokens=4096, timeout=180.0)
        raw = response.choices[0].message.content.strip()

        # Extract JSON from response (handle markdown code blocks)
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw)
        if json_match:
            raw = json_match.group(1).strip()
        elif not raw.startswith('{'):
            brace_match = re.search(r'\{[\s\S]*\}', raw)
            if brace_match:
                raw = brace_match.group(0)

        scenario_data = json.loads(raw)
        scenario_data["source_kind"] = "ai_generated"
        manifest = ModuleRepository().create_structured_module(
            scenario_data,
            source_kind="ai_generated",
            generator={"model": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"), "prompt_version": "scenario_gen_v2"},
        )
        review = ModuleRepository().read_json(manifest["id"], "review.json", {})
        return {"id": manifest["id"], "name": manifest.get("name", ""), "summary": manifest.get("summary", ""), "review": review}
    except json.JSONDecodeError as e:
        logger.warning("Scenario generate JSON parse error: %s", e)
        return JSONResponse({"error": f"LLM返回的JSON格式无效: {str(e)}"}, status_code=500)
    except Exception as e:
        logger.error("Scenario generate failed: %s", e, exc_info=True)
        return JSONResponse({"error": f"生成失败: {str(e)}"}, status_code=500)


# ========== GM API ==========

@app.get("/api/gm/state")
async def api_gm_state():
    char_dict = keeper.character.to_dict() if keeper.character else None
    debug = keeper.get_debug_summary()
    return {
        "character": char_dict,
        "keeper": debug,
        "clues": keeper.discovered_clues,
        "npc_states": keeper.npc_states,
        "scenario_loaded": bool(keeper.scenario_context),
        "module_id": keeper.module_id,
        "combat": keeper.combat.to_dict(),
        "event_log": keeper.event_log.to_list()[-100:],
    }


@app.post("/api/gm/set-stats")
async def api_gm_set_stats(request: Request):
    data = await request.json()
    character = keeper.character
    if not character:
        return JSONResponse({"error": "未加载角色"}, status_code=400)

    if "hp" in data:
        character.hp = max(0, min(character.max_hp, int(data["hp"])))
    if "mp" in data:
        character.mp = max(0, min(character.max_mp, int(data["mp"])))
    if "san" in data:
        character.san = max(0, min(character.max_san, int(data["san"])))
    if "luck" in data:
        character.luck = max(0, min(99, int(data["luck"])))
    for attr in ["str", "con", "siz", "dex", "app", "int", "pow", "edu"]:
        if attr in data:
            character.set_stat(attr, int(data[attr]))
    if "skills" in data:
        for name, val in data["skills"].items():
            character.set_skill_value(name, int(val))

    if character.id:
        await save_character(character)
    return {"ok": True, "character": character.to_dict()}


# ========== 游戏会话 API ==========

@app.post("/api/session/start")
async def api_start_session(request: Request):
    global keeper
    data = await request.json()
    char_id = data.get("character_id")
    scenario_id = data.get("scenario_id")

    character = None
    if char_id:
        character = await load_character(char_id)

    keeper = KeeperAgent()
    if character:
        keeper.set_character(character)

    scenario_context = ""
    if scenario_id:
        scenario = load_scenario(scenario_id)
        if scenario:
            scenario_context = scenario.to_context_string()
            keeper.set_scenario(scenario_context)
            if ModuleRepository().exists(scenario_id):
                repo = ModuleRepository()
                keeper.set_module_runtime(scenario_id)
                structured = repo.read_json(scenario_id, "structured.json", {}) or {}
                initial_objectives = structured.get("initial_objectives") or []
                if initial_objectives:
                    keeper.update_objectives("add", [str(obj) for obj in initial_objectives if str(obj).strip()])

    reply = await keeper.start_session(scenario_name=scenario_id or "")

    return {
        "reply": reply,
        "character": character.to_dict() if character else None,
        "scenario": scenario_context,
    }


@app.post("/api/session/message")
async def api_send_message(request: Request):
    data = await request.json()
    user_input = data.get("message", "")

    if not user_input:
        return JSONResponse({"error": "消息不能为空"}, status_code=400)

    async def event_stream():
        try:
            async for event in keeper.send_message_stream(user_input):
                etype = event["type"]
                if etype == "text":
                    yield f"data: {json.dumps({'content': event['content']}, ensure_ascii=False)}\n\n"
                else:
                    sse_data = {"tool": etype}
                    for k, v in event.items():
                        if k != "type":
                            sse_data[k] = v
                    yield f"data: {json.dumps(sse_data, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error("SSE stream error: %s", e, exc_info=True)
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'done': True}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/session/state")
async def api_get_session_state():
    return keeper.get_state()


@app.get("/api/combat/state")
async def api_get_combat_state():
    return keeper.combat.to_dict()


@app.post("/api/combat/end")
async def api_end_combat(request: Request):
    data = await request.json()
    reason = data.get("reason", "")
    keeper.combat.end(reason)
    keeper.event_log.append("combat.ended", {"reason": reason})
    return {"ok": True, "combat": keeper.combat.to_dict()}


@app.post("/api/session/dice-result")
async def api_inject_dice_result(request: Request):
    data = await request.json()
    text = data.get("result", "")
    if text:
        keeper.add_dice_result(text)
    return {"ok": True}


@app.get("/api/session/quest")
async def api_get_quest():
    return {
        "objectives": keeper.objectives,
        "clues": keeper.discovered_clues,
    }


@app.post("/api/session/save")
async def api_save_session(request: Request):
    data = await request.json()
    name = data.get("name", "未命名存档")
    char_id = data.get("character_id")
    session_id = await save_session(name, char_id, keeper.get_state())
    return {"id": session_id}


@app.post("/api/session/load")
async def api_load_session(request: Request):
    data = await request.json()
    session_id = data.get("session_id")
    session_data = await load_session(session_id)
    if not session_data:
        return JSONResponse({"error": "存档不存在"}, status_code=404)

    keeper.load_state(session_data["keeper_state"])

    character = None
    if session_data["character_id"]:
        character = await load_character(session_data["character_id"])
    if character:
        keeper.set_character(character)

    return {
        "session": session_data,
        "character": character.to_dict() if character else None,
    }


@app.get("/api/sessions")
async def api_list_sessions():
    return await list_sessions()


@app.delete("/api/sessions/{session_id}")
async def api_delete_session(session_id: int):
    await delete_session(session_id)
    return {"ok": True}


# ========== 骰子 API ==========

@app.post("/api/dice/roll")
async def api_roll_dice(request: Request):
    data = await request.json()
    expr = data.get("expression", "1d100")
    try:
        result = parse_dice_expression(expr)
        return {"expression": result.expression, "rolls": result.rolls, "total": result.total, "detail": result.detail}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@app.post("/api/dice/check")
async def api_skill_check(request: Request):
    data = await request.json()
    skill_name = data.get("skill", "")
    skill_value = data.get("value", 50)
    bonus = data.get("bonus_dice", 0)
    penalty = data.get("penalty_dice", 0)
    result = skill_check_with_detail(skill_name, skill_value, bonus, penalty)
    return {
        "skill_name": result.skill_name,
        "skill_value": result.skill_value,
        "roll": result.roll,
        "result": result.result.value,
        "hard_value": result.hard_value,
        "extreme_value": result.extreme_value,
        "detail": result.detail,
    }


# ========== 配置 API ==========

ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")

CONFIG_FIELDS = {
    "DEEPSEEK_API_KEY": "DeepSeek API Key",
    "ENABLE_ACTION_SUGGESTIONS": "Action suggestions",
    "DEEPSEEK_BASE_URL": "API 地址",
    "DEEPSEEK_MODEL": "模型名称",
}


@app.get("/api/config")
async def api_get_config():
    values = {}
    for key in CONFIG_FIELDS:
        values[key] = os.getenv(key, "")
    return values


@app.post("/api/config")
async def api_save_config(request: Request):
    data = await request.json()
    # Read existing .env
    lines = []
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
    # Update or add keys
    existing_keys = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            k = stripped.split("=", 1)[0].strip()
            if k in data:
                new_lines.append(f"{k}={data[k]}\n")
                existing_keys.add(k)
            else:
                new_lines.append(line)
        else:
            new_lines.append(line)
    for k in CONFIG_FIELDS:
        if k in data and k not in existing_keys:
            new_lines.append(f"{k}={data[k]}\n")
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.writelines(new_lines)
    # Reload env
    from dotenv import load_dotenv
    load_dotenv(override=True)
    return {"ok": True}


# ========== 命令 API ==========

@app.post("/api/command")
async def api_command(request: Request):
    data = await request.json()
    cmd = data.get("command", "")
    args = data.get("args", [])

    character = keeper.character

    if cmd == "roll":
        # /roll <skill> [bonus] [penalty] - 技能检定
        if not args:
            return {"ok": False, "error": "用法: /roll <技能名> [奖励骰] [惩罚骰]"}
        skill_name = args[0]
        bonus = int(args[1]) if len(args) > 1 else 0
        penalty = int(args[2]) if len(args) > 2 else 0
        if not character:
            return {"ok": False, "error": "未加载角色，请先开始游戏"}
        value = character.get_skill_value(skill_name)
        if value == 0:
            return {"ok": False, "error": f"角色没有【{skill_name}】技能"}
        result = skill_check_with_detail(skill_name, value, bonus, penalty)
        keeper.add_dice_result(f"{skill_name}检定: {result.detail}")
        return {"ok": True, "type": "check", "detail": result.detail,
                "roll": result.roll, "result": result.result.value}

    elif cmd == "attr":
        # /attr <属性名> - 属性检定 (STR/CON/DEX等)
        if not args:
            return {"ok": False, "error": "用法: /attr <属性缩写> 如 /attr dex"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        attr_map = {
            "str": ("力量", character.str_), "con": ("体质", character.con),
            "siz": ("体型", character.siz), "dex": ("敏捷", character.dex),
            "app": ("外貌", character.app), "int": ("智力", character.int_),
            "pow": ("意志", character.pow), "edu": ("教育", character.edu),
        }
        attr_key = args[0].lower()
        if attr_key not in attr_map:
            return {"ok": False, "error": f"未知属性: {args[0]}，可用: {', '.join(attr_map.keys())}"}
        attr_name, attr_val = attr_map[attr_key]
        result = skill_check_with_detail(attr_name, attr_val)
        keeper.add_dice_result(f"{attr_name}属性检定: {result.detail}")
        return {"ok": True, "type": "check", "detail": result.detail,
                "roll": result.roll, "result": result.result.value}

    elif cmd == "luck":
        # /luck - 幸运检定
        if not character:
            return {"ok": False, "error": "未加载角色"}
        result = skill_check_with_detail("幸运", character.luck)
        keeper.add_dice_result(f"幸运检定: {result.detail}")
        return {"ok": True, "type": "check", "detail": result.detail,
                "roll": result.roll, "result": result.result.value}

    elif cmd == "san":
        # /san <amount> - 扣除SAN值
        if not args:
            return {"ok": False, "error": "用法: /san <数值> 如 /san 5"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        amount = int(args[0])
        result = apply_sanity_loss_full(character, amount)
        detail = f"SAN -{result['actual_loss']}，当前: {result['new_san']}/{result['max_san']}"
        if result["insanity_detail"]:
            detail += f"\n{result['insanity_detail']}"
        keeper.add_dice_result(f"理智损失: {detail}")
        return {"ok": True, "type": "san", "detail": detail,
                "san": character.san, "max_san": character.max_san,
                "insanity": result["insanity"]}

    elif cmd == "hp":
        # /hp <+/-amount> - 修改HP
        if not args:
            return {"ok": False, "error": "用法: /hp <数值> 如 /hp -3 或 /hp +2"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        amount = int(args[0])
        character.modify_hp(amount)
        status = "受伤" if amount < 0 else "恢复"
        detail = f"{status} {abs(amount)} 点HP，当前: {character.hp}/{character.max_hp}"
        keeper.add_dice_result(f"HP变化: {detail}")
        return {"ok": True, "type": "status", "detail": detail,
                "hp": character.hp, "max_hp": character.max_hp}

    elif cmd == "attack":
        # /attack <skill> <damage_expr> [bonus] [penalty]
        if len(args) < 2:
            return {"ok": False, "error": "用法: /attack <武器技能> <伤害表达式> [奖励骰] [惩罚骰]\n例: /attack 手枪 1d10"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        skill_name = args[0]
        damage_expr = args[1]
        bonus = int(args[2]) if len(args) > 2 else 0
        penalty = int(args[3]) if len(args) > 3 else 0
        detail = attack_check(character, skill_name, damage_expr, bonus, penalty)
        keeper.add_dice_result(f"攻击检定: {detail}")
        return {"ok": True, "type": "attack", "detail": detail}

    elif cmd == "db":
        # /db - 查看伤害加值
        if not character:
            return {"ok": False, "error": "未加载角色"}
        db_str, db_val = get_damage_bonus(character)
        build = get_build(character)
        move = get_move_rate(character)
        return {"ok": True, "type": "info",
                "detail": f"伤害加值: {db_str} | 体格: {build} | 移动: {move}"}

    elif cmd == "char":
        # /char - 查看角色卡详情
        if not character:
            return {"ok": False, "error": "未加载角色"}
        skills_text = "\n".join(
            f"  {s.name}: {s.total}" for s in sorted(character.skills.values(), key=lambda x: x.total, reverse=True)
            if s.total > 0
        )
        derived = character.get_derived_stats()
        detail = (
            f"=== {character.name} ===\n"
            f"{character.occupation} · {character.age}岁 · {character.gender}\n"
            f"出生地: {character.birthplace} | 居住地: {character.residence}\n\n"
            f"--- 属性 ---\n"
            f"STR:{character.str_} CON:{character.con} SIZ:{character.siz} DEX:{character.dex}\n"
            f"APP:{character.app} INT:{character.int_} POW:{character.pow} EDU:{character.edu}\n"
            f"DB:{derived['db']} 体格:{derived['build']} 移动力:{derived['move']} 闪避:{derived['dodge']}\n\n"
            f"--- 状态 ---\n"
            f"HP: {character.hp}/{character.max_hp} | MP: {character.mp}/{character.max_mp}\n"
            f"SAN: {character.san}/{character.max_san} | LUCK: {character.luck}\n\n"
            f"--- 技能 (基础值>0) ---\n{skills_text}"
        )
        # 背景信息
        bg_fields = [
            ("外貌", character.appearance), ("信念", character.beliefs),
            ("重要之人", character.significant_people), ("意义非凡之地", character.meaningful_locations),
            ("珍贵之物", character.treasured_possessions), ("特质", character.traits),
            ("恐惧/狂躁", character.phobias_manias), ("伤疤", character.injuries_scars),
            ("神秘学典籍", character.arcane_tomes), ("奇异接触", character.encounters_strange),
            ("同行调查员", character.fellow_investigators), ("背景故事", character.backstory),
        ]
        bg_lines = [f"{label}: {val}" for label, val in bg_fields if val]
        if bg_lines:
            detail += "\n\n--- 调查员背景 ---\n" + "\n".join(bg_lines)
        if character.cash_on_hand or character.assets:
            detail += "\n\n--- 经济 ---"
            if character.cash_on_hand:
                detail += f"\n现金: {character.cash_on_hand}"
            if character.assets:
                detail += f"\n资产: {character.assets}"
        return {"ok": True, "type": "char", "detail": detail}

    elif cmd == "skill":
        # /skill <name> - 查看技能详情
        if not args:
            return {"ok": False, "error": "用法: /skill <技能名>"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        skill = character.get_skill(args[0])
        if not skill:
            return {"ok": False, "error": f"未找到技能: {args[0]}"}
        hard = skill.total // 2
        extreme = skill.total // 5
        detail = (
            f"【{skill.name}】\n"
            f"总值: {skill.total} | 基础: {skill.base} | 职业: {skill.occupation} | 兴趣: {skill.interest}\n"
            f"困难成功: {hard} | 极难成功: {extreme}"
        )
        return {"ok": True, "type": "skill", "detail": detail}

    elif cmd == "clue":
        # /clue <text> - 添加线索
        if not args:
            return {"ok": False, "error": "用法: /clue <线索内容>"}
        clue_text = " ".join(args)
        added = keeper.add_clue(clue_text)
        if added:
            return {"ok": True, "type": "info", "detail": f"线索已记录: {clue_text}"}
        return {"ok": True, "type": "info", "detail": f"线索已存在: {clue_text}"}

    elif cmd == "npc":
        # /npc - 查看NPC状态
        if not keeper.npc_states:
            return {"ok": True, "type": "info", "detail": "暂无NPC记录"}
        lines = []
        for name, state in keeper.npc_states.items():
            lines.append(f"  {name}: {json.dumps(state, ensure_ascii=False)}")
        detail = "=== NPC状态 ===\n" + "\n".join(lines)
        return {"ok": True, "type": "info", "detail": detail}

    elif cmd == "clues":
        # /clues - 查看已发现线索
        if not keeper.discovered_clues:
            return {"ok": True, "type": "info", "detail": "暂无线索记录"}
        lines = [f"  [{i}] {c}" for i, c in enumerate(keeper.discovered_clues)]
        detail = "=== 已发现线索 ===\n" + "\n".join(lines)
        return {"ok": True, "type": "info", "detail": detail}

    elif cmd == "scenario":
        # /scenario - 查看当前模组信息
        if not keeper.scenario_context:
            return {"ok": True, "type": "info", "detail": "当前为自由模式，未加载模组"}
        return {"ok": True, "type": "info", "detail": keeper.scenario_context}

    elif cmd == "inv":
        # /inv - 查看背包
        if not character:
            return {"ok": False, "error": "未加载角色"}
        return {"ok": True, "type": "info", "detail": f"=== 物品背包 ===\n{character.get_inventory_summary()}"}

    elif cmd == "get":
        # /get <name> [qty] - 获得物品
        if not args:
            return {"ok": False, "error": "用法: /get <物品名> [数量]"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        name = args[0]
        qty = int(args[1]) if len(args) > 1 else 1
        character.add_item(name, qty)
        if character.id:
            await save_character(character)
        return {"ok": True, "type": "info", "detail": f"获得: {name}" + (f" x{qty}" if qty > 1 else "")}

    elif cmd == "drop":
        # /drop <name> [qty] - 丢弃物品
        if not args:
            return {"ok": False, "error": "用法: /drop <物品名> [数量]"}
        if not character:
            return {"ok": False, "error": "未加载角色"}
        name = args[0]
        qty = int(args[1]) if len(args) > 1 else 1
        success = character.remove_item(name, qty)
        if character.id:
            await save_character(character)
        if success:
            return {"ok": True, "type": "info", "detail": f"丢弃: {name}" + (f" x{qty}" if qty > 1 else "")}
        else:
            return {"ok": False, "error": f"背包中没有: {name}"}

    elif cmd == "sethp":
        if not args: return {"ok": False, "error": "用法: /sethp <数值>"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.hp = max(0, min(character.max_hp, int(args[0])))
        if character.id: await save_character(character)
        return {"ok": True, "type": "status", "detail": f"HP 设置为 {character.hp}/{character.max_hp}", "hp": character.hp, "max_hp": character.max_hp}

    elif cmd == "setmp":
        if not args: return {"ok": False, "error": "用法: /setmp <数值>"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.mp = max(0, min(character.max_mp, int(args[0])))
        if character.id: await save_character(character)
        return {"ok": True, "type": "status", "detail": f"MP 设置为 {character.mp}/{character.max_mp}"}

    elif cmd == "setsan":
        if not args: return {"ok": False, "error": "用法: /setsan <数值>"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.san = max(0, min(character.max_san, int(args[0])))
        if character.id: await save_character(character)
        return {"ok": True, "type": "san", "detail": f"SAN 设置为 {character.san}/{character.max_san}", "san": character.san, "max_san": character.max_san}

    elif cmd == "setluck":
        if not args: return {"ok": False, "error": "用法: /setluck <数值>"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.luck = max(0, min(99, int(args[0])))
        if character.id: await save_character(character)
        return {"ok": True, "type": "info", "detail": f"LUCK 设置为 {character.luck}"}

    elif cmd == "setattr":
        if len(args) < 2: return {"ok": False, "error": "用法: /setattr <属性缩写> <数值>\n如 /setattr str 80"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.set_stat(args[0], int(args[1]))
        if character.id: await save_character(character)
        return {"ok": True, "type": "info", "detail": f"属性 {args[0]} 设置为 {int(args[1])}"}

    elif cmd == "setskill":
        if len(args) < 2: return {"ok": False, "error": "用法: /setskill <技能名> <数值>\n如 /setskill 侦查 50"}
        if not character: return {"ok": False, "error": "未加载角色"}
        character.set_skill_value(args[0], int(args[1]))
        if character.id: await save_character(character)
        return {"ok": True, "type": "info", "detail": f"技能【{args[0]}】设置为 {int(args[1])}"}

    elif cmd == "heal":
        if not character: return {"ok": False, "error": "未加载角色"}
        character.full_heal()
        if character.id: await save_character(character)
        return {"ok": True, "type": "status", "detail": f"全回复！HP:{character.hp}/{character.max_hp} MP:{character.mp}/{character.max_mp} SAN:{character.san}/{character.max_san}", "hp": character.hp, "max_hp": character.max_hp}

    elif cmd == "insanity":
        if not character: return {"ok": False, "error": "未加载角色"}
        result = keeper._execute_tool("apply_sanity_loss", {"amount": "1d10"})
        return {"ok": True, "type": "san", "detail": result.get("detail", ""), "san": character.san, "max_san": character.max_san}

    elif cmd == "rmclue":
        if not args: return {"ok": False, "error": "用法: /rmclue <编号>（从1开始）"}
        idx = int(args[0]) - 1
        if keeper.remove_clue(idx):
            return {"ok": True, "type": "info", "detail": f"已删除线索 #{args[0]}"}
        return {"ok": False, "error": f"线索编号无效: {args[0]}"}

    elif cmd == "editclue":
        if len(args) < 2: return {"ok": False, "error": "用法: /editclue <编号> <新内容>（编号从1开始）"}
        idx = int(args[0]) - 1
        new_text = " ".join(args[1:])
        if keeper.update_clue(idx, new_text):
            return {"ok": True, "type": "info", "detail": f"线索 #{args[0]} 已更新: {new_text}"}
        return {"ok": False, "error": f"线索编号无效: {args[0]}"}

    elif cmd == "complete":
        if not args: return {"ok": False, "error": "用法: /complete <编号>（从1开始）"}
        idx = int(args[0]) - 1
        if 0 <= idx < len(keeper.objectives):
            obj_text = keeper.objectives[idx]["text"]
            keeper.update_objectives("complete", [obj_text])
            return {"ok": True, "type": "info", "detail": f"已标记完成: {obj_text}"}
        return {"ok": False, "error": f"委托编号无效: {args[0]}"}

    elif cmd == "debug":
        summary = keeper.get_debug_summary()
        lines = [
            "=== 调试信息 ===",
            f"对话消息: {summary['total_messages']} (用户:{summary['message_counts'].get('user',0)} KP:{summary['message_counts'].get('assistant',0)} 系统:{summary['message_counts'].get('system',0)} 工具:{summary['message_counts'].get('tool',0)})",
            f"已发现线索: {summary['discovered_clues']}",
            f"NPC数量: {summary['npc_count']}",
            f"模组: {'已加载' if summary['has_scenario'] else '无'}",
            f"角色: {summary['character_name'] or '无'}",
        ]
        return {"ok": True, "type": "info", "detail": "\n".join(lines)}

    elif cmd == "inject":
        if not args: return {"ok": False, "error": "用法: /inject <消息内容>"}
        text = " ".join(args)
        keeper.inject_system_message(text)
        return {"ok": True, "type": "info", "detail": f"已注入: {text}"}

    elif cmd == "log":
        n = int(args[0]) if args else 30
        n = max(5, min(200, n))
        try:
            if os.path.exists(LOG_FILE):
                with open(LOG_FILE, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                recent = lines[-n:]
                detail = "=== 运行日志 (最近{}条) ===\n{}".format(n, "".join(recent))
            else:
                detail = "日志文件不存在"
            return {"ok": True, "type": "info", "detail": detail}
        except Exception as e:
            return {"ok": False, "error": f"读取日志失败: {e}"}

    else:
        return {"ok": False, "error": f"未知命令: /{cmd}，输入 /help 查看可用命令"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
