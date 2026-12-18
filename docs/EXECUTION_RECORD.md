# 执行记录

> 2026-12-18 整理。以下状态及任务均按记录日期解读，最新实机归档见[阶段总结](PROGRESS.md)。

本页记录任务状态、验证依据和交接信息。运行产物路径以仓库根目录为基准，保留在本地。

## 2026-12-03 初始核查

核查时仓库已有项目计划、数据规范、数据卡、配置说明和目录骨架，采集、控制、训练及推理尚未实现。

本轮实际执行：文件读取、旧CSV结构/计数检查、源码哈希、官方小型文本/模型元信息读取、文档结构与链接检查。未运行设备脚本、相机/USB连接、环境安装、载荷/模型权重下载、训练评测或发布。旧视频本轮未重新解码，帧数历史报告与CSV行数不混称本轮解码结果。

证据等级：本轮文件检查／历史运行记录／官方静态核对／待实现与待测量。该日所有实验任务的初始状态为 not_started。当前状态见下表。

## 本地设备依据

L1 来自仓库外的早期设备原型。

- record_piper.py SHA256 8e508069c160dd3c4cd05ccc443cd073a4c49975588d99e5f6a0fff042197784。
- piper_follow.py SHA256 1e95a66a019015401cfe9d1b1ccb9b6c050726b7aea6d645a0a3294dd8f82966。
- 松灵机械臂.md当前只含设备图片链接，无可机读固件/限位表；本轮未据照片推断固件。
- 试录/20261111-180459-267389存在两MP4、camera_0/1.csv、leader/follower.csv。本轮CSV计数：camera_0=1206、camera_1=1204、leader=11829、follower=129843行；四文件host_ns均无非递增。接收时间单调不证明曝光同步或编码PTS正确。

L2 为早期设备试录的历史报告。历史报告六关节实际变化22.7°–49.3°；夹爪目标与反馈未变化，因此夹爪开合未验证；双视频历史解码1206/1204帧，有重复时间戳警告。此为历史记录，不能代替现在验收。

L1 原型的实现缺口

1. record_piper硬编码USB路径、相机640×480/30fps和CAN bitrate；这些是原型设置，不是本项目批准参数。相机frame时间在rawvideo读完后采样，不是曝光。
2. follow在接收循环中发命令，有相对初始offset、步长/跟随差钳制；主臂目标不等于最终从臂命令。采集器丢弃echo，没有独立send日志，不能把follower.csv直接当全量发送记录。
3. 原型主臂断流时清origin，恢复后自动重取reference；finally device.stop停止的是适配器，不证明机器人安全停止。watchdog依赖接收循环，完整本地联锁与物理停止未验收。
4. 原型关节范围/步长/0.2s等硬编码仅为历史试验值，不抄为安全阈值。正式采集必须P2补记录与停止关卡。
5. 旧样本没有本项目任务/布局/对象/结果/用途/完整动作来源，默认analysis_only；若未来回收须补证据并重新验收，不填入50/100条预算。

## 官方依据与固定版本

