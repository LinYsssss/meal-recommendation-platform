"""
Flink实时流处理作业（使用PyFlink）
1. 使用Flink实时API读取Kafka数据
2. 实现时间窗口统计
3. 异常数据过滤、去重
4. 实时输出统计结果到Kafka/Hive
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

from pyflink.common import WatermarkStrategy, Duration, Types
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common.typeinfo import TypeInformation
from pyflink.datastream import StreamExecutionEnvironment, RuntimeExecutionMode
from pyflink.datastream.connectors.kafka import (
    KafkaSource,
    KafkaOffsetsInitializer,
    KafkaSink,
    KafkaRecordSerializationSchema,
)
from pyflink.datastream.functions import MapFunction, FilterFunction, KeyedProcessFunction
from pyflink.datastream.state import ValueStateDescriptor


class RatingRecord:
    """评分记录数据类"""

    def __init__(
        self,
        user_id: str,
        meal_id: str,
        rating: float,
        review_time: str,
        review: str = "",
        source_line: int = 0,
    ):
        self.user_id = user_id
        self.meal_id = meal_id
        self.rating = rating
        self.review_time = review_time
        self.review = review
        self.source_line = source_line

    def to_dict(self) -> dict:
        return {
            "UserID": self.user_id,
            "MealID": self.meal_id,
            "Rating": self.rating,
            "ReviewTime": self.review_time,
            "Review": self.review,
            "source_line": self.source_line,
        }


class ParseJsonMap(MapFunction):
    """把 Kafka 中的 JSON 字符串解析为评分字典，解析失败时返回空值。"""

    def map(self, value: str) -> dict | None:
        try:
            data = json.loads(value)
            return data
        except json.JSONDecodeError:
            return None


class ValidateRatingFilter(FilterFunction):
    """
    数据验证过滤器 异常数据过滤
    """

    def filter(self, value: dict) -> bool:
        if value is None:
            return False

        # UserID、MealID 和 Rating 是后续分组、去重与统计不可缺少的字段。
        if not all(key in value for key in ["UserID", "MealID", "Rating"]):
            return False

        # 评分必须能转换为数值，并处于业务允许的 1 到 5 分范围。
        try:
            rating = float(value["Rating"])
            if rating < 1.0 or rating > 5.0:
                return False
        except (ValueError, TypeError):
            return False

        # 空用户或空菜品无法形成有效业务事件，因此直接过滤。
        if not value["UserID"] or not value["MealID"]:
            return False

        return True


class DeduplicateKeyedProcessFunction(KeyedProcessFunction):
    """
    去重处理函数
    去重工作
    使用状态存储已见过的记录
    """

    def __init__(self):
        self.seen_state = None

    def open(self, runtime_context):
        # ValueState 与当前 key 绑定，每个事件唯一键维护独立的“是否出现”标记。
        state_descriptor = ValueStateDescriptor("seen", Types.BOOLEAN())
        self.seen_state = runtime_context.get_state(state_descriptor)

    def process_element(self, value, ctx):
        # 首次出现时状态为空；重复事件再次到达时状态已经是 True。
        if self.seen_state.value() is None:
            # 第一次见到该 key 时更新状态并向下游输出。
            self.seen_state.update(True)
            yield value
        # 已出现的 key 不再 yield，相当于从数据流中丢弃重复事件。


class WindowStatisticsProcessFunction(KeyedProcessFunction):
    """
    窗口统计处理函数
    时间窗口统计
    """

    def __init__(self, window_size_sec: int = 30):
        self.window_size_sec = window_size_sec
        self.count_state = None
        self.sum_state = None
        self.timer_state = None

    def open(self, runtime_context):
        self.count_state = runtime_context.get_state(ValueStateDescriptor("count", Types.LONG()))
        self.sum_state = runtime_context.get_state(ValueStateDescriptor("sum", Types.DOUBLE()))
        self.timer_state = runtime_context.get_state(ValueStateDescriptor("timer", Types.LONG()))

    def process_element(self, value, ctx):
        # 从 Keyed State 读取当前菜品在本窗口内累计的记录数和评分总和。
        count = self.count_state.value() or 0
        total = self.sum_state.value() or 0.0

        # 把本次评分累加到状态中，等待窗口结束定时器统一输出。
        count += 1
        rating = float(value.get("Rating", 0))
        total += rating

        self.count_state.update(count)
        self.sum_state.update(total)

        # 首条事件到达时注册定时器，达到窗口结束时间后触发统计输出。
        current_timer = self.timer_state.value()
        if current_timer is None:
            # 同一 key 当前窗口只注册一次，避免重复触发。
            # 采用处理时间窗口：无需为事件分配时间戳/水位线即可稳定触发
            window_end = ctx.timer_service().current_processing_time() + self.window_size_sec * 1000
            ctx.timer_service().register_processing_time_timer(window_end)
            self.timer_state.update(window_end)

    def on_timer(self, timestamp, ctx):
        # 处理时间到达窗口结束点时触发，输出该窗口内的数量、总分和平均分。
        count = self.count_state.value() or 0
        total = self.sum_state.value() or 0.0

        if count > 0:
            avg_rating = total / count
            result = {
                "window_end": timestamp,
                "window_end_time": datetime.fromtimestamp(timestamp / 1000).isoformat(),
                "key": ctx.get_current_key(),
                "count": count,
                "sum": total,
                "avg_rating": round(avg_rating, 2),
            }
            yield result

        # 输出后清空状态，使下一个时间窗口重新累计。
        self.count_state.clear()
        self.sum_state.clear()
        self.timer_state.clear()


def create_flink_job(
    bootstrap_servers: str,
    input_topic: str,
    output_topic: str,
    stats_topic: str = "meal-ratings-stats",
    window_size_sec: int = 30,
    connector_jar: str | None = None,
) -> StreamExecutionEnvironment:
    """
    创建Flink流处理作业
    1. 使用Flink实时API读取Kafka
    2. 实现时间窗口统计（默认30秒）
    3. 异常数据过滤、去重
    4. 实时输出到Kafka
    """
    # StreamExecutionEnvironment 负责构建和调度整条实时处理拓扑。
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_runtime_mode(RuntimeExecutionMode.STREAMING)
    env.set_parallelism(2)  # 设置两个并行子任务，演示 Flink 的并行处理能力。
    if connector_jar:
        jar_uri = connector_jar if connector_jar.startswith("file:") else f"file://{connector_jar}"
        env.add_jars(jar_uri)

    # Kafka Source 从输入主题持续读取评分事件，并从最早偏移量开始消费演示数据。
    kafka_source = (
        KafkaSource.builder()
        .set_bootstrap_servers(bootstrap_servers)
        .set_topics(input_topic)
        .set_group_id("flink-meal-recommendation")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    # Watermark 容忍事件最多乱序 5 秒，并用于判断事件时间窗口何时可以关闭。
    watermark_strategy = WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_seconds(5))

    # 将 Kafka Source 接入执行环境，得到后续转换算子使用的原始字符串流。
    data_stream = env.from_source(kafka_source, watermark_strategy, "Kafka Source")

    # 第 1 步：解析 JSON；无法解析的消息会在校验阶段被过滤。
    parsed_stream = data_stream.map(ParseJsonMap(), output_type=Types.PICKLED_BYTE_ARRAY())

    # 第 2 步：过滤缺字段、评分越界等异常数据，完成实时质量控制。
    validated_stream = parsed_stream.filter(ValidateRatingFilter())

    # 第 3 步：用 UserID、MealID、ReviewTime 组成事件唯一键，通过状态完成去重。
    def create_dedup_key(record: dict) -> str:
        return f"{record['UserID']}:{record['MealID']}:{record.get('ReviewTime', '')}"

    deduplicated_stream = (
        validated_stream.key_by(create_dedup_key, key_type=Types.STRING())
        .process(DeduplicateKeyedProcessFunction())
    )

    # 第 4 步的统计键按 MealID 设计，使每个菜品拥有独立窗口状态。
    def meal_key(record: dict) -> str:
        return record["MealID"]

    # Kafka Sink 接收字符串，因此把字典重新序列化为 JSON。
    def to_json_string(record: dict) -> str:
        return json.dumps(record, ensure_ascii=False)

    # 清洗明细流：序列化后写到输出主题，供下游消费者写入 Hive。
    json_stream = deduplicated_stream.map(to_json_string, output_type=Types.STRING())
    cleaned_sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(bootstrap_servers)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(output_topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )
    json_stream.sink_to(cleaned_sink).name("Kafka Cleaned Sink")

    # 第 5 步：按 MealID 分组做时间窗口统计（count/sum/avg），实现“窗口统计并实时写回 Kafka”。
    # window_size_sec 默认 30 秒（满足模块1要求）；按需传入 60 可用于模块2的 60 秒窗口统计。
    stats_stream = (
        deduplicated_stream
        .key_by(meal_key, key_type=Types.STRING())
        .process(WindowStatisticsProcessFunction(window_size_sec))
        .map(to_json_string, output_type=Types.STRING())
    )
    stats_sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(bootstrap_servers)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(stats_topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )
    # 把窗口统计结果写回独立的统计主题，完成 Kafka → Flink(窗口统计) → Kafka 实时链路。
    stats_stream.sink_to(stats_sink).name("Kafka Stats Sink")

    return env


def main():
    parser = argparse.ArgumentParser(description="Flink实时流处理作业")
    parser.add_argument(
        "--bootstrap-servers",
        default="localhost:9092",
        help="Kafka服务器地址",
    )
    parser.add_argument(
        "--input-topic",
        default="meal-ratings",
        help="输入Kafka主题",
    )
    parser.add_argument(
        "--output-topic",
        default="meal-ratings-cleaned",
        help="清洗后明细输出的Kafka主题",
    )
    parser.add_argument(
        "--stats-topic",
        default="meal-ratings-stats",
        help="窗口统计结果输出的Kafka主题",
    )
    parser.add_argument(
        "--window-size",
        type=int,
        default=30,
        help="时间窗口大小(秒)，模块1用30、模块2用60",
    )
    parser.add_argument(
        "--connector-jar",
        default="",
        help="Flink Kafka Connector JAR 绝对路径",
    )

    args = parser.parse_args()

    print("[INFO] 启动Flink实时流处理作业...")
    print(f"[INFO] Kafka服务器: {args.bootstrap_servers}")
    print(f"[INFO] 输入主题: {args.input_topic}")
    print(f"[INFO] 清洗输出主题: {args.output_topic}")
    print(f"[INFO] 统计输出主题: {args.stats_topic}")
    print(f"[INFO] 窗口大小: {args.window_size}秒")

    # 根据命令行参数构建作业拓扑；只有调用 execute 后任务才会真正提交。
    env = create_flink_job(
        args.bootstrap_servers,
        args.input_topic,
        args.output_topic,
        stats_topic=args.stats_topic,
        window_size_sec=args.window_size,
        connector_jar=args.connector_jar or None,
    )

    # 作业名称会显示在 Flink Web UI 和日志中，便于运行时定位。
    env.execute("Meal Recommendation Flink Streaming Job")


if __name__ == "__main__":
    main()
