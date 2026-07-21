from __future__ import annotations

import argparse
from pathlib import Path


def run_with_pyspark(
    raw_path: str,
    output_dir: str,
    source: str = "json",
    hive_database: str = "meal_recommendation",
    hive_table: str = "ratings_clean_stream",
) -> None:
    # 延迟导入 PySpark，使其他模块读取本文件时不强制要求当前环境已安装 Spark。
    from pyspark.ml.evaluation import RegressionEvaluator
    from pyspark.ml.recommendation import ALS
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F
    from pyspark.sql.window import Window

    # SparkSession 是 Spark SQL、DataFrame 与机器学习功能的统一入口。
    # source=hive 时开启 Hive 支持并直接读取 Hive 表，满足“使用 PySpark 读取 Hive 中的数据”。
    builder = SparkSession.builder.appName("MealRecommendationALS")
    if source == "hive":
        builder = builder.enableHiveSupport()
    spark = builder.getOrCreate()

    if source == "hive":
        print(f"[INFO] 从 Hive 读取数据: {hive_database}.{hive_table}")
        raw = spark.table(f"{hive_database}.{hive_table}")
    else:
        print(f"[INFO] 从 JSON 文件读取数据: {raw_path}")
        raw = spark.read.json(raw_path)
    ratings = (
        raw.select("UserID", "MealID", "Rating", "ReviewTime", "Review")
        # 只保留推荐训练所需字段，并删除关键字段缺失的记录。
        .dropna(subset=["UserID", "MealID", "Rating"])
        .dropDuplicates(["UserID", "MealID", "ReviewTime", "Rating"])
        .filter((F.col("Rating") >= 1) & (F.col("Rating") <= 5))
    )
    # ALS 要求用户和菜品编号为整数，因此先把字符串编号映射为数值索引。
    user_index = ratings.select("UserID").distinct().withColumn("user_index", F.row_number().over(Window.orderBy("UserID")) - 1)
    meal_index = ratings.select("MealID").distinct().withColumn("meal_index", F.row_number().over(Window.orderBy("MealID")) - 1)
    indexed = ratings.join(user_index, "UserID").join(meal_index, "MealID").withColumn("Rating", F.col("Rating").cast("float"))

    # 按比例划分训练集和测试集，用未参与训练的数据评估模型泛化能力。
    train, test = indexed.randomSplit([0.8, 0.2], seed=20260615)
    als = ALS(
        userCol="user_index",
        itemCol="meal_index",
        ratingCol="Rating",
        rank=12,
        maxIter=10,
        regParam=0.08,
        coldStartStrategy="drop",
        nonnegative=True,
        implicitPrefs=False,
    )
    model = als.fit(train)
    predictions = model.transform(test)

    # 用同一组测试集预测结果计算三项回归指标：
    # RMSE 衡量预测偏差，MAE 衡量平均绝对误差，R2 衡量模型对评分方差的解释能力。
    def _evaluate(metric_name: str) -> float:
        return RegressionEvaluator(
            metricName=metric_name, labelCol="Rating", predictionCol="prediction"
        ).evaluate(predictions)

    rmse = _evaluate("rmse")
    mae = _evaluate("mae")
    r2 = _evaluate("r2")

    # 为每位用户生成预测得分最高的 10 个菜品。
    user_recs = model.recommendForAllUsers(10).select("user_index", F.explode("recommendations").alias("rec"))
    user_recs = (
        user_recs.select("user_index", F.col("rec.meal_index").alias("meal_index"), F.col("rec.rating").alias("als_score"))
        .join(user_index, "user_index")
        .join(meal_index, "meal_index")
    )
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    out_uri = out.as_uri()
    # 持久化指标和推荐结果，便于 Spark 作业结束后继续检查和使用。
    # 显式使用 file://，避免 Spark 在 fs.defaultFS=hdfs://localhost:9000 时把本地输出路径写到 HDFS。
    indexed.write.mode("overwrite").parquet(f"{out_uri}/ratings_clean_parquet")
    user_recs.write.mode("overwrite").parquet(f"{out_uri}/als_user_recommendations_parquet")
    metrics_row = [(round(float(rmse), 4), round(float(mae), 4), round(float(r2), 4))]
    spark.createDataFrame(metrics_row, ["rmse", "mae", "r2"]).write.mode("overwrite").csv(f"{out_uri}/als_metrics", header=True)
    spark.stop()
    print(f"Spark ALS completed, RMSE={rmse:.4f}, MAE={mae:.4f}, R2={r2:.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PySpark ALS recommendation job.")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--output", default="data/output/spark")
    parser.add_argument("--source", choices=["json", "hive"], default="hive", help="虚拟机默认从 Hive 表读取")
    parser.add_argument("--hive-database", default="meal_recommendation")
    parser.add_argument("--hive-table", default="ratings_clean_stream")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    raw = str((root / args.raw).resolve() if not Path(args.raw).is_absolute() else Path(args.raw))
    output = str((root / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output))
    run_with_pyspark(raw, output, source=args.source, hive_database=args.hive_database, hive_table=args.hive_table)


if __name__ == "__main__":
    main()
