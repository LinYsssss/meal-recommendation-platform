USE meal_recommendation;

-- 1. 系统总览指标
SELECT metric, value, description FROM overview_statistics;

-- 2. 评分统计学特征：均值、中位数、众数、标准差等
SELECT metric, value, description FROM rating_statistics;

-- 3. 热门菜品 Top 20
SELECT rank_no, MealID, meal_name, category, avg_rating, rating_count, weighted_score
FROM meal_rank
ORDER BY rank_no
LIMIT 20;

-- 4. 品类热度和评分
SELECT category, avg_rating, rating_count, meal_count, user_count
FROM category_statistics
ORDER BY rating_count DESC;

-- 5. 指定用户偏好
SELECT category, rating_count, avg_rating, preference_score
FROM user_preference
WHERE UserID = 'A2WOH395IHGS0T'
ORDER BY preference_score DESC;

-- 6. 指定用户混合推荐列表
SELECT rank_no, MealID, meal_name, category, cuisine, recommend_score, algorithm, reason
FROM recommend_result
WHERE UserID = 'A2WOH395IHGS0T'
ORDER BY rank_no;

-- 7. 指定用户基于用户偏好的推荐列表
SELECT rank_no, MealID, meal_name, category, recommend_score, algorithm, reason
FROM user_based_recommend_result
WHERE UserID = 'A2WOH395IHGS0T'
ORDER BY rank_no;

-- 8. 指定用户基于菜品相似的推荐列表
SELECT rank_no, MealID, meal_name, category, recommend_score, algorithm, reason
FROM item_based_recommend_result
WHERE UserID = 'A2WOH395IHGS0T'
ORDER BY rank_no;

-- 9. 指定菜品相似菜品
SELECT MealID, similar_meal_id, similar_meal_name, category, cuisine, rank_no, similarity_score
FROM meal_similarity
WHERE MealID = 'B0040HNZTW'
ORDER BY rank_no;
