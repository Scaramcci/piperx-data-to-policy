# PiperX 数据规范

唯一字段规范。P2-02 已用合成回合验证原始记录格式，真实源单位和设备行为待现场核对。物理及训练映射通过后登记正式 schema_version，规范变更应使对应数据、模型和部署缓存失效。

## 1. 原始目录、时间与来源

每个原始回合位于 `data/raw/<session_id>/<episode_id>/`，包含以下文件。

- `meta.json`：episode_id、parent_episode_id、session_id、operator_id（匿名）、task_id、instruction_id/text、target_object_id、target_id、layout_id、split_role、control/config/schema版本、start/end、outcome、abort原因、各文件hash和完整性状态。
- `fixed.mp4`、`wrist.mp4` 及各自的 `fixed_frames.csv`、`wrist_frames.csv`。字段包括 frame_id、device_timestamp（未知null）、device_clock_id、host_receive_ns、host_clock_id、video_index、valid、error。host_receive是接收而非曝光；视频帧时间与编码PTS分开。
- `leader_targets.jsonl`：source_seq、host_receive_ns、raw CAN引用、具名目标、单位、valid。可选leader_feedback另存，不假设主臂目标就是反馈。
- `commands.jsonl`：command_seq、host_send_start/end_ns、intended_target、limited_target、protocol_payload、send_result、control_source、request_id/chunk_index（策略时）。真实发送的 limited_target 为训练 action 首选。send_result 单独记录驱动结果，sent=null 表示发送结果未知或只完成部分批次，sent=false 表示无已知发送。发送意图在调用前写入 events.jsonl。
- `follower_state.jsonl`：state_seq、各关节/夹爪值、每子包receive_ns、snapshot_span_ns、raw CAN引用、mode/status、valid。六关节来自多包，最大新鲜度与组装偏差按P2设限。
- `raw_can.jsonl`或原始CSV：role、host_receive_ns、can_id、payload_hex、direction（rx/tx）、发送结果。旧日志缺direction/tx时不可猜补。
- `events.jsonl`、`before.jpg`、`after.jpg`、`resolved_config.json` 和 `completion.json`。正常或中止均封存；reset单独episode或区间，必须可排除。

示例 ID 为 `piper_session_demo_0001`。绝对时间只作运行索引；单调钟用于时序，记录clock_origin_ns。设备钟映射t_host=a*t_device+b按session/重连分段保存拟合残差和证据；不直接减Mac与服务器monotonic。不可测曝光保留unknown，不能把接收时间改名曝光。

状态时刻t取因果可用反馈（≤观测截点、未过期），图像按最大帧龄和两视角偏差选取；动作标签为该观测之后对应的实际下发目标，记录send相对t的偏差。若多个动作落入一格，采用冻结的首个未来目标/分段保持规则并保留frame_map；P2/P4用事件验证后才可训练。禁止用未来从臂实测反馈冒充指令或整体平移消除机械滞后。

## 2. 物体、布局与结果模板

| 文件 | 必需字段 |
| --- | --- |
| `objects.csv` | object_id、color_id/word、brand/package、length/width/height_mm、mass_g、fill_state、deformation、measurement_precision、photo、measured_at |
| `instructions.csv` | instruction_id、text、target_color_id、template/synonym、annotation_source |
| `targets.json` | target_id、frame_id、valid_polygon、upright_required、settle_duration、release_definition |
| `layouts.jsonl` | layout_id/family、frame_id、objects[{id,x_mm,y_mm,yaw_deg}]、target_pose、camera/calibration_id、tolerance_xy/yaw、photo、reachable_status |
| `collection_matrix.csv` | slot_id、layout、target、instruction、session/split_role、planned/actual_episode_id、status、repeat/recollect_of |

成功：目标身份正确，完全位于批准收纳内区、直立并由托盘稳定支撑、夹爪已分离，维持task.yaml的稳定观察时长，且自主回合全程无接管。物体触碰边缘但仍完全支撑/在内区按冻结规则判；悬挂或伸出边界为placement_failure；倾倒首版失败；仍夹着不算完成。遮挡无法判则uncertain并复核，不擅自当成功。

`outcome` 取 `success`、`failure`、`uncertain` 或 `aborted`。独立记录 `failure_reason` 与 `data_issue`。

