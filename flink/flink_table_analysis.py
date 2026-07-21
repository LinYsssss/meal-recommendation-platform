"""
Flink Table API 数据分析模块
使用Flink Table对数据完成统计分析
包含：众数、中位数、标准差等统计学指标
"""
from __future__ import annotations

import argparse
from pathlib import Path

from pyflink.table import EnvironmentSettings, TableEnvironment, DataTypes
from pyflink.table.expressions import col, lit
from pyflink.table.udf import udf
import pandas as pd
import numpy as np


class FlinkTableAnalyzer:
    """Flink Table API统计分析器"""

    def __init__(self, hive_enabled: bool = False):
        """
        初始化Flink Table环境

        Args:
            hive_enabled: 是否启用Hive集成
        """
        # TableEnvironment 是 Table API 与 SQL 的执行入口，本地批模式适合读取离线清洗结果。
        if hive_enabled:
            settings = EnvironmentSettings.in_batch_mode()
        else:
            settings = EnvironmentSettings.in_batch_mode()

        self.t_env = TableEnvironment.create(settings)
        self._register_udfs()

    def _register_udfs(self):
        """注册用户自定义函数"""

        # 注册众数 UDF，用出现频率最高的评分补充 SQL 内置聚合函数未直接提供的指标。
        @udf(result_type=DataTypes.DOUBLE())
        def calculate_mode(values):
            """计算众数"""
            if not values:
                return None
            arr = [float(v) for v in values if v is not None]
            if not arr:
                return None
            counts = {}
            for v in arr:
                counts[v] = counts.get(v, 0) + 1
            return max(counts, key=counts.get)

        # 注册中位数 UDF；排序后根据元素个数奇偶选择中间值或两个中间值的平均数。
        @udf(result_type=DataTypes.DOUBLE())
        def calculate_median(values):
            """计算中位数"""
            if not values:
                return None
            arr = sorted([float(v) for v in values if v is not None])
            if not arr:
                return None
            n = len(arr)
            if n % 2 == 0:
                return (arr[n // 2 - 1] + arr[n // 2]) / 2.0
            else:
                return arr[n // 2]

        self.t_env.create_temporary_function("calc_mode", calculate_mode)
        self.t_env.create_temporary_function("calc_median", calculate_median)

    def load_data_from_csv(self, csv_path: str | Path, table_name: str = "ratings"):
        """
        从CSV加载数据到Flink Table

        Args:
            csv_path: CSV文件路径
            table_name: 表名
        """
        csv_path = Path(csv_path).absolute()

        # 使用文件系统连接器把清洗后的 CSV 注册为表，之后可通过 Table API/SQL 查询。
        ddl = f"""
            CREATE TABLE {table_name} (
                UserID STRING,
                MealID STRING,
                Rating DOUBLE,
                ReviewTime STRING,
                Review STRING,
                source_line INT
            ) WITH (
                'connector' = 'filesystem',
                'path' = 'file:///{str(csv_path).replace("\\", "/")}',
                'format' = 'csv',
                'csv.ignore-parse-errors' = 'true'
            )
        """
        self.t_env.execute_sql(ddl)
        print(f"[INFO] 已加载CSV数据到表 '{table_name}': {csv_path}")

    def load_data_from_hive(self, database: str, table_name: str):
        """
        从Hive加载数据

        Args:
            database: Hive数据库名
            table_name: Hive表名
        """
        self.t_env.use_catalog("hive")
        self.t_env.use_database(database)
        print(f"[INFO] 已连接Hive数据库: {database}.{table_name}")

    def analyze_rating_statistics(self, input_table: str = "ratings") -> dict:
        """
        评分统计分析
        众数、中位数、标准差等统计学分析
        """
        print("\n[分析] 评分统计特征...")

        # 一次聚合得到记录总数、均值、最值和标准差，减少重复扫描输入表。
        basic_stats = self.t_env.sql_query(f"""
            SELECT
                COUNT(*) as total_count,
                COUNT(DISTINCT UserID) as user_count,
                COUNT(DISTINCT MealID) as meal_count,
                AVG(Rating) as avg_rating,
                MIN(Rating) as min_rating,
                MAX(Rating) as max_rating,
                STDDEV_POP(Rating) as stddev_rating
            FROM {input_table}
        """)

        result = basic_stats.to_pandas().iloc[0].to_dict()

        # 按评分分组统计频数，用于观察用户满意度分布。
        rating_dist = self.t_env.sql_query(f"""
            SELECT
                Rating,
                COUNT(*) as count,
                COUNT(*) * 100.0 / (SELECT COUNT(*) FROM {input_table}) as percentage
            FROM {input_table}
            GROUP BY Rating
            ORDER BY Rating
        """)

        dist_df = rating_dist.to_pandas()
        result["rating_distribution"] = dist_df.to_dict("records")

        # 按频数倒序取第一项，得到数据集中最常出现的评分。
        mode_query = self.t_env.sql_query(f"""
            SELECT Rating, COUNT(*) as freq
            FROM {input_table}
            GROUP BY Rating
            ORDER BY freq DESC
            LIMIT 1
        """)
        mode_df = mode_query.to_pandas()
        if not mode_df.empty:
            result["mode_rating"] = float(mode_df.iloc[0]["Rating"])
            result["mode_frequency"] = int(mode_df.iloc[0]["freq"])

        # 当前 PyFlink 版本下使用 Pandas 辅助计算中位数，保证虚拟机环境兼容性。
        all_ratings = self.t_env.sql_query(f"SELECT Rating FROM {input_table}").to_pandas()
        result["median_rating"] = float(all_ratings["Rating"].median())

        # 计算 25% 和 75% 分位点，为后续 IQR 异常检测提供边界。
        result["q1_rating"] = float(all_ratings["Rating"].quantile(0.25))
        result["q3_rating"] = float(all_ratings["Rating"].quantile(0.75))

        print(f"  总评分数: {result['total_count']}")
        print(f"  平均分: {result['avg_rating']:.2f}")
        print(f"  中位数: {result['median_rating']:.2f}")
        print(f"  众数: {result.get('mode_rating', 'N/A')}")
        print(f"  标准差: {result['stddev_rating']:.4f}")
        print(f"  四分位距 (IQR): [{result['q1_rating']:.2f}, {result['q3_rating']:.2f}]")

        return result

    def analyze_user_behavior(self, input_table: str = "ratings") -> pd.DataFrame:
        """
        用户行为统计分析
        """
        print("\n[分析] 用户行为特征...")

        user_stats = self.t_env.sql_query(f"""
            SELECT
                UserID,
                COUNT(*) as rating_count,
                AVG(Rating) as avg_rating,
                MIN(Rating) as min_rating,
                MAX(Rating) as max_rating,
                STDDEV_POP(Rating) as stddev_rating
            FROM {input_table}
            GROUP BY UserID
            ORDER BY rating_count DESC
        """)

        df = user_stats.to_pandas()

        # 按用户聚合评分次数、均分和活跃时间，用于分析用户活跃度。
        user_behavior_stats = {
            "total_users": len(df),
            "avg_ratings_per_user": df["rating_count"].mean(),
            "median_ratings_per_user": df["rating_count"].median(),
            "active_users_10plus": len(df[df["rating_count"] >= 10]),
        }

        print(f"  总用户数: {user_behavior_stats['total_users']}")
        print(f"  人均评分数: {user_behavior_stats['avg_ratings_per_user']:.2f}")
        print(f"  中位数评分数: {user_behavior_stats['median_ratings_per_user']:.1f}")
        print(f"  活跃用户(>=10评分): {user_behavior_stats['active_users_10plus']}")

        return df

    def analyze_meal_popularity(self, input_table: str = "ratings", top_n: int = 20) -> pd.DataFrame:
        """
        菜品热度统计分析
        """
        print(f"\n[分析] 菜品热度统计（Top {top_n}）...")

        meal_stats = self.t_env.sql_query(f"""
            SELECT
                MealID,
                COUNT(*) as rating_count,
                AVG(Rating) as avg_rating,
                MIN(Rating) as min_rating,
                MAX(Rating) as max_rating,
                STDDEV_POP(Rating) as stddev_rating
            FROM {input_table}
            GROUP BY MealID
            ORDER BY rating_count DESC
            LIMIT {top_n}
        """)

        df = meal_stats.to_pandas()
        print(f"  Top菜品平均评分: {df['avg_rating'].mean():.2f}")
        print(f"  Top菜品平均评分数: {df['rating_count'].mean():.1f}")

        return df

    def detect_outliers(self, input_table: str = "ratings") -> pd.DataFrame:
        """
        异常值检测
        异常数据分析
        """
        print("\n[分析] 异常值检测...")

        # 使用 IQR 方法定位评分次数或行为明显偏离整体分布的异常用户。
        outlier_query = self.t_env.sql_query(f"""
            WITH user_stats AS (
                SELECT
                    UserID,
                    COUNT(*) as rating_count,
                    AVG(Rating) as avg_rating,
                    STDDEV_POP(Rating) as stddev_rating
                FROM {input_table}
                GROUP BY UserID
            ),
            global_stats AS (
                SELECT
                    AVG(rating_count) as mean_count,
                    STDDEV_POP(rating_count) as stddev_count
                FROM user_stats
            )
            SELECT
                u.UserID,
                u.rating_count,
                u.avg_rating,
                u.stddev_rating,
                g.mean_count,
                g.stddev_count,
                (u.rating_count - g.mean_count) / g.stddev_count as z_score
            FROM user_stats u, global_stats g
            WHERE ABS((u.rating_count - g.mean_count) / g.stddev_count) > 2.0
            ORDER BY ABS((u.rating_count - g.mean_count) / g.stddev_count) DESC
        """)

        df = outlier_query.to_pandas()
        print(f"  检测到 {len(df)} 个异常用户（Z-score > 2.0）")

        return df

    def export_results(self, output_dir: str | Path):
        """导出分析结果"""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 不同分析结果分别导出，便于前端、报告和人工检查按需使用。
        print(f"\n[INFO] 导出分析结果到: {output_dir}")


def main():
    parser = argparse.ArgumentParser(description="Flink Table API数据分析")
    parser.add_argument(
        "--input-csv",
        default="data/output/ratings_clean.csv",
        help="输入CSV文件路径",
    )
    parser.add_argument(
        "--output-dir",
        default="data/output/flink_analysis",
        help="输出目录",
    )
    parser.add_argument(
        "--use-hive",
        action="store_true",
        help="使用Hive作为数据源",
    )
    parser.add_argument(
        "--hive-database",
        default="meal_recommendation",
        help="Hive数据库名",
    )
    parser.add_argument(
        "--hive-table",
        default="ratings_clean",
        help="Hive表名",
    )

    args = parser.parse_args()

    print("=" * 60)
    print("Flink Table API 统计分析")
    print("=" * 60)

    # 创建分析器并初始化本地 TableEnvironment。
    analyzer = FlinkTableAnalyzer(hive_enabled=args.use_hive)

    # 根据参数选择 CSV 文件或 Hive 表作为输入数据源。
    if args.use_hive:
        analyzer.load_data_from_hive(args.hive_database, args.hive_table)
        table_name = args.hive_table
    else:
        analyzer.load_data_from_csv(args.input_csv)
        table_name = "ratings"

    # 顺序执行评分、用户、菜品热度和异常行为四类分析。
    rating_stats = analyzer.analyze_rating_statistics(table_name)
    user_behavior = analyzer.analyze_user_behavior(table_name)
    meal_popularity = analyzer.analyze_meal_popularity(table_name, top_n=20)
    outliers = analyzer.detect_outliers(table_name)

    # 创建输出目录，避免后续写文件时因目录不存在而失败。
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # JSON 保存汇总指标，CSV 保存适合表格查看的明细结果。
    import json

    with open(output_dir / "rating_statistics.json", "w", encoding="utf-8") as f:
        json.dump(rating_stats, f, ensure_ascii=False, indent=2)

    user_behavior.to_csv(output_dir / "user_behavior.csv", index=False)
    meal_popularity.to_csv(output_dir / "meal_popularity.csv", index=False)
    outliers.to_csv(output_dir / "outliers.csv", index=False)

    print(f"\n[SUCCESS] 分析完成，结果已保存到: {output_dir}")
    print("\n输出文件:")
    print(f"  - rating_statistics.json  (评分统计：均值、中位数、众数、标准差)")
    print(f"  - user_behavior.csv       (用户行为统计)")
    print(f"  - meal_popularity.csv     (菜品热度排行)")
    print(f"  - outliers.csv            (异常值检测)")


if __name__ == "__main__":
    main()
