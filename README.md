# PiperX 牛奶抓放与 π0.5 数据闭环

本项目面向 PiperX 的语言条件抓放，目标是按颜色指令选取牛奶盒并放入固定收纳区。计划采集双视角视频、主臂目标、从臂命令和实测反馈，用于 π0.5 训练，并通过真机评测比较数据规模和质量的影响。

## 项目状态

截至 2026-12-11，已完成任务和设备的桌面盘点。采集、回合封存及停止联锁已通过 23 项假设备测试。服务器已通过 CPU 合成前向。真实设备适配与物理停止待现场验收，数据集、模型权重和真机评测结果尚未发布。任务状态以[执行记录](docs/EXECUTION_RECORD.md#当前任务状态)为准。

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
| [项目计划](docs/PROJECT_PLAN.md) | 唯一计划入口：两周现场窗口、滚动采训、正式配对评测与离校验收 |
| [数据规范](docs/DATA_SPEC.md) | 回合目录、时间戳、七维动作、标注和评测口径 |
| [执行记录](docs/EXECUTION_RECORD.md) | 任务状态、版本依据和验收记录 |
| [配置说明](configs/README.md) | 已有配置、现场参数及后续配置职责 |
| [数据卡](docs/DATASET_CARD.md) | 待发布数据集的元信息模板 |

## 仓库内容与发布范围

- [`src/`](src/) 包含 Transport 接口、采集器和假设备实现。
- [`scripts/`](scripts/) 提供合成回合 CLI，[`tests/`](tests/) 包含正常与故障路径测试。
- `data/`、`outputs/`、`checkpoints/` 和 `*.local.yaml` 由 [`.gitignore`](.gitignore) 排除。真实采集数据、设备配置和运行记录保存在本地。
- 代码许可尚未指定。数据、模型权重和 tokenizer 的发布范围与许可见[发布交付任务](docs/MODULE_07_EXPERIMENTS.md)。