- wrong_object：抓取非指令目标；empty_grasp：闭爪后未有效持物；slip：持物后意外掉落。
- placement_failure：错误区域、边缘悬挂、倾倒、未完全松爪；timeout：冻结最大时长内未完成。
- execution_error：硬件/服务/记录链路异常；human_takeover：自主段结束，另记assisted_outcome。
- 原始损坏、可修复错误、语义不确定、任务失败为四类处理原因，失败不自动等于数据坏。

## 3. 七通道与模型字段

首版项目定义：从臂实测关节位置＋夹爪开口为state，实际下发的绝对目标为action；不使用主臂原目标替代经过offset/限速的从臂命令。用弧度和米作为项目规范单位，SDK/API/原始CAN各层单位必须分别核对，禁止重复缩放。

| 源具名字段 | 模型槽 | 项目单位 | 反变换和验收 |
| --- | --- | --- | --- |
| follower.joint_1 / sent.joint_1 | state/action[0] | rad | q1同名；按已核对协议转单位/符号 |
| follower.joint_2 / sent.joint_2 | [1] | rad | q2同名；正负方向P2验证 |
| follower.joint_3 / sent.joint_3 | [2] | rad | q3同名；零位P2记录 |
| follower.joint_4 / sent.joint_4 | [3] | rad | q4同名；Piper_X固件/模式符号须核验 |
| follower.joint_5 / sent.joint_5 | [4] | rad | q5同名；禁止复用别模式的符号补偿 |
| follower.joint_6 / sent.joint_6 | [5] | rad | q6同名；腕部线缆约束另验 |
| follower.gripper / sent.gripper | [6] | m开口宽度 | 增大表示张开，现场验证；力矩/使能不是第7维 |

旧原型将joint CAN整数/1000解释为deg，gripper整数/1000为mm；这是代码解码事实，须按当前固件协议复核。若成立，CAN joint→rad=int/1000×π/180，gripper→m=int/1e6。SDK若已输出rad/m则不再套上述转换。范围、速度和符号源在control.local.yaml逐关节记录；未确认任何一维禁止使能和正式训练。数值往返容差由dtype与源量化决定；浮点测试不能替代方向现场验收。

| LeRobot/模型字段 | 形状与类型 | 约定 |
| --- | --- | --- |
| observation.state | float32[7] | 以上反馈，顺序固定 |
| action | float32[7] | 以上实际下发目标，绝对量 |
| observation.images.fixed | video RGB H×W×3 uint8（保存）；loader张量按实际接口核验 | 固定相机，序列号/安装hash绑定 |
| observation.images.wrist | 同上 | 腕部相机，不能靠索引或键名猜物理角色 |
| task | string，经writer关联task_index | 固定词表指令，写模型processor要求的task字段 |
| timestamp / frame_index / episode_index | writer生成 | 原始时间另有frame_map，不丢源时戳 |
| action_is_pad | bool[B,H]（loader batch） | true代表episode尾超界；不得跨父轨迹/控制源/缺口 |

S1当前PI05为max_state_dim/max_action_dim32、默认chunk_size50/n_action_steps50；这不是PiperX频率/执行长度。真实output_features为7维，模型内部padding到32，损失/预测回到真实7维；以单batch确认，不能沿用Hub原32维features。当前源码确有action_is_pad时间mask，不是任意逐关节缺失mask；全padding窗口拒绝，中间无效必需标签裁断或排除。动作chunk不得跨reset、接管边界或源episode。

图像固定RGB，保留原始分辨率，模型路径按选定processor一次性resize/pad到224；记录HWC/CHW、uint8到float规则及变换哈希。两个真实视角配置为模型输入；基座预设三视角需显式覆盖并核验missing image行为，不复制固定图冒充另一视角。部署缺任一必需相机则停止，不临时改训练定义。

首版use_relative_actions=false、MEM/RTC关闭。QUANTILES归一化调用锁定processor，保存实际q01/q99等统计与实现；只用当前训练子集拟合。π0.5在该配置把归一化state离散写入prompt。norm前后应对真实样本往返验证常值维/超范围处理，按锁定版本核对公式。训练保存pre/postprocessor及统计hash；部署服务器只反归一化一次，客户端接收physical_absolute七维目标。

## 4. 标注阶段、事件与审核

轨迹必填meta身份/指令/对象/目标/布局/批次/用途/outcome；control_source区间为expert/policy/human_correction/reset。数据quality_status=pending/accepted/needs_review/excluded与training_use=supervision/analysis_only/reset分开。

阶段区间采用左闭右开 `[start_ns, end_ns)`，各段互不重叠。空闲或未知段可标 `idle` 或 `unknown`。失败后按实际终止位置填写。

