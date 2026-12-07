"""研究方向的公开目录与可解释的具身智能词法规则。

这些是应用筛选规则，不是 arXiv 官方子分类或论文录用判断。
采集预设、已有论文投影和主题过滤使用同一组稳定 ID。
"""

import re
from functools import lru_cache

BASE_TOPICS = [
    {"id": "inference", "label_zh": "高效推理", "label_en": "Efficient inference"},
    {"id": "moe", "label_zh": "混合专家", "label_en": "Mixture of experts"},
    {"id": "systems", "label_zh": "系统与服务", "label_en": "Systems & serving"},
    {"id": "reasoning", "label_zh": "推理与 RL", "label_en": "Reasoning & RL"},
    {"id": "quantization", "label_zh": "模型量化", "label_en": "Quantization"},
    {"id": "architecture", "label_zh": "模型架构", "label_en": "Architecture"},
]
BASE_PROFILES = {
    "inference": {"categories": ["cs.DC", "cs.LG", "cs.PF"], "terms": ["efficient inference", "speculative decoding", "llm inference", "language model inference", "inference acceleration", "kv cache", "pagedattention", "flashattention"]},
    "moe": {"categories": ["cs.DC", "cs.LG"], "terms": ["mixture of experts", "mixture-of-experts", "sparse experts", "expert parallelism", "moe"]},
    "systems": {"categories": ["cs.DC", "cs.OS", "cs.NI"], "terms": ["distributed systems", "distributed system", "distributed training", "distributed computing", "llm serving", "model serving", "inference serving", "replicated state machine", "cloud computing", "gpu scheduling", "operating system", "operating systems"]},
    "reasoning": {"categories": ["cs.AI", "cs.LG", "cs.CL"], "terms": ["chain of thought", "chain-of-thought", "language model reasoning", "reasoning model", "reasoning models", "reinforcement learning", "rlhf", "rlvr", "test time scaling"]},
    "quantization": {"categories": ["cs.LG", "cs.DC"], "terms": ["model quantization", "neural network quantization", "post training quantization", "quantization aware training", "weight quantization", "llm quantization", "low bit", "low-bit"]},
    "architecture": {"categories": ["cs.LG", "cs.AI", "cs.CL"], "terms": ["transformer architecture", "language model architecture", "neural architecture", "state space model", "state-space model", "linear attention", "attention mechanism", "mamba", "deepseekmoe"]},
}
ROBOT_CONTEXT = ("robot", "robots", "robotic", "robotics", "embodied")
CATEGORIES = ["cs.RO", "cs.CV", "cs.AI", "cs.LG"]
PROFILES = {
    "embodied_vla": {
        "label_zh": "视觉语言动作（VLA）", "label_en": "Vision-language-action (VLA)",
        "terms": ["vision language action", "vision-language-action", "vla", "robot foundation model"],
    },
    "embodied_manipulation": {
        "label_zh": "机器人操作与灵巧手", "label_en": "Manipulation & dexterity",
        "terms": ["robot manipulation", "robotic manipulation", "robot grasping"],
        "contextual_terms": ["grasping", "manipulation", "bimanual", "dexterous manipulation", "bimanual manipulation", "dexterous hand"],
    },
    "embodied_navigation": {
        "label_zh": "视觉语言导航（VLN）", "label_en": "Navigation & VLN",
        "terms": ["vision language navigation", "vision-language-navigation", "vln", "embodied navigation", "object goal navigation", "robot navigation", "objectnav", "pointnav"],
    },
    "embodied_world_models": {
        "label_zh": "世界模型与规划", "label_en": "World models & planning",
        "terms": ["embodied world model", "robot world model", "world models for robotics"],
        "contextual_terms": ["world model", "world models", "model predictive control", "model based planning"],
    },
    "embodied_policy_learning": {
        "label_zh": "模仿学习与机器人强化学习", "label_en": "Imitation learning & robot RL",
        "terms": ["robot reinforcement learning", "robot imitation learning", "robot policy learning"],
        "contextual_terms": ["imitation learning", "reinforcement learning", "diffusion policy", "behavior cloning", "behaviour cloning", "offline rl"],
    },
    "embodied_locomotion": {
        "label_zh": "运动控制与人形机器人", "label_en": "Locomotion & humanoids",
        "terms": ["humanoid robot", "robot locomotion", "bipedal robot", "legged robot"],
        "contextual_terms": ["whole body control", "humanoid", "quadruped", "legged locomotion", "bipedal locomotion"],
    },
    "embodied_sim2real": {
        "label_zh": "仿真迁移与机器人数据", "label_en": "Sim-to-real & robot data",
        "terms": ["sim to real", "sim2real", "robot dataset", "robotics dataset", "robot simulation", "embodied benchmark"],
    },
    "embodied_perception": {
        "label_zh": "三维感知与场景理解", "label_en": "3D perception & scene understanding",
        "terms": ["3d perception", "3d scene understanding", "embodied perception", "3d grounding", "3d spatial reasoning"],
        "contextual_terms": ["scene graph", "spatial reasoning", "open vocabulary segmentation"],
    },
}
PARENT_TERMS = ["embodied intelligence", "embodied ai", "robot learning", "robotics", "robot", "robotic"]
TOPIC_RULES_VERSION = "unified-context-quality-2026-12-07-v3"
LEGACY_TOPIC_RULES_VERSION = "unified-partitioned-2026-12-06-v2"


