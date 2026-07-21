from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sqlalchemy.engine import Engine

CATEGORIES = ["川湘热菜", "江浙家常", "粤式烧腊", "西北面食", "轻食沙拉", "日式料理", "韩式拌饭", "甜品饮品", "早餐小吃", "地方特色"]
CUISINES = ["川菜", "湘菜", "粤菜", "江浙菜", "西北菜", "轻食", "日料", "韩餐", "甜品", "早餐"]
MEAL_PREFIX = ["招牌", "人气", "经典", "手作", "炙烤", "鲜香", "秘制", "轻盈", "匠心", "精选"]
CATEGORY_CUISINES = {
    "川湘热菜": ["川菜", "湘菜"],
    "江浙家常": ["江浙菜"],
    "粤式烧腊": ["粤菜"],
    "西北面食": ["西北菜"],
    "轻食沙拉": ["轻食"],
    "日式料理": ["日料"],
    "韩式拌饭": ["韩餐"],
    "甜品饮品": ["甜品"],
    "早餐小吃": ["早餐"],
    "地方特色": ["川菜", "湘菜", "粤菜", "江浙菜", "西北菜"],
}
CATEGORY_DISHES = {
    "川湘热菜": ["麻婆豆腐", "水煮牛肉", "剁椒鱼头", "回锅肉", "辣子鸡", "酸菜鱼", "毛血旺", "小炒黄牛肉", "干锅花菜", "口水鸡", "鱼香肉丝", "香辣虾"],
    "江浙家常": ["东坡肉", "西湖醋鱼", "龙井虾仁", "糖醋小排", "响油鳝糊", "梅干菜扣肉", "油焖春笋", "清炒河虾仁", "蟹粉豆腐", "雪菜黄鱼", "葱油拌面", "苏式熏鱼"],
    "粤式烧腊": ["蜜汁叉烧", "烧鹅饭", "白切鸡", "豉汁蒸排骨", "腊味煲仔饭", "烧鸭双拼", "豉油鸡", "叉烧滑蛋饭", "广式烧肉", "清蒸鲈鱼", "虾饺皇", "云吞面"],
    "西北面食": ["牛肉拉面", "羊肉泡馍", "臊子面", "油泼面", "肉夹馍", "凉皮", "大盘鸡拌面", "孜然羊肉饭", "手抓饭", "烩麻食", "酸汤水饺", "刀削面"],
    "轻食沙拉": ["鸡胸藜麦沙拉", "牛油果虾仁沙拉", "低脂三文鱼饭", "时蔬能量碗", "黑椒牛肉藜麦饭", "凯撒鸡肉卷", "鲜蔬鸡蛋沙拉", "金枪鱼全麦三明治", "照烧鸡腿轻食", "南瓜燕麦碗", "低卡牛肉卷", "彩虹蔬菜碗"],
    "日式料理": ["照烧鸡排饭", "肥牛寿喜锅", "豚骨拉面", "鳗鱼饭", "日式咖喱猪排饭", "三文鱼寿司", "亲子丼", "和风牛肉饭", "天妇罗乌冬", "大阪烧", "味噌汤定食", "章鱼小丸子"],
    "韩式拌饭": ["石锅拌饭", "泡菜五花肉饭", "韩式炸鸡", "部队锅", "辣炒年糕", "芝士鸡排饭", "韩式冷面", "牛肉拌饭", "泡菜豆腐汤", "烤肉饭", "海苔饭团", "韩式煎饼"],
    "甜品饮品": ["杨枝甘露", "芋圆烧仙草", "双皮奶", "红豆冰沙", "抹茶拿铁", "鲜果酸奶杯", "芒果班戟", "珍珠奶茶", "芝士莓莓", "椰汁西米露", "焦糖布丁", "柠檬气泡水"],
    "早餐小吃": ["鲜肉小笼包", "豆浆油条", "鸡蛋灌饼", "皮蛋瘦肉粥", "煎饼果子", "葱油手抓饼", "三鲜馄饨", "牛肉锅贴", "茶叶蛋套餐", "烧麦拼盘", "紫菜蛋花汤", "火腿蛋堡"],
    "地方特色": ["重庆小面", "潮汕牛肉丸", "云南过桥米线", "柳州螺蛳粉", "海南鸡饭", "长沙臭豆腐", "武汉热干面", "东北锅包肉", "贵州酸汤鱼", "新疆炒米粉", "福建沙茶面", "河南烩面"],
}
MEAL_STYLES = ["", "家常", "秘制", "香辣", "藤椒", "蒜香", "黑椒", "番茄", "菌菇", "炭烤", "低脂", "现炒"]
MEAL_PORTION_LABELS = ["小份", "大份", "双人份", "家庭装", "加量", "少辣", "多肉", "低脂", "套餐A", "套餐B"]

