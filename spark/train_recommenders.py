"""
推荐模型训练与对比编排脚本（模块3：混合推荐 + 模型对比 + 冷启动）
依次运行/汇总三类推荐模型，产出统一口径的评价指标对比表，并选出最优模型：
  1. PySpark ALS 协同过滤  —— 指标(RMSE/R2/MAE)由 spark/spark_job.py 在集群上产出，这里读取汇总；
  2. sklearn 基于内容推荐  —— 本脚本调用 content_recommender 训练并评估；
  3. PyTorch 矩阵分解      —— 本脚本调用 deep_recommender 训练并评估（未装 torch 则跳过）。
对比指标：Coverage、RMSE、MAE、NDCG@10。结果直接写入虚拟机 MySQL，供 Web 展示。
"""
from __future__ import annotations

import argparse
from io import StringIO
from pathlib import Path
import subprocess
import sys

import pandas as pd
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import MYSQL_URL
from analysis_core import build_meals, clean_reviews, load_reviews, write_mysql_tables
from run_vm_pipeline import load_hive_ratings


def _read_als_metrics(spark_output: Path) -> dict | None:
    """读取 Spark ALS 作业产出的指标 CSV（若存在）。"""
    metrics_dir = spark_output / "als_metrics"
    frames: list[pd.DataFrame] = []
    if metrics_dir.exists():
        frames.extend(pd.read_csv(csv) for csv in metrics_dir.glob("*.csv"))
    else:
        # 兼容旧脚本在 fs.defaultFS=hdfs://... 时把绝对输出路径写入 HDFS 的情况。
        try:
            result = subprocess.run(
                ["hdfs", "dfs", "-cat", f"{metrics_dir}/*.csv"],
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                frames.append(pd.read_csv(StringIO(result.stdout)))
        except FileNotFoundError:
            pass
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    for col in ["rmse", "mae", "r2"]:
        df[col] = pd.to_numeric(df.get(col), errors="coerce")
    df = df.dropna(subset=["rmse", "mae", "r2"])
    if df.empty:
        return None
    row = df.iloc[0]
    return {
        "model": "pyspark_als",
        "Coverage": None,
        "RMSE": round(float(row.get("rmse", float("nan"))), 4),
        "MAE": round(float(row.get("mae", float("nan"))), 4),
        "NDCG@10": None,
        "R2": round(float(row.get("r2", float("nan"))), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="训练并对比多种推荐模型(ALS/内容/PyTorch)")
    parser.add_argument("--source", choices=["hive", "json"], default="hive")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--hive-database", default="meal_recommendation")
    parser.add_argument("--hive-table", default="ratings_clean_stream")
    parser.add_argument("--output", default="data/output")
    parser.add_argument("--mysql-url", default=MYSQL_URL)
    parser.add_argument("--top-n", type=int, default=10)
    parser.add_argument("--skip-deep", action="store_true", help="跳过 PyTorch 模型(未装 torch 时使用)")
    args = parser.parse_args()
    from content_recommender import run_content_recommender

    root = ROOT
    raw_path = root / args.raw if not Path(args.raw).is_absolute() else Path(args.raw)
    output_dir = root / args.output if not Path(args.output).is_absolute() else Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    raw = (
        load_hive_ratings(args.hive_database, args.hive_table)
        if args.source == "hive"
        else load_reviews(raw_path)
    )
    clean = clean_reviews(raw)
    meals = build_meals(clean)

    tables_to_save: dict[str, pd.DataFrame] = {}
    metrics_rows: list[dict] = []

    # 模型一：sklearn 基于内容推荐
    print("[1/3] 训练 sklearn 基于内容推荐模型 ...")
    content_recs, content_metrics = run_content_recommender(clean, meals, top_n=args.top_n)
    content_recs.to_csv(output_dir / "content_recommend_result.csv", index=False, encoding="utf-8-sig")
    tables_to_save["content_recommend_result"] = content_recs
    metrics_rows.append(content_metrics)
    print(f"      指标: {content_metrics}")

    # 模型二：PyTorch 矩阵分解（可选）
    if not args.skip_deep:
        try:
            from deep_recommender import run_deep_recommender
            print("[2/3] 训练 PyTorch 矩阵分解模型 ...")
            deep_recs, deep_metrics = run_deep_recommender(clean, meals, top_n=args.top_n)
            deep_recs.to_csv(output_dir / "deep_recommend_result.csv", index=False, encoding="utf-8-sig")
            tables_to_save["deep_recommend_result"] = deep_recs
            metrics_rows.append(deep_metrics)
            print(f"      指标: {deep_metrics}")
        except Exception as exc:  # noqa: BLE001 - 缺少 torch 或训练异常时不阻断整体对比
            print(f"[2/3] 跳过 PyTorch 模型: {exc}")
    else:
        print("[2/3] 按参数跳过 PyTorch 模型")

    # 模型三：PySpark ALS（读取集群作业产出的指标）
    print("[3/3] 读取 PySpark ALS 指标 ...")
    als_metrics = _read_als_metrics(output_dir / "spark")
    if als_metrics:
        metrics_rows.append(als_metrics)
        print(f"      指标: {als_metrics}")
    else:
        print("      未找到 ALS 指标(需先在集群运行 spark/spark_job.py)，对比表中暂缺该行。")

    # 汇总对比表，并按 RMSE 最低选出最优模型（缺失 RMSE 的模型不参与选择）。
    comparison = pd.DataFrame(metrics_rows)
    valid = comparison.dropna(subset=["RMSE"]) if "RMSE" in comparison else comparison
    best_model = valid.sort_values("RMSE").iloc[0]["model"] if not valid.empty else "n/a"
    comparison["is_selected"] = comparison["model"] == best_model
    comparison.to_csv(output_dir / "model_comparison.csv", index=False, encoding="utf-8-sig")
    tables_to_save["model_comparison"] = comparison

    engine = create_engine(args.mysql_url, pool_pre_ping=True, future=True)
    write_mysql_tables(tables_to_save, engine)

    print("\n===== 模型对比结果 =====")
    print(comparison.to_string(index=False))
    print(f"\n按 RMSE 选出最优模型: {best_model}")
    print(f"结果已写入 CSV: {output_dir} 与虚拟机 MySQL")


if __name__ == "__main__":
    main()
