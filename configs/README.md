# 配置职责与运行校验

[`task.yaml`](task.yaml) 是任务设计草案。现场参数填写在本地的 `hardware.local.yaml` 和 `control.local.yaml`，两者在 Git 中忽略。当前[离线 CLI](../docs/MODULE_02_COLLECTION.md#离线入口)的 `--config` 接收合成回合的 JSON 元数据覆盖。数据字段和待验证事项见[数据规范](../docs/DATA_SPEC.md)和[执行记录](../docs/EXECUTION_RECORD.md)。

| 配置文件 | 对应任务与必需内容 |
| --- | --- |
| `hardware.local.yaml` | P2-01：主机/允许目录、设备身份、CAN传输/连接、固件/SDK、相机序列号/安装hash、服务器访问别名；实地枚举，不硬编码旧端口 |
| `control.local.yaml` | P2-02/03：每关节/夹爪单位与符号、当前限位/速度/新鲜度、stop实现/状态确认、watchdog、重新arm要求；厂商资料与现场验证证据 |
| `task.yaml` | P1/P2-04：对象/词表/目标、成功边界、settle_duration/timeout、布局容差；尺秤/重复摆放/试采测量 |
| `collection.yaml` | P1/P2-04：用途矩阵、session、操作者、通道、原始采样参数、输出根、封存策略 |
| `processing.yaml` | P2-03/P4-02：clock map、频率、最大帧龄/组装偏差、重采样/保持规则、裁剪和chunk边界、处理版本 |
| `quality.yaml` | P3/P4-01：规则ID、字段、阈值/依据、等级、人工参考集、校准/独立审核集、分层抽检seed和比例、批次回查规则 |
| `dataset.yaml` | P4-03：schema、features、release/split/group、source manifest、LeRobot版本、统计来源/hash |
| `train_pi05.yaml` | P5：代码/依赖/基座/tokenizerrevision、device、train_expert_only、dtype、有效batch/更新步数/seed、optimizer/schedule、save/eval节点、push=false |
| `train_act.yaml` | P5-04 的 ACT 版本、目标颜色编码、双图与状态映射、预算、选型与重载记录 |
| `deploy.yaml` | P6 同步、异步、RTC 分模式记录队列和过期处理、兼容性、模型/processor/schema/stats绑定、图像键、物理动作约定、H/K/频率、max_obs_age/timeout、单回合generation、RPC范围、stop配置引用 |
| `experiments.yaml` | P7-01：A/B/C/D 各组清单、固定项/变化项、分层覆盖、训练预算、初始化/seed、模型选择、资源上限 |
| `eval.yaml` | P7-01/02：开发与最终布局、泛化措辞、执行方式、配对 ID、顺序、回合数、成功定义版本、重试/追加评测上限、日志/视频输出 |

## 12 月 17 日现场范围

[现场卡](../docs/FIELD_20261217.md)只使用 C 组第 6000 步和 v1 英文指令。下次部署不得直接沿用 task.yaml 中的中文草案或实验快照内的旧选型方案。四组配置保留作训练追溯。

## 解析流程（待开发）

基础配置→命名实验覆盖→显式CLI覆盖，保存每个覆盖来源和最终resolved快照/hash。路径解析为所在机器绝对路径，验证文件、可写目录、设备与模型身份；未解析值用null＋unknown_id，运行前按阶段必需项检查，拒绝用默认示例绕过关卡。

P5训练字段需映射锁定版本TrainPipelineConfig/PI05Config，并用实际lerobot-train --help核对，不承诺此项目YAML可直接被上游解析。基座config携带mps/push_to_hub/32维特征等值必须显式覆盖并在resolved中检查。首轮采用绝对动作、专家训练、关闭MEM/RTC；若改变则新实验配置。

dry_run默认true、enable_motion默认false、push_to_hub默认false；缺限位/stop验收/有效许可时使能失败。记录配置不能代替现场当前安全确认。生产运行输出不可覆盖，恢复须核对checkpoint step、optimizer、数据/config hash。

校验器验收样本：缺固件/相机映射、错统计域、错7维顺序、旧模型hash、K>H、未知split、同parent跨集合、超预算、未确认停止等分别拒绝；合法小样例输出resolved并保留来源链。配置哈希变动使相关缓存和部署许可失效。

## 预算测量

服务器记录GPU型号/UUID、可用显存而非假定卡数；训练记录batch、梯度累积、峰值allocated/reserved、稳态steps/s及编译耗时。采集记录任务/复位秒数与有效率；审核记录逐条分钟；存储记录raw/派生/导出/视频与checkpoint各层字节。按候选规模×实测分位数估算范围和重试成本，再由用户确认上限。8张48GB不能视为单卡384GB。

每次训练冻结 dataset revision、父轨迹清单和本组 train-only 统计。experiments 记录 π0.5 的 90/90/180 预算、覆盖匹配及包含关系，单列 ACT 全量基线与运行成本；eval 固定布局实例 × 三色指令、平衡顺序、计划分母、重试上限和 checkpoint 哈希。以上为历史设计，实际执行范围见[阶段总结](../docs/PROGRESS.md)。