- approach：开始向对象运动至close_start。
- grasp：close_start至物体离开支撑且持握稳定；无lift_off则以失败结束。
- transport：稳定持物至release_start。
- release：release_start至物体稳定支撑且夹爪分离。
- retreat：完成释放后撤离；recovery失败恢复，reset准备下一回合。

事件包括task_start/end、close_start、lift_off、slip、release_start、takeover、return_to_policy、abort；保存不确定时间范围、判断依据、frame/command引用。

标注记录：episode_id、标签/区间、value、source=human/rule/model、annotator、tool_version、confidence/uncertain、evidence、created_at、annotation_seconds；修改记录old/new/reason/reviewer/revision/review_seconds。规则候选不自动等于人工确认。
正常/空抓/纠正/复位/遮挡歧义五例见P3-02；原始指令不能为把抓错变成功而修改，真正录入错误须有现场证据并保留原值。

## 5. 数据层与版本

| 层 | 进入条件 | 内容与训练权限 |
| --- | --- | --- |
| raw | 任一录制，包括失败/中止 | 不可变文件和完整性状态，不能直接全量监督 |
| basic_valid | 文件/单位/时间/控制范围硬检查通过 | 可有任务失败、待审和低质量；仅候选池 |
| reviewed | 全量轨迹核验、必要精标和疑点处置 | accepted/needs_review/excluded及用途；不确定不训练 |
| train_release | accepted且supervision，split及变换冻结 | LeRobot、source manifest、frame map、修改记录、schema/norm和hash |

manifest至少含parent IDs、source path/hash、group_id、schema/代码/参数/审核版本、frame interval、用途/状态、split、输出hash。原始只读，修复新revision；中断按stage输入/参数hash恢复。质量阈值唯一在quality.yaml，源于P2测量＋P3参考集，不在多文档复制数字。

全量核对轨迹级标签；试采全部精查。正式自动通过分层精查20%起点，少于10条全审，告警/失败/纠正优先全部精查；P3/P4实际抽样清单与比例均保存。已知损坏不进入任何训练对照。人工参考集校准与独立审核分开；报告TP/FP/FN及范围，不以告警数宣称准确率。

## 6. 计数、划分与动作溯源

一次完整抓放为一条独立示教，两相机一条；裁片保留parent、不增独立数；复位另计；纠正报片段数及父回合数，不与完整示教混称。raw数、损坏排除数、有效训练数、val数、policy回合数、接管数、重采数及有效秒数分别报告。

按session、布局族、parent和近重复组分train/val；相邻帧、裁片、同源重新编码不跨split。dev/final是真机协议集合，不是训练数据子集；最终失败不回流当前训练。嵌套规模按独立父轨迹和条件分层，不重复拼片凑数。

单动作追踪字段：episode_id、request_id、generation_id、obs_host_ns、camera_frame_ids/age、state_seq、model/schema/stats_hash、response_receive_ns、chunk_index、planned_execute_ns、predicted_target、limited_target、command_seq、send_result、feedback_seq、stop_reason。未发送也记录sent=false，拒绝响应保留原因。

## 7. 真机回合结果契约

rollouts.jsonl每计划回合至少一行：run/episode/attempt/retry_of、model/checkpoint_hash、data_revision、train_seed、layout_group/id、instruction/object、actual_pose_error、order、before_photo、config_hash、start/end、steps、autonomous_success、takeover、assisted_success、outcome/failure/data_issue、timeout、video/step_logs、latency摘要。
未知成功置null并复核；系统错与安全中止保留计划分母，额外报告条件分母。人工接管救回成功不算自主成功；软件结束不是任务成功。回合/布局block/训练seed三层分开统计，帧不能作独立样本。

以下是结构示例。

```json
{
  "episode_id": "example_001",
  "control_source": "policy",
  "autonomous_success": false,
  "takeover": true,
  "assisted_success": true,
  "failure_reason": "slip"
}
```

### 批次台账与正式评分

每批按用途分列计划原始录制数、实际录制数、有效独立训练数、独立验证数、裁片数、定向补采数和评测回合数；失败、接管、复位分别计数。按 parent ID 去重，已纳入的试采和补采另列来源，不再加到总计。正式回合关联固定和腕部视频、观测来源、控制来源、实际发送及反馈、时延和起始照片。区分计划席位与实际 attempt；未执行记录原因，补测链接原席位，评分按预注册分母。
