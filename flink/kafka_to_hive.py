"""
Kafka消费者：实时读取Flink处理后的数据并写入Hive
实时数据输出到Hive数据仓库
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from kafka import KafkaConsumer
from kafka.errors import KafkaError


class KafkaToHiveWriter:
    """消费清洗后的 Kafka 消息，并按批次写入可供 Hive 加载的暂存文件。"""

    def __init__(
        self,
        bootstrap_servers: str,
        topic: str,
        group_id: str = "hive-writer",
        hive_output_dir: str = "data/output/hive_staging",
        hive_database: str = "meal_recommendation",
        hive_table: str = "ratings_clean_stream",
        load_to_hive: bool = False,
        buffer_size: int = 10000,
    ):
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self.group_id = group_id
        self.hive_output_dir = Path(hive_output_dir)
        self.hive_output_dir.mkdir(parents=True, exist_ok=True)
        self.hive_database = hive_database
        self.hive_table = hive_table
        # load_to_hive=True 时，每写完一批就调用 Hive CLI 把暂存文件 LOAD 进 Hive 表（需在已配置 hive 的 VM 上运行）。
        self.load_to_hive = load_to_hive

        self.consumer = None
        self.buffer = []
        self.buffer_size = buffer_size  # 达到阈值后写盘并 LOAD 进 Hive，减少频繁启动 Hive CLI。

    def create_consumer(self, timeout_sec: int) -> KafkaConsumer:
        """创建从最早偏移量读取并自动反序列化 JSON 的 Kafka 消费者。"""
        return KafkaConsumer(
            self.topic,
            bootstrap_servers=self.bootstrap_servers,
            group_id=self.group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=True,
            consumer_timeout_ms=max(timeout_sec, 1) * 1000,
            value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        )

    def write_to_staging(self, records: list[dict], batch_id: str):
        """把一批清洗后的记录写入本地暂存 JSON 文件，并在开启时 LOAD 进 Hive。"""
        output_file = self.hive_output_dir / f"batch_{batch_id}.json"

        with open(output_file, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        print(f"[WRITE] 已写入 {len(records)} 条记录到: {output_file}")

        if self.load_to_hive:
            self._load_into_hive(output_file)

    def _load_into_hive(self, output_file: Path) -> None:
        """调用 Hive CLI 把暂存文件加载进 Hive 表（ratings_clean_stream 为 JSON SerDe 文本表）。"""
        # LOAD DATA LOCAL INPATH 会把本地文件搬入 Hive 表对应的 HDFS 目录，实现“清洗结果输出至 Hive”。
        load_sql = (
            f"LOAD DATA LOCAL INPATH '{output_file.as_posix()}' "
            f"INTO TABLE {self.hive_database}.{self.hive_table}"
        )
        try:
            subprocess.run(["hive", "-e", load_sql], check=True)
            print(f"[HIVE] 已加载到 {self.hive_database}.{self.hive_table}: {output_file.name}")
        except FileNotFoundError:
            print("[HIVE][WARN] 未找到 hive 命令，跳过入库（请在已安装 Hive 的虚拟机上运行，或去掉 --load-to-hive）")
        except subprocess.CalledProcessError as exc:
            print(f"[HIVE][WARN] LOAD DATA 执行失败: {exc}")

    def consume_and_write(self, max_messages: int = None, timeout_sec: int = 60):
        """
        消费Kafka数据并写入Hive

        Args:
            max_messages: 最大消费消息数，None表示无限制
            timeout_sec: 超时时间（秒），无消息时等待
        """
        self.consumer = self.create_consumer(timeout_sec)

        print(f"[INFO] 开始消费Kafka主题: {self.topic}")
        print(f"[INFO] 消费组: {self.group_id}")
        print(f"[INFO] Hive Staging目录: {self.hive_output_dir}")
        print(f"[INFO] Hive写入批大小: {self.buffer_size}")

        message_count = 0
        batch_id = int(time.time())
        last_message_time = time.time()

        try:
            for message in self.consumer:
                # 消费器已完成 JSON 反序列化，这里将业务记录放入批量缓冲区。
                record = message.value
                self.buffer.append(record)
                message_count += 1
                last_message_time = time.time()

                # 缓冲区达到阈值后写入 staging 文件，后续通过 Hive LOAD DATA 导入。
                if len(self.buffer) >= self.buffer_size:
                    self.write_to_staging(self.buffer, f"{batch_id}_{message_count}")
                    self.buffer.clear()

                # 定期输出消费进度，用于确认任务仍在持续运行。
                if message_count % 100 == 0:
                    print(f"[PROGRESS] 已消费 {message_count} 条消息")

                # 最大消息数用于限制演示规模；未设置时持续消费。
                if max_messages and message_count >= max_messages:
                    print(f"[INFO] 已达到最大消息数 {max_messages}，停止消费")
                    break

                # 长时间没有新消息时退出，避免演示脚本永久阻塞。
                if time.time() - last_message_time > timeout_sec:
                    print(f"[INFO] {timeout_sec}秒内无新消息，停止消费")
                    break

        except KeyboardInterrupt:
            print("\n[INFO] 用户中断消费")
        finally:
            # 退出前写入不足一个完整批次的尾部消息，保证已消费数据不丢失。
            if self.buffer:
                self.write_to_staging(self.buffer, f"{batch_id}_{message_count}_final")
                self.buffer.clear()

            self.consumer.close()
            print(f"\n[SUMMARY] 消费完成，共消费 {message_count} 条消息")


def main():
    parser = argparse.ArgumentParser(description="Kafka消费者：写入Hive数据仓库")
    parser.add_argument(
        "--bootstrap-servers",
        default="localhost:9092",
        help="Kafka服务器地址",
    )
    parser.add_argument(
        "--topic",
        default="meal-ratings-cleaned",
        help="消费的Kafka主题",
    )
    parser.add_argument(
        "--group-id",
        default="hive-writer",
        help="Kafka消费组ID",
    )
    parser.add_argument(
        "--output-dir",
        default="data/output/hive_staging",
        help="Hive staging输出目录",
    )
    parser.add_argument(
        "--hive-database",
        default="meal_recommendation",
        help="目标 Hive 数据库",
    )
    parser.add_argument(
        "--hive-table",
        default="ratings_clean_stream",
        help="目标 Hive 表",
    )
    parser.add_argument(
        "--load-to-hive",
        action="store_true",
        help="每批写盘后调用 hive CLI 自动 LOAD DATA 入库（在已安装 Hive 的虚拟机上使用）",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        help="最大消费消息数",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        help="无新消息超时时间（秒）",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10000,
        help="每批写入 Hive 的消息数，默认10000，值越大 LOAD DATA 次数越少",
    )

    args = parser.parse_args()

    # 根据命令行参数创建写入器并启动消费流程。
    writer = KafkaToHiveWriter(
        bootstrap_servers=args.bootstrap_servers,
        topic=args.topic,
        group_id=args.group_id,
        hive_output_dir=args.output_dir,
        hive_database=args.hive_database,
        hive_table=args.hive_table,
        load_to_hive=args.load_to_hive,
        buffer_size=args.batch_size,
    )

    writer.consume_and_write(
        max_messages=args.max_messages,
        timeout_sec=args.timeout,
    )

    print("\n[INFO] Kafka消费者已关闭")
    if not args.load_to_hive:
        print("[INFO] 数据已写入staging目录，可在虚拟机上通过以下Hive命令手动加载：")
        print(f"  LOAD DATA LOCAL INPATH '{args.output_dir}/' INTO TABLE {args.hive_database}.{args.hive_table};")
    else:
        print(f"[INFO] 数据已实时 LOAD 进 Hive 表 {args.hive_database}.{args.hive_table}")


if __name__ == "__main__":
    main()
