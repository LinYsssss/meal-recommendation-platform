from __future__ import annotations

import sys
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import config
from backend.db import connect, one, rows, table_exists
FRONTEND_DIR = ROOT_DIR / "frontend"

# 管理员演示账号
ADMIN_ACCOUNT = "admin"
ADMIN_PASSWORD = "admin123"


def create_app() -> Flask:
    """创建并配置 Flask 应用，统一承载前端静态页面和后端数据接口。"""
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    CORS(app)

    def ensure_db() -> None:
        """确认虚拟机 MySQL 中已经写入核心分析结果。"""
        with connect() as conn:
            if not table_exists(conn, "overview_statistics"):
                raise RuntimeError(
                    "MySQL 尚无分析结果，请先在虚拟机运行 scripts/run_vm_pipeline.sh"
                )

    # ---------------- 页面与基础接口 ----------------

    @app.route("/")
    def index():
        """返回登录首页（三方角色入口）。"""
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.route("/api/health")
    def health():
        """检查 Web 服务和核心结果表是否可用。"""
        with connect() as conn:
            ok = table_exists(conn, "overview_statistics")
        payload = {
            "status": "ok" if ok else "waiting",
            "database": "mysql",
            "ready": ok,
        }
        return jsonify(payload), 200 if ok else 503

    @app.route("/api/login", methods=["POST"])
    def login():
        """三方角色登录：订餐人/商家校验身份是否存在，管理员校验账号密码。"""
        ensure_db()
        payload = request.get_json(silent=True) or {}
        role = (payload.get("role") or "").strip()
        account = (payload.get("account") or "").strip()
        password = (payload.get("password") or "").strip()

        with connect() as conn:
            if role == "diner":
                hit = one(conn, "SELECT UserID FROM user_activity WHERE UserID=?", (account,))
                if not hit:
                    return jsonify({"ok": False, "message": "订餐人 ID 不存在，请从列表中选择有效用户"}), 401
                return jsonify({"ok": True, "role": role, "account": account, "name": account})
            if role == "merchant":
                hit = one(conn, "SELECT merchant_id, merchant_name FROM meals WHERE merchant_id=? LIMIT 1", (account,))
                if not hit:
                    return jsonify({"ok": False, "message": "商家编号不存在，请从列表中选择"}), 401
                return jsonify({"ok": True, "role": role, "account": account, "name": hit["merchant_name"]})
            if role == "admin":
                if account == ADMIN_ACCOUNT and password == ADMIN_PASSWORD:
                    return jsonify({"ok": True, "role": role, "account": account, "name": "系统管理员"})
                return jsonify({"ok": False, "message": "管理员账号或密码错误（演示账号 admin/admin123）"}), 401
        return jsonify({"ok": False, "message": "未知角色"}), 400

    # ---------------- 通用统计接口 ----------------

    @app.route("/api/overview")
    def overview():
        """返回评分数、用户数、菜品数、省份数、平均分和稀疏度等总览指标。"""
        ensure_db()
        with connect() as conn:
            metrics = rows(conn, "SELECT metric, value, description FROM overview_statistics")
        return jsonify({"items": metrics})

    @app.route("/api/rating-distribution")
    def rating_distribution():
        """返回不同星级对应的评分数量，供评分分布柱状图使用。"""
        ensure_db()
        with connect() as conn:
            data = rows(conn, "SELECT Rating AS rating, count FROM rating_distribution ORDER BY Rating")
        return jsonify({"items": data})

    @app.route("/api/category-stats")
    def category_stats():
        """返回各菜品类别的均分、评分量、菜品数和用户数。"""
        ensure_db()
        with connect() as conn:
            data = rows(conn, "SELECT category, ROUND(avg_rating, 4) AS avg_rating, rating_count, meal_count, user_count FROM category_statistics ORDER BY rating_count DESC")
        return jsonify({"items": data})

    @app.route("/api/provinces")
    def provinces():
        """返回购买省份统计（订单量、用户数、均分、客单价、占比）。"""
        ensure_db()
        with connect() as conn:
            data = rows(conn, "SELECT province, order_count, user_count, avg_rating, avg_amount, share_pct FROM province_statistics ORDER BY order_count DESC")
        return jsonify({"items": data})

    @app.route("/api/feature-analysis")
    def feature_analysis():
        """返回关键特征（购买省份/客单价/评分）的众数、中位数、标准差与分析结论。"""
        ensure_db()
        with connect() as conn:
            if not table_exists(conn, "feature_analysis"):
                return jsonify({"items": []})
            data = rows(conn, "SELECT feature, mode, median, std, summary, conclusion FROM feature_analysis")
        return jsonify({"items": data})

    @app.route("/api/timeseries")
    def timeseries():
        """按天返回订单量、平均评分和销售额(GMV)，支持按商家过滤，用于随时间累计变化的可视化。"""
        ensure_db()
        merchant_id = request.args.get("merchant_id")
        with connect() as conn:
            if merchant_id:
                data = rows(conn, """
                    SELECT r.rating_date AS period,
                           COUNT(*) AS orders,
                           ROUND(AVG(r.Rating), 3) AS avg_rating,
                           ROUND(SUM(r.amount), 2) AS gmv
                    FROM ratings_clean r JOIN meals m ON r.MealID = m.MealID
                    WHERE m.merchant_id = ? AND r.rating_date IS NOT NULL AND r.rating_date != ''
                    GROUP BY period ORDER BY period
                """, (merchant_id,))
            else:
                data = rows(conn, """
                    SELECT rating_date AS period,
                           COUNT(*) AS orders,
                           ROUND(AVG(Rating), 3) AS avg_rating,
                           ROUND(SUM(amount), 2) AS gmv
                    FROM ratings_clean
                    WHERE rating_date IS NOT NULL AND rating_date != ''
                    GROUP BY period ORDER BY period
                """)
        return jsonify({"items": data})

    @app.route("/api/top-meals")
    def top_meals():
        """返回按加权得分排序的热门菜品列表。"""
        ensure_db()
        limit = min(int(request.args.get("limit", 20)), 100)
        with connect() as conn:
            data = rows(conn, """
                SELECT rank_no, MealID, meal_name, category, ROUND(avg_rating, 4) AS avg_rating,
                       rating_count, ROUND(weighted_score, 4) AS weighted_score
                FROM meal_rank ORDER BY rank_no LIMIT ?
            """, (limit,))
        return jsonify({"items": data})

    @app.route("/api/users")
    def users():
        """返回活跃用户列表，供订餐人登录下拉框选择。"""
        ensure_db()
        limit = min(int(request.args.get("limit", 50)), 500)
        with connect() as conn:
            data = rows(conn, "SELECT UserID, rating_count, ROUND(avg_rating, 4) AS avg_rating, last_rating_time FROM user_activity ORDER BY rating_count DESC LIMIT ?", (limit,))
        return jsonify({"items": data})

    @app.route("/api/search-meals")
    def search_meals():
        """按照菜品名称、类别或菜品编号进行模糊搜索。"""
        ensure_db()
        keyword = f"%{request.args.get('q', '').strip()}%"
        with connect() as conn:
            data = rows(conn, """
                SELECT MealID, meal_name, category, cuisine, merchant_name, avg_rating, rating_count
                FROM meals
                WHERE meal_name LIKE ? OR category LIKE ? OR MealID LIKE ?
                ORDER BY rating_count DESC LIMIT 30
            """, (keyword, keyword, keyword))
        return jsonify({"items": data})

    # ---------------- 订餐人接口 ----------------

    @app.route("/api/recommendations")
    def recommendations():
        """返回指定用户的偏好标签，以及混合/基于用户/基于菜品/内容/深度多种推荐结果与模型对比。"""
        ensure_db()
        limit = min(int(request.args.get("limit", 10)), 50)
        user_id = request.args.get("user_id")
        with connect() as conn:
            if not user_id:
                first = one(conn, "SELECT UserID FROM user_activity ORDER BY rating_count DESC LIMIT 1")
                user_id = first["UserID"] if first else ""

            def recs_from(table: str) -> list:
                if not table_exists(conn, table):
                    return []
                return rows(conn, f"""
                    SELECT rank_no, MealID, meal_name, category, ROUND(recommend_score, 4) AS recommend_score, reason, algorithm
                    FROM {table} WHERE UserID=? ORDER BY rank_no LIMIT ?
                """, (user_id, limit))

            hybrid = recs_from("recommend_result")
            user_based = recs_from("user_based_recommend_result")
            item_based = recs_from("item_based_recommend_result")
            content_based = recs_from("content_recommend_result")
            deep_based = recs_from("deep_recommend_result")
            prefs = rows(conn, "SELECT category, rating_count, ROUND(avg_rating, 4) AS avg_rating, ROUND(preference_score, 4) AS preference_score FROM user_preference WHERE UserID=? ORDER BY preference_score DESC LIMIT 5", (user_id,))
            comparison = rows(conn, "SELECT * FROM model_comparison") if table_exists(conn, "model_comparison") else []
        return jsonify({
            "user_id": user_id,
            "preferences": prefs,
            "items": hybrid,
            "user_based": user_based,
            "item_based": item_based,
            "content_based": content_based,
            "deep_based": deep_based,
            "model_comparison": comparison,
        })

    @app.route("/api/diner/profile")
    def diner_profile():
        """返回订餐人的统计概况与最近评分历史。"""
        ensure_db()
        user_id = request.args.get("user_id", "")
        with connect() as conn:
            summary = one(conn, """
                SELECT COUNT(*) AS order_count, ROUND(AVG(Rating), 3) AS avg_rating,
                       ROUND(AVG(amount), 2) AS avg_amount, ROUND(SUM(amount), 2) AS total_amount
                FROM ratings_clean WHERE UserID=?
            """, (user_id,))
            province = one(conn, "SELECT province, COUNT(*) c FROM ratings_clean WHERE UserID=? GROUP BY province ORDER BY c DESC LIMIT 1", (user_id,))
            history = rows(conn, """
                SELECT r.MealID, m.meal_name, m.category, m.merchant_name, r.Rating, r.amount, r.rating_date
                FROM ratings_clean r LEFT JOIN meals m ON r.MealID = m.MealID
                WHERE r.UserID=? ORDER BY r.ReviewTime DESC LIMIT 50
            """, (user_id,))
        return jsonify({
            "user_id": user_id,
            "summary": summary or {},
            "province": province["province"] if province else "",
            "history": history,
        })

    # ---------------- 商家接口 ----------------

    @app.route("/api/merchants")
    def merchants():
        """返回商家列表（编号、名称、菜品数、订单数），供商家登录选择。"""
        ensure_db()
        with connect() as conn:
            data = rows(conn, """
                SELECT merchant_id, merchant_name, COUNT(*) AS meal_count, SUM(rating_count) AS order_count
                FROM meals GROUP BY merchant_id, merchant_name ORDER BY order_count DESC
            """)
        return jsonify({"items": data})

    @app.route("/api/merchant/summary")
    def merchant_summary():
        """返回某商家的经营概况：菜品数、订单数、均分、客单价、GMV、好评率。"""
        ensure_db()
        merchant_id = request.args.get("merchant_id", "")
        with connect() as conn:
            name_row = one(conn, "SELECT merchant_name FROM meals WHERE merchant_id=? LIMIT 1", (merchant_id,))
            summary = one(conn, """
                SELECT COUNT(DISTINCT m.MealID) AS meal_count,
                       COUNT(*) AS order_count,
                       ROUND(AVG(r.Rating), 3) AS avg_rating,
                       ROUND(AVG(r.amount), 2) AS avg_amount,
                       ROUND(SUM(r.amount), 2) AS gmv,
                       ROUND(SUM(CASE WHEN r.Rating >= 4 THEN 1 ELSE 0 END) * 1.0 / COUNT(*), 4) AS good_rate
                FROM ratings_clean r JOIN meals m ON r.MealID = m.MealID
                WHERE m.merchant_id=?
            """, (merchant_id,))
        return jsonify({
            "merchant_id": merchant_id,
            "merchant_name": name_row["merchant_name"] if name_row else merchant_id,
            "summary": summary or {},
        })

    @app.route("/api/merchant/meals")
    def merchant_meals():
        """返回某商家旗下菜品及其订单量、均分、客单价。"""
        ensure_db()
        merchant_id = request.args.get("merchant_id", "")
        with connect() as conn:
            data = rows(conn, """
                SELECT m.MealID, m.meal_name, m.category, m.cuisine,
                       COUNT(*) AS order_count, ROUND(AVG(r.Rating), 3) AS avg_rating, ROUND(AVG(r.amount), 2) AS avg_amount
                FROM ratings_clean r JOIN meals m ON r.MealID = m.MealID
                WHERE m.merchant_id=? GROUP BY m.MealID, m.meal_name, m.category, m.cuisine
                ORDER BY order_count DESC LIMIT 50
            """, (merchant_id,))
        return jsonify({"items": data})

    @app.route("/api/merchant/province")
    def merchant_province():
        """返回某商家订单的省份分布。"""
        ensure_db()
        merchant_id = request.args.get("merchant_id", "")
        with connect() as conn:
            data = rows(conn, """
                SELECT r.province, COUNT(*) AS order_count, ROUND(AVG(r.Rating), 3) AS avg_rating
                FROM ratings_clean r JOIN meals m ON r.MealID = m.MealID
                WHERE m.merchant_id=? GROUP BY r.province ORDER BY order_count DESC
            """, (merchant_id,))
        return jsonify({"items": data})

    # ---------------- 管理员接口 ----------------

    @app.route("/api/model-comparison")
    def model_comparison():
        """返回多种推荐模型的评价指标对比表。"""
        ensure_db()
        with connect() as conn:
            if not table_exists(conn, "model_comparison"):
                return jsonify({"items": []})
            data = rows(conn, "SELECT * FROM model_comparison")
        return jsonify({"items": data})

    return app


app = create_app()

if __name__ == "__main__":
    # 调试模式会在源码修改后自动重载服务，适合课程设计开发阶段；正式部署应关闭 debug 并改用 WSGI。
    app.run(host=config.APP_HOST, port=config.APP_PORT, debug=True)