| ID | 来源 | 本轮静态确认／边界 |
| --- | --- | --- |
| S1 | [LeRobot commit](https://github.com/huggingface/lerobot/tree/9fda2ddb130ac4a9b5187da776013bdef5c2e609) 9fda2ddb130ac4a9b5187da776013bdef5c2e609 | pyproject Python>=3.12，pi extra、lerobot-train入口；datasets/dataset_metadata.py格式v3.0；不是已安装 |
| S1a | [PI05配置](https://github.com/huggingface/lerobot/blob/9fda2ddb130ac4a9b5187da776013bdef5c2e609/src/lerobot/policies/pi05/configuration_pi05.py) | train_expert_only、freeze_vision_encoder、chunk/n_action_steps、32维padding、QUANTILES、绝对/相对动作及RTC参数存在 |
| S1b | [PI05实现](https://github.com/huggingface/lerobot/blob/9fda2ddb130ac4a9b5187da776013bdef5c2e609/src/lerobot/policies/pi05/modeling_pi05.py) | _set_requires_grad冻结paligemma；forward截真实action维、处理action_is_pad；predict_action_chunk返回真实维。A6000资源与实机接口未验证 |
| S1c | [processor](https://github.com/huggingface/lerobot/blob/9fda2ddb130ac4a9b5187da776013bdef5c2e609/src/lerobot/policies/pi05/processor_pi05.py) | normalize→state离散写prompt→模型；后处理unnormalize→按配置恢复absolute；不能重复反归一化 |
| S1d | [数据writer](https://github.com/huggingface/lerobot/blob/9fda2ddb130ac4a9b5187da776013bdef5c2e609/src/lerobot/datasets/lerobot_dataset.py) | create/add_frame/save_episode/finalize存在；features/时间/video索引须实际导出验收 |
| S1e | [训练入口](https://github.com/huggingface/lerobot/blob/9fda2ddb130ac4a9b5187da776013bdef5c2e609/src/lerobot/scripts/lerobot_train.py) | 使用项目配置解析为上游配置并核对help；不编造已验证训练命令 |
| S2 | [lerobot/pi05_base](https://huggingface.co/lerobot/pi05_base/tree/22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0) 22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0 | API nongated，已读config，未下载权重。config含device=mps、push_to_hub=true、三视角/32维；必须显式覆盖和记录 |
| S3 | [pyAgxArm](https://github.com/agilexrobotics/pyAgxArm/tree/d90e234ba8e408cfa964b38aa9120b3131fc9f85) d90e234ba8e408cfa964b38aa9120b3131fc9f85 | README当前Mac文档为slcan，与本地gs_usb不同；不能直接称官方SDK已在当前硬件通过 |
| S3a | [固件参考](https://github.com/agilexrobotics/pyAgxArm/blob/d90e234ba8e408cfa964b38aa9120b3131fc9f85/docs/piper/firmware_reference.md) | Piper_X的关节符号补偿与控制模式/固件有关，不能只看关节维度 |
| S3b | [Piper API](https://github.com/agilexrobotics/pyAgxArm/blob/d90e234ba8e408cfa964b38aa9120b3131fc9f85/docs/piper/piper_api.md) | 固件与状态/控制接口参考；本机固件、允许运动模式、停止反馈条件均待P2取得 |
| S4 | [官方π0.5说明](https://huggingface.co/docs/lerobot/pi05) | 模型路线参考；执行参数以S1源码及实际help为准 |

当前LeRobot树未找到旧src/lerobot/async_inference目录，计划不假设旧server/client命令可用；P6薄RPC明确为待开发。源码main可能继续变化，实施固定S1；若依赖不可解先记录，再选新版本并重新审计。

代码许可、模型/Gemma/tokenizer条件与自采数据许可分别核对，SDK许可不自动赋予录像公开权。S2可访问不代表已审完所有权重条款。

## 待确认事项

| ID | 未知内容／取得方法 | 负责者／记录 | 决策与影响 |
| --- | --- | --- | --- |
| U1 | 实有颜色、包装尺寸/重量/状态、托盘；拍照尺秤 | 用户P1-01，data/design | 三色同桌任务已定，具体颜色词、实体 ID 与实测值待填 |
| U2 | 当前型号/固件/SDK/传输/相机身份；铭牌、厂商工具与只读查询 | 双方P2-01，hardware_inventory | 固件/模式未确认阻止运动和单位冻结 |
| U3 | 关节/夹爪顺序、单位、符号/限位/速度、可达区；官方资料＋受控验证 | 双方P2-02/03，control.local.yaml/报告 | 不采用旧原型硬编码，阻止采集/部署 |
| U4 | 物理急停/软件stop/断连/接管行为 | 现场监护＋Codex P2-02/P6-03，stop_verification | 未通过禁止运动，逻辑测试不能替代物理停止 |
| U5 | 时钟、帧龄、组装偏差、频率和机械延迟 | Codex测量、用户事件标注P2-03，timing_report | 决定重采样/新鲜度，阻止正式数据导出 |
| U6 | 成功稳定时长、timeout、摆放容差和复核阈值 | 双方P1/P2/P3/P4，task/quality配置 | 根据试采及人工误差，不为通过率调阈值 |
| U7 | 服务器访问/GPU数量/显存/存储配额 | 用户给访问与额度，Codex P2-01/P5-02实测 | 决定batch/规模，不把8卡当单卡 |
| U8 | checkpoint/依赖兼容、trainable参数与吞吐 | Codex P5-01/02，版本锁/参数/资源报告 | 决定训练方案、预算和运行入口 |
| U9 | 实际RPC延迟、K/频率、超时/过期窗口 | Codex P6-01/02＋现场约束，deploy.yaml | 通过后才P6-03；慢则修传输/算力而非放宽安全窗口 |
| U10 | 数据有效率、审核成本与总预算 | 双方P2/P3/P4/P7，budget/costs | 核对 A/B 各 90、C/D 各 180 的覆盖和预算，缺口复核现有来源 |
| U11 | 发布账号/许可/脱敏与范围 | 用户P7-04，DATASET_CARD/publication_manifest | 仅阻塞公开发布，不阻塞本地合规研究与文档 |

需要用户明确选择：实际物体/包装和托盘、服务器及存储额度、现场监护与可操作时间、发布范围/许可/账号。频率、动作映射、batch、阈值等由指定测量任务取得，不把所有未知推回用户。改固件/更换传输硬件/扩大任务范围先给证据与影响再决定。

## 当前任务状态

| 任务 | 状态 | 证据／下一动作 |
| --- | --- | --- |
| DOC-01 文档与静态审计 | `pass` | 本文来源；未执行硬件任务 |
| DOC-02 桌面演练与结构检查 | `pass` | 见本文末尾；不代表实验完成 |
| P1-01 | `blocked` | 完成桌面盘点和填写表。等待实物、称量、托盘内区与照片（U1） |
| P1-02 | `blocked` | 布局与矩阵字段就绪。等待桌面坐标、重复复原与可达证据（U1/U3/U6） |
| P1-03 | `needs_review` | v1 六排列 × 三色各 10 条，全量 train。17 日按单模型现场卡验证 |
| P2-01 | `blocked` | Mac 和服务器资源已盘点。现场设备身份、连接权限、固件及个人 GPFS 配额仍待确认（U2/U3/U7） |
| P2-02 | `needs_review` | 采集与停止契约、23 项假设备测试通过。真实适配器和现场停止关卡待验（U2–U5） |
| P2-03 | `needs_review` | 真实主从跟随、双路视频与回显已有证据，部署前复核物理映射与停止 |
| P2-04 | `needs_review` | 本轮采集和补录结束，共 217 个原始回合，保留现场结果待核字段 |
| P3-01 | `needs_review` | 已有双视角关键帧与动作时序复核，待统一回放工具 |
| P3-02 | `needs_review` | 已整理三色与补录审核记录，原始现场结果仍为 pending_review |
| P3-03 | `in_progress` | 已复核 52 组关键帧，事件时间和独立复标未完成 |
| P4-01 | `needs_review` | 已有批次异常检查，待校准与独立参考集复核 |
| P4-02 | `needs_review` | v1 具备父回合、帧映射和原始哈希，待复现检查 |
| P4-03 | `needs_review` | 本地与服务器均已读回，360 个首尾窗口通过。现场动作物理映射待复核 |
| P4-04 | `in_progress` | 180 条已排序，14 条邻盒可见性或位移告警，待独立复标 |
| P5-01 | `pass` | 单卡 A6000 已严格加载 S2，版本与 tokenizer 适配差异见 12 月 15 日记录 |
| P5-02 | `needs_review` | 离线短跑、固定噪声重载和正式续训通过。现场单位和边界待核验 |
| P5-03 | `in_progress` | C、A 均完成 6000 步并通过离线复验，B 已恢复断点并继续训练 |
| P5-04 | `in_progress` | ACT 已通过十步 CPU 试训，GPU 训练排在 B 组离线验收之后 |
| P6-01 | `in_progress` | C 组恢复资料准备中，同步推理服务与现场客户端联调待完成 |
| P6-02 | `not_started` | 按模块生成真实证据后更新 |
| P6-03 | `not_started` | 按模块生成真实证据后更新 |
| P6-04 | `not_started` | 按模块生成真实证据后更新 |
| P6-05 | `deferred` | 本轮取消异步与 RTC 对照 |
| P7-01 | `in_progress` | 固定训练预算与选型规则，A/B 各 90 条及独立统计已生成，17 日只用固定 C 组，验证量到场前按时间确定 |
| P7-02 | `not_started` | 仅 C 组同步可行性验证，默认 9 次，可提前结束，允许无实机结果 |
| P7-03 | `not_started` | 按已有证据做简短结果和失败分析 |
| P7-04 | `not_started` | 按模块生成真实证据后更新 |

## 执行交接模板

将运行日志保存到本地 `outputs/<任务号>/<run_id>/`，在本页追加脱敏摘要。公开记录使用仓库相对路径和机器别名。

```yaml
task_id: P2-01
status: not_started
operator: unresolved
machine_alias: unresolved
cwd: unresolved
environment: unresolved
commands: []
source_and_model_versions: {}
data_revision_and_config_hash: unresolved
inputs: []
outputs: []
acceptance_evidence: []
errors_fixes: []
unresolved_ids: []
next_task: P2-02
```

现场运动还须记录：本次监护者、空间/急停确认、设备版本、motion许可发放/撤销、stop验证引用。运行中安全异常保留原始回合，不以清理日志替代修复。

## 2026-12-03 桌面演练

| 路径 | 发现的易猜点 | 已补入出口 |
| --- | --- | --- |
| 第一次摆牛奶→采集 | 三色与空满盒未确认、摆放误差未定义 | P1目录/测量/布局卡，P2试采冻结判据 |
| 旧原型→正式录制 | 主臂目标经过offset/钳制，缺发送日志 | P2独立commands及组装时间；旧样本不直接计训练 |
| 录制→同步回放 | 接收时间被误叫曝光，MP4标称fps掩盖缺帧 | P2 clock map与P3 frame-index/帧龄，保留unknown |
| 回放→标注质检 | 自动候选与人审确认、失败与坏数据混淆 | P3全轨迹核验、P4四层状态及用途 |
| 质检→导出 | chunk跨reset/接管，未来反馈当action | P4/DATA_SPEC因果映射、边界/有效性测试 |
| 导出→首次训练 | 基座mps/32维/三视角/push默认值 | P5 resolved覆盖、参数表、前向与往返检查 |
| 首次训练→推理接入 | 旧async目录已不在固定树、反归一化两次 | P6薄RPC待开发，服务器统一postprocess |
| 空运行→运动 | 停发送不等于机械停止，断流自动恢复 | P2/P6本地独立watchdog、物理停止、重新arm |
| 首次真机→对照 | 模型选型与P6互相等待 | 首候选固定终点接入；之后所有组同开发选择规则 |
| 等量质量对照 | 筛选改变覆盖、random可能含坏动作 | P7共同硬有效/监督资格池、分层匹配、同预算、独立train-only stats |
| 对照→结论 | 50回合误作50次训练、测试持续补采 | P7按布局/训练seed分层，最终不回流，区间与负结果 |

桌面审查覆盖两条完整路径，每个缺工具节点均先有开发契约、验收样例与后续使用任务；未知值有U编号和取得者。本轮末尾另做相对链接、24个任务编号、各步骤要素、交接说明和状态一致性检查；未执行文中后续命令。

### 初始文档结构检查

初始检查覆盖 7 个模块、24 个任务编号、现场清单、交接说明和相对文件链接。固定版本的源码路径当时与 Git tree 一致。桌面演练补充了试采人工结束规则、逐动作时限和真机接入前置条件。

## 2026-12-07 执行交接

工作目录为项目根。Mac 为 arm64、macOS 27.2.1；P2-02 分别使用 Python 3.15.2 和旧环境 Python 3.12.0，FFmpeg/FFprobe 9.0.2。执行过程仅涉及本地文件、系统只读枚举和假设备。

### P1-01～03 桌面盘点

- 本地实物与场地盘点记录为 `outputs/P1-01/P1-01_20261207T121114Z_a309ce95d9/measurement.md`。Python 标准库生成的对象、词表、目标、布局、用途矩阵和分组填写表位于 `data/design/`。当前为 0 实物、0 布局、0 计划回合。
- [task.yaml](../configs/task.yaml) 是任务草案，短哈希 `a309ce95d9`。确认实物、托盘和桌面后再录入 ID 与分组；稳定时间、超时和容差待测。试采和规模预算均为计划。

### P2-01 本地只读盘点

- 本地运行目录为 `outputs/P2-01/P2-01_20261207T121142Z_a3efc580e6/`，包含 `hardware_inventory.json`、`versions.json` 和 `probe.txt`。现场配置为 `configs/hardware.local.yaml`，配置短哈希为 `a3efc580e6`。
- 执行 `sw_vers`、`uname -m`、`ffmpeg -version`、`ffprobe -version`、`df -h .`、`system_profiler SPUSBDataType SPCameraDataType -json`、`ioreg -r -c IOUSBHostDevice -k idVendor -d 1`、`shasum -a 256 record_piper.py piper_follow.py`及包 metadata 查询。当前枚举无 USB 设备或相机条目，项目路径写入并 fsync 成功；L1 两个哈希未变。旧虚拟环境的包版本供参考，当前设备访问权限仍未知。
- Homebrew 枚举尝试触发沙箱锁文件限制，随后直接读取本地 libusb 安装软链接，确认为 1.0.30。未更新软件。服务器未取得登录和配额证据，U7 保留。

### P2-02 离线采集与停止契约

- 本地运行目录为 `outputs/P2-02/P2-02_20261207T121933Z_0e89b82a79/`，包含 `adapter_contract.json`、`fake_device_tests/`、`source_diff.patch` 和 `stop_verification.md`。现场配置为 `configs/control.local.yaml`，短哈希为 `0e89b82a79`。真实控制参数和停止证据待现场确认。
- 执行 `python3 -m unittest discover -s tests -v`，再用旧项目 Python 3.12 执行同一命令。两套各通过 23 项。可通过[离线入口](MODULE_02_COLLECTION.md#离线入口)复跑。执行 `python3 scripts/record_episode.py --help` 和 `python3 scripts/record_episode.py --output <测试目录>`，分别使用默认参数及 `--exercise-stop`，生成完整的合成回合。默认 0 次发送，假控制 3 次发送、1 次停止，双视频均各 4 帧且封存完整。
- 真实 CAN、相机采集源及停止接口尚未绑定。到场先补 P1 和 P2-01 证据，确认实际适配器的停止与取消行为，再完成 P2-02 现场关卡。P2-03 仍待开始。

## 2026-12-11 服务器环境准备

服务器资源、共享缓存、项目专用环境、真实执行命令和依赖锁统一见两个项目上级目录的 `SERVER_ENVIRONMENT.md`。P2-01 的服务器登录、设备与可写目录盘点已完成，现场硬件和个人存储配额待确认。

P5-01 安装并检查了固定 commit 的 LeRobot CPU 环境，训练目录与仿真项目独立。训练入口、视频解码和合成七维动作前向通过。已固定 LeRobot 基座及 tokenizer revision，基座只取得配置和清单。预训练权重前向和 PyTorch CUDA 待验，P5-02 仍待开始。

下一步可用 P2-02 的合成回合开发 [P3-01](MODULE_03_ANNOTATION.md#p3-01-开发联合回放并检查第一条轨迹) 的联合回放。真实样本的同步和动作语义在现场交付 P2-04 试采后再验收。

## 2026-12-11 两周现场窗口桌面演练

本次仅核对文档交接和失败出口。既有任务状态与服务器、假设备证据保留。

| 桌面走查节点 | 传给下一任务的证据 | 缺失时的处理 |
| --- | --- | --- |
| P2 试采 → P3/P4 | 停止与映射验收、10–15 条真实回合、联合回放与导出读回 | 暂停扩采，修复后重录受影响数据 |
| P4 → P5 首批训练，同时扩采 | 冻结 50–100 条及独立验证、统计与哈希；新增数据进下一版 | CUDA/权重未就绪则继续合格采集，按现场剩余量倒排 |
| P5 → P6 首模型开发测试 | 可重载 checkpoint、processor、七维往返与本地停止证据 | 接口或时序异常先修；仅开发失败可触发补采 |
| 主数据冻结 → A/B/C | 两个匹配百条子集、约三百条 C、父 ID 包含报告和相同训练预算 | 无法匹配先补或缩共同范围，披露偏差 |
| P6 → P7 正式评测 | 冻结模型与布局，三模型各 60 回合；人工复原、照片、双路日志 | 预留时数不足先取消扩展，再减至每组 30；C 延误优先 A/B，单组只报告描述性结果 |
| P7 → 离校交接 | 独立副本哈希比对、抽样回放、模型重载、成绩绑定与缺口表 | 缺件优先现场找回；失去现场条件后只补离线工作 |

此次演练未产生实验样本或成绩。下一班先补 P1 实物与 P2-01 设备身份；Codex 可并行用合成回合开发联合回放。

## 2026-12-12 P2 现场接收与离线跟随诊断

- USB 1.1 收到示教目标，1.3 收到执行反馈。固件查询分别为 Piper_X_MC S-V1.8-9260615、S-V1.8-9260616。当前程序核对适配器序列号，真实控制参数仍待验收。
- 现场调用 scripts/local_trial.py 的 record(60, …, camera_indices())。在 data/trials/20261212-192834-965960/episode 保留诊断样本，仅供分析。两路 D455 各 1805 帧，解码与帧号一致。示教与执行 CAN 分别 10453、192063 行。相机角色与曝光同步待核。
- python3 scripts/check_follow.py data/trials/20261212-192834-965960/episode 离线预览跳过启动短脉冲，按旧程序的 200 ms 诊断阈值生成 210 组相对关节目标，约 41.73 s 锁停，后续来帧未恢复。该阈值仅用于回放。手柄原始换算 −0.6 至 83.2 mm，执行夹爪 99.2 mm，无法据此确定方向或比例。预览未产生夹爪命令。
- python3 -m unittest discover -s tests 通过 23 项既有测试。P2-02 保持 needs_review。真实停止与取消未绑定，物理停止、关节与夹爪映射、受控跟随均待验。历史原型 --follow 仍有自动重建参考行为，现场试录入口仅接收。

### P2-02 跟随接口复核（2026-12-12）

新增 src/piper_follow.py 的分组接收、相对目标、分帧发送与停止状态核对。scripts/local_trial.py 保持无发送，完成后自动调用离线预览。两次只读复核执行臂均为教学模式 0x02，结束记录 0x02。新接收器末次快照跨度 4.33225 ms，六轴度数 2.869、−0.344、0.745、35.673、−0.681、1.359，夹爪 99.2 mm。J2/J3 略越 SDK 预设，J4 零位未确认。现场未切模式、使能、急停或发送目标。

两组历史日志按原 200 ms 诊断阈值分别产生 210、713 组预览。python3 -m unittest discover -s tests 共 29 项通过，含模拟写入、取消、停止过期回执和 Recorder 联合测试。真实 USB 写入、停止状态与物理停稳、方向和夹爪标定尚未实测。先按随机器手册第 6 页核实机械零点及实际限位，再完成现场验收并接入运动入口。严禁把模拟回执作为停稳依据。

### 2026-12-12 20:22 六轴跟随启动检查（夹爪输出关闭）

- outputs/P2-01/preflight_20261212_202246/ 保存两端 5 秒接收摘要、执行臂六轴 0x472 查询及 0x473 返回值（limits.json）。执行臂模式 0x02、示教记录结束、错误码 0。实测 J2 −0.265° 低于控制器下限 0°，J3 +0.956° 高于上限 0°，J4 +35.731°。尚未确认机械零点，未发使能、运动、停止或切换命令。
- offline_joint_only.json 使用 19:28 实录主臂、合成从臂起点和模拟停止回执。离线限速设为 2°/s，236 组关节目标、夹爪帧 0，200 ms 断流锁停后抑制 2353 组。29 项单测通过。现场需按随机器手册第 6 页核对零位与关节读数，再完成真实停止验收；不将模拟结果记为实机通过。

### 2026-12-12 P2-02 主从启动阻塞更正

- 当天识别的两臂为 S-V1.8-9 系列。[松灵 ROS 接口说明](https://github.com/agilexrobotics/agx_arm_ros#服务调用)写明 Piper 1.8.5 起支持无缝模式切换。不能从旧版手册推断需要手动将反馈逐轴调成精确 0°，也没有依据将 J2/J3 的偏差直接设成允许误差。
- 20:34 只读结果见 `outputs/P2-01/preflight_20261212_203420/`。5 秒内示教端无新目标，执行端状态为 `0200000200000000`。不使用先前缓存的目标初始化。
- 同学的 `piper_native_master_slave.py --help` 可运行。Mac 项目虚拟环境在沙盒外单独打开脚本使用的两个 SocketCAN 接口 `can_master`、`can_slave` 均返回 `OSError [Errno 43] Protocol not supported`。未运行使能或转发逻辑。现有 Mac 试录入口仅接收，尚未接入实机跟随。
- 现场人员口头确认实测过物理急停及 Mac 程序停止，未留文件。尚未核对当时程序与本仓库停止实现是否一致。保留口述结果，不能据此填写当前版本的停止反馈判据。下一步对接 Mac 的 gs_usb 接收与跟随会话，核对实际停止路径、轴映射与启动边界。未启动跟随，未产生示教样本。

### 2026-12-13 P2-01/02 Linux 采集环境与离线验收

**现场状态**　本次为 Ubuntu 26.04 x86_64。执行 `git ls-remote --heads origin`，远端仅 master，与本地同为 `c8c7e9d`。当前检出缺少 Mac 的 `scripts/local_trial.py`、`src/piper_follow.py`、现场 local 配置和 12 日诊断样本。`python3 -B scripts/check_follow.py --help` 报缺少 `src.piper_follow`。12 日 29 项为历史结果。本机 `cat /sys/bus/usb/devices/*/product`、`cat /sys/class/video4linux/*/name`、`ls /sys/class/net` 未发现 D455 或两臂 CAN 接口。本次无硬件连接、使能、发送、实机停止或上传。P2-02 保持 `needs_review`。真实示教 0 条，合格 0 条，无新重采判定。

**本地安装**　在主项目上一级执行以下命令，两个仓库均独立，保留各自上游，`git status --porcelain` 均为空。未改动两仓库源码和配置。

```bash
git clone https://github.com/agilexrobotics/piper_sdk_demo.git piper_sdk_demo
git clone https://github.com/ZhangCXLVII/Teleop_Data_Collection.git Teleop_Data_Collection
~/miniconda3/envs/lerobot/bin/python -m venv --system-site-packages .venv-piperx
```

- SDK demo `d457fdfd4b919bc2460455128795eee0ba59dc63`，采集仓库 `5701177907381ca65f7ce7e48dcab7856a723334`。Python 3.12.14 环境复用已有 Conda 包，新增包放在 `../.venv-piperx`。本机原 LeRobot 0.6.2 的 create 不收 vcodec，采集端从本机 Git 标签 v0.5.0 归档安装，配套 CPU Torch 2.10.0、Rerun 0.26.2、pyAgxArm S3、piper_sdk 0.6.2、python-can 4.6.1、pin 4.1.0 和 pyrealsense2 2.59.2.11152。服务器训练版本 S1 保持原计划。清空 ROS 的 PYTHONPATH 后 pip check 通过。
- 本次目录 `outputs/P2-02/linux_20261213/`（下称 O）包含完整安装与检查命令 `install_commands.txt`、`packages.txt`、帮助和测试日志。ethtool、iproute2 已有。系统禁止 sudo 提权，`sudo -n apt-get install -y --no-install-recommends can-utils` 未安装。按 apt 元数据校验 Ubuntu can-utils 2023.03-1build1 的 SHA-256，解包至虚拟环境，`bin/candump -h` 通过。官方 `can_activate.sh` 检查系统 dpkg，使用该脚本前仍需管理员安装系统包。未运行任何 CAN 配置脚本。

**离线结果**　在主项目根执行前四行，随后在 O 内回放。SDK V1/V2 共 58 个 Python 文件内存编译通过，两版接口可导入。23 项单测通过。合成回合 `O/fake_session/fake_0001/` 完整封存，双视频各 4 帧，模拟发送 3 次、模拟停止 1 次。核验文件哈希、帧索引、限幅前后七维值、模拟 TX 与反馈引用，结果见 `fake_trace.json`。模拟载荷为占位字节，无法证明真实发包或停稳。

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/record_episode.py --output outputs/P2-02/linux_20261213 --exercise-stop
cd outputs/P2-02/linux_20261213
python3 -B check_raw.py
PYTHONPATH="" RERUN_ANALYTICS_ENABLED=false ../../../../.venv-piperx/bin/python -B raw_replay.py fake_session/fake_0001 fake_raw.rrd
RERUN_ANALYTICS_ENABLED=false ../../../../.venv-piperx/bin/rerun rrd verify fake_raw.rrd synthetic.rrd
```

采集仓库内运行 `python example/teleop/piper_native_master_slave.py --help`、`python example/teleop/piper_master_slave_collect.py --help`、`python example/teleop/test_piper_lerobot_v3.py` 均通过。另以 `python "$O/check_v3.py" "$O/v3_final"` 校验合成 CAN 解码、URDF 正运动学、流式编码与逐帧读回。2 个合成回合共 10 个时间步，双路图像、指令、主从七维向量全部读回。执行 `python scripts/visual_lerobot_v3_rerun.py "$O/v3_final" --list` 和同入口 `--episode 0 --save "$O/synthetic.rrd"`，两份 RRD 均通过文件校验。所有产物仅供分析，未做真实闭爪、抬起、释放验收。

**实机入口复核**

- 两个 Teleop 入口写死 ArmModel.PIPER，S3 为 PIPER_X 单列驱动，型号和轴符号须现场确认。两入口均在回车前设置模式并使能，采集器还在回车前启动自己的桥。不可并行启动两份转发。原生桥 Ctrl-C 退出转发，采集器先 finalize 再停桥，复位期仍转发。均未调用 SDK demo 的 V2/piper_stop.py 所示 MotionCtrl_1，也未确认停稳。当前不启动运动入口。
- 采集器将 0x155～157 按 J1～J6 依次从毫度转弧度，0x159 首个有符号整数乘 1e-6 记米。缺失夹爪包或反馈可写成 0。合成映射通过，实物方向、符号、比例和限位待测。主臂解码先于 send，直接转发，无独立限幅后 TX 和逐包结果。action.joint_absolute 是主臂快照，action 是两套位姿来源的末端差，均不能直接作为项目动作标签。
- task 可写入，但缺逐回合布局、结果、失败原因和复位台账，中止会丢弃半条。待在外部接入实际发送记录和回合封存，保留原仓库。先静态核对适配器与接线、型号和相机角色，再按 P2 验停止和七维映射。候选表 `O/pilot_candidate.csv` 按三色各 5 条排 15 个席位，尚待实测可达性、托盘位置及复原卡。首条暂定从固定相机看左红中黄右蓝，抓红盒。真实首条通过联合回放后再继续，独立复位和中止不计完整示教。

### 2026-12-13 20:38–20:42 P2-01/02 接入四台设备

本次在 Linux 实机检查，目录为 `outputs/P2-01/linux_20261213_connected/`。首次两接口为 DOWN，提前绑定的监听器在接口切换时返回 ENETDOWN，启用后重新绑定成功。用户在本机终端执行 `sudo ip link set can0 up type can bitrate 1000000 && sudo ip link set can1 up type can bitrate 1000000`。两路 gs_usb 均为 UP、1 Mbit/s，复核时 RX/TX 错误、丢包和 bus-off 计数均为 0。保留 can0、can1 名称，原始仓库未修改。

- 使用 `../.venv-piperx/bin/python -B` 内联调用同学采集器的 `list_realsense_serials()` 和 `D455Camera(sn,640,480,30)`，两台同时运行并各取 45 帧 RGB。按接收时刻计算 29.95、29.99 fps。见 `rgb_stats.json`，无图像留存，未核验实际机位和曝光同步。
- 以下命令从主项目根执行。4 秒只收期间 can1 的状态和六轴、夹爪每组各 800 帧，can0 未收到新示教目标。随后按 SDK 查询两臂固件（0x4AF）与执行臂六轴限位（0x472），共 8 帧查询。can0 在 USB 3-2.2，Piper_X_MC S-V1.8-9260615，对应 12 日示教端。can1 在 3-2.1.1，Piper_X_MC S-V1.8-9260616，对应执行端。未用枚举顺序推断角色。
- 执行端状态字为 0000000000000000。3 秒复核每轴 600 帧，六轴读数为 3.044、−2.257、−0.669、41.667、6.620、−2.590 度，夹爪 1.5 mm。J2 始终低于控制器查询下限 0°，未判定成因，未改零点或阈值。见 `query_1797165705708540855.json`、`static_1797165728528117689.json`。
- 已核对 pyAgxArm v189 的 Piper 与 Piper X 驱动共用桥接脚本调用的连接、模式、使能和拖动恢复方法，结果见 `driver_compare.json`。同学脚本会先使能再等回车，Ctrl-C 结束转发，当前版本物理停稳仍需现场确认。P2-02 保持 needs_review，未切换模式、使能、转发或录制。先核对 J2 实物及启动边界，再确认示教输入、姿态与现场停止条件。

```bash
D=outputs/P2-01/linux_20261213_connected
ip -details -statistics link show type can
../.venv-piperx/bin/python -B ../Teleop_Data_Collection/example/teleop/piper_native_master_slave.py --help
../.venv-piperx/bin/python -B "$D/receive.py"
../.venv-piperx/bin/python -B "$D/query_info.py"
../.venv-piperx/bin/python -B "$D/sample_status.py"
```

### 2026-12-13 20:46 P2-02 用户启动原生跟随后复核

用户确认 J2 机械标记对齐，刚才只启动了主从跟随。本次只读检查，未发送任何指令。沿用 `D=outputs/P2-01/linux_20261213_connected`，执行 `ps -eo pid,tty,stat,etime,comm,args` 筛选跟随及采集脚本、`ip -details -statistics link show type can`、`cat /proc/net/can/rcvlist_{all,fil,sff}`、`../.venv-piperx/bin/python -B "$D/receive.py"` 和 `../.venv-piperx/bin/python -B "$D/sample_status.py"`。另用 Python SocketCAN 只收 1 秒 can1，按本地 S3 解析驱动状态。

- 先前 can0 接收量从 45 增至 14388，can1 发送量从 7 增至 14296，与发生过转发相符。检查期间未发现跟随或录制进程，两次核对 CAN 接收列表均无相应订阅。4 秒内 can0 无新帧，can1 无新增发送，六轴与夹爪反馈各组 800 帧，无总线错误或丢包。进程退出原因未知。见 `bridge_link.txt`、`listeners.txt`、`rx_1797165983492998966.json`。
- `static_1797165994606879192.json` 中 3 秒内每轴 600 个反馈值无变化，J2 为 +0.071°，J3 为 +0.784°，超过此前查询的 J3 上限 0°。状态字 0100010001000000。`drive_1797166015242467172.json` 中 0x261–266 各 40 帧的驱动状态及 200 帧夹爪状态均为 0x40，六轴及夹爪仍使能。未将静止反馈记作停止验收。未发现此次录制样本。下一步核对原终端末尾输出及现场停机状态，P2-02 保持 needs_review。

### 2026-12-13 20:48 P2-02 现场补充与退出后复查

用户确认原生主从跟随正常，主动按 Ctrl+C 退出，解除上条退出原因疑点。沿用上述 D 路径，复跑 `../.venv-piperx/bin/python -B "$D/sample_status.py"` 并用 Python SocketCAN 只收 1 秒驱动状态。见 `static_1797166079158422491.json` 和 `drive_1797166080200757210.json`。J3 的 600 个采样均为 +0.784°，此前控制器返回上限 0°。退出后六轴和夹爪仍报使能，未确认该姿态的启动条件。未发送命令或启动录制。

复核同学仓库录制入口。回车前已启动跟随，复位期间持续转发。达到 num_episodes 后自动保存、封存并退出。中途 Ctrl+C 会丢弃未完成回合，先封存再请求停止转发。停止验收和实际发送记录仍待补，首次仅安排单条技术试采。

### 2026-12-13 20:52 P2-04 回车逐条录制入口（离线验证）

新增 [record_manual.py](../scripts/record_manual.py)，复用相邻 Teleop_Data_Collection 的相机、主从桥、运动学和数据字段，两个外部仓库均未修改。默认模拟。实机参数 `--live` 会在等待录制前启用跟随，不能同时运行另一份桥。等候期间保持跟随，不写示教帧。每次在“等待第 N 条”提示后按回车录一条，默认 25 秒、30 fps，保存后无限等待。整批共用同一 task，可选 `--num-episodes` 限制条数。默认实机目录 `data/trials/<名称>_<时间戳>/`。Ctrl+C 请求停止转发，已开始保存的完整回合先提交，未完成回合清空并在 `meta/piper_capture.json` 记中止，最后封存。不能据退出判定机械停稳或失能。

实际命令从主项目根执行，本次未使用实机入口。

```bash
../.venv-piperx/bin/python -B scripts/record_manual.py --help
python3 -B -m unittest discover -s tests
PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 ../.venv-piperx/bin/python -B tests/manual_record_smoke.py outputs/P2-04
```

既有 23 项单测通过。模拟终端与真实 LeRobot v3 读写见 `outputs/P2-04/manual_ngxugodt/`。录制时提前按回车不会启动下一条。第 2 条保存时退出和等待第 3 条时退出均读回 2 条各 5 帧，第 2 条录制中退出读回完整第 1 条共 5 帧。三组均逐帧验证双路图像、回合索引、指令及七维形状。额外以 Mock 检查单桥启动、停止请求和资源释放。实机尚未运行，当前 J3 启动边界、现场停止和实际发送溯源仍待验，数据沿用上游动作语义并标为 analysis_only。

### 2026-12-13 20:53 P2-04 现场试录文件核验

执行 `find data/trials -type f`，读取 `data/trials/red_milk_L01_20261213-20-51-39/meta/{info,piper_capture}.json`，并用 Python pathlib 递归清点 MP4 和 Parquet。该目录为自动录制配置，1 条 × 25 秒、30 fps，登记了两个相机序列号。20:52:04 结束时 interrupted=true，completed_episodes、total_episodes、total_frames、total_tasks 均为 0。仅两份元数据，未找到可恢复的视频、动作表或已保存指令，无法联合回放或判定抓放结果。目录名提示红盒 L01，实际目标和中断原因未核实。保留原目录，计中断尝试 1 次、完整 0 条、合格 0 条。模拟回合不计入。下一次先重录红盒 L01，看到“第 1 条已保存”并进入等待后再结束整批，检查双视角、动作来源与结果后再扩采。

### 2026-12-13 21:05 P2-04 回车切换录制与三色计划（离线）

[record_manual.py](../scripts/record_manual.py) 默认按回车开始，再按回车停止取帧并保存。只有显式传入 `--episode-seconds` 才使用原定时模式。等待与复位不写帧，保存时的多余回车会清除。实机等待时仍跟随，Ctrl+C 请求结束程序，不保证机械停稳或失能。录制中直接 Ctrl+C 会中止未完成条目，已开始写盘的完整条目会先完成提交。

[record_boxes.sh](../scripts/record_boxes.sh) 读取本地忽略文件 `configs/.env.boxes`，实机启动前检查 CAN 适配器序列号、接口状态和重复进程。两相机序列号采用上次配置，机位仍需确认。未在本次执行实机命令。拟用 `bash scripts/record_boxes.sh all --live`，可将 all 换为 red、yellow、blue，分别录单色。三色计划沿用 L01–L05，每色每布局 4 条，共 60 条。每条按计划设置英文 task，`meta/piper_capture.json` 另存计划布局、目标、帧数和回合索引。实际布局和结果待审核。达到计划上限后不再录制，等 Ctrl+C 封存。中途退出，按原模式追加 `--start-at N` 从未录计划号 N 新建一批，旧数据不覆盖。

实际执行命令（从项目根运行，全部模拟）：

```bash
bash -n scripts/record_boxes.sh
python3 -B -m unittest discover -s tests
PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 ../.venv-piperx/bin/python -B tests/manual_record_smoke.py outputs/P2-04
PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 ../.venv-piperx/bin/python -B tests/manual_color_smoke.py outputs/P2-04
bash scripts/record_boxes.sh all --start-at 60
bash scripts/record_boxes.sh red --start-at 20
```

23 项单测和原定时入口回归通过，见 `outputs/P2-04/manual_9gacudlb/`。回车模拟终端测试见 `outputs/P2-04/colors_ss38691p/`。60 条各色 20 条、双视频各解码 270 帧，逐回合读回指令、索引和首帧。保存时多按回车未触发下一条。黄盒从第 19 条续录，保存 1 条，录第 20 条时中止，读回 1 条 4 帧。简写命令模拟数据在 `outputs/manual_sim/`。工具终端第一次发送 Ctrl+C 报退出码 1，但已写结束标记，Parquet 可读 17 帧。独立 PTY 复测单色启动器退出码 0，封存 1 条 24 帧。所有测试数据不计真实示教。未改变跟随协议，仍缺确认发送记录。J3 启动条件及现场停止验收待核。

### 2026-12-14 P2-01/02 重新接线后的入口检查

本机 `bash scripts/record_boxes.sh ports` 核对 gs_usb 适配器序列号。相对 12 月 13 日，今天主臂适配器为 can1，从臂适配器为 can0，均 DOWN。未确认适配器至臂端线缆是否仍对应，不凭接口序号启动。已将本项目脚本的跟随、录制和检查入口改为按登记序列号匹配。外部仓库未改动。执行 `bash -n scripts/record_boxes.sh` 通过。用临时目录模拟两种枚举顺序，跟随、三色、单色、断点参数路由正确，未识别适配器被拒。模拟数据核对 J3 +0.784° 能提示超出上次查询上限。

本机 `bash scripts/record_boxes.sh check` 在接口 DOWN 时退出。实际单独执行 `PYTHONPATH="" ../.venv-piperx/bin/python -B -c "from scripts.check_boxes import check_cameras; check_cameras('$WRIST_SERIAL', '$THIRD_SERIAL')"`，两台 D455 各取得 30 帧 640×480 RGB，未存图像。需现场确认固定和腕部视角。未启用 CAN，未连接或操作机械臂。本次没有运行跟随、录制或实机姿态对齐。

补查 `data/trials/milk_all_20261213-21-05-54-245274/meta/piper_capture.json`，上次在 recording 阶段报 `stop() cannot be called before start()`，完成 0 条，无可用视频或动作。缺少当时异常堆栈，原因待核。今日短时相机测试未复现，不代表实机录制已通过。下一步先核验从臂实时反馈、两臂参考姿态和停止条件，再单条试录，封存后先检查。

### 2026-12-14 P3-01 19:21 红盒首条回放与掉线后检查

现场报告相机线脱落后退出。原始目录 `data/trials/milk_all_20261214-19-21-57-330339/`，主 can1、从 can0。入口记录手动回车起止，已存 1 条，19:22:55 在 waiting 阶段中断。无法从文件确定拔线时刻。事后两台 D455 各读到 30 帧，仅说明短时收流恢复。本次检查未启动跟随或录制。

从项目根执行的检查与回放命令如下。复核脚本中的人工判定仅适用本条。

```bash
export D=data/trials/milk_all_20261214-19-21-57-330339 O=outputs/P3-01/red_L01_20261214_192157
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
for video in "$D"/videos/*/chunk-000/file-000.mp4; do
  ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=width,height,nb_read_frames,avg_frame_rate,duration,codec_name "$video"
done
python -B ../Teleop_Data_Collection/scripts/visual_lerobot_v3_rerun.py "$D" --episode 0 --save "$O/episode_000.rrd"
rerun rrd verify "$O/episode_000.rrd"
python -B "$O/check_saved.py"
PYTHONPATH="" ../.venv-piperx/bin/python -B -c "from scripts.check_boxes import check_cameras; check_cameras('$WRIST_SERIAL','$THIRD_SERIAL')"
```

- LeRobot v3 本地读回 1 条，Parquet 474 行，双路各完整解码 474 帧，640×480，30 fps，播放时长 15.8 秒。首个相邻接收间隔固定约 349 ms、腕部约 357 ms。Rerun 文件校验通过。抽查 0、280、300、473 帧的两路图像、红盒英文指令、动作和反馈。结果与哈希见 `$O/review.json`，对照图见 `$O/paired.jpg`。
- 首帧红盒已在绿盘中，约第 9–10 秒人手取出红盒放回桌上。末帧固定视角从左到右红蓝黄，计划 L01 为红黄蓝。托盘部分出画。没有机械臂闭爪、抬起或释放过程。474 帧的主从状态、两种动作值及主臂目标时间戳分别只有一个取值。`action.joint_absolute` 来源为主臂目标，缺少限幅后实际下发记录。
- 保留原件及原始 pending_review。单独标注 reset、excluded，抓放结果无法判定。该批合格 0 条，计划第 1 条红盒待重录。录制前核对空盘、布局和终端录制提示，保存后再单独复位。

### 2026-12-14 P3-01 19:26 追加三条现场抓放

检查期间发现另一批。19:28:44 在 waiting 退出，已封存。录制进程仍在等待时，Parquet 暂无文件尾，退出后成功读回。复用上节环境，在项目根执行下列检查。

```bash
export D=data/trials/milk_all_20261214-19-26-30-005235 O=outputs/P3-01/red_L01_20261214_192630
for video in "$D"/videos/*/chunk-000/file-000.mp4; do
  ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=width,height,nb_read_frames,avg_frame_rate,duration,codec_name "$video"
done
python -B "$O/verify_closed.py"
for i in 0 1 2; do
  python -B ../Teleop_Data_Collection/scripts/visual_lerobot_v3_rerun.py "$D" --episode "$i" --save "$O/episode_00$i.rrd"
  rerun rrd verify "$O/episode_00$i.rrd"
done
```

LeRobot 本地读回 3 条共 2190 行。双路各完整解码 2190 帧，640×480、30 fps。每条首、中、末帧图像可读，指令、动作和反馈与原表一致，3 份 Rerun 回放均通过文件校验。人工看图与逐帧统计保存在 `$O/three.jpg`、`$O/visual_review.jsonl` 和 `$O/verified.json`。逐条原始 outcome 为 pending_review，未替现场操作者判定成功。

| 计划号 | 帧数 | 存储指令 | 画面入盘 | 从臂夹爪反馈示例，张开→夹持→释放（mm） | 处理 |
|---|---:|---|---|---|---|
| 1 | 880 | 红 | 红 | 81.6 → 68.7 → 71.8（帧 360、420、600） | 托盘部分出画，待复核 |
| 2 | 660 | 蓝 | 黄 | 81.5 → 42.3 → 58.6（帧 330、390、540） | 指令不符，排除 |
| 3 | 650 | 黄 | 蓝 | 67.9 → 43.4 → 63.1（帧 240、300、450） | 指令不符，排除 |

三条初始布局均为固定视角红蓝黄，计划 L01 为红黄蓝，目标顺序为红、蓝、黄。原始标签未修改。三条分别从第 36、50、30 帧才有首次主臂目标时间戳更新，首帧目标比反馈早约 5.13、27.83、10.06 秒。动作仍无真实发送记录，不能验收为训练标签。合计两批保留人工复位 1 条、抓放 3 条，直接可训练 0 条。继续批采前先解决动作溯源和起始数据新鲜度，再按正确布局与指令复验单条。

### 2026-12-14 P3-02 单色分组入口与数据预算

新增 [单色操作说明](SINGLE_COLOR_COLLECTION.md) 和 `scripts/record_boxes.py`。默认预览，显式传入 `--live` 才走现有适配器序列号匹配与实机跟随入口。保留旧入口，外部两仓库无改动。本次未启动机械臂、跟随或相机。旧试采目录不变。已在 Git 忽略区创建 `data/collection/milk_v1/{yellow,red,blue}/`，真实批次将按颜色和时间分目录保存。

单色计划版本 `single_color_six_v1` 依次使用 L01 红黄蓝、L04 蓝黄红、L06 红蓝黄、L03 蓝红黄、L05 黄红蓝、L02 黄蓝红。每格默认录 10 条，单色 60 条，三色 180 条。按已封存批次的颜色、布局 ID、组内序号去重和续录。每格 10 增至 15 时按组补 5 条，总计增加 90 条。保存数与训练合格数分开。失败可用 `f 原因` 加回车保留，并立即重试该计划号。训练清单先按会话独立划分，`scripts/sample_boxes.py` 对合格训练示教按颜色、布局做分层随机抽样。

实机单色入口同时只读观察从臂 SocketCAN 上本机发送回显。原生桥接逻辑不变。每条在 `tx/episode_XXXXXX.jsonl` 记录观察到的时间戳、CAN ID 和原始字节，元数据保存早于录制窗口的主臂目标帧数及首次观察齐四类报文的帧号。回显不能证明发送调用的返回值、每个报文来源或控制器执行结果。原有 action 字段语义未改，仍为 analysis_only。上机首条需核验回显完整性、时间关联和实际发送标签，不据模拟测试认定可直接训练。

实际执行的离线检查如下。

```bash
bash -n scripts/record_boxes.sh
python3 -B scripts/record_boxes.py y
python3 -B scripts/record_boxes.py r --rounds 15
python3 -B scripts/record_boxes.py b --start-at 12
python3 -B -m unittest discover -s tests
PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 ../.venv-piperx/bin/python -B tests/manual_color_smoke.py outputs/P3-02
```

30 项单测通过，覆盖三色六种排列、位置均衡、自动接续、10 扩 15、失败排除、模拟 CAN 回显方向和时间窗、训练清单抽样。模拟终端测试首次复跑时，等待提示分段到达导致测试误报，改为检查是否真的开启下一条后全部通过。最终样本见 `outputs/P3-02/colors_imki_vpb/`，日志见 `outputs/P3-02/final_smoke.log`。7 个模拟批次均通过双视频解码和 LeRobot 读回。新入口黄色 5 条含 1 条失败重试，跨 10→11 换布局，第 13 条中止，续录号 13。红色、蓝色分别测试末尾 2 条、1 条。未计入真实数据。建议先以 180 条合格训练示教为预算，独立验证和实机测试另计，开发评测后再决定是否扩到 270。

### 2026-12-14 P3-01 黄色单色首批 13 条质检与续录

原始目录 `data/collection/milk_v1/yellow/milk_yellow_20261214-19-49-21-296380/`。19:56:04 在 waiting 封存，13 条均为黄色指令，计划 L01 10 条、L04 3 条，next_slot 为 14。以下检查全部离线，原始数据和元数据未改。预览与启动提示增加明确的下一条计划号，原有 --start-at 参数和跟随逻辑不变。补充单色指南中的收尾步骤。

```bash
export D=data/collection/milk_v1/yellow/milk_yellow_20261214-19-49-21-296380 O=outputs/P3-02/yellow_20261214_194921
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
python -B "$O/check.py"
python -B "$O/read.py"
python -B "$O/trace.py"
python -B "$O/check_mismatch.py"
python3 -B scripts/record_boxes.py y
python3 -B scripts/record_boxes.py y --start-at 14
python3 -B -m unittest discover -s tests
git diff --check
```

- 双视频均完整解码 6701 帧，640×480、30 fps，Parquet 6701 行。LeRobot 抽查每条首、中、末帧的回合号、指令、双图像和动作反馈字段通过。附图 `$O/third{1,2,3}.jpg`、`$O/wrist{1,2,3}.jpg` 与指标 `$O/metrics.json`。两路时间戳为主机接收时刻，不据此认定曝光同步。
- 第 1 条 449 帧，黄盒已在盘里，人手取出并调整托盘，夹爪反馈全程约 0.3 mm。排除为人工复位，需补 1 条红黄蓝布局的黄盒。第 6 条先有人手复位，再完整抓放，见 `$O/start6.jpg`。标记从本条零基第 178 帧（约 5.93 秒）开始作为候选，需同步裁切图像和状态动作。其余 11 条未见同类复位混入。第 2–10 条实际任务段红黄蓝，第 11–13 条蓝黄红。12 条均看到黄盒被夹持、抬起、松开和直立留在盘内，待现场结果及训练审核。当前候选 L01 9 条、L04 3 条，未将候选计为正式通过。
- 第 2–13 条先剔除分析窗口前 30–178 帧旧目标，按从臂反馈接收时间回查本机发送回显。5418 帧中 5281 帧的最近历史报文组合与主臂七维目标在 1e-6 绝对容差内相符。其余 137 帧涉及 149 个分包，在前后 0.579 ms 内均能找到相同载荷。仅为时序核对，未用未来数据填充标签，不能证明控制器执行或发送调用结果。回显行号与各分包时间差见 `$O/tx_trace.parquet`，近邻结果见 `$O/mismatch.json`。人工审核建议见 `$O/review.json`，保持 analysis_only。
- 用从臂夹爪再次张开越过 53 mm 估计这批的释放附近时刻，双视角交叉核对。此后还录了约 3.8–6.5 秒。第 13 条约 13.9 秒开始放开，约 15 秒已撤离，18.2 秒结束，见 `$O/slot13.jpg`。后续以完全释放、夹爪离开、盒子站稳为终点，可留约 1 秒观察，归位和人工复位放到保存后。正式稳定时长仍待确定。
- 自动续录及手动指定 14 的预览均指向蓝黄红、抓中间黄色、本组 4/10。30 项单测通过。保存数与合格数分开，原计划号 1 后续用 --start-at 1 单独补录，保存后在等待状态封存。本次未启动跟随或硬件。

### 2026-12-14 P3-01 黄色 13 条共享视频的回合边界复核

沿用上一节的 D、O 和离线环境，执行 `python -B "$O/check_boundaries.py" > "$O/boundaries.log" 2>&1`。两机位各一个 MP4。13 条回合起止时间与数据行范围逐一对齐，覆盖 6701 帧。以本机 LeRobotDataset 和 pyav 读每条首帧、倒数第 3 帧、末帧，共 39 个样本。50 步 action 窗口在倒数第 3 帧保留 3 步并标记 47 步填充，在最后一帧保留 1 步并标记 49 步填充。12 个内部边界均未串入下一条动作。此项验证数据加载器，未运行服务器训练或验证训练损失的掩码处理。第 1 条及第 6 条开头的人工复位位于回合内，仍需按审核记录排除。

### 2026-12-14 P3-01 黄色 60 条分布局质检

第一批 13 条沿用 19:49 的原始目录与审核记录。第二批 `data/collection/milk_v1/yellow/milk_yellow_20261214-20-01-55-384277/` 于 20:21:45 在 quota_reached 封存 47 条。两批黄色计划号 1–60 各出现一次。仅离线读取，不改原始视频或标签，不启动跟随。按现场要求，等红色和蓝色采完再合并三色缺口并编写补录程序。

从项目根执行的检查如下。输出目录内的脚本只用于复核本次封存数据，summary.py 包含人工看图判读结果。

```bash
export D=data/collection/milk_v1/yellow/milk_yellow_20261214-20-01-55-384277 O=outputs/P3-02/yellow_20261214_60
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
python3 -B scripts/record_boxes.py y
for step in check trace check_mismatch read check_boundaries; do
  python -B "$O/$step.py" > "$O/$step.log" 2>&1 || break
done
python -B "$O/frames.py"
python -B "$O/bounds.py"
python -B "$O/summary.py"
python -B "$O/evidence.py"
python3 -B scripts/record_boxes.py r
```

第二批双视频各完整解码 21920 帧，640×480、30 fps，数据表等长。LeRobot 读回 47 条，141 个样本的 50 步动作窗口未跨回合。合计两机位各 28621 帧。第 14 条开头到第二帧主机接收间隔约 0.25 秒，此后第二批相邻接收间隔均小于 100 ms。第二批每条首 30–86 帧沿用录制前的主臂目标。首次观察齐四类发送回显后，19458 帧中 583 帧的主臂目标与反馈时刻最近历史回显组合有差异，涉及 651 个分包，在前后 0.705 ms 内均找到相同载荷。仅作时序诊断，不用未来载荷替换训练动作。每条均有从臂反馈与本机 CAN 回显。最终训练标签、现场结果、稳定时长仍待审核。

固定及腕部视角按回合抽查抓取、抬起、释放和结尾。第 1 条仅人工复位，第 14 条黄盒松爪后侧倒，排除。第 6 条从零基第 178 帧开始保留候选，第 35、40 条尾部人工复位，建议分别保留至零基第 367、413 帧（含）。第 31 条黄盒较靠前。第 15–40 条固定画面内绿盘比前后批次偏左，部分盒子靠近画面边界，后续保持机位和盘位固定。未裁改原件。第 21–30、41、51–53 条共 14 条实际布局与计划不符，按实际顺序单独归组。

| 固定视角从左到右 | 实际抓放候选计划号 | 候选条数 | 按每组 10 条暂缺 |
|---|---|---:|---:|
| 红黄蓝 L01 | 2–10 | 9 | 1 |
| 蓝黄红 L04 | 11–13、15–20 | 9 | 1 |
| 红蓝黄 L06 | 无 | 0 | 10 |
| 蓝红黄 L03 | 21–40 | 20 | 0 |
| 黄红蓝 L05 | 42–53 | 12 | 0 |
| 黄蓝红 L02 | 41、54–60 | 8 | 2 |

58 条视觉候选中按每组最多 10 条可选 46 条，额外 12 条保留备用。按六组均衡暂缺 14 条，已含两条排除造成的缺口，不能再加 2。逐条判读和建议保留范围见 `outputs/P3-02/yellow_20261214_60/yellow_review.csv`、`yellow_review.jsonl`。分布局缺口见同目录 `yellow_gaps.json`。关键帧 `examples1.jpg` 自上而下为 14、35、40。未生成正式训练集。

### 2026-12-14 P3-01 红色 60 条分布局质检

本地原始目录 `data/collection/milk_v1/red/milk_red_20261214-20-27-09-806492/`，20:48:38 在 quota_reached 封存。红色第 1–60 条保存完整，原始 outcome 均为 pending_review。未启动设备，未覆盖或裁剪原始文件。按现场安排等蓝色完成后再统一处理。

本次从项目根运行以下命令。输出目录内的分析脚本只适用于这一批，summary.py 中的实际摆放和问题编号来自对照画面复核。

```bash
export D=data/collection/milk_v1/red/milk_red_20261214-20-27-09-806492 O=outputs/P3-02/red_20261214_60
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
python3 -B scripts/record_boxes.py r
for step in check frames read check_boundaries trace check_mismatch; do
  python -B "$O/$step.py" > "$O/$step.log" 2>&1 || break
done
for step in detail positions refine evidence summary; do
  python -B "$O/$step.py" || break
done
```

- 两路 640×480、30 fps 视频各解码 21577 帧，与 Parquet 行数一致。逐回合核对指令、首中末帧和动作反馈。LeRobot 的 180 个 50 步窗口样本检查通过，59 个内部边界无动作跨回合。第 1 条初始主机接收间隔固定约 284 ms、腕部约 286 ms，位于抓取前。此后双路相邻接收间隔未见超过 100 ms。
- 各条均有从臂反馈和本机 CAN 发送回显。开头 27–73 帧仍含录制前主臂目标，已标记首次观察齐四类报文的候选起点。其后 18868 帧中，618 帧的最近历史回显组合与主臂目标有差异，涉及的 657 个分包均在前后 0.862 ms 内找到相同载荷。只用于诊断，未用未来载荷替换动作，未据此认定训练标签或控制器执行通过。详见 `tx_trace.parquet` 和 `mismatch.json`。
- 按回合抽查固定及腕部画面的布局、闭爪、搬运、释放和撤离。部分释放开度低于黄色批次的筛查阈值，第 59 条有两次闭爪，已结合最长稳定夹持区间和画面复核，阶段定位采用 `refined.json`，逐条结论以 `red_review.jsonl` 为准。实际从左到右依次为红黄蓝、蓝黄红、红蓝黄、蓝红黄、黄红蓝、黄蓝红，每组 10 条。均观察到红盒直立入盘并松爪撤离。正式成功仍待现场判定和训练审核。
- 第 56 条末尾人工复位。建议双视频、状态和动作同步取零基区间 [32, 291)，即保留至第 290 帧。第 59 条第一次闭爪后松开，第二次夹起红盒并入盘。第 60 条搬运时邻近蓝盒转动移位，仍直立。第 59、60 条留作备用。关键帧 `examples1.jpg` 自上而下依次为第 56、59、60 条。
- 60 条视觉候选中，优先 58 条（含第 56 条裁剪建议），备用 2 条。按布局数量必补 0 条。若希望每个布局均有 10 条一次夹取且未扰动相邻盒子的示教，L02 黄蓝红可选补 2 条，抓最右侧红盒。合并时读取 `outputs/P3-02/red_20261214_60/red_gaps.json` 的 needed 与 optional_extra，分开统计。逐条清单同目录 `red_review.csv` 与 `red_review.jsonl`。黄色暂缺 14 条另计。未生成补录程序或训练集。

## 2026-12-14 蓝色 60 条离线复核与三色补录准备

蓝色样本在 `data/collection/milk_v1/blue/` 下。第一批 `milk_blue_20261214-20-55-29-418659` 录制第 1–6 条，2454 帧。第二批 `milk_blue_20261214-20-58-55-714685` 录制第 7–60 条，17828 帧。两批已封存。本轮未启动硬件，三色原始数据和同学仓库保持原样。

从项目根运行了以下离线检查。批次分析脚本及画面核对结果保存在本机输出目录。

```bash
export B=data/collection/milk_v1/blue R=outputs/P3-02/red_20261214_60 Y=outputs/P3-02/yellow_20261214_60 O=outputs/P3-02/blue_20261214_60
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
python -B "$O/prepare.py"
bash "$O/run.sh" check trace check_mismatch
bash "$O/run.sh" read check_boundaries
python -B "$O/frames.py"
python -B "$O/evidence.py"
python -B "$O/summary.py"
python -B "$O/handoff.py"
bash -n scripts/record_boxes.sh
python3 -B scripts/record_boxes.py retake
python3 -B -m unittest discover -s tests
../.venv-piperx/bin/python -B tests/retake_smoke.py outputs/P3-02 > "$O/retake_test.log" 2>&1
```

- 固定和腕部视频各解码 20282 帧，640×480、30 fps，与 Parquet 对齐。LeRobot 读回 180 个 50 步窗口样本，58 个批内边界的填充检查通过。两批首条的开头有约 0.29 秒接收间隔。
- 指令均为蓝色。按夹爪反馈检查双路关键帧，57 条观察到蓝盒夹起、直立入盘及撤离。第 7 条 114 帧和第 44 条 107 帧均已在盘内，第 34 条只有 2 帧。三条排除。见 `$O/blue_review.csv`、`blue_review.jsonl`、`evidence1.jpg` 及两路分组关键帧。
- 每批的 `tx_trace.parquet` 和 `mismatch.json` 记录发送回显对照。取得完整历史回显后比较 17429 帧，524 帧与主臂目标有差异。579 个差异分包均在前后 0.658 ms 内找到相同载荷，仅作时序诊断。未用未来记录回填，尚未验收训练标签或控制器执行结果。
- 蓝色第 21–30 条实际为黄蓝红，第 41–50 条中 9 条有效画面为红黄蓝。按实摆统计，红黄蓝 18、蓝黄红 10、红蓝黄 0、蓝红黄 9、黄红蓝 0、黄蓝红 20。蓝色缺 21 条，黄色缺 14 条。红色 59、60 有重抓或带动邻盒，保留备用，可选补 2 条。蓝色第 7 条的名额可用原第 41 条，黄色第 41 和 51 条按实际布局交换归组。
- `$O/provisional_180.csv` 核对了 18 个颜色与布局组合各 10 个名额。原始候选 145 条无重复，含 2 条备用。另 35 个名额待补，所有条目仍待训练审核。未替换或合并数据。
- `configs/retakes_20261214.json` 共 37 个编号。操作见 `docs/SINGLE_COLOR_COLLECTION.md`。现场入口 `python3 scripts/record_boxes.py retake --live` 留给操作者启动，保存至 `data/collection/milk_v1/补录/`。按 `retake_id` 对应计划名额，逐条保留双视频、反馈、目标、发送回显及结果。失败记录单独保留。实机模式下不足一秒、发送回显报错或未集齐、夹爪反馈开度变化不足 1 毫米的片段自动标失败待重试。其余仍需复核。
- 预览与 32 项单元测试通过。模拟终端测试输出 `outputs/P3-02/retake_ujcsem02/`，走完全部编号，含第 22 条主动标失败并重试，最终封存 38 条、153 帧，读回通过。补录模式尚未实机验证。

## 2026-12-14 补录复核与 π0.5 离线试训数据 v1

现场已完成 `data/collection/milk_v1/补录/milk_retake_20261214-21-24-23-690159/`。21:38:14 以 quota_reached 封存 37 条、11640 帧。用户决定停止补采。全程离线处理，原始 6 个批次、两份外部仓库未改动。未上传、未启动设备。

从项目根执行以下检查和导出。补录画面分析使用本机输出目录脚本。初次 PyAV 转封装尝试因 libdav1d 编码器名无法识别退出，改为 opaque 模板直接复制原 AV1 数据包。build02 是验收通过后移入目标目录的暂存名，最终目录存在时禁止覆盖。

```bash
export D=data/collection/milk_v1/补录/milk_retake_20261214-21-24-23-690159 T=outputs/P3-02/retake_20261214
export PYTHONPATH="" HF_HOME="$PWD/../.venv-piperx/hf" HF_HUB_OFFLINE=1 RERUN_ANALYTICS_ENABLED=false
export PATH="$PWD/../.venv-piperx/bin:$PATH"
export O="$T"
python -B "$T/check.py"
python -B "$T/frames.py"
python "$T/inspect_times.py"
ffmpeg -loglevel error -i "$D"/videos/observation.images.third/chunk-000/file-000.mp4 -vf "select='between(n,5661,6000)*not(mod(n-5661,30))',scale=220:-2,tile=4x3" -frames:v 1 "$T/reset19.jpg"
python -B scripts/build_milk_pi05.py "$T/build02"
python -B -c "from scripts.build_milk_pi05 import *; finish(Path('$T/build02'))"
python -B scripts/check_milk_pi05.py "$T/build02" > "$T/checked.log" 2>&1
python -B -m unittest discover -s tests
python -B "$T/manifest.py"
(cd data/collection/milk_pi05_v1 && sha256sum --quiet -c SHA256SUMS)
```

构建时分步执行视频统计，最终版 build_milk_pi05.py 已包含 finish，重建可省略单独调用。发布前在暂存目录加入 README.md。验收后在最终目录按 README 的加载方式再次检查索引 0、25000、53381，分别读出蓝、红、黄指令，最后一帧 action_is_pad 合计 49。

- 本轮逐条查看固定和腕部关键帧，结合状态、夹持及释放时间。补录 19 开头为人工复位，见 `$T/reset19.jpg`，保留零基 [306,542) 的完整蓝盒示教。原黄 6、35、40 和红 56 同步裁去复位。按实际布局重排，原蓝 41 填蓝 7，黄 41 和 51 调换名额。原红 59、60 用补录 36、37 替换。人工现场 outcome 未改写，视觉判定用于离线试训。
- 217 个父回合中保留 143 条原录和全部 37 条补录，合计 180 个独立父回合。5 条不完整、复位或倾倒，30 条同布局富余，2 条已替换，均另列未选清单。三色各 60 条，每个颜色与摆放组合 10 条。全量 train，无独立 val，未混入评测。按回合均衡，按帧蓝 15781、黄 20669、红 16932。
- 输出 `data/collection/milk_pi05_v1/` 约 447 MiB。LeRobot v3，53382 帧，30 fps，1779.4 秒，两路 640×480。双视频共同关键帧起切，原始包哈希一致，完整解码。状态为从臂七维反馈。动作按 0x155、156、157、159 四包齐全的本机回显重建，单位 rad 和 m。50993 帧选状态时刻后 1/30 秒内第一组完整新目标，2389 帧沿用同回合上一组，最长 1197.12 ms。超过 100 ms 的保持值均与主臂快照一致。保留夹爪原始目标 −0.9 至 97.3 mm，无额外裁限。未用反馈替代动作，未平移轨迹。
- 53382 行动作全部按原日志行号反解核对，已归档载荷。按释放前夹持反馈中位数加 2 mm 筛查松开时序，反馈相对命令同帧 1 条、晚 1 帧 136 条、晚 2 帧 43 条。回显可追溯至本机接口，驱动发送返回值和控制器逐包执行未知。设备方向、限位和执行端映射仍需在部署前验收。
- LeRobot 0.5.0、PyAV 读回 540 个 50 步窗口，1080 张图像哈希匹配，动作、语言、状态及尾部 padding 通过。三色同批 action 形状 [3,50,7]，状态 [3,7]。全量 QUANTILES 往返最大绝对误差 2.39e-7。32 项单测通过，30 个交付文件 SHA256 校验通过。详情见训练目录 `audit/validation.json`、`episodes.csv`、`excluded.csv`、`manifest.jsonl`、`frame_map.parquet` 与 `tx_payload.parquet`。
- 采集机直接导入 PI05Config 时，LeRobot 的策略初始化经 GROOT 抛出 TypeError，提示 backbone_cfg 在默认字段后。改用独立的数据集、特征转换及归一化模块完成离线检查，未改采集环境。尚未实跑 π0.5 前向、训练或上机测试。

## 2026-12-14 冻结服务器与实机阶段计划

用户确认六项正式工作。当时以 12 月 14 日方案为准，旧记录中的扩采建议和小批次预算保留作历史。沿用 180 条 v1，不再安排新示教。取消单相机与双相机消融、自然语言交互界面、LoRA 与其他微调方式对比及 270 条扩采。

- 先接入服务器做 P5-01～02，校验数据、依赖、权重与真实批次。先训全量 π0.5 C 并验证同步部署。并行将现有检查脚本整理成 P4-04 自动化质检工具。
- P7-01 统一管理 A 随机 90、B 精选 90 和 C 全量 180 的质量与规模对照。D 按 P5-04 用相同 180 条训练 ACT 基线。P6-05 在 C 上比较同步、异步推理与 RTC。P7-02 加入语言与位置泛化，P7-03 交付失败分析和可视化。
- 四组同步主比较目标 240 回合，现场紧张可在开测前统一缩至 120 回合。额外泛化和执行方式实验独立核算，预先冻结分母。每个实验单独记录进度，未实测的项目不填成绩。
- 本次只修改计划、配置说明和状态表。核对 v1 的 meta/info.json、audit/validation.json 和 audit/manifest.jsonl，检查模块任务编号、相对链接及 `git diff --check`。未修改训练数据、启动训练或操作设备。

## 2026-12-15 服务器恢复与离线训练准备

**P5-01**　用户提供 24 小时窗口。复核已有 SSH 主机指纹后登录，使用原 GPFS 项目目录。分配 1 张 RTX A6000，49140 MiB，驱动 570.124.06，CPU 配额 12 核，/dev/shm 4 GiB。命令包括 `nvidia-smi --query-gpu=index,name,memory.free,memory.total,utilization.gpu,driver_version --format=csv`、`df -h`、`cat /sys/fs/cgroup/cpu.max`。未改原 CPU 环境。没有接入机械臂或公开上传。

- 项目目录记为 P，父目录中的 pi05-shared 记为 S。SSH 传入 data/collection/milk_pi05_v1.zip，压缩包 SHA-256 为 `b5f33f9f430e08bf9ac88965b64691a3b5d60dc1832b0a5b7233bda9fbb7aedf`，用原 Python 3.12 的 `python -m zipfile -e milk_pi05_v1.zip .` 解压，在训练目录执行 `sha256sum -c SHA256SUMS`，30 项通过。
- 独立环境 `.envs/lerobot-cu128-t28` 使用已缓存的 LeRobot 0.7.1 固定源码、Transformers 5.22.2、PyTorch 2.8.0+cu128、torchvision 0.23.0+cu128 和 torchcodec 0.7.0。早期 2.9.1 新下载过慢，已停止这次安装。新环境复用服务器现有 Python 3.12 的 PyTorch、torchvision、Triton 和 NVIDIA 库链接，未写入提供库的环境。复现时需重新安装对应版本。uv pip check 的 101 项依赖通过。该 Torch 不支持无关 Praxis 的部分编译接口，在新环境取消 PraxisPolicy 的提前导入。保留原 PI05 实现。详见服务器 `outputs/P5-01/20261215/` 的 freeze28.txt、check28.log、torch28-praxis.patch 和 mapping.log。
- Google tokenizer 端点返回 HTTP 401。改用服务器原有 OpenPI PaliGemma SentencePiece 模型，SHA-256 和基座版本见 `configs/experiments/milk_v1.json`。按锁定版 LeRobot 做状态分位数归一化与提示词生成，添加 BOS，无 EOS，右侧填充到 200。三个同状态异色提示的 token 序列不同，全量最长 51 个 token。未验证它与受限的 Hugging Face 版本逐 token 等价，推理须复用同一适配器。
- 两路各 53382 帧全解码，核对 1080 个 RGB 哈希。用锁定版 resize_with_pad_torch 生成 224×224 半精度缓存，逐回合首尾 360 个窗口对照原始 LeRobot 读回，检查双图、任务、状态、动作及尾部掩码。缓存放在当前容器私有 /tmp，容器更换后需从训练包重建。模型文件头与模型之间 437 个视觉参数名多一层 vision_model。移除该层名字后 813 个键与形状完全匹配，脚本强制校验整份权重和 strict=True。随机参数测试只测资源，未用作训练初始化。

**P4-04 / P7-01**　新增只读质检脚本及训练预算快照。逐帧核对发送原始字节、行号与时刻，验证父回合、切片、指令、图像接收时刻和动作映射。全量 180 条通过这批技术检查。分层随机种子 20261215，A 候选 90 条，每格 5 条。B 待校准，不从训练结果倒推排序。训练集没有独立验证集。现场评测卡和最终分母仍待冻结。

```bash
PYTHONPATH="" ../.venv-piperx/bin/python -B scripts/audit_pi05_release.py data/collection/milk_pi05_v1 outputs/P4-04/audit_20261215 --raw data/collection/milk_v1
PYTHONPATH="" ../.venv-piperx/bin/python -B -m unittest discover -s tests
```

本地 35 项测试通过。产物为 `outputs/P4-04/audit_20261215/audit.json` 和 `episode_metrics.csv`。此次自动检查未判断硬件安全边界、邻盒干扰或正式评分规则。

### 2026-12-15 全量 C 组启动与断点恢复

**P5-01～03**　S2 的 model.safetensors 共 14,467,165,872 字节，SHA-256 与固定清单一致，见 `configs/experiments/milk_v1.json`。运行入口直接调用锁定版 LeRobot PI05Policy。实际配置见 `checkpoints/C_20261215/plan.json`，脚本快照见 `outputs/P5-02/20261215/`。本地和服务器的训练、数据适配与启动脚本 SHA-256 一致。

在服务器项目根目录执行下列阶段。以下省略等待基座校验完成的外层启动器，对应本次运行的参数。缓存只在空目录构建。已有后台训练时只执行最后的进度查询。绝对截止时间限本次使用。

```bash
P=$PWD
S=${P%/*}/pi05-shared
D=$P/data/collection/milk_pi05_v1
C=/tmp/px15-8e16-milk-v1
T=$S/openpi-cache/big_vision/paligemma_tokenizer.model
R=$P/outputs/P5-01/20261215
Q=$P/outputs/P5-02/20261215
RUN=$P/checkpoints/C_20261215
source "$S/activate.sh" piper-lerobot
python -Bu scripts/pi05_data.py "$D" "$C" "$T" >"$R/cache.log" 2>&1
export PIPERX_CACHE="$C" PIPERX_RUN_ID=20261215 PIPERX_DEADLINE=1797385800
nohup setsid bash scripts/run_milk_c.sh </dev/null >>"$Q/launcher.log" 2>&1 &
echo $! > "$Q/launcher.pid"
# 以下检查在第 10 步断点写入后启动
source "$P/.envs/lerobot-cu128-t28/bin/activate"
nohup setsid python -Bu scripts/check_milk_predictions.py "$D" "$RUN" "$Q/sample_report.json" \
  --launcher-pid "$(cat "$Q/launcher.pid")" --deadline "$PIPERX_DEADLINE" </dev/null >"$Q/sample_report.log" 2>&1 &
echo $! > "$Q/sample_report.pid"
python3 -B scripts/milk_training_status.py
```

- 北京时间 10:19 进入独立 probe。基座共 4,143,404,816 个参数，训练动作专家与投影层共 693,422,112 个。真实微批 1、2、4 分别耗时 0.228、0.340、0.563 秒，微批 4 峰值 allocated 32,395 MiB、reserved 35,522 MiB。固定三色各一段做 100 步拟合，首末记录 loss 分别为 0.311862 和 0.001264。固定噪声下重载前后三段 50×7 动作最大绝对差为 0。详见 `probe/probe.json`。短跑参数仅用于诊断。
- 10:21 C 从原始 S2 重新初始化。AdamW，峰值学习率 0.000025，200 步预热，余弦衰减至 10%，BF16 混合精度，微批 4 × 累积 4，有效批量 16。种子 20261215，先均匀抽回合再均匀抽帧。目标 6000 步共 96,000 个窗口，平均每条约 533 次。每 1000 步保存专家权重，优化器保留最近两份。候选为 2000、4000、6000 步。每份专家权重均需配合基座、相同 tokenizer、适配代码和 stats.json。
- 10:22 在 `checkpoints/C_20261215/step_000010/` 保存后主动退出训练进程。新进程重载基座，验证计划、专家与优化器哈希，恢复 CPU、GPU 及抽样随机状态。10:23 观察到 restored 10 和 update 20。10:24:50 达 60/6000，恢复后均速 2.17 秒/步，峰值 allocated 34,062 MiB。进度、断点与完成分别以 progress.json、latest.json、finished.json 为准。后台启动器设 12 月 16 日 09:50 北京时间上限，提前约 5 分钟尝试存盘。尚未启动 A、B 或 ACT。
- 启动证据快照已取回本地 `outputs/P5-01/20261215/evidence/`。每个断点的 sample_predictions.npy 固定取蓝、红、黄三段训练窗口，分别自回合 0 第 136 帧、39 第 155 帧、118 第 120 帧起算，索引从 0 开始。第 10 步 J3 有 12/150 个值高于示教最大值，最大差 0.07999 rad，其余六维均在示教范围内。本地和服务器的 sample_report.json 哈希一致。后续报告由同机 CPU 进程随本轮断点更新，保存在 `outputs/P5-02/20261215/sample_report.json`。这些范围只描述训练数据分布，不能推断硬件限位或泛化表现。
- 下一步核验最终权重、离线反归一化预测、推理耗时和部署清单。正式实机前仍需完成现场映射、停止和接管验收。本轮未发机械臂命令。

### 2026-12-15 C 组中期检查和 A 组接续

**P5-03**　按服务器 UTC 加 8 小时记录北京时间。C 从第 10～500 步到第 2310～2800 步，每 10 步抽一个日志点，两段各 50 点，均值从 0.08198 降至 0.04035。第 2000 步的专家权重、优化器及 200 个等间隔训练记录通过校验。固定三段训练窗口共 150 个动作，1000 和 2000 步的七维均未超出示教范围，六轴平均绝对误差从 0.0944 降至 0.0762 rad，夹爪从 5.40 降至 4.24 mm。固定输入只用于排查训练异常。模型仍待独立实机评测。

**P7-01**　沿用 v1 的入选条件与此前随机种子，独立复算 A 的 90 个父回合，三色 × 六排列每格 5 条，覆盖六个采集批次，含 19 条补录。26,970 帧，899 秒。按原构建算法重新计算状态和动作统计，重新编码状态及指令，只通过原帧号共享只读图像缓存。清单与统计文件在 `outputs/P7-01/20261215/A/`。服务器以 CPU 核对 90 条的首尾和 3 个固定窗口，逐行检查帧索引、尾帧掩码及动作往返，模拟 6000 × 16 个采样起点，全部在 A 内。A 的清单 SHA-256 为 `9c4f315b7e7021c401e1d7a3d47e8d90785d210a7bab678b5c6857b2cf8dbe65`，统计 SHA-256 为 `a83845bffe0b9c49cb053b4521acaeec26bd2c131b22009512e09e8ede91998c`。

**P3-03**　为 B 的评分校准预抽 52 个独立父回合。每个颜色和布局组合按来源排序，随机起点系统抽取两条，分别供校准和独立审核。每格各一条，共 36 条。另补 9 条带复核备注的示教和 7 条未入选的问题或纠偏示例，合计校准 27、审核 25。盲审空表和对应关系分开存放。此拆分只评估质检规则。未完成独立复标、质量分或 B 的选取。

本地命令如下。生成步骤使用新目录。

```bash
../.venv-piperx/bin/python -B scripts/milk_subset.py data/collection/milk_pi05_v1 outputs/P4-04/audit_20261215/audit.json outputs/P7-01/20261215/A
python3 -B scripts/milk_review_split.py data/collection/milk_pi05_v1 outputs/P3-03/review_20261215
PYTHONPATH="" ../.venv-piperx/bin/python -B -m unittest discover -s tests
bash -n scripts/run_milk_after_c.sh
git diff --check
```

训练服务器保留 C 的原始运行脚本和缓存。A 使用 `outputs/P5-03/20261215/` 中的单独快照，冻结文件见 frozen.sha256。以下为本次接续的运行参数。队列已在后台启动，不重复运行。进度查询用最后一行。

```bash
P=$PWD
S=${P%/*}/pi05-shared
Q=$P/outputs/P5-02/20261215
J=$P/outputs/P5-03/20261215
M=$P/checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0
D=$P/data/collection/milk_pi05_v1
C=/tmp/px15-8e16-milk-v1
T=$S/openpi-cache/big_vision/paligemma_tokenizer.model
SUB=$J/outputs/P7-01/20261215/A
source "$S/activate.sh" piper-lerobot
source "$P/.envs/lerobot-cu128-t28/bin/activate"
CUDA_VISIBLE_DEVICES="" python -Bu "$J/scripts/check_milk_subset.py" --data "$D" --cache "$C" --tokenizer "$T" --subset "$SUB" --report "$J/inputs_A.json"
python -Bu "$J/scripts/verify_milk_run.py" --run "$P/checkpoints/C_20261215" --logs "$Q" --data "$D" --source "$Q" --base "$M" --config "$J/configs/experiments/milk_v1.json" --cache "$C" --tokenizer "$T" --report "$J/verified_C.json" --group C --preflight
export PIPERX_RUN_ID=20261215 PIPERX_DEADLINE=1797385800 PIPERX_CACHE="$C"
nohup setsid bash "$J/scripts/run_milk_after_c.sh" </dev/null >>"$J/launcher.log" 2>&1 &
echo $! >"$J/launcher.pid"
python3 -B scripts/milk_training_status.py
```

12:08:54 启动器进入 waiting_for_C，已查到 flock 正在等待同一 GPU 锁。C 正常退出后检查 6000 步完成标记、日志连续性、候选权重与优化器哈希，按 C 快照重载第 6000 步。固定噪声复现误差容差为 atol/rtol 各 1e-5。三段固定样本超出示教范围、非有限值或同场景任一颜色对六轴预测完全相同，均暂停接续供复核。指令响应有差异不能证明选色正确。结果写入 verified_C.json 和同名 npz。通过后才短跑 A，再从相同原始基座以相同预算训练 A，验证第 10 步续训，最后离线复验。任何阶段失败均停在对应日志，时间上限沿用 12 月 16 日 09:50。B 和 ACT 未加入本次队列。无硬件动作。

**半程复查**　北京时间 12:17 已到 3160/6000，平均 2.18 秒/步。再次执行上述 preflight，第 3000 步模型与优化器通过，300 个每十步采样的更新记录完整且数值有限。2510～3000 步平均 loss 为 0.03982。第 3000 步三段固定样本均在示教范围，六轴 MAE 0.0714 rad，夹爪 MAE 5.75 mm，后者高于第 2000 步，需继续观察抓取和释放。半程日志、预测检查、A 的预检和冻结清单已取回 `outputs/P5-03/20261215/mid/`。清单中的 12 项与本地哈希一致，38 项本地单测通过。A 仍在排队。

### 2026-12-15 C 完成、A 续训、B 与 ACT 离线准备

**P5-03**　北京时间 14:00:38，C 组完成 6000 步，14:02:04 离线验证通过。最终专家文件 `checkpoints/C_20261215/step_006000/expert.safetensors` 的 SHA-256 为 `fc2c98c864e139482ebd759e7685fe52b66043e35755d4eda0089cff3614336c`。最后 50 个等间隔日志点平均 loss 为 0.03121。固定噪声重载最大误差 0。三段训练窗口的 150 个七维动作都在示教范围内，六轴 MAE 均值 0.04117 rad，夹爪 MAE 3.47 mm。使用三段起始观测做同图同状态换指令，九次两两比较均有响应差异。没有实机成功率证据。

A 组 14:02:04 进入独立短跑，14:03:41 从原始基座开始正式训练，14:04:49 进入第 10 步恢复流程。对 4000 步专家、优化器和 400 个日志点执行 preflight 通过。17:09:29 已到 5080 步，约 2.18 秒/步。训练结束和离线通过分别查看 `checkpoints/A_20261215/finished.json` 和 `outputs/P5-03/20261215/verified_A.json`。

**P3-03、P4-04、P7-01**　复查 52 个父回合的固定相机关键帧，45 条 v1 的最终画面均为目标直立入盘。7 条未入选参考里，3 条没有完整抓放、1 条人工复位、1 条侧倒、2 条最终入盘但原记录标出重抓或邻盒干扰。复核依据和首轮录入分别见 `outputs/P3-03/review_20261215/` 的 frames/、first_entry.csv 和 frame_review.csv。对照单条图条修正了 R006、R016～018 的颜色录入。已接触部分原标签，未将此次单人关键帧检查计为独立双盲验证。没有逐帧标定离地与释放时刻。

- 用校准部分的 23 条 v1 轨迹构建参考分布。成本为关节加速度 P95 和释放前停顿占比的经验分位之和，另加两项等权平均的时间指标分位，分别为双图最大时间差与沿用上条命令的帧占比。停顿代理采用六帧间六轴位移范数小于 0.01 rad。以原释放估计截断搜索，检查闭合后重新张开再闭合。首尾邻盒色块中心位移超过校准 P95（10.34 像素）或色块不清的 14 条不选入 B。画面里存在夹爪遮挡，告警不等同实际碰撞。未改写 C、A 或原录制数据。
- 每格先匹配来源，再控制与 A 总时长差在 10% 内，按总成本排序，同分按父回合名。B 90 条、26,394 帧、879.8 秒，与 A 重合 43 条。18 格时长均达标，17 格来源计数相同，黄目标红黄蓝布局中 B 比 A 少一条补录，多一条原录。A/B 平均停顿 8.03%/5.04%，最大双图偏差的均值 5.38/4.65 ms，沿用命令占比均值 4.48%/3.36%，关节加速度 P95 的均值 11.61/11.71 rad/s²。质量收益待配对评测，遮挡和采集批次仍可能影响比较。
- B 清单、规则和独立归一化统计位于 `outputs/P7-01/20261215/B/`。明细位于 `outputs/P4-04/score_20261215/metrics.csv`。独立服务器目录 `outputs/P5-03/B_20261215/` 的 inputs_B.json 确认首尾和固定窗口共 183 个，96,000 个模拟起点均在组内。初版清单 SHA-256 为 `2c0705f077fa4940db9871a6a367c7cb424edc7f4c74ccae84ebc9a450369140`。

**P5-04**　D 使用 C 全部 180 条，固定与腕部两路 RGB，224×224，ImageNet 归一化。将蓝、红、黄顺序的独热码拼在标准化七维反馈后，输入 10 维，预测 50×7 绝对动作。LeRobot ACT 共 51,576,711 参数，torchvision ResNet18 默认 ImageNet 权重已验哈希。CPU 微批 3 跑 10 步，检查末帧补齐、反向更新、保存重载。同图换色三对预测均有区别，重载误差为 0。拟定正式批量 16、6000 步，主学习率 1e-4、骨干 1e-5，未测 GPU 吞吐。B、D 均未启动正式训练或自动排队。

在本地运行以下命令。评分前需有本次 frame_review.csv，生成清单时输出目录必须为空且未创建。

```bash
../.venv-piperx/bin/python -B scripts/milk_quality_frames.py
../.venv-piperx/bin/python -B scripts/milk_quality.py
PYTHONPATH="" ../.venv-piperx/bin/python -B -m unittest discover -s tests
bash -n scripts/run_milk_bd.sh
git diff --check
```

在服务器项目根目录复用前节 S、C、T、D、J、M 和两次 source 的训练环境。ACT 通过 torchvision 的 ResNet18_Weights.IMAGENET1K_V1.get_state_dict 预取并校验权重。以下是本次检查使用的命令，probe 为首次写入的新目录。

```bash
B=$PWD/outputs/P5-03/B_20261215
K=$PWD/outputs/P5-04/20261215
export TORCH_HOME="$K/torch" CUDA_VISIBLE_DEVICES=""
python -Bu "$K/train_milk_act.py" --data "$D" --cache "$C" --out "$K/probe" --mode probe
python -Bu "$B/scripts/check_milk_subset.py" --data "$D" --cache "$C" --tokenizer "$T" --subset "$B/outputs/P7-01/20261215/B" --report "$B/inputs_B.json"
python -Bu "$J/scripts/verify_milk_run.py" --run "$PWD/checkpoints/A_20261215" --logs "$J" --data "$D" --source "$J/scripts" --base "$M" --config "$J/configs/experiments/milk_v1.json" --cache "$C" --tokenizer "$T" --report "$J/verified_A.json" --group A --subset "$J/outputs/P7-01/20261215/A" --preflight
bash "$K/run_milk_bd.sh" check
python3 -B scripts/milk_training_status.py
```

本地 41 项测试通过。服务器 check 返回 B inputs and D CPU probe verified。日志和数值证据读回至 `outputs/P5-04/20261215/evidence/`。核对了 B 的冻结文件和 ACT 入口哈希，并从 verified_C.npz 重新计算三段误差。无机器人发送。

### 2026-12-15 A 完成，B 与 ACT 自动接续

**P5-03 / P5-04**　用户将本次可用窗口更新为连续 72 小时，并要求后续计划内训练自动接续。按原窗口起点 12 月 15 日 10:00 北京时间计算，沿用 10 分钟余量，启动器截止时间调整到 12 月 18 日 09:50。现场反馈有低利用率持续 3 小时回收的风险，未独立核实平台规则。训练在同一张 GPU 串行执行，A 和 B 的离线验收完成后即交接。失败写入日志并停止，ACT 完成后本轮训练结束。没有空转保活任务。

- 北京时间 17:42:12，后台进程 191462 进入 waiting_for_A。A 组 17:42:49 完成 6000 步。17:43:54 验收通过，固定噪声重载误差为 0，三段固定训练样本各维均在示教范围。最终专家文件 `checkpoints/A_20261215/step_006000/expert.safetensors` 的 SHA-256 为 `e2cacd11c4af10570bbf24cdfbce344d06a945718fd2ed4e2fcb1135246697cc`。A 和 C 的固定样本不同，不能按训练损失或这几段的误差排名。
- 同秒进入 B 组独立试训。100 步试训通过，17:45:26 从原始基座开始正式训练。17:46:43 进入恢复流程，17:47:29 完成第 10 步恢复。17:50:22 到 90 步，采样 GPU 利用率 100%，显存 34,914 MiB。随后归档到 130 步，平均约 2.16 秒/步。实际训练清单和统计与本地 B 组冻结版本逐字节相同。
- D 组已排队。B 组目标 6000 步，须通过原定的权重、重载、动作和指令响应复验后才进入 D。ACT 使用 C 全部 180 条独立训练 6000 步，最终检查权重哈希、重载误差和三对目标颜色响应。未授权实机动作。

本地 `scripts/run_milk_bd.sh` 以独立快照 `run_milk_bd_chain.sh` 上传，保留原版本。两端 SHA-256 为 `b049e8858f42c6749f3283548a5ae7b0537b574743a585c7537c287f77d100b2`。在服务器项目根目录执行了下列命令。已运行时，只需用最后一行查询。

```bash
K=$PWD/outputs/P5-04/20261215
export PIPERX_DEADLINE=1797558600 PIPERX_CACHE=/tmp/px15-8e16-milk-v1
bash -n "$K/run_milk_bd_chain.sh"
bash "$K/run_milk_bd_chain.sh" check
nohup setsid bash "$K/run_milk_bd_chain.sh" chain </dev/null >>"$K/bd.log" 2>&1 &
python3 -B scripts/milk_training_status.py
```

阶段日志为 `outputs/P5-04/20261215/bd.status`，B 组日志位于 `outputs/P5-03/B_20261215/`，D 正式启动后写入 `outputs/P5-04/20261215/train.log`。本地快照在 `outputs/P5-04/20261215/chain-evidence/`。新增离线队列测试覆盖 B 通过后交接 D，以及 B 失败时禁止启动 D。

### 2026-12-15 改为 17 日晚单模型验证

**范围覆盖旧计划**　用户可用现场时间大幅缩短，可能无法上机。全部实机机会含检查与调试上限 120 次。取消本轮模型间实机对照、多检查点选型、泛化及执行方式对照。继续已授权的服务器训练队列，其他组只留作离线资料。现场固定 C 组第 6000 步、同步方式、训练原句，默认 9 次。时间很短只做 3 次，充裕时可预选 18 次。无条件则 0 次，提前中止也保留结果。详见[现场卡](FIELD_20261217.md)与[当前结果](RESULTS.md)。

- **P7-01～03**　新增纯离线记分与备份校验工具 `scripts/field_c.py`。核对 18 行顺序与文档一致，3 条英文原句与 v1 和 C 组报告相同。测试覆盖颜色与位置覆盖、额度、跳号、接管、未判定、提前结束及零回合。没有创建正式实机结果。同步客户端、现场零发送、停止与接管验收仍待完成。
- **P5-03 / P7-04**　以服务器时钟北京时间 18:54:48 为快照，B 在 1870/6000 步，ACT 待 B 复验后启动。本次只读检查服务器状态，未改训练参数和队列。在本地私有目录 `checkpoints/field_C_20261217/` 备份固定 C 组推理所需文件，路径受 Git 忽略。训练优化器、整套 Python 环境和图像缓存不在本次推理备份内。使用已有私有 SSH 连接从服务器项目目录读出文件，以下用 GPU 指代该 SSH 连接，P 代表服务器项目目录，S 为服务器共享依赖目录。
- **P6-01**　本机沙箱内无法读取驱动，在主机执行 `nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv` 读出 RTX 4090 Laptop 16376 MiB。采集环境 Python 包为 torch 2.10.0+cpu、LeRobot 0.5.0、Transformers 5.5.4，缺 sentencepiece。与训练环境不一致，未改采集环境，尚未证明本机推理可用。现场需要确认服务器可用或另行验证兼容推理环境。没有连接机械臂或授权运动。

本次文件传输命令的脱敏等价形式如下。避免覆盖已有备份。服务器固定版本基座目录为 `checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0`。

```bash
ssh GPU 'cd "$P" && python3 -B scripts/milk_training_status.py'
out=checkpoints/field_C_20261217
mkdir -p checkpoints
mkdir "$out"
ssh GPU 'cd "$P" && tar -cf - checkpoints/C_20261215/{plan.json,stats.json,latest.json,finished.json,step_006000/{checksums.json,sample_predictions.npy}} outputs/P5-02/20261215/{pi05_data.py,train_milk_pi05.py,environment.txt,torch28-praxis.patch} outputs/P5-03/20261215/{verified_C.json,verified_C.npz} outputs/P5-01/20261215/freeze28.txt -C "$S/openpi-cache/big_vision" paligemma_tokenizer.model -C "$P" checkpoints/C_20261215/step_006000/expert.safetensors' | tar -xmf - -C "$out"
mkdir "$out/base"
ssh GPU 'cat "$P/checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0/model.safetensors"' > "$out/base/model.safetensors.partial"
(cd "$out/base" && echo '0eb11ca9587678c1d2ef8cf32807c29f8ce53a2bfdfc1aa4a4c96f16fca59b0f  model.safetensors.partial' | sha256sum -c - && mv model.safetensors.partial model.safetensors)
PYTHONPATH="" ../.venv-piperx/bin/python -B -m unittest discover -s tests
git diff --check
```

本地执行 `python3 -B scripts/field_c.py check`，基座、专家权重、分词器、统计、训练脚本、适配器共 6 项 SHA-256 均与原运行记录一致，检查点与离线报告相符。48 项本地测试、文档相对路径检查及 `git diff --check` 通过。记录在 `outputs/P7-01/field_20261217/`。本轮未运行实时推理或实机验证。
