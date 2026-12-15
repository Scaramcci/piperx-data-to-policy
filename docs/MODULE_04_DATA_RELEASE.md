# 模块 4 · 质检、格式转换与数据版本

[项目计划](PROJECT_PLAN.md) · [数据规范](DATA_SPEC.md) · [执行记录](EXECUTION_RECORD.md)

[DATA_SPEC](DATA_SPEC.md)定义数据层和字段；quality.yaml是阈值的唯一来源。basic_valid只表示结构与控制语义有效，不保证任务成功或高质量。

## 规则表（实现与校准任务，不是已测阈值）

| ID | 输入与逻辑 | 阈值依据 | 等级／人工动作 | 修复后验证 |
| --- | --- | --- | --- | --- |
| Q01 | 文件hash、解码、帧索引、必需字段/shape/dtype/NaN | schema精确检查，非有限必拦 | block，恢复文件或排除 | 完整解码/逐行读取 |
| Q02 | 时间单调、重置、clock map、帧龄、缺帧 | P2实测时序；半个目标周期仅初始告警参考 | warn/block，关键事件人工复核 | 原时间轴与事件联合回放 |
| Q03 | 多包状态组装、seq和命令发送结果 | P2控制新鲜度和最大组装偏差 | block无可信action/state窗口 | 七通道齐全且seq可查 |
| Q04 | 单位/符号/关节范围/速度 | 当前设备配置与P2实测，不能用百分位替代硬限位 | block，查协议/设备；禁止越界数据训练 | 映射往返、反馈与配置一致 |
| Q05 | 命令-反馈误差及变化率 | P2机械滞后基线，按阶段校准 | warn；机械故障则block | 非接触/接触分别检查 |
| Q06 | 近重复、静止长段、哈希/源区间 | 精确重复直接分组，近似阈值用参考集 | group/warn；保留正常等待 | 子集计数及split无泄漏 |
| Q07 | 指令/对象/抓取结果冲突 | P1词表与P3人审 | review，修标签或标失败 | 回放确认，不篡改原指令 |
| Q08 | 夹爪开合、接触、抬起/释放附近缺口/跳变 | P3事件区间与时间不确定范围 | review/block，关键段缺失则排除 | 事件前后帧、命令和反馈 |
| Q09 | 相机角色、control_source、复位/接管边界 | 安装hash与事件记录 | block不明来源窗口 | 双视角与源区间核查 |

规则输出必须含episode/frame/测量值/阈值版本/severity/evidence；任务失败与数据损坏分列，不能以失败率替代质量率。

## P4-01 实现质检并校准人工参考集

**目标、执行者与位置**　维护者实现，用户复核；Mac/服务器数据环境。

**前置与输入**　P3-03参考集、P2时序/控制范围，DATA_SPEC。

**操作步骤**

1. 实现Q01–Q09，先跑正常和明确破坏副本：缺字段、NaN、错单位、时间倒序、遗漏发送、chunk跨来源。禁止自动删raw。
2. 用参考集校准速度/时序/误差告警，保留测量分布和手工依据；用独立审核部分统计TP/FP/FN及实际案例。硬件硬限位不可为减少误报放宽。
3. 正式每批全部审核warn/block，再对自动通过按颜色/布局/session抽20%为起点，不足10条全审；对自动排除也抽检误杀。所有样本仍做P3轨迹级核验。
4. 发现单位、映射、时间或关键接触系统漏检，冻结同批并全查/重算；修改阈值生成新规则版本，不覆盖旧报告。

**命令／实现契约**　待开发src/quality.py、scripts/check_quality.py，配置输入manifest/schema/quality，输出rules.jsonl与review_queue；解码异常记录定位并继续下条，汇总非零退出。error/review/accept分开，未知阈值不可默认通过。

**输出**　configs/quality.yaml；outputs/P4-01/run_id/rules.jsonl、calibration.md、confusion.csv、review_queue.jsonl。

**验收**　所有人工造硬错被拦；真实参考集误报漏报有分母；自动通过抽检可回溯；技术实现通过不等于质量统计可靠。

**失败处理**　误报查真实快速动作/接触再调阈值；漏报先查字段与时间映射；规则变动重跑该规则全批及结构检查。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P4-02。

## P4-02 处理决策与不可变版本链

**目标、执行者与位置**　维护者转换，用户裁决语义疑点；Mac/服务器。

**前置与输入**　P4-01报告、P3审核、固定raw manifest。

**操作步骤**

1. raw不可变；basic_valid保留结构/单位/可控范围通过的记录；reviewed追加全量轨迹审核和问题处理；train_release仅选用途允许的accepted监督。各层manifest引用父版本，不复制修改raw。
2. 数据损坏不可恢复→隔离并排除；元信息/索引错误有证据→修正；时序不确定/关键接触缺帧→复核或排除；录制正确但任务失败→analysis_only。完整成功expert优先监督。
3. 已确认有效human_correction可单独监督，但保留接管前状态上下文、切换时刻和父轨迹；自主失败默认不监督，reset排除。首次质量对照不混入新的纠正来源。
4. 按P2冻结网格重采样：图像选时距合格的原帧并保留index/age；状态只在短、连续、同模式区间插值，动作作为真实下发的分段常值保持，不虚构中间命令。夹爪跃迁、接触、控制切换、长缺口不跨越插值。
5. 时间修正只用已证实clock map/记录错误，保存前后与证据，不通过移动动作对齐机械滞后。裁剪保留完整任务含必要上下文，裁片不增独立计数；重建chunk边界与padding。
6. 每个stage按输入hash+代码/参数hash缓存，临时写入校验后封存；中断后仅重跑不完整阶段，修改规则只重算相关层。

