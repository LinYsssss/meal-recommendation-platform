# 餐饮平台实时数据处理与智能推荐系统

面向餐饮评分数据的大数据处理与推荐分析课程项目，包含实时数据采集、流式清洗、Hive 数据仓库、Spark 分析、多模型推荐和 Flask Web 展示。

## 技术栈

Python、Kafka、PyFlink、Hive、HDFS、PySpark、Spark MLlib、Pandas、scikit-learn、PyTorch、Flask、MySQL。

## 主要模块

- `flink/`：Kafka 数据生产、Flink 实时清洗、状态去重、时间窗口统计和清洗结果写入。
- `spark/`：Spark ALS、内容推荐、PyTorch 矩阵分解、推荐评估和分析结果生成。
- `backend/`：Flask REST API 和数据库访问模块。
- `frontend/`：订餐人、商家和管理员数据展示页面。
- `sql/`：数据库与 Hive 表结构脚本。
- `data/`：输入数据和项目运行输出。

## 项目规模

当前输出结果包含 38,384 条有效评分记录、5,130 名用户和 1,685 道菜品。推荐模型统一计算 RMSE、MAE、Coverage 和 NDCG@K 等指标。

## 说明

项目为课程设计实践，运行前请根据本地环境配置 Kafka、Flink、Hive、Spark 和 MySQL 等依赖。数据库连接信息支持通过环境变量覆盖，建议不要将真实密码写入代码或提交到仓库。
