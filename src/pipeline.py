"""基于大数据技术的电商销售分析与用户画像系统。

运行 `python src/pipeline.py` 后，脚本会自动完成：
读取电商交易数据 -> 数据清洗 -> 销售统计分析 -> 用户画像构建 -> RFM 用户价值分层
-> 用户聚类画像 -> 生成图表、结构化结果和分析报告。

输出目录：
- outputs/data/：清洗后的交易明细、用户画像宽表、RFM 明细、用户聚类结果
- outputs/figures/：销售分析、用户画像与分群图表
- outputs/reports/：JSON/CSV 汇总结果和分析报告
- outputs/api/：面向前端交互看板的静态 JSON 数据接口
"""

from __future__ import annotations

import json
import math
import shutil
import warnings
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


# =========================
# 1. 路径与字段配置
# =========================
ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "ecommerce_data.csv"
OUTPUT_DIR = ROOT / "outputs"
DATA_DIR = OUTPUT_DIR / "data"
FIG_DIR = OUTPUT_DIR / "figures"
REPORT_DIR = OUTPUT_DIR / "reports"
API_DIR = OUTPUT_DIR / "api"
MODEL_DIR = OUTPUT_DIR / "models"

COL_USER_ID = "用户ID"
COL_USER_NAME = "用户姓名"
COL_PRODUCT_ID = "商品ID"
COL_PRODUCT_NAME = "商品名称"
COL_CATEGORY = "商品类别"
COL_PRICE = "单价"
COL_TIME = "购买时间"
COL_QUANTITY = "购买数量"
COL_AMOUNT = "消费金额"
COL_CITY = "用户城市"
COL_GENDER = "用户性别"
COL_AGE = "用户年龄"

REQUIRED_COLUMNS = [
    COL_USER_ID,
    COL_USER_NAME,
    COL_PRODUCT_ID,
    COL_PRODUCT_NAME,
    COL_CATEGORY,
    COL_PRICE,
    COL_TIME,
    COL_QUANTITY,
    COL_AMOUNT,
    COL_CITY,
    COL_GENDER,
    COL_AGE,
]

warnings.filterwarnings("ignore", message="Glyph .* missing from font")
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")
warnings.filterwarnings("ignore", category=RuntimeWarning, module="matplotlib")
plt.rcParams["axes.unicode_minus"] = False

font_candidates = [
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
    Path("/usr/share/fonts/truetype/arphic/ukai.ttc"),
]
for font_path in font_candidates:
    if font_path.exists():
        fm.fontManager.addfont(str(font_path))
available_fonts = {f.name for f in fm.fontManager.ttflist}
for font in ["Noto Sans CJK SC", "Noto Sans CJK JP", "Droid Sans Fallback", "AR PL UKai CN", "SimHei", "Microsoft YaHei", "DejaVu Sans"]:
    if font in available_fonts:
        plt.rcParams["font.sans-serif"] = [font]
        break


# =========================
# 2. 通用工具
# =========================
def reset_outputs() -> None:
    """清理旧运行产物并重新创建输出目录。"""
    for path in [DATA_DIR, FIG_DIR, REPORT_DIR, API_DIR, MODEL_DIR]:
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)


def read_csv(path: Path) -> pd.DataFrame:
    """读取 CSV 文件，自动尝试常见中文编码。"""
    for encoding in ["utf-8", "utf-8-sig", "gbk", "gb18030"]:
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path)


def to_jsonable(value):
    """把 pandas/numpy 类型转换成 JSON 可写类型。"""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        if math.isnan(float(value)):
            return None
        return float(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_jsonable(v) for v in value]
    return value


def save_json(obj: object, path: Path) -> None:
    path.write_text(json.dumps(to_jsonable(obj), ensure_ascii=False, indent=2), encoding="utf-8")


def save_table_json(df: pd.DataFrame, path: Path) -> None:
    save_json(df.to_dict(orient="records"), path)


def markdown_table(df: pd.DataFrame) -> str:
    """生成不依赖第三方库的 Markdown 表格。"""
    display = df.copy()
    for col in display.columns:
        if pd.api.types.is_float_dtype(display[col]):
            display[col] = display[col].map(lambda x: f"{x:.4f}" if abs(float(x)) < 1 else f"{x:.2f}")
        else:
            display[col] = display[col].astype(str)
    headers = list(display.columns)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for _, row in display.iterrows():
        lines.append("| " + " | ".join(str(row[col]) for col in headers) + " |")
    return "\n".join(lines)


def money(value: float) -> str:
    return f"{float(value):,.2f} 元"


def percent(value: float) -> str:
    return f"{float(value) * 100:.2f}%"


def add_value_labels(ax, fmt="{:.0f}") -> None:
    for container in ax.containers:
        ax.bar_label(container, labels=[fmt.format(v.get_height()) for v in container], padding=3, fontsize=8)


def save_fig(path: Path) -> None:
    plt.tight_layout()
    plt.savefig(path, dpi=180, bbox_inches="tight")
    plt.close()


def mode_value(series: pd.Series) -> str:
    values = series.dropna().astype(str)
    if values.empty:
        return "未知"
    return values.mode().iloc[0]


