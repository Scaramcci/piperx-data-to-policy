# 执行记录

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
| U10 | 数据有效率、审核成本与总预算 | 双方P2/P3/P4/P7，budget/costs | 决定50→100→300，质量池不足先补/缩范围 |
| U11 | 发布账号/许可/脱敏与范围 | 用户P7-04，DATASET_CARD/publication_manifest | 仅阻塞公开发布，不阻塞本地合规研究与文档 |

需要用户明确选择：实际物体/包装和托盘、服务器及存储额度、现场监护与可操作时间、发布范围/许可/账号。频率、动作映射、batch、阈值等由指定测量任务取得，不把所有未知推回用户。改固件/更换传输硬件/扩大任务范围先给证据与影响再决定。

## 当前任务状态

| 任务 | 状态 | 证据／下一动作 |
| --- | --- | --- |
| DOC-01 文档与静态审计 | `pass` | 本文来源；未执行硬件任务 |
| DOC-02 桌面演练与结构检查 | `pass` | 见本文末尾；不代表实验完成 |
| P1-01 | `blocked` | 完成桌面盘点和填写表。等待实物、称量、托盘内区与照片（U1） |
| P1-02 | `blocked` | 布局与矩阵字段就绪。等待桌面坐标、重复复原与可达证据（U1/U3/U6） |
| P1-03 | `blocked` | 已记录用途和候选预算。实际分组、配额和矩阵等待对象及布局确认 |
| P2-01 | `blocked` | Mac 和服务器资源已盘点。现场设备身份、连接权限、固件及个人 GPFS 配额仍待确认（U2/U3/U7） |
| P2-02 | `needs_review` | 采集与停止契约、23 项假设备测试通过。真实适配器和现场停止关卡待验（U2–U5） |
| P2-03 | `not_started` | 按模块生成真实证据后更新 |
| P2-04 | `not_started` | 按模块生成真实证据后更新 |
| P3-01 | `not_started` | 按模块生成真实证据后更新 |
| P3-02 | `not_started` | 按模块生成真实证据后更新 |
| P3-03 | `not_started` | 按模块生成真实证据后更新 |
| P4-01 | `not_started` | 按模块生成真实证据后更新 |
| P4-02 | `not_started` | 按模块生成真实证据后更新 |
| P4-03 | `not_started` | 按模块生成真实证据后更新 |
| P5-01 | `blocked` | 固定版 LeRobot CPU 环境已安装。待解决 CUDA 运行条件、官方 tokenizer 授权及基座权重预算 |
| P5-02 | `not_started` | 按模块生成真实证据后更新 |
| P5-03 | `not_started` | 按模块生成真实证据后更新 |
| P6-01 | `not_started` | 按模块生成真实证据后更新 |
| P6-02 | `not_started` | 按模块生成真实证据后更新 |
| P6-03 | `not_started` | 按模块生成真实证据后更新 |
| P6-04 | `not_started` | 按模块生成真实证据后更新 |
| P7-01 | `not_started` | 按模块生成真实证据后更新 |
| P7-02 | `not_started` | 按模块生成真实证据后更新 |
| P7-03 | `not_started` | 按模块生成真实证据后更新 |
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
