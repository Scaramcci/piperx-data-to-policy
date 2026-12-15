# 模块 5 · π0.5 数据适配和训练

[项目计划](PROJECT_PLAN.md) · [数据规范](DATA_SPEC.md) · [执行记录](EXECUTION_RECORD.md)

**12 月 15 日调整**　本轮训练按已启动的队列收尾。现场固定 C 组第 6000 步，暂停实机选型和 A/B/D 部署。下文涉及多候选同台评测的内容仅保留设计依据。见[现场卡](FIELD_20261217.md)。

训练计划使用 LeRobot 和 PyTorch，固定版本见[依赖依据](EXECUTION_RECORD.md#官方依据与固定版本)的 S1 和 S2。通过导出的参数表验证 `train_expert_only` 的冻结行为。分别记录预测序列长度与实际执行步数。

## P5-01 锁定实现、基座与服务器环境

**目标、执行者与位置**　维护者只在后续授权执行阶段安装/加载；项目专用 Linux 服务器环境。

**前置与输入**　P2-01服务器资源与路径；S1/S2版本，不需机器人运动。

**操作步骤**

1. 获取S1指定commit的LeRobot到third_party/，保存工作树diff及依赖锁。该版pyproject要求Python>=3.12，pi extra包含相关模型依赖；用独立环境，不升级Mac控制环境。
2. 读取该版本安装说明与pyproject后安装，运行lerobot-train --help，保存GPU可见性与torch版本。先确认包/视频解码，再下载完整模型；训练/数据/模型磁盘预算由清单估算。
3. 基座使用S2的lerobot/pi05_base固定revision，另固定tokenizer来源revision与条款。HF元信息可见不等于已能加载；下载仅发生后续任务，保存文件hash，使用本地快照路径防止漂移。
4. 基座config默认device=mps、push_to_hub=true且预设32维/三视角；明确覆盖为服务器CUDA、本地不发布、PiperX 7维真实features和两视角。保存resolved配置而非盲用Hub config。
5. train_expert_only=True为第一方案，启用或不启用gradient checkpointing/混合精度由P5-02测量。三组 π0.5 使用同一微调方案，首轮关闭 MEM、RTC 和相对动作。RTC 执行实验见 P6-05。

**命令／实现契约**　已有静态入口lerobot-train（pyproject指向lerobot.scripts.lerobot_train:main）。安装后先--help；训练配置由P5-03生成，不提供未经核对完整启动命令。待建立scripts/resolve_train_config.py：合并基座+项目配置，检查device、push、features、数据hash及预算，输出运行快照。

**输出**　outputs/P5-01/run_id/env_lock、help.txt、source_versions.json、model_inventory.json、resolved_draft.json；third_party/与checkpoints/base本地。

**验收**　GPU和依赖可用，固定基座完整可加载；没有自动发布；PiperX维度/视角覆盖生效。

**失败处理**　加载失败先基座/代码版本→依赖/精度→文件完整性；内存不足先短跑探测不全量训练。无法兼容时列证据再选锁定稳定版或openpi，不悄悄切换实现。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P5-02（等P4-03）。

## P5-02 单样本到短跑与资源探测

**目标、执行者与位置**　维护者服务器运行，用户可审关键帧；不连接机器人。

**前置与输入**　P5-01、P4-03 的 milk_pi05_v1、DATA_SPEC 映射。先验 SHA256SUMS，复现真实双相机与七维批次，检查 GROOT 依赖是否阻塞策略导入。

**操作步骤**

1. 读取一个真实样本，把raw→LeRobot→processor→model每层字段/shape/dtype和动作七维打印；比较接近/闭爪/释放时刻。禁止随机样本替代语义验收。
2. 加载匹配processor：默认QUANTILES归一化后将state离散成语言token，非直接连续状态头。双图键名按DATA_SPEC，224模型图像处理只有一处；核对RGB、通道顺序和实际缺视角mask。
3. batch1前向，检查loss/梯度、有效action维与action_is_pad。当前源码对真实action维截断loss并处理[B,H]时间padding；未知中间标签不能仅靠自造mask蒙混，按P4拒绝/裁断。
4. 将真实action经normalize→unnormalize，验证7维和夹爪方向、量纲、顺序及允许范围；另将模型预测反变换，记录超限但不下发。当前绝对动作不需要状态相加，避免重复反归一化。
5. 少量示教过拟合检查与短跑：建议10步先看更新/保存恢复，再100步诊断；保存warmup和学习率实际调度。导出所有requires_grad参数路径、数量、梯度，确认VLM不更新、动作专家/投影有更新。
6. 从batch1逐步加倍测稳定训练step的峰值allocated/reserved、nvidia-smi占用、编译开销、稳态steps/s及数据等待；OOM回退上一可持续值留余量。保存/重载后用固定输入和noise/seed复核输出，不用loss下降代表真机成功。

**命令／实现契约**　待开发scripts/check_policy_contract.py、probe_training.py，复用官方loader/processor/optimizer。正常与异常测试：错关节顺序、m/mm、重复norm、缺相机、action_is_pad形状错、全padding拒绝；脚本只读或离线训练，不import硬件适配器。

**输出**　outputs/P5-02/run_id/keyframes、mapping_report.json、roundtrip.csv、trainable_params.csv、resource_probe.json、train.log、reload_check；checkpoints/short_run。

**验收**　batch可前向更新，映射往返满足dtype工程容差并经物理单位核查；冻结生效、checkpoint可恢复；资源为真实测值，无硬件发送。

**失败处理**　loss异常保存坏batch查时间/单位/norm→mask→优化；OOM查batch、冻结是否生效、精度与并发，不改动作含义省显存。回对应P4/P5重验，不盲降学习率。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P5-03；P6-01可用短跑模型仅做离线。

## P5-03 冻结训练配置并训练首个模型

**目标、执行者与位置**　维护者服务器执行，用户确认计算上限。

**前置与输入**　P5-02 短跑通过，核对 P4 的 v1 训练资格。P7-01 先固定预算和选择规则。全量 train，无独立 val，训练损失仅供诊断。

**操作步骤**

1. 写train_pi05.yaml和experiments.yaml：固定基座/代码、数据release及split/hash、七维动作、视角、train-only stats、有效batch、更新步数、seed、AdamW/schedule、保存节点与训练模块。
2. 第一轮采用固定更新步数S和有效batch B，S由短跑吞吐及允许GPU小时确定。报告总窗口曝光S×B及平均每episode采样次数；不是每条轨迹相同epoch。梯度累积若启用记录microbatch×accumulation×GPU数。
3. 先训练 C 全量 180 条，再训练 A 分层随机 90 条和 B 质量精选 90 条。三组各自从同一基座初始化，禁止用 C 续训 A/B。保存日志、loss分维、吞吐、资源和异常，所有结果为空直到实际生成。
4. 保存预定数量checkpoint。首个部署候选可先用固定最终步checkpoint；完成P6后统一以固定开发布局自主成功率选型，同分选较早，所有组同候选数量/规则，不看最终测试。
5. 记录中断恢复的optimizer/step/rng/data版本；不同数据或参数另开run，不假装resume。输出模型及processor/norm绑定的deployment manifest。

**命令／实现契约**　生成后以实际lerobot-train --help核对参数名，保存完整真实命令；必要时用配置文件入口，以该commit parser确认。resolved配置校验失败禁止启动，push_to_hub显式false。

**输出**　checkpoints/experiment_id/seed/；outputs/P5-03/run_id/命令、配置、训练/开发日志、资源、deployment_manifest.json。

**验收**　训练完成可重载，数据/模型/统计绑定，候选规则一致，结果仅表示训练链路通；首模型是否抓放在P6验证。

**失败处理**　训练正常真机差先回P6核接口再检查覆盖；中断只从可校验checkpoint恢复；预算不足缩所有对照的相同S，不单独给某组更多选型机会。

**交接**　按[执行交接模板](EXECUTION_RECORD.md#执行交接模板)追加真实命令、版本、状态、产物、遗留问题；更新该任务状态。下一步 P6；P7对照继续。

## P5-04 ACT 基线模型对比

**输入**　D 与 C 使用完全相同的 180 个父回合、双图、七维状态和绝对动作。核对锁定版本 ACT 的输入能力。将标准指令解析为三维目标颜色独热向量，拼接至 ACT 状态输入，单独配置归一化，输出仍为七维。记录适配代码、特征顺序和词表。禁止把目标位置、真实结果或回合号作为提示。

**训练与验收**　同一画面和状态分别切换三种目标，核对训练和部署端编码一致、条件实际进入网络。完成单批、短跑、保存重载及离线轨迹检查。记录更新步数、样本曝光、参数量、峰值显存、GPU 小时及推理延迟。与 C 使用相同开发选型规则、同步执行和配对布局，报告各自输入与计算预算差异。D 的显式颜色条件只评估指定颜色抓放，改写指令的语言理解由 π0.5 单独评测。

**交付**　`outputs/P5-04/<run_id>/` 下保存训练日志、配置、条件检查、资源报告及模型清单。沿 P6 独立验收后参加 P7 的 C/D 对比。

## 现场人员清单

仅审阅关键帧与配置、确认GPU额度；本模块不发机器人命令。

## 执行交接

> 新会话请先读 [PROJECT_PLAN](PROJECT_PLAN.md) 与最新[执行记录](EXECUTION_RECORD.md)，保留已有证据。服务器并行推进 P5。沿用已核实的 CPU 环境，先解决 GPU 兼容、tokenizer 授权和基座加载。短跑测反向显存及吞吐，再按冻结预算训练；先训 C 并交现场开发测试，再完成 A、B 及 P5-04 的 ACT 基线。将实际输入、产物、验收和阻塞写回原任务编号。