# =========================
# 3. 数据加载与清洗
# =========================
def load_data() -> pd.DataFrame:
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"未找到数据文件：{DATA_PATH}")
    raw = read_csv(DATA_PATH)
    missing = [col for col in REQUIRED_COLUMNS if col not in raw.columns]
    if missing:
        raise ValueError(f"数据文件缺少必要字段：{missing}")
    return raw


def assign_age_group(age: float) -> str:
    if pd.isna(age):
        return "未知"
    if age <= 24:
        return "18-24岁"
    if age <= 34:
        return "25-34岁"
    if age <= 44:
        return "35-44岁"
    if age <= 54:
        return "45-54岁"
    return "55岁及以上"


def clean_data(raw: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, object]]:
    df = raw.copy()
    before_rows = len(df)
    df = df.drop_duplicates().copy()
    duplicate_rows = before_rows - len(df)

    for col in [COL_USER_ID, COL_USER_NAME, COL_PRODUCT_ID, COL_PRODUCT_NAME, COL_CATEGORY, COL_CITY, COL_GENDER]:
        df[col] = df[col].astype(str).str.strip()

    for col in [COL_PRICE, COL_QUANTITY, COL_AMOUNT, COL_AGE]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[COL_TIME] = pd.to_datetime(df[COL_TIME], errors="coerce")
    key_cols = [COL_USER_ID, COL_PRODUCT_ID, COL_CATEGORY, COL_TIME, COL_PRICE, COL_QUANTITY, COL_AMOUNT, COL_CITY, COL_GENDER, COL_AGE]
    missing_key_rows = int(df[key_cols].isna().any(axis=1).sum())
    df = df.dropna(subset=key_cols).copy()

    abnormal_mask = (
        (df[COL_PRICE] <= 0)
        | (df[COL_QUANTITY] <= 0)
        | (df[COL_AMOUNT] <= 0)
        | (df[COL_AGE] < 0)
        | (df[COL_AGE] > 100)
    )
    abnormal_rows = int(abnormal_mask.sum())
    df = df.loc[~abnormal_mask].copy()

    df[COL_QUANTITY] = df[COL_QUANTITY].round().astype(int)
    df[COL_AGE] = df[COL_AGE].round().astype(int)
    df["金额校验误差"] = (df[COL_PRICE] * df[COL_QUANTITY] - df[COL_AMOUNT]).abs()

    df["购买日期"] = df[COL_TIME].dt.date.astype(str)
    df["月份"] = df[COL_TIME].dt.to_period("M").astype(str)
    df["季度"] = "Q" + df[COL_TIME].dt.quarter.astype(str)
    df["星期"] = df[COL_TIME].dt.day_name().map(
        {
            "Monday": "周一",
            "Tuesday": "周二",
            "Wednesday": "周三",
            "Thursday": "周四",
            "Friday": "周五",
            "Saturday": "周六",
            "Sunday": "周日",
        }
    )
    df["小时"] = df[COL_TIME].dt.hour
    df["年龄段"] = df[COL_AGE].apply(assign_age_group)

    price_labels = ["低价", "中低价", "中价", "中高价", "高价"]
    try:
        df["价格带"] = pd.qcut(df[COL_PRICE], q=5, labels=price_labels, duplicates="drop").astype(str)
    except ValueError:
        df["价格带"] = "常规价格"

    quality = {
        "raw_rows": int(len(raw)),
        "cleaned_rows": int(len(df)),
        "raw_columns": int(raw.shape[1]),
        "cleaned_columns": int(df.shape[1]),
        "duplicate_rows_removed": int(duplicate_rows),
        "rows_removed_for_missing_key_fields": int(missing_key_rows),
        "rows_removed_for_abnormal_values": int(abnormal_rows),
        "amount_check_max_error": float(df["金额校验误差"].max() if len(df) else 0),
        "amount_check_bad_rows": int((df["金额校验误差"] > 0.01).sum()),
        "missing_values_after_cleaning": int(df.isna().sum().sum()),
    }
    return df, quality


# =========================
# 4. 销售分析
# =========================
def build_summary(df: pd.DataFrame, quality: Dict[str, object]) -> Dict[str, object]:
    total_sales = float(df[COL_AMOUNT].sum())
    record_count = int(len(df))
    user_count = int(df[COL_USER_ID].nunique())
    summary = {
        "project_name": "实验16-综合实验-数据可视化分析展示系统：电商销售分析与用户画像看板",
        "dataset_name": "电商交易明细数据集",
        "data_file": "data/ecommerce_data.csv",
        "date_start": df[COL_TIME].min().strftime("%Y-%m-%d"),
        "date_end": df[COL_TIME].max().strftime("%Y-%m-%d"),
        "total_sales": total_sales,
        "transaction_records": record_count,
        "total_quantity": int(df[COL_QUANTITY].sum()),
        "user_count": user_count,
        "product_count": int(df[COL_PRODUCT_ID].nunique()),
        "product_name_count": int(df[COL_PRODUCT_NAME].nunique()),
        "category_count": int(df[COL_CATEGORY].nunique()),
        "city_count": int(df[COL_CITY].nunique()),
        "average_transaction_amount": float(total_sales / record_count if record_count else 0),
        "average_user_spend": float(total_sales / user_count if user_count else 0),
        "average_quantity_per_record": float(df[COL_QUANTITY].mean()),
        "quality": quality,
    }
    return summary


