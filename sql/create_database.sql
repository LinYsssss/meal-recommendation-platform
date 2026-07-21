-- 创建虚拟机分析结果数据库。结果表由 Spark/Pandas 任务通过 SQLAlchemy 自动创建。
CREATE DATABASE IF NOT EXISTS meal_recommendation DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE meal_recommendation;