# 全国省级行政区，作为“购买省份”特征的取值域。
PROVINCES = [
    "北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江", "上海", "江苏",
    "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西",
    "海南", "重庆", "四川", "贵州", "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆",
]

# 原始评分数据没有地域字段，这里按“经济活跃省份订单更多”的规律构造一个加权抽样表，
# 使派生出的购买省份分布更贴近真实业务（属于课程设计演示用的派生特征，并非真实地理数据）。
_PROVINCE_WEIGHTED = (
    ["广东"] * 9 + ["江苏"] * 7 + ["浙江"] * 7 + ["山东"] * 6 + ["河南"] * 5
    + ["四川"] * 5 + ["北京"] * 5 + ["上海"] * 5 + ["湖北"] * 4 + ["福建"] * 4
    + ["湖南"] * 4 + ["河北"] * 4 + ["安徽"] * 3 + ["辽宁"] * 3 + ["陕西"] * 3
    + ["江西"] * 2 + ["广西"] * 2 + ["重庆"] * 2 + ["云南"] * 2 + ["山西"] * 2
    + ["天津"] * 2 + ["黑龙江"] * 2 + ["吉林", "贵州", "内蒙古", "新疆", "甘肃", "海南", "宁夏", "青海", "西藏"]
)

# 原始数据没有商家实体，这里按 MealID 稳定派生 40 家“商户”，每家拥有一批菜品，
# 用于支撑 Web 端“商家”角色的经营看板（同样是课程设计演示用的派生维度）。
MERCHANT_COUNT = 40
MERCHANT_BRANDS = ["味知", "鲜厨", "食光", "膳坊", "佳味", "食客", "食尚", "百味", "食全", "知味", "尚膳", "悦食"]


def _decode_json_objects(line: str) -> Iterable[dict]:
    """解析普通 JSONL 行，也兼容一行意外拼接多个 JSON 对象的情况。"""
    decoder = json.JSONDecoder()
    idx = 0
    line = line.strip()
    while idx < len(line):
        while idx < len(line) and line[idx].isspace():
            idx += 1
        if idx >= len(line):
            break
        obj, next_idx = decoder.raw_decode(line, idx)
        yield obj
        idx = next_idx


def load_reviews(path: str | Path) -> pd.DataFrame:
    """逐行读取 JSONL 原始评分文件并转换为 DataFrame。"""
    # 逐行解析可在个别行损坏时继续处理后续数据，避免整个批处理任务中断。
    rows: list[dict] = []
    for line_no, line in enumerate(Path(path).open("r", encoding="utf-8", errors="replace"), start=1):
        if not line.strip():
            continue
        try:
            for obj in _decode_json_objects(line):
                obj["source_line"] = line_no
                rows.append(obj)
        except json.JSONDecodeError:
            # 无法解析的异常 JSON 行直接跳过，使少量脏数据不会导致整条流水线失败。
            continue
    return pd.DataFrame(rows)