def analyze_monthly_sales(df: pd.DataFrame) -> pd.DataFrame:
    result = (
        df.groupby("月份")
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            活跃用户数=(COL_USER_ID, "nunique"),
        )
        .reset_index()
        .sort_values("月份")
    )
    result["客单价"] = result["销售额"] / result["交易记录数"]
    result["人均消费"] = result["销售额"] / result["活跃用户数"]
    return result


def analyze_category_sales(df: pd.DataFrame) -> pd.DataFrame:
    result = (
        df.groupby(COL_CATEGORY)
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            购买用户数=(COL_USER_ID, "nunique"),
            平均单价=(COL_PRICE, "mean"),
        )
        .reset_index()
        .sort_values("销售额", ascending=False)
    )
    result["销售额占比"] = result["销售额"] / result["销售额"].sum()
    result["人均消费"] = result["销售额"] / result["购买用户数"]
    return result


def analyze_top_products(df: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    result = (
        df.groupby([COL_PRODUCT_NAME, COL_CATEGORY])
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            购买用户数=(COL_USER_ID, "nunique"),
            平均单价=(COL_PRICE, "mean"),
        )
        .reset_index()
        .sort_values("销售额", ascending=False)
        .head(n)
    )
    return result


def analyze_city_sales(df: pd.DataFrame) -> pd.DataFrame:
    result = (
        df.groupby(COL_CITY)
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            用户数=(COL_USER_ID, "nunique"),
        )
        .reset_index()
        .sort_values("销售额", ascending=False)
    )
    result["人均消费"] = result["销售额"] / result["用户数"]
    result["销售额占比"] = result["销售额"] / result["销售额"].sum()
    return result


def analyze_group_sales(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    result = (
        df.groupby(group_col)
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            用户数=(COL_USER_ID, "nunique"),
        )
        .reset_index()
        .sort_values("销售额", ascending=False)
    )
    result["人均消费"] = result["销售额"] / result["用户数"]
    result["销售额占比"] = result["销售额"] / result["销售额"].sum()
    return result


# =========================
# 5. 用户画像、RFM 与聚类
# =========================
def weighted_top_value(df: pd.DataFrame, user_col: str, value_col: str, weight_col: str) -> pd.Series:
    tmp = df.groupby([user_col, value_col])[weight_col].sum().reset_index()
    idx = tmp.sort_values([user_col, weight_col], ascending=[True, False]).groupby(user_col).head(1).index
    return tmp.loc[idx].set_index(user_col)[value_col]


