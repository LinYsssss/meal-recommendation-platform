from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def evaluate_recommendations(
    test_ratings: pd.DataFrame,
    recommendations: pd.DataFrame,
    k: int = 10
) -> dict[str, float]:
    """使用多种离线指标评价推荐结果质量。

    参数:
        test_ratings: 作为真实答案的评分数据，至少包含 UserID、MealID、Rating。
        recommendations: 待评价的推荐结果，包含用户、菜品、排名和推荐分数。
        k: 只评价每位用户排名前 K 的推荐项。

    返回:
        包含 RMSE、MAE、Precision@K、Recall@K、NDCG@K 和 Coverage 的指标字典。
    """
    # 先截取 Top-K，并把每位用户的推荐菜品和高分相关菜品转换为集合，便于计算交集。
    recommendations_topk = recommendations[recommendations["rank_no"] <= k]
    recommended_items = recommendations_topk.groupby("UserID")["MealID"].apply(set).to_dict()
    all_items = set(test_ratings["MealID"].unique())
    relevant_items_by_user = (
        test_ratings[test_ratings["Rating"] >= 4.0]
        .groupby("UserID")["MealID"]
        .apply(set)
        .to_dict()
    )

    precision_list = []
    recall_list = []
    ndcg_list = []

    # Precision 衡量推荐结果中命中相关菜品的比例，Recall 衡量相关菜品被找回的比例；
    # NDCG 进一步考虑命中项在推荐列表中的位置，越靠前贡献越高。
    for user_id in recommended_items:
        recommended = recommended_items.get(user_id, set())
        relevant = relevant_items_by_user.get(user_id, set())
        if not relevant:
            continue
        hit = len(recommended & relevant)
        precision = hit / len(recommended) if recommended else 0.0
        recall = hit / len(relevant)
        precision_list.append(precision)
        recall_list.append(recall)

        user_recs = recommendations_topk[recommendations_topk["UserID"] == user_id].sort_values("rank_no")
        dcg = 0.0
        for idx, (_, row) in enumerate(user_recs.iterrows(), start=1):
            if row["MealID"] in relevant:
                dcg += 1.0 / np.log2(idx + 1)
        ideal_dcg = sum(1.0 / np.log2(i + 2) for i in range(min(len(relevant), k)))
        ndcg = dcg / ideal_dcg if ideal_dcg > 0 else 0.0
        ndcg_list.append(ndcg)

    # Coverage 表示推荐系统覆盖了全部候选菜品中的多少比例，用于观察结果是否过度集中。
    recommended_items_all = set()
    for items in recommended_items.values():
        recommended_items_all.update(items)
    coverage = len(recommended_items_all) / len(all_items)

    # 只有测试评分和推荐结果中同时出现的用户-菜品对才能计算评分预测误差。
    merged = test_ratings.merge(
        recommendations[["UserID", "MealID", "recommend_score"]],
        on=["UserID", "MealID"],
        how="inner"
    )
    if len(merged) > 0:
        rmse = np.sqrt(np.mean((merged["Rating"] - merged["recommend_score"]) ** 2))
        mae = np.mean(np.abs(merged["Rating"] - merged["recommend_score"]))
    else:
        rmse = np.nan
        mae = np.nan

    return {
        "RMSE": round(float(rmse), 4),
        "MAE": round(float(mae), 4),
        f"Precision@{k}": round(float(np.mean(precision_list)), 4) if precision_list else 0.0,
        f"Recall@{k}": round(float(np.mean(recall_list)), 4) if recall_list else 0.0,
        f"NDCG@{k}": round(float(np.mean(ndcg_list)), 4) if ndcg_list else 0.0,
        "Coverage": round(float(coverage), 4),
    }


def main() -> None:
    """从 CSV 文件读取数据，计算推荐指标并把结果写回 CSV。"""
    parser = argparse.ArgumentParser(description="计算推荐系统离线评价指标。")
    parser.add_argument("--test-ratings", default="data/output/ratings_clean.csv", help="测试评分 CSV 路径")
    parser.add_argument("--recommendations", default="data/output/recommend_result.csv", help="推荐结果 CSV 路径")
    parser.add_argument("--output", default="data/output/recommendation_metrics.csv", help="指标输出 CSV 路径")
    parser.add_argument("--k", type=int, default=10, help="评价时采用的 Top-K 数量")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    test_ratings_path = root / args.test_ratings if not Path(args.test_ratings).is_absolute() else Path(args.test_ratings)
    recommendations_path = root / args.recommendations if not Path(args.recommendations).is_absolute() else Path(args.recommendations)
    output_path = root / args.output if not Path(args.output).is_absolute() else Path(args.output)

    test_ratings = pd.read_csv(test_ratings_path)
    recommendations = pd.read_csv(recommendations_path)

    metrics = evaluate_recommendations(test_ratings, recommendations, k=args.k)
    metrics_df = pd.DataFrame([{"metric": k, "value": v} for k, v in metrics.items()])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_df.to_csv(output_path, index=False, encoding="utf-8-sig")

    print("Recommendation Evaluation Metrics:")
    for metric, value in metrics.items():
        print(f"  {metric}: {value}")
    print(f"Metrics saved to: {output_path}")


if __name__ == "__main__":
    main()
