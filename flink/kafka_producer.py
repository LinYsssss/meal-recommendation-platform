"""
Kafka生产者：模拟实时评分数据流
使用Kafka集群模拟实时数据传输
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Iterator

from kafka import KafkaProducer
from kafka.errors import KafkaError


def load_raw_data(raw_path: str | Path) -> Iterator[dict]:
    """读取原始 JSONL 评分数据，并兼容单行拼接多个 JSON 对象的情况。"""
    with open(raw_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                # raw_decode 会返回本次对象的结束位置，可以继续解析同一行中的下一个对象。
                decoder = json.JSONDecoder()
                idx = 0
                while idx < len(line):
                    while idx < len(line) and line[idx].isspace():
                        idx += 1
                    if idx >= len(line):
                        break
                    obj, next_idx = decoder.raw_decode(line, idx)
                    obj["source_line"] = line_no
                    yield obj
                    idx = next_idx
            except json.JSONDecodeError as e:
                print(f"[WARN] Line {line_no} JSON decode error: {e}")
                continue


def create_kafka_producer(bootstrap_servers: str = "localhost:9092") -> KafkaProducer:
    """创建带 JSON 序列化、可靠确认和压缩配置的 Kafka 生产者。"""
    return KafkaProducer(
        bootstrap_servers=bootstrap_servers,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        key_serializer=lambda k: k.encode("utf-8") if k else None,
        acks="all",  # 等待所有同步副本确认，降低 Broker 故障时的消息丢失风险。
        retries=3,
        compression_type="gzip",
        linger_ms=5,
        batch_size=32768,
    )


def send_stream_data(
    producer: KafkaProducer,
    topic: str,
    raw_path: str | Path,
    interval_ms: int = 100,
    total_duration_sec: int = 1800,
    batch_size: int = 10,
) -> tuple[int, int]:
    """
    模拟实时数据流发送到Kafka

    Args:
        producer: Kafka生产者实例
        topic: Kafka主题名
        raw_path: 原始数据文件路径
        interval_ms: 发送间隔(毫秒)
        total_duration_sec: 总发送时长(秒)，默认30分钟
        batch_size: 每批发送记录数

    Returns:
        (成功发送数, 失败数)
    """
    batch_size = max(int(batch_size), 1)
    interval_ms = max(int(interval_ms), 0)
    success_count = 0
    error_count = 0
    start_time = time.time()

    data_iter = load_raw_data(raw_path)
    batch = []

    no_time_limit = total_duration_sec <= 0
    duration_label = "不限时，读取完整JSON文件" if no_time_limit else f"{total_duration_sec}秒"
    print(f"[INFO] 开始向Kafka主题 '{topic}' 发送实时数据流...")
    print(f"[INFO] 发送参数: 间隔={interval_ms}ms, 批大小={batch_size}, 总时长={duration_label}")

    def send_batch(items: list[dict]) -> tuple[int, int]:
        """批量发送并统一等待确认，避免逐条同步等待拖慢完整链路。"""
        futures = []
        send_errors = 0
        for item in items:
            try:
                # 使用 UserID 作为消息键，使同一用户的记录进入同一分区并保持顺序。
                key = str(item.get("UserID", ""))
                futures.append(producer.send(topic, key=key, value=item))
            except KafkaError as e:
                print(f"[ERROR] 发送失败: {e}")
                send_errors += 1

        ok = 0
        wait_errors = send_errors
        for future in futures:
            try:
                future.get(timeout=10)
                ok += 1
            except KafkaError as e:
                print(f"[ERROR] 发送确认失败: {e}")
                wait_errors += 1
        return ok, wait_errors

    try:
        for record in data_iter:
            # total_duration_sec <= 0 表示不限时，直到原始 JSON 文件读取结束。
            if not no_time_limit and time.time() - start_time > total_duration_sec:
                print(f"[INFO] 已达到总时长 {total_duration_sec} 秒，停止发送")
                break

            batch.append(record)

            # 累积到指定批量后统一发送，兼顾吞吐量和演示实时性。
            if len(batch) >= batch_size:
                ok, errors = send_batch(batch)
                success_count += ok
                error_count += errors
                batch.clear()

                # 定期输出累计成功数、失败数和发送速率，便于观察运行状态。
                if success_count % 100 == 0:
                    elapsed = time.time() - start_time
                    rate = success_count / elapsed if elapsed > 0 else 0
                    print(f"[PROGRESS] 已发送 {success_count} 条, 失败 {error_count} 条, "
                          f"用时 {elapsed:.1f}s, 速率 {rate:.1f} 条/秒")

                # 主动休眠以模拟持续到达的实时评分，而不是瞬间发完离线数据。
                time.sleep(interval_ms / 1000.0)

        # 主循环结束后补发不足一个完整批次的尾部记录，避免遗漏。
        if batch:
            ok, errors = send_batch(batch)
            success_count += ok
            error_count += errors

        # flush 等待客户端缓冲区清空，确保已提交消息发送完成后再关闭。
        producer.flush()

    except KeyboardInterrupt:
        print("\n[INFO] 用户中断发送")
    finally:
        total_time = time.time() - start_time
        print(f"\n[SUMMARY] 发送完成:")
        print(f"  - 成功: {success_count} 条")
        print(f"  - 失败: {error_count} 条")
        print(f"  - 总用时: {total_time:.2f} 秒")
        print(f"  - 平均速率: {success_count / total_time:.2f} 条/秒")

    return success_count, error_count


def main():
    parser = argparse.ArgumentParser(description="Kafka生产者：发送实时评分数据流")
    parser.add_argument("--raw", default="data/raw/user_meal_rating.json", help="原始数据文件路径")
    parser.add_argument("--bootstrap-servers", default="localhost:9092", help="Kafka服务器地址")
    parser.add_argument("--topic", default="meal-ratings", help="Kafka主题名")
    parser.add_argument("--interval-ms", type=int, default=100, help="发送间隔(毫秒)")
    parser.add_argument("--duration-sec", type=int, default=1800, help="总发送时长(秒)，传0表示不限时并读取完整JSON文件")
    parser.add_argument("--batch-size", type=int, default=10, help="每批发送记录数")

    args = parser.parse_args()

    # 连接 Kafka 前先验证输入文件，避免创建网络资源后才发现参数错误。
    raw_path = Path(args.raw)
    if not raw_path.exists():
        print(f"[ERROR] 数据文件不存在: {raw_path}")
        return

    # 创建生产者并开始模拟实时数据流，结束时由 finally 负责关闭连接。
    print(f"[INFO] 连接到Kafka: {args.bootstrap_servers}")
    producer = create_kafka_producer(args.bootstrap_servers)

    try:
        send_stream_data(
            producer,
            args.topic,
            raw_path,
            interval_ms=args.interval_ms,
            total_duration_sec=args.duration_sec,
            batch_size=args.batch_size,
        )
    finally:
        producer.close()
        print("[INFO] Kafka生产者已关闭")


if __name__ == "__main__":
    main()