def build_user_profile(df: pd.DataFrame) -> pd.DataFrame:
    base = (
        df.groupby(COL_USER_ID)
        .agg(
            用户姓名=(COL_USER_NAME, mode_value),
            用户城市=(COL_CITY, mode_value),
            用户性别=(COL_GENDER, mode_value),
            用户年龄=(COL_AGE, "median"),
            总消费金额=(COL_AMOUNT, "sum"),
            总购买数量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            平均单次消费金额=(COL_AMOUNT, "mean"),
            平均购买数量=(COL_QUANTITY, "mean"),
            购买品类数=(COL_CATEGORY, "nunique"),
            购买商品数=(COL_PRODUCT_NAME, "nunique"),
            首次购买时间=(COL_TIME, "min"),
            最近购买时间=(COL_TIME, "max"),
            购买月份数=("月份", "nunique"),
        )
        .reset_index()
    )
    base["用户年龄"] = base["用户年龄"].round().astype(int)
    base["年龄段"] = base["用户年龄"].apply(assign_age_group)
    base["月均消费"] = base["总消费金额"] / base["购买月份数"].replace(0, np.nan)
    base["月均交易记录数"] = base["交易记录数"] / base["购买月份数"].replace(0, np.nan)
    base["偏好品类"] = base[COL_USER_ID].map(weighted_top_value(df, COL_USER_ID, COL_CATEGORY, COL_AMOUNT))
    base["偏好商品"] = base[COL_USER_ID].map(weighted_top_value(df, COL_USER_ID, COL_PRODUCT_NAME, COL_AMOUNT))
    base["偏好价格带"] = base[COL_USER_ID].map(weighted_top_value(df, COL_USER_ID, "价格带", COL_AMOUNT))
    max_time = df[COL_TIME].max()
    base["最近消费间隔天数"] = (max_time - base["最近购买时间"]).dt.days
    base["首次购买时间"] = base["首次购买时间"].dt.strftime("%Y-%m-%d %H:%M:%S")
    base["最近购买时间"] = base["最近购买时间"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return base.sort_values("总消费金额", ascending=False)


def score_high_is_good(series: pd.Series) -> pd.Series:
    rank = series.rank(method="first", pct=True)
    return np.ceil(rank * 5).clip(1, 5).astype(int)


def score_low_is_good(series: pd.Series) -> pd.Series:
    rank = series.rank(method="first", ascending=False, pct=True)
    return np.ceil(rank * 5).clip(1, 5).astype(int)


def segment_rfm(row: pd.Series) -> str:
    r, f, m = int(row["R得分"]), int(row["F得分"]), int(row["M得分"])
    if r >= 4 and f >= 4 and m >= 4:
        return "高价值用户"
    if r >= 4 and f >= 3 and m >= 3:
        return "重点保持用户"
    if r >= 3 and m >= 4:
        return "重点发展用户"
    if r >= 4 and (f <= 2 or m <= 2):
        return "潜力用户"
    if r <= 2 and (f >= 4 or m >= 4):
        return "流失风险用户"
    return "一般用户"


def analyze_rfm(user_profile: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    rfm = user_profile[[COL_USER_ID, "用户城市", "用户性别", "年龄段", "总消费金额", "交易记录数", "最近消费间隔天数"]].copy()
    rfm = rfm.rename(columns={"最近消费间隔天数": "R值", "交易记录数": "F值", "总消费金额": "M值"})
    rfm["R得分"] = score_low_is_good(rfm["R值"])
    rfm["F得分"] = score_high_is_good(rfm["F值"])
    rfm["M得分"] = score_high_is_good(rfm["M值"])
    rfm["RFM总分"] = rfm["R得分"] + rfm["F得分"] + rfm["M得分"]
    rfm["用户分层"] = rfm.apply(segment_rfm, axis=1)

    segments = (
        rfm.groupby("用户分层")
        .agg(
            用户数=(COL_USER_ID, "count"),
            销售贡献=("M值", "sum"),
            平均消费=("M值", "mean"),
            平均交易记录数=("F值", "mean"),
            平均最近间隔天数=("R值", "mean"),
            平均RFM总分=("RFM总分", "mean"),
        )
        .reset_index()
        .sort_values("销售贡献", ascending=False)
    )
    segments["用户占比"] = segments["用户数"] / segments["用户数"].sum()
    segments["销售贡献占比"] = segments["销售贡献"] / segments["销售贡献"].sum()
    return rfm.sort_values("RFM总分", ascending=False), segments


def run_kmeans(features: np.ndarray, k: int = 5, max_iter: int = 80) -> Tuple[np.ndarray, np.ndarray]:
    if len(features) == 0:
        return np.array([]), np.empty((0, features.shape[1] if features.ndim == 2 else 0))
    k = min(k, len(features))
    order = np.argsort(features[:, 0])
    positions = np.linspace(0, len(features) - 1, k).round().astype(int)
    centers = features[order[positions]].copy()
    labels = np.zeros(len(features), dtype=int)
    for _ in range(max_iter):
        distances = ((features[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        new_labels = distances.argmin(axis=1)
        new_centers = centers.copy()
        for idx in range(k):
            members = features[new_labels == idx]
            if len(members):
                new_centers[idx] = members.mean(axis=0)
        if np.array_equal(new_labels, labels) and np.allclose(new_centers, centers):
            break
        labels, centers = new_labels, new_centers
    return labels, centers


def cluster_users(user_profile: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    feature_cols = ["总消费金额", "交易记录数", "总购买数量", "平均单次消费金额", "购买品类数", "最近消费间隔天数", "购买月份数"]
    cluster_df = user_profile.copy()
    matrix = cluster_df[feature_cols].fillna(0).astype(float).values
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0)
    std[std == 0] = 1
    scaled = (matrix - mean) / std
    labels, _ = run_kmeans(scaled, k=5)
    cluster_df["聚类编号"] = labels + 1

    summary = (
        cluster_df.groupby("聚类编号")
        .agg(
            用户数=(COL_USER_ID, "count"),
            平均总消费=("总消费金额", "mean"),
            平均交易记录数=("交易记录数", "mean"),
            平均购买数量=("总购买数量", "mean"),
            平均客单价=("平均单次消费金额", "mean"),
            平均购买品类数=("购买品类数", "mean"),
            平均最近间隔天数=("最近消费间隔天数", "mean"),
            代表城市=("用户城市", mode_value),
            代表年龄段=("年龄段", mode_value),
            代表偏好品类=("偏好品类", mode_value),
        )
        .reset_index()
    )
    summary["消费能力排名"] = summary["平均总消费"].rank(ascending=False, method="first").astype(int)
    summary["活跃度排名"] = summary["平均交易记录数"].rank(ascending=False, method="first").astype(int)
    summary["近期待激活排名"] = summary["平均最近间隔天数"].rank(ascending=True, method="first").astype(int)

    ordered = summary.sort_values(["平均总消费", "平均交易记录数"], ascending=False)["聚类编号"].tolist()
    names = ["高价值核心客群", "高频活跃客群", "高客单潜力客群", "稳定成长客群", "低活跃待唤醒客群"]
    name_map = {cluster_id: names[i] for i, cluster_id in enumerate(ordered)}
    summary["客群名称"] = summary["聚类编号"].map(name_map)
    cluster_df["客群名称"] = cluster_df["聚类编号"].map(name_map)
    summary = summary.sort_values("平均总消费", ascending=False)
    return cluster_df, summary


# =========================
# 6. 图表生成
# =========================
def plot_monthly_sales(monthly: pd.DataFrame) -> None:
    fig, ax1 = plt.subplots(figsize=(10, 5))
    months = monthly["月份"].astype(str).tolist()
    ax1.plot(months, monthly["销售额"].to_numpy(), marker="o", linewidth=2.5, color="#2f7ed8", label="销售额")
    ax1.set_title("月度销售额趋势")
    ax1.set_xlabel("月份")
    ax1.set_ylabel("销售额（元）")
    ax1.tick_params(axis="x", rotation=45)
    ax1.grid(axis="y", alpha=0.25)
    ax2 = ax1.twinx()
    ax2.bar(months, monthly["活跃用户数"].to_numpy(), alpha=0.24, color="#f59e0b", label="活跃用户数")
    ax2.set_ylabel("活跃用户数")
    fig.legend(loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.02))
    save_fig(FIG_DIR / "monthly_sales_trend.png")


def plot_category_sales(category: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    data = category.sort_values("销售额")
    ax.barh(data[COL_CATEGORY].astype(str).tolist(), data["销售额"].to_numpy(), color="#4f8a67")
    ax.set_title("商品类别销售额排行")
    ax.set_xlabel("销售额（元）")
    ax.grid(axis="x", alpha=0.25)
    save_fig(FIG_DIR / "category_sales_bar.png")

    fig, ax = plt.subplots(figsize=(7, 7))
    ax.pie(category["销售额"].to_numpy(), labels=category[COL_CATEGORY].astype(str).tolist(), autopct="%1.1f%%", startangle=120)
    ax.set_title("商品类别销售额占比")
    save_fig(FIG_DIR / "category_sales_share.png")


def plot_top_products(top_products: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(10, 6))
    data = top_products.sort_values("销售额")
    labels = (data[COL_PRODUCT_NAME].astype(str) + "（" + data[COL_CATEGORY].astype(str) + "）").tolist()
    ax.barh(labels, data["销售额"].to_numpy(), color="#7c3aed")
    ax.set_title("热销商品销售额 Top 15")
    ax.set_xlabel("销售额（元）")
    ax.grid(axis="x", alpha=0.25)
    save_fig(FIG_DIR / "top_products_sales.png")


def plot_city_sales(city: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(city[COL_CITY].astype(str).tolist(), city["销售额"].to_numpy(), color="#0891b2")
    ax.set_title("城市销售额排行")
    ax.set_xlabel("城市")
    ax.set_ylabel("销售额（元）")
    ax.tick_params(axis="x", rotation=35)
    ax.grid(axis="y", alpha=0.25)
    save_fig(FIG_DIR / "city_sales_bar.png")


def plot_group_sales(gender: pd.DataFrame, age_group: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    axes[0].pie(gender["销售额"].to_numpy(), labels=gender[COL_GENDER].astype(str).tolist(), autopct="%1.1f%%", startangle=120)
    axes[0].set_title("不同性别销售额占比")
    axes[1].bar(gender[COL_GENDER].astype(str).tolist(), gender["人均消费"].to_numpy(), color="#ef7d22")
    axes[1].set_title("不同性别人均消费")
    axes[1].set_ylabel("人均消费（元）")
    axes[1].grid(axis="y", alpha=0.25)
    save_fig(FIG_DIR / "gender_sales.png")

    order = ["18-24岁", "25-34岁", "35-44岁", "45-54岁", "55岁及以上"]
    data = age_group.set_index("年龄段").reindex([x for x in order if x in set(age_group["年龄段"])]).reset_index()
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.bar(data["年龄段"].astype(str).tolist(), data["销售额"].to_numpy(), color="#16a34a")
    ax.set_title("年龄段消费金额分布")
    ax.set_xlabel("年龄段")
    ax.set_ylabel("销售额（元）")
    ax.grid(axis="y", alpha=0.25)
    save_fig(FIG_DIR / "age_group_sales.png")


def plot_rfm(segments: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    data = segments.sort_values("用户数")
    ax.barh(data["用户分层"].astype(str).tolist(), data["用户数"].to_numpy(), color="#0f766e")
    ax.set_title("RFM 用户价值分层分布")
    ax.set_xlabel("用户数")
    ax.grid(axis="x", alpha=0.25)
    save_fig(FIG_DIR / "rfm_segment_distribution.png")

    fig, ax = plt.subplots(figsize=(9, 5))
    data = segments.sort_values("销售贡献")
    ax.barh(data["用户分层"].astype(str).tolist(), data["销售贡献"].to_numpy(), color="#db2777")
    ax.set_title("不同用户分层销售贡献")
    ax.set_xlabel("销售贡献（元）")
    ax.grid(axis="x", alpha=0.25)
    save_fig(FIG_DIR / "rfm_value_contribution.png")


def plot_user_clusters(cluster_users_df: pd.DataFrame, cluster_summary: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9, 6))
    for name, group in cluster_users_df.groupby("客群名称"):
        ax.scatter(group["交易记录数"].to_numpy(), group["总消费金额"].to_numpy(), s=18, alpha=0.62, label=name)
    ax.set_title("用户聚类画像散点图")
    ax.set_xlabel("交易记录数")
    ax.set_ylabel("总消费金额（元）")
    ax.grid(alpha=0.22)
    ax.legend(fontsize=8)
    save_fig(FIG_DIR / "user_cluster_scatter.png")

    metrics = ["平均总消费", "平均交易记录数", "平均购买数量", "平均客单价", "平均购买品类数"]
    radar = cluster_summary[["客群名称"] + metrics].copy()
    for col in metrics:
        max_value = radar[col].max()
        radar[col] = radar[col] / max_value if max_value else 0
    angles = np.linspace(0, 2 * np.pi, len(metrics), endpoint=False).tolist()
    angles += angles[:1]
    fig = plt.figure(figsize=(8, 8))
    ax = plt.subplot(111, polar=True)
    for _, row in radar.iterrows():
        values = [row[col] for col in metrics]
        values += values[:1]
        ax.plot(angles, values, linewidth=1.8, label=row["客群名称"])
        ax.fill(angles, values, alpha=0.08)
    ax.set_thetagrids(np.degrees(angles[:-1]), metrics)
    ax.set_title("用户群体特征雷达图")
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.12), fontsize=8)
    save_fig(FIG_DIR / "user_cluster_radar.png")


# =========================
# 7. 静态 JSON API
# =========================
def build_sales_cube(df: pd.DataFrame) -> pd.DataFrame:
    """生成前端多维筛选使用的销售数据立方。"""
    result = (
        df.groupby(["月份", COL_CATEGORY, COL_CITY, COL_GENDER, "年龄段"])
        .agg(
            销售额=(COL_AMOUNT, "sum"),
            销量=(COL_QUANTITY, "sum"),
            交易记录数=(COL_AMOUNT, "size"),
            活跃用户数=(COL_USER_ID, "nunique"),
            商品数=(COL_PRODUCT_ID, "nunique"),
        )
        .reset_index()
        .sort_values(["月份", COL_CATEGORY, COL_CITY, COL_GENDER, "年龄段"])
    )
    result["客单价"] = result["销售额"] / result["交易记录数"]
    result["人均消费"] = result["销售额"] / result["活跃用户数"]
    return result


def build_dimension_options(df: pd.DataFrame, rfm_users: pd.DataFrame, cluster_summary: pd.DataFrame) -> Dict[str, List[str]]:
    """输出前端筛选控件所需的维度值。"""
    return {
        "months": sorted(df["月份"].astype(str).unique().tolist()),
        "categories": sorted(df[COL_CATEGORY].astype(str).unique().tolist()),
        "cities": sorted(df[COL_CITY].astype(str).unique().tolist()),
        "genders": sorted(df[COL_GENDER].astype(str).unique().tolist()),
        "age_groups": sorted(df["年龄段"].astype(str).unique().tolist()),
        "rfm_segments": sorted(rfm_users["用户分层"].astype(str).unique().tolist()),
        "clusters": cluster_summary.sort_values("平均总消费", ascending=False)["客群名称"].astype(str).tolist(),
    }


def build_manifest(summary: Dict[str, object]) -> Dict[str, object]:
    """生成静态 API 清单，便于前端和文档对照。"""
    return {
        "project": "实验16-综合实验-数据可视化分析展示系统",
        "theme": "电商销售分析与用户画像可视化看板",
        "api_version": "1.0",
        "generated_by": "src/pipeline.py",
        "data_file": summary["data_file"],
        "date_start": summary["date_start"],
        "date_end": summary["date_end"],
        "files": {
            "summary": "summary.json",
            "dimensionOptions": "dimension_options.json",
            "salesCube": "sales_cube.json",
            "monthlySales": "monthly_sales.json",
            "categorySales": "category_sales.json",
            "citySales": "city_sales.json",
            "genderSales": "gender_sales.json",
            "ageGroupSales": "age_group_sales.json",
            "topProducts": "top_products.json",
            "rfmSegments": "rfm_segments.json",
            "userClusters": "user_clusters_summary.json",
            "insights": "insights.json",
        },
    }


def write_api_outputs(
    summary: Dict[str, object],
    cleaned: pd.DataFrame,
    monthly: pd.DataFrame,
    category: pd.DataFrame,
    top_products: pd.DataFrame,
    city: pd.DataFrame,
    gender: pd.DataFrame,
    age_group: pd.DataFrame,
    rfm_users: pd.DataFrame,
    rfm_segments: pd.DataFrame,
    cluster_summary: pd.DataFrame,
    insights: List[Dict[str, str]],
) -> None:
    """写出供前端交互分析使用的静态 JSON API 文件。"""
    api_tables = {
        "monthly_sales": monthly,
        "category_sales": category,
        "top_products": top_products,
        "city_sales": city,
        "gender_sales": gender,
        "age_group_sales": age_group,
        "rfm_segments": rfm_segments,
        "user_clusters_summary": cluster_summary,
        "sales_cube": build_sales_cube(cleaned),
    }
    for name, table in api_tables.items():
        save_table_json(table, API_DIR / f"{name}.json")

    save_json(summary, API_DIR / "summary.json")
    save_json(insights, API_DIR / "insights.json")
    save_json(build_dimension_options(cleaned, rfm_users, cluster_summary), API_DIR / "dimension_options.json")
    save_json(build_manifest(summary), API_DIR / "manifest.json")


# =========================
# 8. 洞察与报告
# =========================
def generate_insights(summary: Dict[str, object], category: pd.DataFrame, city: pd.DataFrame, segments: pd.DataFrame, clusters: pd.DataFrame) -> List[Dict[str, str]]:
    top_category = category.iloc[0]
    top_city = city.iloc[0]
    top_segment = segments.iloc[0]
    top_cluster = clusters.iloc[0]
    return [
        {
            "title": "核心经营规模",
            "value": money(summary["total_sales"]),
            "description": f"数据周期覆盖 {summary['date_start']} 至 {summary['date_end']}，累计 {summary['transaction_records']:,} 条交易记录。",
        },
        {
            "title": "销售额最高品类",
            "value": str(top_category[COL_CATEGORY]),
            "description": f"该品类贡献 {money(top_category['销售额'])}，占整体销售额 {percent(top_category['销售额占比'])}。",
        },
        {
            "title": "重点城市市场",
            "value": str(top_city[COL_CITY]),
            "description": f"该城市销售额为 {money(top_city['销售额'])}，人均消费 {money(top_city['人均消费'])}。",
        },
        {
            "title": "最高价值用户分层",
            "value": str(top_segment["用户分层"]),
            "description": f"该分层贡献 {money(top_segment['销售贡献'])}，建议进行会员权益、专属优惠和复购激励。",
        },
        {
            "title": "核心画像客群",
            "value": str(top_cluster["客群名称"]),
            "description": f"该客群平均消费 {money(top_cluster['平均总消费'])}，代表偏好品类为 {top_cluster['代表偏好品类']}。",
        },
    ]


def generate_report(
    summary: Dict[str, object],
    monthly: pd.DataFrame,
    category: pd.DataFrame,
    top_products: pd.DataFrame,
    city: pd.DataFrame,
    gender: pd.DataFrame,
    age_group: pd.DataFrame,
    segments: pd.DataFrame,
    clusters: pd.DataFrame,
    insights: List[Dict[str, str]],
) -> None:
    best_month = monthly.sort_values("销售额", ascending=False).iloc[0]
    best_product = top_products.iloc[0]
    best_gender = gender.sort_values("人均消费", ascending=False).iloc[0]
    best_age = age_group.sort_values("人均消费", ascending=False).iloc[0]

    lines = [
        "# 实验16-综合实验-数据可视化分析展示系统分析报告",
        "",
        "## 一、项目背景与目标",
        "",
        "本项目面向电商交易明细数据，构建从数据读取、数据清洗、统计分析、用户画像、用户分层到可视化展示的完整分析流程。系统以交易记录为基础，分析平台整体销售表现、商品结构、城市消费差异和用户消费特征，并通过 RFM 与用户聚类形成可解释的运营分群。",
        "",
        "## 二、数据集说明",
        "",
        f"- 数据文件：`data/ecommerce_data.csv`",
        f"- 数据周期：{summary['date_start']} 至 {summary['date_end']}",
        f"- 清洗后交易记录数：{summary['transaction_records']:,}",
        f"- 用户数：{summary['user_count']:,}",
        f"- 商品数：{summary['product_count']:,}",
        f"- 商品类别数：{summary['category_count']:,}",
        f"- 覆盖城市数：{summary['city_count']:,}",
        "",
        "核心字段包括用户ID、用户姓名、商品ID、商品名称、商品类别、单价、购买时间、购买数量、消费金额、用户城市、用户性别和用户年龄。",
        "",
        "## 三、数据预处理",
        "",
        "数据预处理阶段完成字段完整性校验、重复记录清理、数值字段转换、购买时间解析、异常值过滤和金额一致性检查，并进一步构造月份、季度、星期、小时、年龄段和价格带等分析字段。",
        "",
        f"- 删除重复记录：{summary['quality']['duplicate_rows_removed']} 条",
        f"- 关键字段缺失剔除：{summary['quality']['rows_removed_for_missing_key_fields']} 条",
        f"- 异常取值剔除：{summary['quality']['rows_removed_for_abnormal_values']} 条",
        f"- 金额一致性异常记录：{summary['quality']['amount_check_bad_rows']} 条",
        "",
        "## 四、销售分析结果",
        "",
        f"系统累计销售额为 **{money(summary['total_sales'])}**，总购买数量为 **{summary['total_quantity']:,}**，平均单条交易金额为 **{money(summary['average_transaction_amount'])}**，人均消费为 **{money(summary['average_user_spend'])}**。",
        "",
        f"销售额最高的月份为 **{best_month['月份']}**，当月销售额为 **{money(best_month['销售额'])}**，活跃用户数为 **{int(best_month['活跃用户数']):,}**。",
        "",
        f"销售额最高的商品类别为 **{category.iloc[0][COL_CATEGORY]}**，贡献销售额 **{money(category.iloc[0]['销售额'])}**，销售额占比 **{percent(category.iloc[0]['销售额占比'])}**。",
        "",
        f"热销商品榜首为 **{best_product[COL_PRODUCT_NAME]}**，所属类别为 **{best_product[COL_CATEGORY]}**，贡献销售额 **{money(best_product['销售额'])}**。",
        "",
        f"销售额最高的城市为 **{city.iloc[0][COL_CITY]}**，销售额 **{money(city.iloc[0]['销售额'])}**，人均消费 **{money(city.iloc[0]['人均消费'])}**。",
        "",
        "## 五、用户属性画像",
        "",
        f"从性别维度看，人均消费较高的群体为 **{best_gender[COL_GENDER]}**，人均消费 **{money(best_gender['人均消费'])}**。",
        "",
        f"从年龄维度看，人均消费较高的年龄段为 **{best_age['年龄段']}**，人均消费 **{money(best_age['人均消费'])}**。",
        "",
        "## 六、RFM 用户价值分层",
        "",
        "RFM 分析使用最近消费间隔、交易记录数和总消费金额衡量用户价值。最近消费越近、交易越频繁、消费金额越高，用户价值越高。",
        "",
        markdown_table(segments),
        "",
        "## 七、用户聚类画像",
        "",
        "系统选取总消费金额、交易记录数、总购买数量、平均单次消费金额、购买品类数、最近消费间隔和购买月份数作为聚类特征，形成可运营解释的用户群体。",
        "",
        markdown_table(clusters[["客群名称", "用户数", "平均总消费", "平均交易记录数", "平均客单价", "代表偏好品类"]]),
        "",
        "## 八、运营洞察与建议",
        "",
    ]
    for item in insights:
        lines.extend([f"### {item['title']}：{item['value']}", "", item["description"], ""])
    lines.extend(
        [
            "## 九、总结",
            "",
            "本项目完成了电商交易数据的清洗、聚合分析、用户画像、RFM 分层、用户聚类和前端可视化展示。分析结果能够帮助运营人员识别核心品类、重点城市、高价值用户和不同用户群体特征，为商品运营、会员分层、城市营销和精准触达提供数据依据。",
            "",
        ]
    )
    (REPORT_DIR / "分析报告.md").write_text("\n".join(lines), encoding="utf-8")


# =========================
# 9. 主流程
# =========================
def main() -> None:
    reset_outputs()
    raw = load_data()
    cleaned, quality = clean_data(raw)
    cleaned.to_csv(DATA_DIR / "ecommerce_cleaned.csv", index=False, encoding="utf-8-sig")

    quality_df = pd.DataFrame(
        [
            {
                "字段名": col,
                "原始缺失数": int(raw[col].isna().sum()) if col in raw.columns else 0,
                "原始唯一值数": int(raw[col].nunique(dropna=False)) if col in raw.columns else 0,
                "原始类型": str(raw[col].dtype) if col in raw.columns else "",
            }
            for col in raw.columns
        ]
    )
    quality_df.to_csv(REPORT_DIR / "data_quality_report.csv", index=False, encoding="utf-8-sig")

    summary = build_summary(cleaned, quality)
    monthly = analyze_monthly_sales(cleaned)
    category = analyze_category_sales(cleaned)
    top_products = analyze_top_products(cleaned)
    city = analyze_city_sales(cleaned)
    gender = analyze_group_sales(cleaned, COL_GENDER)
    age_group = analyze_group_sales(cleaned, "年龄段")

    user_profile = build_user_profile(cleaned)
    rfm_users, rfm_segments = analyze_rfm(user_profile)
    user_clusters, cluster_summary = cluster_users(user_profile)
    insights = generate_insights(summary, category, city, rfm_segments, cluster_summary)

    user_profile.to_csv(DATA_DIR / "user_profile.csv", index=False, encoding="utf-8-sig")
    rfm_users.to_csv(DATA_DIR / "rfm_users.csv", index=False, encoding="utf-8-sig")
    user_clusters.to_csv(DATA_DIR / "user_clusters.csv", index=False, encoding="utf-8-sig")

    tables = {
        "monthly_sales": monthly,
        "category_sales": category,
        "top_products": top_products,
        "city_sales": city,
        "gender_sales": gender,
        "age_group_sales": age_group,
        "rfm_segments": rfm_segments,
        "user_clusters_summary": cluster_summary,
    }
    for name, table in tables.items():
        table.to_csv(REPORT_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
        save_table_json(table, REPORT_DIR / f"{name}.json")

    save_json(summary, REPORT_DIR / "summary.json")
    save_json(insights, REPORT_DIR / "insights.json")
    save_json(user_profile.head(20).to_dict(orient="records"), REPORT_DIR / "user_profile_sample.json")

    write_api_outputs(summary, cleaned, monthly, category, top_products, city, gender, age_group, rfm_users, rfm_segments, cluster_summary, insights)

    plot_monthly_sales(monthly)
    plot_category_sales(category)
    plot_top_products(top_products)
    plot_city_sales(city)
    plot_group_sales(gender, age_group)
    plot_rfm(rfm_segments)
    plot_user_clusters(user_clusters, cluster_summary)

    generate_report(summary, monthly, category, top_products, city, gender, age_group, rfm_segments, cluster_summary, insights)
    print("实验16数据可视化分析展示系统运行完成，结果已生成到 outputs/ 目录。")


if __name__ == "__main__":
    main()