def expand_topic_ids(topic_ids):
    """将旧偏好中的具身总方向展开为八个具体方向，公开结果不保留旧父ID。

    父ID只用于兼容既有配置、兴趣和冻结任务；它不再是可选择的研究方向。
    未登记ID会被丢弃，采集配置的输入校验则在调用本函数前明确拒绝它们。
    """
    known = {*BASE_PROFILES, *PROFILES}
    expanded = {identifier for identifier in topic_ids if identifier in known}
    if "embodied" in topic_ids:
        expanded.update(PROFILES)
    return sorted(expanded)


def public_topic_ids(topic_ids):
    """供偏好／任务配置的读取投影使用；不直接推断单篇论文的分类。"""
    return expand_topic_ids(topic_ids)


def normalize(value):
    """统一连字符/标点，缩写仍按完整词匹配，避免 VLA 命中无关单词。"""
    return " ".join(re.findall(r"\w+", value.casefold()))


@lru_cache(maxsize=512)
def _registered_term(term):
    return " " + normalize(term) + " "


def contains(text, term):
    return _registered_term(term) in " " + text + " "


def paper_text(paper):
    return normalize(" ".join([paper.get("title", ""), paper.get("abstract", ""), *paper.get("tags", [])]))


def classify_paper(paper):
    # 只缓存公开材料的纯规则结果，不缓存收藏、笔记或用户信息。
    return list(_classify_text(paper_text(paper), "cs.RO" in paper.get("tags", []), paper.get("venue") == "OSDI 2025"))


@lru_cache(maxsize=16384)
def _classify_text(text, robotics_category, osdi_proceedings):
    """有界缓存避免翻页时对全库重复执行同一组词法规则。材料变化即换键。"""
    context = robotics_category or any(contains(text, term) for term in ROBOT_CONTEXT)
    children = []
    for topic_id, rule in PROFILES.items():
        if any(contains(text, term) for term in rule["terms"]) or (context and any(contains(text, term) for term in rule.get("contextual_terms", []))):
            children.append(topic_id)
    base = [identifier for identifier, rule in BASE_PROFILES.items() if any(contains(text, term) for term in rule["terms"])]
    if osdi_proceedings and "systems" not in base:
        base.append("systems")  # The registered systems proceedings is an explicit source taxonomy.
    return tuple(children + base)


