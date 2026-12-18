# PiperX 牛奶抓放与 π0.5 数据闭环

根据颜色指令从同桌三个饮料盒中选择目标，抓取并放入固定托盘。项目覆盖双视角采集、数据清洗、π0.5 微调和实机执行分析。

截至 2026-12-18，已整理 180 条示教、53,382 帧，A、C 两组均完成 6,000 步训练。12 月 17 日归档了 11 条实机动作记录，其中 3 条为预定验证。尚无可核验的完整成功率。详见[阶段总结](docs/PROGRESS.md)。

## 快速开始

需要 Python 3.12 或以上，以及已加入 `PATH` 的 `ffmpeg` 和 `ffprobe`。在仓库根目录运行以下命令。

```bash
python3 -m unittest discover -s tests -v
python3 scripts/record_episode.py --output outputs/demo
```

第二条命令生成一个包含双路合成视频及逐回合日志的样例。默认模式零发送，重跑时请使用新的输出目录。假设备停止验证见[离线入口](docs/MODULE_02_COLLECTION.md#离线入口)。

## 文档

| 文档 | 内容 |
| --- | --- |
| [当前结果](docs/RESULTS.md) | C 组离线证据与实机验证状态 |
| [实机动作索引](records/pi05_field_20261217/README.md) | 分组、指令、模型预测与反馈 |
| [数据规范](docs/DATA_SPEC.md) | 回合目录、时间戳、七维动作、标注和评测口径 |
| [执行记录](docs/EXECUTION_RECORD.md) | 历史任务、版本依据和验收记录 |
| [配置说明](configs/README.md) | 已有配置、现场参数及后续配置职责 |
| [数据卡](docs/DATASET_CARD.md) | 待发布数据集的元信息模板 |

## 仓库内容与发布范围

- [`src/`](src/) 包含 Transport 接口、采集器和假设备实现。
- [`scripts/`](scripts/) 提供合成回合 CLI，[`tests/`](tests/) 包含正常与故障路径测试。
- `data/`、`outputs/`、`checkpoints/` 和 `*.local.yaml` 由 [`.gitignore`](.gitignore) 排除。真实采集数据、设备配置和运行记录保存在本地。
- 代码许可尚未指定。数据、模型权重和 tokenizer 的发布范围与许可见[发布交付任务](docs/MODULE_07_EXPERIMENTS.md)。
