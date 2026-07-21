from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import MYSQL_URL
from spark.analysis_core import (
    build_meal_similarity,
    build_meals,
    clean_reviews,
    compute_tables,
    generate_item_based_recommendations,
    generate_recommendations,
    load_reviews,
    merge_hybrid_recommendations,
    write_mysql_tables,
    write_outputs,
)


def load_hive_ratings(database: str, table: str) -> pd.DataFrame:
    """通过启用 Hive 支持的 SparkSession 读取清洗评分表。"""
    from pyspark.sql import SparkSession

    spark = (
        SparkSession.builder
        .appName("MealRecommendationVMAnalysis")
        .enableHiveSupport()
        .getOrCreate()
    )
    try:
        df = spark.table(f"{database}.{table}").toPandas()
        return df.rename(columns={
            "userid": "UserID",
            "mealid": "MealID",
            "rating": "Rating",
            "reviewtime": "ReviewTime",
            "review": "Review",
        })
    finally:
        spark.stop()


def build_result_tables(clean: pd.DataFrame, top_n: int = 10) -> dict[str, pd.DataFrame]:
    """生成 Web 所需统计、维度和轻量混合推荐结果表。"""
    meals = build_meals(clean)
    tables = compute_tables(clean, meals)
    tables["user_based_recommend_result"] = generate_recommendations(clean, meals, top_n)
    tables["item_based_recommend_result"] = generate_item_based_recommendations(clean, meals, top_n)
    tables["recommend_result"] = merge_hybrid_recommendations(
        tables["user_based_recommend_result"],
        tables["item_based_recommend_result"],
        top_n,
    )
    tables["meal_similarity"] = build_meal_similarity(meals, top_n=5)
    return tables


def main() -> None:
    parser = argparse.ArgumentParser(
        description="虚拟机分析入口：读取 Hive/JSON，生成统计与推荐结果并直接写入 MySQL。"
    )
    parser.add_argument("--source", choices=["hive", "json"], default="hive")
    parser.add_argument("--hive-database", default="meal_recommendation")
    parser.add_argument("--hive-table", default="ratings_clean_stream")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--output", default="data/output")
    parser.add_argument("--mysql-url", default=MYSQL_URL)
    parser.add_argument("--top-n", type=int, default=10)
    args = parser.parse_args()

    root = ROOT
    if args.source == "hive":
        raw = load_hive_ratings(args.hive_database, args.hive_table)
    else:
        raw_path = Path(args.raw)
        if not raw_path.is_absolute():
            raw_path = root / raw_path
        raw = load_reviews(raw_path)

    clean = clean_reviews(raw)
    tables = build_result_tables(clean, top_n=args.top_n)
    output_dir = Path(args.output)
    if not output_dir.is_absolute():
        output_dir = root / output_dir
    write_outputs(tables, output_dir)

    engine = create_engine(args.mysql_url, pool_pre_ping=True, future=True)
    write_mysql_tables(tables, engine)
    print(f"已写入 MySQL：{len(tables)} 张结果表")
    for name, frame in tables.items():
        print(f"- {name}: {len(frame)} 行")


if __name__ == "__main__":
    main()