def matches_research_topics(paper, topic_ids):
    classified = classify_paper(paper)
    if not topic_ids or set(classified) & set(topic_ids):
        return True
    # 已冻结的旧任务保持原有总方向语义；新配置会在校验时展开为八子方向。
    if "embodied" in topic_ids:
        text = paper_text(paper)
        return (bool(set(classified) & set(PROFILES)) or "cs.RO" in paper.get("tags", [])
                or any(contains(text, term) for term in [*ROBOT_CONTEXT, *PARENT_TERMS]))
    return False


def matches_topic(paper, topic_id):
    assigned = paper.get("topic_ids", [paper.get("topic")])
    return (topic_id == "all" or topic_id in assigned
            or (topic_id == "embodied" and bool(set(assigned) & set(PROFILES))))


def arxiv_query(topic_ids):
    """预设词进入上游查询，泛词需要机器人上下文；只拼装内置词表。"""
    def alternatives(terms):
        return "(" + " OR ".join('all:"' + term + '"' for term in sorted(set(terms))) + ")"
    selected = list(dict.fromkeys([*(PROFILES if "embodied" in topic_ids else []), *[value for value in topic_ids if value != "embodied"]]))
    parts = []
    if "embodied" in topic_ids:
        parts.append(alternatives(PARENT_TERMS))
    for topic_id in selected:
        rule = {**BASE_PROFILES, **PROFILES}[topic_id]
        parts.append(alternatives(rule["terms"]))
        if rule.get("contextual_terms"):
            parts.append("(" + alternatives(rule["contextual_terms"]) + " AND (cat:cs.RO OR " + alternatives(ROBOT_CONTEXT) + "))")
    return "(" + " OR ".join(parts) + ")" if parts else ""


def categories_for_topics(topic_ids):
    return sorted({category for identifier in topic_ids for category in (BASE_PROFILES[identifier]["categories"] if identifier in BASE_PROFILES else CATEGORIES)})


def topic_queries(topic_ids):
    """A separate relevance query per topic keeps weak APIs from ANDing unrelated fields.

    Crossref does not expose arXiv's Boolean syntax. Candidate matching remains local
    and explainable; these queries are discovery strategies, not coverage guarantees.
    """
    if not topic_ids:
        return ["machine learning"]
    selected = [identifier for identifier in topic_ids if not ("embodied" in topic_ids and identifier in PROFILES)]
    queries = []
    for identifier in selected:
        if identifier == "embodied":
            queries += ["robotics", *[rule["terms"][0] for rule in PROFILES.values()]]
        else:
            queries.append({**BASE_PROFILES, **PROFILES}[identifier]["terms"][0])
    return list(dict.fromkeys(queries))


def arxiv_topic_scopes(topic_ids):
    """Keep Boolean trees bounded rather than join every application's topic.

    The embodied parent already contains child rules. Each independent request
    remains a Boolean OR of its own aliases; the runner unions stable paper IDs.
    """
    selected = [identifier for identifier in topic_ids if not ("embodied" in topic_ids and identifier in PROFILES)]
    return [[identifier] for identifier in selected] or [[]]


def ieee_query(topic_ids):
    # Registered terms only, with exactly the same context guard as local rules.
    return arxiv_query(topic_ids).replace('all:', '').replace('cat:cs.RO OR ', '') or '"machine learning"'


TOPICS = [{**topic, "group": "computing", "parent_id": None,
           "acquisition_preset": {"categories": BASE_PROFILES[topic["id"]]["categories"], "keywords": BASE_PROFILES[topic["id"]]["terms"]}}
          for topic in BASE_TOPICS] + [{
    "id": topic_id, "label_zh": rule["label_zh"], "label_en": rule["label_en"],
    "group": "embodied", "parent_id": None,
    "acquisition_preset": {"categories": CATEGORIES, "keywords": list(dict.fromkeys(rule["terms"] + rule.get("contextual_terms", [])))},
} for topic_id, rule in PROFILES.items()]
TOPIC_LABELS = {topic["id"]: topic for topic in TOPICS}
