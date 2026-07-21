"""
基于 PyTorch 的深度推荐模型（矩阵分解 + 偏置项）
使用 PyTorch 框架开发推荐模型并输出评价指标，
作为与 ALS、sklearn 内容推荐进行对比的“其他深度学习模型”。

模型结构（带偏置的矩阵分解，是 NeuMF/深度推荐的基础形态）：
    预测评分 = 全局偏置 + 用户偏置 + 菜品偏置 + <用户隐向量, 菜品隐向量>
用 MSE 损失 + Adam 优化器在 (user_index, meal_index, Rating) 上训练。
冷启动：训练中未出现的用户/菜品没有专属隐向量，回退到“全局偏置+菜品偏置”的热门排序。
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import torch
    from torch import nn
    _TORCH_AVAILABLE = True
except ImportError:  # 允许在未安装 torch 的环境导入本模块而不报错（编排脚本会据此跳过）。
    _TORCH_AVAILABLE = False


class MatrixFactorization(nn.Module if _TORCH_AVAILABLE else object):
    """带偏置项的矩阵分解评分预测模型。"""

    def __init__(self, n_users: int, n_items: int, n_factors: int = 32):
        super().__init__()
        self.user_factors = nn.Embedding(n_users, n_factors)
        self.item_factors = nn.Embedding(n_items, n_factors)
        self.user_bias = nn.Embedding(n_users, 1)
        self.item_bias = nn.Embedding(n_items, 1)
        self.global_bias = nn.Parameter(torch.zeros(1))
        # 小幅随机初始化，避免初始预测全部相同。
        nn.init.normal_(self.user_factors.weight, std=0.05)
        nn.init.normal_(self.item_factors.weight, std=0.05)
        nn.init.zeros_(self.user_bias.weight)
        nn.init.zeros_(self.item_bias.weight)

    def forward(self, users, items):
        dot = (self.user_factors(users) * self.item_factors(items)).sum(dim=1)
        return dot + self.user_bias(users).squeeze(1) + self.item_bias(items).squeeze(1) + self.global_bias


def _train_model(train: pd.DataFrame, n_users: int, n_items: int, epochs: int = 40, lr: float = 0.01, n_factors: int = 24, weight_decay: float = 0.004):
    """在训练集上训练矩阵分解模型并返回训练好的模型。

    数据非常稀疏（人均评分很少），因此用较小隐向量维度 + 较强 L2 正则，
    让模型主要依赖全局/用户/菜品偏置项，避免背下训练集导致测试集泛化差。
    """
    torch.manual_seed(20260615)
    model = MatrixFactorization(n_users, n_items, n_factors)
    # 用训练集平均分初始化全局偏置，模型只需学习相对偏差，收敛更稳也更不易过拟合。
    with torch.no_grad():
        model.global_bias.fill_(float(train["Rating"].mean()))
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    loss_fn = nn.MSELoss()

    users = torch.tensor(train["user_index"].to_numpy(), dtype=torch.long)
    items = torch.tensor(train["meal_index"].to_numpy(), dtype=torch.long)
    ratings = torch.tensor(train["Rating"].to_numpy(), dtype=torch.float32)

    n = len(train)
    batch_size = 2048
    model.train()
    for epoch in range(epochs):
        perm = torch.randperm(n)
        total = 0.0
        for start in range(0, n, batch_size):
            idx = perm[start:start + batch_size]
            optimizer.zero_grad()
            pred = model(users[idx], items[idx])
            loss = loss_fn(pred, ratings[idx])
            loss.backward()
            optimizer.step()
            total += loss.item() * len(idx)
        if (epoch + 1) % 5 == 0:
            print(f"  epoch {epoch + 1}/{epochs} train_mse={total / n:.4f}")
    return model


def run_deep_recommender(clean: pd.DataFrame, meals: pd.DataFrame, top_n: int = 10, seed: int = 20260615) -> tuple[pd.DataFrame, dict]:
    """训练 PyTorch 矩阵分解模型，输出推荐结果与评价指标(Coverage/RMSE/MAE/NDCG@10)。"""
    if not _TORCH_AVAILABLE:
        raise RuntimeError("未安装 PyTorch，无法运行深度推荐模型。请先 pip install torch。")

    from content_recommender import _ndcg_at_k  # 复用统一的 NDCG 计算，保证与其他模型口径一致。

    n_users = int(clean["user_index"].max()) + 1
    n_items = int(clean["meal_index"].max()) + 1

    shuffled = clean.sample(frac=1.0, random_state=seed).reset_index(drop=True)
    split = int(len(shuffled) * 0.8)
    train, test = shuffled.iloc[:split], shuffled.iloc[split:]

    model = _train_model(train, n_users, n_items)
    model.eval()

    # 在测试集上预测评分，计算 RMSE/MAE。
    with torch.no_grad():
        tu = torch.tensor(test["user_index"].to_numpy(), dtype=torch.long)
        ti = torch.tensor(test["meal_index"].to_numpy(), dtype=torch.long)
        pred = model(tu, ti).clamp(1.0, 5.0).numpy()
    actual = test["Rating"].to_numpy(dtype=np.float32)
    rmse = float(np.sqrt(np.mean((pred - actual) ** 2)))
    mae = float(np.mean(np.abs(pred - actual)))

    # 取出训练好的嵌入与偏置，向量化地为每个用户对全部菜品打分。
    with torch.no_grad():
        uf = model.user_factors.weight.numpy()
        if_ = model.item_factors.weight.numpy()
        ub = model.user_bias.weight.numpy().ravel()
        ib = model.item_bias.weight.numpy().ravel()
        gb = float(model.global_bias.item())
    score_matrix = uf @ if_.T + ub[:, None] + ib[None, :] + gb  # (n_users, n_items)

    meal_index_to_id = clean.drop_duplicates("meal_index").set_index("meal_index")["MealID"].to_dict()
    meal_info = meals.set_index("MealID")
    rated_by_user_idx = clean.groupby("user_index")["meal_index"].apply(set).to_dict()
    uid_of_index = clean.drop_duplicates("user_index").set_index("user_index")["UserID"].to_dict()
    popular_idx = clean.groupby("meal_index")["Rating"].count().sort_values(ascending=False).index.tolist()

    def _build_recs(for_user_indices) -> pd.DataFrame:
        rows: list[dict] = []
        for u_idx in for_user_indices:
            rated = rated_by_user_idx.get(u_idx, set())
            order = np.argsort(-score_matrix[u_idx])
            user_rows: list[dict] = []
            for m_idx in order:
                if len(user_rows) >= top_n:
                    break
                if m_idx in rated:
                    continue
                meal_id = meal_index_to_id.get(int(m_idx))
                if meal_id is None or meal_id not in meal_info.index:
                    continue
                info = meal_info.loc[meal_id]
                user_rows.append({
                    "UserID": uid_of_index.get(u_idx, str(u_idx)),
                    "MealID": meal_id,
                    "meal_name": info["meal_name"],
                    "category": info["category"],
                    "cuisine": info["cuisine"],
                    "rank_no": len(user_rows) + 1,
                    "recommend_score": round(float(score_matrix[u_idx, m_idx]), 4),
                    "reason": "PyTorch 矩阵分解预测您对该菜品评分较高",
                    "algorithm": "pytorch_mf",
                })
            rows.extend(user_rows)
        return pd.DataFrame(rows)

    # 仅用训练集出现过的用户评估 覆盖率 / NDCG（与其它模型同一套口径）。
    train_user_indices = train["user_index"].unique().tolist()
    eval_recs = _build_recs(train_user_indices)
    coverage = eval_recs["MealID"].nunique() / n_items if not eval_recs.empty else 0.0
    ndcg = _ndcg_at_k(
        eval_recs.merge(clean[["user_index", "UserID"]].drop_duplicates(), on="UserID", how="left"),
        test, k=10,
    )

    metrics = {
        "model": "pytorch_mf",
        "Coverage": round(coverage, 4),
        "RMSE": round(rmse, 4),
        "MAE": round(mae, 4),
        "NDCG@10": round(ndcg, 4),
    }

    full_recs = _build_recs(list(rated_by_user_idx.keys()))
    return full_recs, metrics


def main() -> None:
    """命令行入口：训练 PyTorch 推荐模型并打印指标。"""
    from analysis_core import build_meals, clean_reviews, load_reviews

    parser = argparse.ArgumentParser(description="基于 PyTorch 的矩阵分解推荐模型与评价")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json")
    parser.add_argument("--output", default="data/output")
    parser.add_argument("--top-n", type=int, default=10)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    raw_path = root / args.raw if not Path(args.raw).is_absolute() else Path(args.raw)
    output_dir = root / args.output if not Path(args.output).is_absolute() else Path(args.output)

    clean = clean_reviews(load_reviews(raw_path))
    meals = build_meals(clean)
    recs, metrics = run_deep_recommender(clean, meals, top_n=args.top_n)

    output_dir.mkdir(parents=True, exist_ok=True)
    recs.to_csv(output_dir / "deep_recommend_result.csv", index=False, encoding="utf-8-sig")
    print("PyTorch 深度推荐模型 指标：")
    for key, value in metrics.items():
        print(f"  {key}: {value}")
    print(f"推荐结果已写入: {output_dir / 'deep_recommend_result.csv'} ({len(recs)} 行)")


if __name__ == "__main__":
    main()