def clean_reviews(df: pd.DataFrame) -> pd.DataFrame:
    """清洗原始评分，并生成后续统计与推荐所需的辅助字段。"""
    # 只保留统计和推荐真正需要的字段，减少内存占用并明确输入数据边界。
    required = ["UserID", "MealID", "Rating", "ReviewTime", "Review"]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"Raw data missing required columns: {missing}")

    clean = df[required].copy()
    # 非法评分或时间值会转换为 NaN，并在下一步与其他缺失数据一起删除。
    clean["Rating"] = pd.to_numeric(clean["Rating"], errors="coerce")
    clean["ReviewTime"] = pd.to_numeric(clean["ReviewTime"], errors="coerce")
    clean["Review"] = clean["Review"].fillna("").astype(str).str.strip()
    # 删除关键字段缺失的数据，并仅保留 1 到 5 分范围内的合法评分。
    clean = clean.dropna(subset=["UserID", "MealID", "Rating", "ReviewTime"])
    clean = clean[(clean["Rating"] >= 1) & (clean["Rating"] <= 5)]
    # 同一用户、菜品、时间和分数组合视为重复上报，只保留第一条记录。
    clean = clean.drop_duplicates(subset=["UserID", "MealID", "ReviewTime", "Rating"])
    # 生成时间字段及用户/菜品数值索引，供时间统计和机器学习模型使用。
    clean["rating_time"] = pd.to_datetime(clean["ReviewTime"], unit="s", errors="coerce")
    clean["rating_date"] = clean["rating_time"].dt.date.astype(str)
    clean["user_index"] = pd.factorize(clean["UserID"])[0].astype(int)
    clean["meal_index"] = pd.factorize(clean["MealID"])[0].astype(int)
    # 派生“购买省份”和“客单价(消费金额)”两个关键特征，供数据分析阶段做统计学分析。
    # 同一用户固定落在同一省份；客单价由菜品基础价加用户/时间扰动构成，保证可复现且有合理离散度。
    clean["province"] = clean["UserID"].map(
        lambda u: _PROVINCE_WEIGHTED[_stable_index(str(u), len(_PROVINCE_WEIGHTED))]
    )
    clean["amount"] = [
        round(
            15
            + _stable_index(str(meal_id), 80)                       # 菜品基础价 15~94 元
            + _stable_index(str(user_id) + str(int(review_time)), 35)  # 用户/时间扰动 0~34 元
            + _stable_index(str(meal_id) + str(user_id), 100) / 100.0,  # 角分位，增加离散度
            2,
        )
        for meal_id, user_id, review_time in zip(clean["MealID"], clean["UserID"], clean["ReviewTime"])
    ]
    return clean.reset_index(drop=True)


def _stable_index(value: str, modulo: int) -> int:
    return sum((idx + 1) * ord(ch) for idx, ch in enumerate(value)) % modulo


def _stable_hash_index(value: str, modulo: int) -> int:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % modulo


def _stable_pick(options: list[str], meal_id: str, salt: str) -> str:
    return options[_stable_hash_index(f"{meal_id}:{salt}", len(options))]


def build_meals(clean: pd.DataFrame) -> pd.DataFrame:
    """根据菜品编号构建用于展示的菜品维度表。"""
    # 原始数据只有 MealID，没有名称、类别和菜系等展示字段。
    # 课程演示通过稳定规则生成这些属性；生产系统中应改为关联真实菜品主数据。
    stats = clean.groupby("MealID").agg(
        avg_rating=("Rating", "mean"),
        rating_count=("Rating", "count"),
        first_seen=("rating_time", "min"),
        last_seen=("rating_time", "max"),
    ).reset_index()
    records = []
    used_names_by_merchant: dict[str, set[str]] = {}
    for _, row in stats.iterrows():
        meal_id = str(row["MealID"])
        # 稳定派生该菜品所属商家：编号 SH001~SH040，名称由品牌词 + 序号组成。
        merchant_seq = _stable_index(meal_id + "m", MERCHANT_COUNT) + 1
        merchant_id = f"SH{merchant_seq:03d}"
        merchant_name = f"{MERCHANT_BRANDS[(merchant_seq - 1) % len(MERCHANT_BRANDS)]}{merchant_seq:02d}号店"

        category = CATEGORIES[_stable_hash_index(f"{meal_id}:category", len(CATEGORIES))]
        cuisine = _stable_pick(CATEGORY_CUISINES[category], meal_id, "cuisine")
        prefix = _stable_pick(MEAL_PREFIX, meal_id, "prefix")
        style = _stable_pick(MEAL_STYLES, meal_id, "style")
        dish = _stable_pick(CATEGORY_DISHES[category], meal_id, "dish")
        meal_name = f"{prefix}{style}{dish}"

        used_names = used_names_by_merchant.setdefault(merchant_id, set())
        if meal_name in used_names:
            for label in MEAL_PORTION_LABELS:
                variant_name = f"{meal_name}（{label}）"
                if variant_name not in used_names:
                    meal_name = variant_name
                    break
            else:
                meal_name = f"{meal_name}（{meal_id[-4:]}）"
        used_names.add(meal_name)
        records.append({
            "MealID": meal_id,
            "meal_name": meal_name,
            "category": category,
            "cuisine": cuisine,
            "merchant_id": merchant_id,
            "merchant_name": merchant_name,
            "avg_rating": round(float(row["avg_rating"]), 4),
            "rating_count": int(row["rating_count"]),
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
        })
    return pd.DataFrame(records)


