"""
基于内容的推荐模型（scikit-learn）
使用 SK-Learn 框架开发基于内容的推荐模型，
输出覆盖率(Coverage)、RMSE、NDCG@10 等指标，并显式处理冷启动问题。

核心思路：
1. 用 TF-IDF 把每个菜品的“类别 + 菜系 + 名称”文本向量化（中文用字符 n-gram，无需分词）；
2. 计算菜品之间的余弦相似度，得到内容相似度矩阵；
3. 评分预测：用户对目标菜品的预测分 = 该用户历史评分按内容相似度加权平均（item-based kNN）；
4. 生成推荐：对用户高分菜品的相似菜品打分排序，取 TopN；
5. 冷启动：无历史或相似度为 0 的用户回退到全局热门菜品。
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


_DISPLAY_QUALIFIERS = (
    "招牌", "人气", "经典", "手作", "炙烤", "鲜香", "秘制", "轻盈", "匠心", "精选",
    "家常", "香辣", "藤椒", "蒜香", "黑椒", "番茄", "菌菇", "炭烤", "低脂", "现炒",
)


def _dish_display_key(meal_name: str) -> str:
    """提取用于前端去重的基础菜名，避免同一道菜的多个修饰版本连续出现。"""
    name = str(meal_name or "").split("（", 1)[0]
    changed = True
    while changed and name:
        changed = False
        for qualifier in _DISPLAY_QUALIFIERS:
            if name.startswith(qualifier) and len(name) > len(qualifier):
                name = name[len(qualifier):]
                changed = True
                break
    return name or str(meal_name or "")


def build_item_similarity(meals: pd.DataFrame) -> tuple[list[str], np.ndarray]:
    """根据菜品的类别、菜系和名称文本，构建菜品间的内容相似度矩阵。"""
    meals = meals.reset_index(drop=True)
    # 中文文本没有空格分词，这里用字符级 2~3gram 的 TF-IDF，既能利用菜品名称也能利用类别/菜系。
    corpus = (
        meals["category"].fillna("") + " "
        + meals["cuisine"].fillna("") + " "
        + meals["meal_name"].fillna("")
    ).tolist()
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), min_df=1)
    tfidf = vectorizer.fit_transform(corpus)
    # 余弦相似度衡量两个菜品内容向量的夹角，值越大内容越接近。
    sim = cosine_similarity(tfidf, dense_output=True).astype(np.float32)
    np.fill_diagonal(sim, 0.0)  # 不把菜品自身计入相似邻居
    return meals["MealID"].tolist(), sim


def _popularity_order(meals: pd.DataFrame) -> list[str]:
    """按 加权热度 = 均分 × log(1+评分数) 排序，得到冷启动回退用的热门菜品顺序。"""
    pop = meals.copy()
    pop["pop_score"] = pop["avg_rating"].fillna(0) * np.log1p(pop["rating_count"].fillna(0))
    return pop.sort_values("pop_score", ascending=False)["MealID"].tolist()


def _predict_ratings(train: pd.DataFrame, test: pd.DataFrame, meal_ids: list[str], sim: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """用 item-based kNN（内容相似度加权）在测试集上预测评分，返回(预测值, 真实值)。"""
    idx = {m: k for k, m in enumerate(meal_ids)}
    # 按用户聚合训练集评分：user -> (菜品行索引数组, 评分数组)
    user_train: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for uid, group in train.groupby("UserID"):
        rows = [idx[m] for m in group["MealID"] if m in idx]
        rats = [float(r) for m, r in zip(group["MealID"], group["Rating"]) if m in idx]
        if rows:
            user_train[uid] = (np.asarray(rows), np.asarray(rats, dtype=np.float32))

    preds: list[float] = []
    actuals: list[float] = []
    for uid, meal_id, rating in zip(test["UserID"], test["MealID"], test["Rating"]):
        if meal_id not in idx or uid not in user_train:
            continue
        rows, rats = user_train[uid]
        s = sim[idx[meal_id], rows]
        denom = float(np.abs(s).sum())
        if denom <= 1e-8:
            continue
        pred = float((s * rats).sum() / denom)
        preds.append(min(5.0, max(1.0, pred)))  # 约束在合法评分区间
        actuals.append(float(rating))
    return np.asarray(preds), np.asarray(actuals)


def _ndcg_at_k(recommend_df: pd.DataFrame, test_ratings: pd.DataFrame, k: int = 10) -> float:
    """以测试集中评分>=4 的菜品为相关项，计算推荐列表的平均 NDCG@K。"""
    relevant_by_user = (
        test_ratings[test_ratings["Rating"] >= 4.0].groupby("UserID")["MealID"].apply(set).to_dict()
    )
    topk = recommend_df[recommend_df["rank_no"] <= k]
    ndcgs: list[float] = []
    for uid, group in topk.groupby("UserID"):
        relevant = relevant_by_user.get(uid)
        if not relevant:
            continue
        dcg = 0.0
        for pos, meal_id in enumerate(group.sort_values("rank_no")["MealID"], start=1):
            if meal_id in relevant:
                dcg += 1.0 / np.log2(pos + 1)
        ideal = sum(1.0 / np.log2(i + 2) for i in range(min(len(relevant), k)))
        if ideal > 0:
            ndcgs.append(dcg / ideal)
    return float(np.mean(ndcgs)) if ndcgs else 0.0


def generate_content_recommendations(
    clean: pd.DataFrame,
    meals: pd.DataFrame,
    meal_ids: list[str],
    sim: np.ndarray,
    top_n: int = 10,
) -> pd.DataFrame:
    """基于内容相似度为每个用户生成 TopN 推荐，并对冷启动用户回退热门菜品。"""
    idx = {m: k for k, m in enumerate(meal_ids)}
    meal_info = meals.set_index("MealID")
    popular = _popularity_order(meals)
    rated_by_user = clean.groupby("UserID")["MealID"].apply(list).to_dict()
    high = clean[clean["Rating"] >= 4]
    high_by_user = {uid: list(zip(g["MealID"], g["Rating"])) for uid, g in high.groupby("UserID")}

    def _meal_row(user_id, meal_id, rank, score, reason, cold):
        info = meal_info.loc[meal_id]
        return {
            "UserID": user_id,
            "MealID": meal_id,
            "meal_name": info["meal_name"],
            "category": info["category"],
            "cuisine": info["cuisine"],
            "rank_no": rank,
            "recommend_score": round(float(score), 4),
            "reason": reason,
            "algorithm": "content_cold_start" if cold else "content_based",
        }

    rows: list[dict] = []
    for user_id, rated in rated_by_user.items():
        rated_set = set(rated)
        seeds = high_by_user.get(user_id) or [(m, 4.0) for m in rated]
        seed_rows = np.asarray([idx[m] for m, _ in seeds if m in idx])
        seed_weight = np.asarray([float(r) for m, r in seeds if m in idx], dtype=np.float32)

        user_rows: list[dict] = []
        used_meal_ids: set[str] = set()
        used_meal_names: set[str] = set()
        used_dish_keys: set[str] = set()

        def append_unique(meal_id: str, score: float, reason: str, cold: bool) -> bool:
            if meal_id in rated_set or meal_id in used_meal_ids or meal_id not in meal_info.index:
                return False
            meal_name = str(meal_info.loc[meal_id]["meal_name"])
            dish_key = _dish_display_key(meal_name)
            # 前端内容推荐主要展示菜名；同一用户列表里同名或同基础菜名都会被误认为重复推荐。
            if meal_name in used_meal_names or dish_key in used_dish_keys:
                return False
            used_meal_ids.add(meal_id)
            used_meal_names.add(meal_name)
            used_dish_keys.add(dish_key)
            user_rows.append(_meal_row(user_id, meal_id, len(user_rows) + 1, score, reason, cold))
            return True

        if seed_rows.size > 0:
            scores = sim[:, seed_rows] @ seed_weight  # 对全部菜品的内容相似度加权得分
            for j in np.argsort(-scores):
                if len(user_rows) >= top_n:
                    break
                if scores[j] <= 0:
                    continue
                append_unique(
                    meal_ids[j], float(scores[j]),
                    "与您高分评价的菜品在类别/菜系/名称上高度相似", cold=False,
                )

        # 冷启动、相似度全为 0 或去重后不足 TopN：用全局热门菜品补足。
        if len(user_rows) < top_n:
            cold_start_mode = len(user_rows) == 0
            for meal_id in popular:
                if len(user_rows) >= top_n:
                    break
                rank = len(user_rows) + 1
                append_unique(
                    meal_id, max(0.0, 5.0 - rank * 0.05),
                    "冷启动：历史不足，优先推荐高人气菜品" if cold_start_mode else "补足推荐：优先选择不同菜名的高人气菜品",
                    cold=cold_start_mode,
                )
        rows.extend(user_rows)
    return pd.DataFrame(rows)


def run_content_recommender(clean: pd.DataFrame, meals: pd.DataFrame, top_n: int = 10, seed: int = 20260615) -> tuple[pd.DataFrame, dict]:
    """训练内容推荐模型、计算评价指标并生成完整推荐结果。

    返回 (推荐结果DataFrame, 指标字典{Coverage, RMSE, MAE, NDCG@10})。
    """
    meal_ids, sim = build_item_similarity(meals)

    # 划分训练/测试集：评分预测的 RMSE/MAE 用测试集真实评分作答案，避免在训练数据上自评。
    shuffled = clean.sample(frac=1.0, random_state=seed).reset_index(drop=True)
    split = int(len(shuffled) * 0.8)
    train, test = shuffled.iloc[:split], shuffled.iloc[split:]

    preds, actuals = _predict_ratings(train, test, meal_ids, sim)
    if preds.size > 0:
        rmse = float(np.sqrt(np.mean((preds - actuals) ** 2)))
        mae = float(np.mean(np.abs(preds - actuals)))
    else:
        rmse = mae = float("nan")

    # 仅用训练集生成推荐再对测试集评估 覆盖率 / NDCG，方法上更严谨。
    eval_recs = generate_content_recommendations(train, meals, meal_ids, sim, top_n=top_n)
    covered = eval_recs["MealID"].nunique() if not eval_recs.empty else 0
    coverage = covered / len(meal_ids) if meal_ids else 0.0
    ndcg = _ndcg_at_k(eval_recs, test, k=10)

    metrics = {
        "model": "sklearn_content_based",
        "Coverage": round(coverage, 4),
        "RMSE": round(rmse, 4),
        "MAE": round(mae, 4),
        "NDCG@10": round(ndcg, 4),
    }

    # 用全量数据生成最终对外推荐结果（质量最好），供 Web 展示与入库。
    full_recs = generate_content_recommendations(clean, meals, meal_ids, sim, top_n=top_n)
    return full_recs, metrics


def main() -> None:
    """命令行入口：加载清洗数据、训练内容推荐模型并打印指标。"""
    from analysis_core import build_meals, clean_reviews, load_reviews

    parser = argparse.ArgumentParser(description="基于内容(sklearn)的推荐模型与评价")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--output", default="data/output")
    parser.add_argument("--top-n", type=int, default=10)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    raw_path = root / args.raw if not Path(args.raw).is_absolute() else Path(args.raw)
    output_dir = root / args.output if not Path(args.output).is_absolute() else Path(args.output)

    clean = clean_reviews(load_reviews(raw_path))
    meals = build_meals(clean)
    recs, metrics = run_content_recommender(clean, meals, top_n=args.top_n)

    output_dir.mkdir(parents=True, exist_ok=True)
    recs.to_csv(output_dir / "content_recommend_result.csv", index=False, encoding="utf-8-sig")
    print("内容推荐模型(sklearn) 指标：")
    for key, value in metrics.items():
        print(f"  {key}: {value}")
    print(f"推荐结果已写入: {output_dir / 'content_recommend_result.csv'} ({len(recs)} 行)")


if __name__ == "__main__":
    main()
