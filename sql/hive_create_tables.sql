-- Hive 外部表建表脚本
-- 用于将 HDFS 上的原始数据映射为 Hive 表，供 Spark SQL/PySpark 读取

-- 1. 创建数据库
CREATE DATABASE IF NOT EXISTS meal_recommendation
COMMENT 'Meal recommendation system data warehouse'
LOCATION '/meal_recommendation/warehouse';

USE meal_recommendation;

-- 2. 原始评分数据外部表（JSON 格式）
DROP TABLE IF EXISTS raw_ratings;
CREATE EXTERNAL TABLE raw_ratings (
  UserID STRING COMMENT '用户 ID',
  MealID STRING COMMENT '菜品 ID',
  Rating DOUBLE COMMENT '评分',
  ReviewTime BIGINT COMMENT '评分时间戳',
  Review STRING COMMENT '评论文本',
  source_line INT COMMENT '来源行号'
)
ROW FORMAT SERDE 'org.apache.hive.hcatalog.data.JsonSerDe'
STORED AS TEXTFILE
LOCATION '/meal_recommendation/raw'
TBLPROPERTIES ('serialization.null.format'='');

-- 2b. Flink 实时清洗结果流式落地表（JSON 文本，供 kafka_to_hive.py 通过 LOAD DATA 写入）
-- Kafka(清洗主题) -> Kafka消费者 -> 本地暂存JSON -> LOAD DATA INTO 本表，实现“清洗去重后输出至 Hive”。
DROP TABLE IF EXISTS ratings_clean_stream;
CREATE TABLE ratings_clean_stream (
  UserID STRING COMMENT '用户 ID',
  MealID STRING COMMENT '菜品 ID',
  Rating DOUBLE COMMENT '评分',
  ReviewTime BIGINT COMMENT '评分时间戳',
  Review STRING COMMENT '评论文本',
  source_line INT COMMENT '来源行号'
)
ROW FORMAT SERDE 'org.apache.hive.hcatalog.data.JsonSerDe'
STORED AS TEXTFILE
TBLPROPERTIES ('serialization.null.format'='');

-- 3. 清洗后评分表（Parquet 格式，分区表）
DROP TABLE IF EXISTS ratings_clean;
CREATE EXTERNAL TABLE ratings_clean (
  UserID STRING,
  MealID STRING,
  Rating DOUBLE,
  ReviewTime BIGINT,
  Review STRING,
  rating_time TIMESTAMP,
  user_index INT,
  meal_index INT
)
PARTITIONED BY (rating_date STRING)
STORED AS PARQUET
LOCATION '/meal_recommendation/cleaned/ratings'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 4. 菜品维表
DROP TABLE IF EXISTS meals;
CREATE EXTERNAL TABLE meals (
  MealID STRING,
  meal_name STRING,
  category STRING,
  cuisine STRING,
  avg_rating DOUBLE,
  rating_count INT,
  first_seen TIMESTAMP,
  last_seen TIMESTAMP
)
STORED AS PARQUET
LOCATION '/meal_recommendation/dimension/meals'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 5. 用户活跃表
DROP TABLE IF EXISTS user_activity;
CREATE EXTERNAL TABLE user_activity (
  UserID STRING,
  rating_count INT,
  avg_rating DOUBLE,
  last_rating_time TIMESTAMP
)
STORED AS PARQUET
LOCATION '/meal_recommendation/aggregated/user_activity'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 6. 品类统计表
DROP TABLE IF EXISTS category_statistics;
CREATE EXTERNAL TABLE category_statistics (
  category STRING,
  avg_rating DOUBLE,
  rating_count INT,
  meal_count INT,
  user_count INT
)
STORED AS PARQUET
LOCATION '/meal_recommendation/aggregated/category_statistics'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 7. 推荐结果表
DROP TABLE IF EXISTS recommend_result;
CREATE EXTERNAL TABLE recommend_result (
  UserID STRING,
  MealID STRING,
  meal_name STRING,
  category STRING,
  cuisine STRING,
  rank_no INT,
  recommend_score DOUBLE,
  reason STRING,
  algorithm STRING
)
PARTITIONED BY (recommend_date STRING)
STORED AS PARQUET
LOCATION '/meal_recommendation/recommend/result'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 8. Spark ALS 推荐结果表
DROP TABLE IF EXISTS als_recommendations;
CREATE EXTERNAL TABLE als_recommendations (
  user_index INT,
  meal_index INT,
  als_score DOUBLE,
  UserID STRING,
  MealID STRING
)
STORED AS PARQUET
LOCATION '/meal_recommendation/spark/als_recommendations'
TBLPROPERTIES ('parquet.compression'='SNAPPY');

-- 9. 验证表是否创建成功
SHOW TABLES;

-- 10. 查看原始评分表结构
DESCRIBE FORMATTED raw_ratings;

-- 11. 查询原始数据样例（用于验证 JSON 解析是否正常）
SELECT UserID, MealID, Rating, ReviewTime
FROM raw_ratings
LIMIT 10;

-- 12. 查询清洗后数据样例
SELECT UserID, MealID, Rating, rating_date
FROM ratings_clean
LIMIT 10;

-- 13. 刷新分区（清洗后数据写入时需要）
-- 使用方式：数据处理完成后执行
-- MSCK REPAIR TABLE ratings_clean;
-- MSCK REPAIR TABLE recommend_result;