def compute_tables(clean: pd.DataFrame, meals: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """构建仪表盘和推荐接口所需的全部统计结果表。"""
    # 统计结果预先离线计算，Web 请求只查询结果表，避免每次刷新都扫描原始数据。
    merged = clean.merge(meals[["MealID", "meal_name", "category", "cuisine"]], on="MealID", how="left")
    overview = pd.DataFrame([
        {"metric": "rating_count", "value": int(len(clean)), "description": "有效评分记录数"},
        {"metric": "user_count", "value": int(clean["UserID"].nunique()), "description": "用户数"},
        {"metric": "meal_count", "value": int(clean["MealID"].nunique()), "description": "菜品数"},
        {"metric": "province_count", "value": int(clean["province"].nunique()), "description": "覆盖省份数"},
        {"metric": "avg_rating", "value": round(float(clean["Rating"].mean()), 4), "description": "平均评分"},
        {"metric": "sparsity", "value": round(1 - len(clean) / (clean["UserID"].nunique() * clean["MealID"].nunique()), 6), "description": "用户-菜品矩阵稀疏度"},
    ])
    rating_distribution = clean.groupby("Rating").size().reset_index(name="count").sort_values("Rating")
    rating_statistics = pd.DataFrame([
        {"metric": "mean", "value": round(float(clean["Rating"].mean()), 4), "description": "评分均值"},
        {"metric": "median", "value": round(float(clean["Rating"].median()), 4), "description": "评分中位数"},
        {"metric": "mode", "value": round(float(clean["Rating"].mode().iloc[0]), 4), "description": "评分众数"},
        {"metric": "std", "value": round(float(clean["Rating"].std()), 4), "description": "评分标准差"},
        {"metric": "min", "value": round(float(clean["Rating"].min()), 4), "description": "最低评分"},
        {"metric": "max", "value": round(float(clean["Rating"].max()), 4), "description": "最高评分"},
    ])
    meal_rank = merged.groupby(["MealID", "meal_name", "category"]).agg(
        avg_rating=("Rating", "mean"),
        rating_count=("Rating", "count"),
    ).reset_index()
    meal_rank["weighted_score"] = meal_rank["avg_rating"] * np.log1p(meal_rank["rating_count"])
    meal_rank = meal_rank.sort_values(["weighted_score", "rating_count", "avg_rating"], ascending=False).reset_index(drop=True)
    meal_rank["rank_no"] = np.arange(1, len(meal_rank) + 1)

    category_stats = merged.groupby("category").agg(
        avg_rating=("Rating", "mean"),
        rating_count=("Rating", "count"),
        meal_count=("MealID", "nunique"),
        user_count=("UserID", "nunique"),
    ).reset_index().sort_values("rating_count", ascending=False)

    user_activity = clean.groupby("UserID").agg(
        rating_count=("Rating", "count"),
        avg_rating=("Rating", "mean"),
        last_rating_time=("rating_time", "max"),
    ).reset_index().sort_values("rating_count", ascending=False)

    user_preference = merged.groupby(["UserID", "category"]).agg(
        rating_count=("Rating", "count"),
        avg_rating=("Rating", "mean"),
    ).reset_index()
    user_preference["preference_score"] = user_preference["avg_rating"] * np.log1p(user_preference["rating_count"])
    user_preference = user_preference.sort_values(["UserID", "preference_score"], ascending=[True, False])

    # ---- 关键特征统计分析（购买省份 + 客单价 + 评分）----
    # 购买省份：各省订单量、用户数、均分、客单价，用于分布分析和 Web 可视化。
    province_statistics = clean.groupby("province").agg(
        order_count=("Rating", "count"),
        user_count=("UserID", "nunique"),
        avg_rating=("Rating", "mean"),
        avg_amount=("amount", "mean"),
    ).reset_index().sort_values("order_count", ascending=False)
    province_statistics["avg_rating"] = province_statistics["avg_rating"].round(4)
    province_statistics["avg_amount"] = province_statistics["avg_amount"].round(2)
    province_statistics["share_pct"] = (province_statistics["order_count"] / len(clean) * 100).round(2)

    # 客单价（数值特征）：均值、中位数、众数、标准差、极值。
    amount_statistics = pd.DataFrame([
        {"metric": "mean", "value": round(float(clean["amount"].mean()), 2), "description": "客单价均值(元)"},
        {"metric": "median", "value": round(float(clean["amount"].median()), 2), "description": "客单价中位数(元)"},
        {"metric": "mode", "value": round(float(clean["amount"].mode().iloc[0]), 2), "description": "客单价众数(元)"},
        {"metric": "std", "value": round(float(clean["amount"].std()), 2), "description": "客单价标准差(元)"},
        {"metric": "min", "value": round(float(clean["amount"].min()), 2), "description": "最低客单价(元)"},
        {"metric": "max", "value": round(float(clean["amount"].max()), 2), "description": "最高客单价(元)"},
    ])

    # 购买省份的众数与“中位数”：众数取订单量最大的省份；
    # 中位数按 PROVINCES 固定顺序给省份编码后取记录编码的中位数，再映射回省份名称。
    province_code = {name: idx for idx, name in enumerate(PROVINCES)}
    code_series = clean["province"].map(province_code)
    median_province = PROVINCES[int(round(float(code_series.median())))]
    mode_province_row = province_statistics.iloc[0]
    top3_province = "、".join(province_statistics.head(3)["province"].tolist())

    # 特征分析汇总表：给出每个关键特征的统计量与文字结论，便于报告与答辩直接引用。
    feature_analysis = pd.DataFrame([
        {
            "feature": "购买省份",
            "mode": str(mode_province_row["province"]),
            "median": str(median_province),
            "std": round(float(code_series.std()), 4),
            "summary": f"众数={mode_province_row['province']}(订单占比{mode_province_row['share_pct']}%)，中位数省份={median_province}，覆盖{clean['province'].nunique()}个省份",
            "conclusion": f"订单主要集中在{top3_province}等经济活跃省份，建议优先在这些区域投放商家与营销资源。",
        },
        {
            "feature": "客单价",
            "mode": str(round(float(clean["amount"].mode().iloc[0]), 2)),
            "median": str(round(float(clean["amount"].median()), 2)),
            "std": round(float(clean["amount"].std()), 2),
            "summary": f"中位数={round(float(clean['amount'].median()), 2)}元，众数={round(float(clean['amount'].mode().iloc[0]), 2)}元，标准差={round(float(clean['amount'].std()), 2)}元",
            "conclusion": "客单价集中在中位数附近，价格带较为稳定，适合按价格区间做套餐组合与满减运营。",
        },
        {
            "feature": "评分",
            "mode": str(round(float(clean["Rating"].mode().iloc[0]), 2)),
            "median": str(round(float(clean["Rating"].median()), 2)),
            "std": round(float(clean["Rating"].std()), 4),
            "summary": f"均值={round(float(clean['Rating'].mean()), 2)}，中位数={round(float(clean['Rating'].median()), 2)}，众数={round(float(clean['Rating'].mode().iloc[0]), 2)}，标准差={round(float(clean['Rating'].std()), 4)}",
            "conclusion": "整体评分偏高、以正面评价为主，评分分布右偏，说明用户满意度较好但需警惕好评惯性。",
        },
    ])

    return {
        "ratings_clean": clean,
        "meals": meals,
        "overview_statistics": overview,
        "rating_distribution": rating_distribution,
        "rating_statistics": rating_statistics,
        "province_statistics": province_statistics,
        "amount_statistics": amount_statistics,
        "feature_analysis": feature_analysis,
        "meal_rank": meal_rank,
        "category_statistics": category_stats,
        "user_activity": user_activity,
        "user_preference": user_preference,
    }


def generate_recommendations(clean: pd.DataFrame, meals: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    """根据用户历史类别偏好生成轻量级推荐结果。"""
    # 先以全局热门菜品得分为基础，再提升与用户偏好类别匹配的候选菜品得分。
    tables = compute_tables(clean, meals)
    meal_rank = tables["meal_rank"].merge(meals[["MealID", "cuisine"]], on="MealID", how="left")
    global_popular = meal_rank.head(300).copy()
    rated_by_user = clean.groupby("UserID")["MealID"].apply(set).to_dict()
    preference = tables["user_preference"].groupby("UserID").head(3)
    pref_map = {
        user_id: dict(zip(group["category"], group["preference_score"]))
        for user_id, group in preference.groupby("UserID")
    }

    rows: list[dict] = []
    active_users = tables["user_activity"].sort_values("rating_count", ascending=False)["UserID"].tolist()
    for user_id in active_users:
        already = rated_by_user.get(user_id, set())
        user_pref = pref_map.get(user_id, {})
        # 排除用户已经评分的菜品，避免把已消费内容再次作为新推荐。
        candidates = global_popular[~global_popular["MealID"].isin(already)].copy()
        if candidates.empty:
            candidates = meal_rank[~meal_rank["MealID"].isin(already)].head(300).copy()
        candidates["preference_bonus"] = candidates["category"].map(user_pref).fillna(0.0)
        candidates["recommend_score"] = candidates["weighted_score"] + candidates["preference_bonus"] * 0.35
        top = candidates.sort_values(["recommend_score", "weighted_score"], ascending=False).head(top_n)
        for rank, (_, item) in enumerate(top.iterrows(), start=1):
            rows.append({
                "UserID": user_id,
                "MealID": item["MealID"],
                "meal_name": item["meal_name"],
                "category": item["category"],
                "cuisine": item.get("cuisine", ""),
                "rank_no": rank,
                "recommend_score": round(float(item["recommend_score"]), 4),
                "reason": f"偏好{item['category']}，且菜品综合评分{float(item['avg_rating']):.2f}/5",
            })
    result = pd.DataFrame(rows)
    if not result.empty:
        result["algorithm"] = "user_preference"
    return result


def generate_item_based_recommendations(clean: pd.DataFrame, meals: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    """根据用户高评分菜品所属类别，生成基于菜品相似性的推荐结果。"""
    # 该轻量策略无需训练模型，适合本地课程演示和结果解释。
    tables = compute_tables(clean, meals)
    meal_rank = tables["meal_rank"].merge(meals[["MealID", "cuisine"]], on="MealID", how="left")
    meal_rank_by_category = {
        category: group.sort_values(["weighted_score", "rating_count"], ascending=False).copy()
        for category, group in meal_rank.groupby("category")
    }
    rated_by_user = clean.groupby("UserID")["MealID"].apply(set).to_dict()
    merged = clean.merge(meals[["MealID", "category", "meal_name"]], on="MealID", how="left")
    high_rated = merged[merged["Rating"] >= 4]
    user_category_score = high_rated.groupby(["UserID", "category"]).agg(
        avg_rating=("Rating", "mean"),
        rating_count=("Rating", "count"),
    ).reset_index()
    user_category_score["item_similarity_score"] = user_category_score["avg_rating"] * np.log1p(user_category_score["rating_count"])
    category_pref = {
        user_id: dict(zip(group["category"], group["item_similarity_score"]))
        for user_id, group in user_category_score.groupby("UserID")
    }

    rows: list[dict] = []
    active_users = tables["user_activity"].sort_values("rating_count", ascending=False)["UserID"].tolist()
    fallback = meal_rank.head(400).copy()
    for user_id in active_users:
        already = rated_by_user.get(user_id, set())
        prefs = category_pref.get(user_id, {})
        candidate_frames = []
        for category in sorted(prefs, key=prefs.get, reverse=True)[:3]:
            category_candidates = meal_rank_by_category.get(category)
            if category_candidates is not None:
                tmp = category_candidates[~category_candidates["MealID"].isin(already)].head(80).copy()
                tmp["similarity_bonus"] = prefs[category]
                candidate_frames.append(tmp)
        if candidate_frames:
            candidates = pd.concat(candidate_frames, ignore_index=True).drop_duplicates("MealID")
        else:
            candidates = fallback[~fallback["MealID"].isin(already)].copy()
            candidates["similarity_bonus"] = 0.0
        candidates["recommend_score"] = candidates["weighted_score"] + candidates["similarity_bonus"] * 0.4
        top = candidates.sort_values(["recommend_score", "weighted_score"], ascending=False).head(top_n)
        for rank, (_, item) in enumerate(top.iterrows(), start=1):
            rows.append({
                "UserID": user_id,
                "MealID": item["MealID"],
                "meal_name": item["meal_name"],
                "category": item["category"],
                "cuisine": item.get("cuisine", ""),
                "rank_no": rank,
                "recommend_score": round(float(item["recommend_score"]), 4),
                "reason": f"与您高分评价的{item['category']}菜品相似，适合作为同类扩展推荐",
                "algorithm": "item_based",
            })
    return pd.DataFrame(rows)


def merge_hybrid_recommendations(user_based: pd.DataFrame, item_based: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    """合并用户偏好推荐和菜品相似推荐，形成混合 TopN 列表。"""
    # 同一菜品被两种算法命中时去重并保留较强得分，兼顾两类推荐信号。
    if user_based.empty:
        return item_based.copy()
    if item_based.empty:
        return user_based.copy()
    combined = pd.concat([user_based, item_based], ignore_index=True)
    combined["source_weight"] = combined["algorithm"].map({"user_preference": 1.0, "item_based": 0.95}).fillna(1.0)
    combined["hybrid_score"] = combined["recommend_score"] * combined["source_weight"]
    rows: list[dict] = []
    for user_id, group in combined.groupby("UserID"):
        group = group.sort_values(["hybrid_score", "recommend_score"], ascending=False)
        deduped = group.drop_duplicates("MealID").head(top_n).copy()
        for rank, (_, item) in enumerate(deduped.iterrows(), start=1):
            rows.append({
                "UserID": user_id,
                "MealID": item["MealID"],
                "meal_name": item["meal_name"],
                "category": item["category"],
                "cuisine": item.get("cuisine", ""),
                "rank_no": rank,
                "recommend_score": round(float(item["hybrid_score"]), 4),
                "reason": f"混合推荐：{item['reason']}",
                "algorithm": "hybrid",
            })
    return pd.DataFrame(rows)


def build_meal_similarity(meals: pd.DataFrame, top_n: int = 5) -> pd.DataFrame:
    """按类别、菜系和评分构建可解释的轻量菜品相似度表。"""
    # 相同类别贡献最高，相同菜系次之，高评分菜品获得少量质量加成。
    rows: list[dict] = []
    for _, meal in meals.iterrows():
        candidates = meals[meals["MealID"] != meal["MealID"]].copy()
        candidates["similarity_score"] = 0.0
        candidates.loc[candidates["category"] == meal["category"], "similarity_score"] += 0.65
        candidates.loc[candidates["cuisine"] == meal["cuisine"], "similarity_score"] += 0.25
        candidates["similarity_score"] += (candidates["avg_rating"] / 5.0) * 0.10
        top = candidates.sort_values(["similarity_score", "rating_count"], ascending=False).head(top_n)
        for rank, (_, similar) in enumerate(top.iterrows(), start=1):
            rows.append({
                "MealID": meal["MealID"],
                "similar_meal_id": similar["MealID"],
                "similar_meal_name": similar["meal_name"],
                "category": similar["category"],
                "cuisine": similar["cuisine"],
                "rank_no": rank,
                "similarity_score": round(float(similar["similarity_score"]), 4),
            })
    return pd.DataFrame(rows)


def write_outputs(tables: dict[str, pd.DataFrame], output_dir: str | Path) -> None:
    """把每张结果表分别导出为 CSV，方便人工检查和其他工具继续使用。"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        csv_df = df.copy()
        for col in csv_df.columns:
            if pd.api.types.is_datetime64_any_dtype(csv_df[col]):
                csv_df[col] = csv_df[col].astype(str)
        csv_df.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig")


def write_mysql_tables(tables: dict[str, pd.DataFrame], engine: Engine) -> None:
    """将分析和推荐结果直接覆盖写入虚拟机 MySQL。"""
    for name, df in tables.items():
        sql_df = df.copy()
        for col in sql_df.columns:
            if pd.api.types.is_datetime64_any_dtype(sql_df[col]):
                sql_df[col] = sql_df[col].astype(str)
        sql_df.to_sql(
            name,
            engine,
            if_exists="replace",
            index=False,
            chunksize=5000,
            method="multi",
        )
