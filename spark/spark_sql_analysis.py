from __future__ import annotations

import argparse
from pathlib import Path


def run_spark_sql_analysis(raw_path: str, output_dir: str) -> None:
    """使用 Spark SQL 完成评分总览、分布、用户活跃度和菜品排行统计。"""
    # PySpark 在函数内部导入，使只运行 Pandas 本地模式时不必安装 Spark。
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F
    from pyspark.sql.window import Window

    # 开启 Hive 支持后，同一 SparkSession 既能处理文件，也能扩展访问 Hive 表。
    spark = SparkSession.builder.appName("MealSparkSQLAnalysis").enableHiveSupport().getOrCreate()
    raw = spark.read.json(raw_path)
    ratings = (
        raw.select("UserID", "MealID", "Rating", "ReviewTime", "Review")
        .dropna(subset=["UserID", "MealID", "Rating", "ReviewTime"])
        .dropDuplicates(["UserID", "MealID", "ReviewTime", "Rating"])
        .filter((F.col("Rating") >= 1) & (F.col("Rating") <= 5))
        .withColumn("rating_time", F.from_unixtime("ReviewTime"))
    )
    # 注册临时视图后，可以用标准 SQL 表达统计逻辑，便于展示 Spark SQL 能力。
    ratings.createOrReplaceTempView("ratings_clean")

    overview = spark.sql("""
        SELECT 'rating_count' AS metric, CAST(COUNT(*) AS DOUBLE) AS value, '有效评分记录数' AS description FROM ratings_clean
        UNION ALL SELECT 'user_count', CAST(COUNT(DISTINCT UserID) AS DOUBLE), '用户数' FROM ratings_clean
        UNION ALL SELECT 'meal_count', CAST(COUNT(DISTINCT MealID) AS DOUBLE), '菜品数' FROM ratings_clean
        UNION ALL SELECT 'avg_rating', ROUND(AVG(Rating), 4), '平均评分' FROM ratings_clean
    """)
    rating_distribution = spark.sql("""
        SELECT Rating, COUNT(*) AS count
        FROM ratings_clean
        GROUP BY Rating
        ORDER BY Rating
    """)
    user_activity = spark.sql("""
        SELECT UserID, COUNT(*) AS rating_count, ROUND(AVG(Rating), 4) AS avg_rating, MAX(rating_time) AS last_rating_time
        FROM ratings_clean
        GROUP BY UserID
        ORDER BY rating_count DESC
    """)
    meal_rank = spark.sql("""
        SELECT MealID,
               ROUND(AVG(Rating), 4) AS avg_rating,
               COUNT(*) AS rating_count,
               ROUND(AVG(Rating) * LOG(1 + COUNT(*)), 4) AS weighted_score
        FROM ratings_clean
        GROUP BY MealID
        ORDER BY weighted_score DESC, rating_count DESC
    """).withColumn("rank_no", F.row_number().over(Window.orderBy(F.desc("weighted_score"), F.desc("rating_count"))))

    # 每项统计结果单独写入目录；coalesce(1) 便于课程演示时直接查看单个结果文件。
    out = Path(output_dir)
    overview.coalesce(1).write.mode("overwrite").option("header", True).csv(str(out / "spark_sql_overview"))
    rating_distribution.coalesce(1).write.mode("overwrite").option("header", True).csv(str(out / "spark_sql_rating_distribution"))
    user_activity.coalesce(1).write.mode("overwrite").option("header", True).csv(str(out / "spark_sql_user_activity"))
    meal_rank.coalesce(1).write.mode("overwrite").option("header", True).csv(str(out / "spark_sql_meal_rank"))
    spark.stop()
    print(f"Spark SQL analysis completed: {output_dir}")


def main() -> None:
    """解析输入输出路径并启动 Spark SQL 分析任务。"""
    parser = argparse.ArgumentParser(description="使用 Spark SQL 统计餐饮评分数据。")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--output", default="data/output/spark_sql")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    raw = str((root / args.raw).resolve() if not Path(args.raw).is_absolute() else Path(args.raw))
    output = str((root / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output))
    run_spark_sql_analysis(raw, output)


if __name__ == "__main__":
    main()