**命令／实现契约**　待开发src/processing.py、scripts/process_dataset.py，输入原始manifest/审核/processing配置，输出派生帧表、frame_map和changes；拒绝未解单位/跨源窗口/未审疑点，零有效行标excluded不假成功。

**输出**　data/basic_valid/revision/manifest.jsonl、data/reviewed/revision/manifest.jsonl；data/derived/revision/frame_map.parquet、changes.jsonl；outputs/P4-02/rebuild_log.jsonl。

**验收**　任何训练帧可追溯原视频/命令/审核；关键事件未被平滑；中断恢复与一次小批结果一致。

**失败处理**　修正改变action语义返回P2/P3，不能只再导出；重复job不重复计数；坏文件只重建受影响stage，保留旧版本。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P4-03。

## P4-03 导出LeRobot并冻结训练版本

**目标、执行者与位置**　维护者实现导出；服务器数据环境，用户审图。

**前置与输入**　P4-02 reviewed manifest，P1 split，S1锁定LeRobot v3源码。

**操作步骤**

1. 先开发单episode导出，使用LeRobotDataset.create→add_frame→save_episode→finalize（静态核对）；按DATA_SPEC映射双RGB、反馈state、实际发送action与task文字，使用该版writer管理meta和视频offset，不手改版本号。
2. 导出当前反馈为state[t]，action[t]为对应该观测的下一次有效发送目标；用P2因果时间契约审查，不能用未来反馈当动作。每个源frame/index保存在sidecar。
3. 按session/布局族/parent/近重复组冻结train/val；所有子集可追溯完整父轨迹。读取每episode首中尾及事件帧，比较raw与导出数值/图像；全量loader扫描并检查action_is_pad。
4. 只从训练子集拟合统计；每个规模/质量组各自train-only stats，同组训练部署共享同hash，不从全候选或val借统计。记录stats差异也是数据流程的一部分；如需固定stats另列受控实验。
5. 从固定raw、代码、配置和审核重建小版本，比较manifest、数值、分组和视频帧；编码不可逐字节一致时记录像素容差及codec，不谎称hash一致。
6. 以已导出的 180 条 v1 为共同池，按 P7-01 生成两个 90 条子集并分别计算统计。C 与 D 共享父轨迹，评测与训练始终隔离。

**命令／实现契约**　待开发scripts/export_lerobot.py与verify_release.py。S1 create真实参数含repo_id、fps、features、root、robot_type、use_videos；writer记录task。先按锁定接口开发并测试坏shape/缺task/缺视频/越episode边界。导出是本地操作，push默认false。

**输出**　data/train_release/release_id/合法LeRobot v3目录；source_manifest.jsonl、split.json、schema.json、frame_map、norm统计与hash；outputs/P4-03/verification.md。

**验收**　逐行可读，双视频与action/state对齐，训练与独立验证无交集，实验组之间的重叠可追溯，norm仅来自训练，干净目录重建通过；实际条数不冒用计划预算。

**失败处理**　视频索引错查writer/finalize与编码；统计维度错回映射；发现泄漏重建split/stats并作废相关训练，不只改报告。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P5-02；P7-01形成对照清单。

## P4-04 自动化数据质检工具

**起点**　复用 `scripts/build_milk_pi05.py`、`scripts/check_milk_pi05.py` 和 v1 的 audit 证据。现有脚本绑定批次、固定计数和本机输出路径。把这些输入改为显式参数，原始数据和已封存版本保持只读。

1. 支持训练包独立检查和携带原始日志的完整追溯。检查双视频解码、帧数、回合边界、动作来源、时间偏差、指令和布局，标记误触、复位、可疑重抓及停顿。缺少源日志时明确哪些检查未执行。
2. 区分硬错误与质量排序。通过硬检后按动作平滑度、停顿、重抓、邻盒扰动和同步质量评分，记录各分项和证据帧。画面语义不确定时交人工复核。按 P3-03 参考集校准并在选 B 前冻结规则和同分处理。
3. 输出逐条 CSV、异常关键帧、分层覆盖、阈值版本与运行摘要。用缺视频、跨回合、错量纲、旧动作和重复父 ID 样例回归。对 v1 重跑核对 180 条和 53,382 帧，解释差异，同一输入与配置应复现排名和入选清单。

**交付**　离线 CLI、用法、测试和 `outputs/P4-04/<run_id>/` 质检报告。把质量分与审核依据交给 P7-01，通用工具开发可与 C 的服务器验证并行。

## 现场人员清单

审核告警与关键接触段；决定可追溯修复或 analysis_only；不为达到数量配额接受不明样本。

## 执行交接

> 新会话请先读 [PROJECT_PLAN](PROJECT_PLAN.md) 与最新[执行记录](EXECUTION_RECORD.md)，保留已有证据。服务器并行执行 P4-01～03。先验试采导出与源日志，再按批冻结。训练启动时只读该 release；异常批次隔离，核查现有原始资料并记录对覆盖的影响。将实际输入、产物、验收和阻塞写回原任务编号。
