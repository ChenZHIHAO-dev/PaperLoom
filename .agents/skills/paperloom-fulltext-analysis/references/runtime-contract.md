# 当前运行契约：narrative-v1

- `narrative.py`负责单次公开双语生成、提示词hash、基本格式检查和完成缓存；system规则在`policies/narrative.md`，正文／元数据在user消息，全部已取得文字保留且只发送一份。
- `automatic.py`负责材料选择、后台队列、共享预算和只读缓存投影；`materials`负责公开完整正文优先及完整摘要回退。`ANALYSIS_WORKFLOW`缺省为narrative，旧AUTO_REVIEW不启用第二次请求。
- 一次返回`sections`下的problem、evidence、method、validation；每项为text_zh、text_en和可选source_ids。中英为同事实的连贯自然段，不返回逐条claims／facts／checks／issues，不设最低字数。
- 后端要求可解析的完整JSON、必要字段和非空双语正文。有效编号解析为冻结原文的逐字引用；未知编号舍弃并记私有诊断。引用是相关材料，程序不以数值、单位、比较词、语言比例或语义支持判定拦截正文。
- 新完成任务`review_status=ai_generated`，公开阶段为generating、validating_format、completed或generation_failed，api_progress为0／1至1／1。界面不要把生成完成解释为严格事实核验通过。字段`supported`是旧接口兼容状态，仅表示有生成正文。
- 页面显示连续段落和每栏目统一折叠的相关来源；旧fragment仍保留引用与段落的映射，不把合并引用当作每句话都被支持。来源页码和偏移只来自实际材料。
- 普通GET只读、零下载／队列写／模型调用；切语言投影同一持久缓存。读取已有合格旧结果不改变其原生成／审阅来源。旧失败、原响应及账本保持不变，不自动补发或重标通过。
- 全文可用则使用全部已取得正文，真实取得失败才回退完整摘要；模型失败不降级范围。单份输入超界先失败，不能截文或变成多次调用。输入／输出应用上限留空、thinking、SSE／900秒均保留，提供商限制仍适用。
- 每个实际请求原子计入公私共享UTC日额度。已发送／未知中断的请求不重复，失败保留安全原因和私有原响应；思考字段不公开。传输中止或不完整stop仍为失败，不把半成品当完整解读。

本轮只验证离线机制，不新增真实API调用；当前代码通过不意味着真实模型语义合格。完整试验应单独记录实际调用、材料、页面及费用结果。

## Legacy two-phase contract

下文只保留给显式legacy_review模式及历史任务维护；与新narrative模式冲突的强制审阅、逐论断／数量门槛不适用于当前默认流程。

### 程序边界与定位

- `analysis/runtime.py`：载入三份运行时规范、计算缓存策略hash、构造单一JSON契约、验证结构化数量和最终审阅覆盖。
- `analysis/policies/common.md`：两种语言、完整材料、来源ID、量名／条件／变体、四项深度及未知内容规则。
- `analysis/policies/generate.md`和`review.md`：分别约束初稿、全量来源审阅与一次修正版；不请求或公开模型隐式思考。
- `analysis/provider.py`：新workflow覆盖旧生成提示词，保留提供商JSON／深度分析配置，无应用输出Token参数时不发送两个上限字段。
- `analysis/pipeline.py`：事务领取固定attempt0/1，保存初稿审计、预算等待／中断状态和最终缓存，调用前检查材料／策略变化。
- `analysis/automatic.py`：普通后台调度和缓存；`smoke.py`受控单篇调用同一流程，不能用旧repair追加第三次。
- `analysis/preflight.py`：只读导出初稿、最终稿、来源定位、量值及诊断，不是部署必需的人工审核步骤。

初稿claim在原text_zh/text_en/source_ids基础上新增facts数组。每个fact包含quantity/value/unit/comparison/setting/variant/source_ids；value为无逗号的单十进制或科学计数值文本，comparison是=、<、>、<=、>=或~，无量纲unit为空。每个叙述中的数值须有共享fact支持，引用必须取自本claim。程序校验字面量值、单位和比较符，不宣称能独立理解所有量名。

第二次返回`analysis`（完整四项和conditions）及`review`（checks/issues）。checks覆盖每条最终claim，来源ID与其一致；issues保留发现的问题及corrected/removed/unresolved处理结果。存在unresolved、unsupported、uncertain或最终校验失败就不发布。报告中自称通过或置信度不能绕过后端门槛。

公开元数据analysis_stage：generating、validating_draft、reviewing、validating_final、completed或quality_review_failed。api_progress是0..2/2；chunk_progress仍表示单输入part进度。成功review_status=automated_review_passed，automated_review只含安全计数；失败不展示初稿。source_reviewed是以前显式原文校正发布版，二者不能混淆。

系统提示词现包含本次冻结材料的引用ID闭集、格式示例及来源／语义／数量审阅顺序；claim-support-v2为每条最终论断要求私有双语来源支撑摘要。温度0.2、深度分析保留、整篇输入和不发送应用输出Token上限。用户要求格式不必过严：公开引用上限16、有效重复引用去重；四个固定栏目保留充分内容与依据要求，但分段数不是验收目标。序数、明确变量下标、中文万／k和科学记号只作确定性解析，原始模型正文、量值及来源不改；真实漏数、错误比较符、语义或来源问题仍拒绝。

validation_runs.py是维护入口，默认只读；普通自动流程无该依赖。私有审阅support摘要不能充当正确性证明，15条正文未改也不是失败的充分条件：正确正文可保留，存在的错误未修才是验收失败原因。

系统提示词和实际HTTP请求按事实优先组织：每claim先facts／source_ids再双语说明；审阅先列待检初稿和完整诊断，消息末尾携带完整来源。适配层重建navigation后再次保持来源顺序，正文逐字哈希及单份发送已有离线验证。HTTP失败仅内部保存有界解析出的状态码和安全厂商码，公开使用固定中英原因，区分模型未开通、模型／IP限制、内容拒绝、冻结及停用；不保存错误正文或密钥。api_progress表示返回的模型阶段结果，不代表HTTP请求数、收费次数或内容通过。

权限恢复入口只供明确维护操作，不替代实际云端权限确认，完整约束见运行步骤。

公开两阶段响应增加无损容器兼容：仅在finish_reason=stop、四项解读和四类实验条件完整且无重复JSON键时，允许补一个根对象闭合符、把误置的sections.conditions移回conditions；审阅响应仍必须原有analysis/review完整。不增删或改写任何论断、数字、facts、来源ID或审阅结论。原始响应与归一化前后SHA保留内部审计；字符串／数组／内层对象截断、length结束、缺失字段、冲突容器仍拒绝。新增step训练迭代单位，与运行次数、秒数、样本数和序列长度分开；明确矩阵维度乘号及时间下标作词法解析，不改变原文。

format_recovery.py仅恢复升级前同job尚未发出的原定审阅；其默认只读预览、digest和私有审计边界见运行步骤。初稿内容不因结构整理直接发布，第二阶段的内容与来源门槛不变。

长耗时请求可配置ANALYSIS_STREAM=true；兼容端点以SSE持续接收，仍只在完整stop和[DONE]后执行格式／内容校验，不向页面展示半成品。usage使用最后有效的累计统计，不把分片累加；思考字段仅消费后丢弃，原始可见回答及已有partial审计仍私有保存。ANALYSIS_TIMEOUT_SECONDS接受5..3600秒；长正文可按提供商能力配置1800秒。流式总截止时间之外，连接／单次静默读取最长60秒，可见内容1MiB、单行／事件256KiB、总传输64MiB有界；这些是传输安全边界，不是应用Token上限。提供商在同次请求改返JSON可直接处理，不重发。独立provider_timeout固定原因与其他连接失败分开；失败仍计共享额度且不自动重试。传输开关不改材料／模型／语义策略或增加任何调用机会。该支持目前只有离线验收，Pro真实流式成功尚未验证。

维护者明确更换模型并授权额外一次审阅时，可用review_transfer.transfer复用旧API初稿。仅接受完整正文、旧初稿完整且原审阅因连接／等待失败而无任何输出或用量的任务；目标模型必须不同，正文及语义规则不变。默认只读，apply绑定源行和策略摘要；私有paper_analysis_review_transfers保留来源／目标与原因，原任务和账本不改。新任务seed0标记no_network及reused_no_network，0／0仅表示本轮没有重新生成，旧Pro用量仍在原账本；只为phase1预留一次实际调用。公开draft_origin说明初稿模型，最终model为审阅模型。不得把逻辑阶段2／2说成这轮发了两次请求，也不得把跨模型追加算进旧两次预算。失败、重启、跨日或切换传输参数不增加新机会；禁止转移链、覆盖已有目标缓存及普通浏览／调度器自动转移。本地构建审阅失败且未发送HTTP的seed也不被旧账本迁移补记为收费。普通新论文仍使用一次生成＋一次审阅。

公开审阅响应还兼容完整review容器误置analysis.review的格式错误：仅在root无review、已有checks／issues完整且移出后analysis仍为四项＋四类条件时提升到root.review；可以与单个根闭合符补齐组合，原字符串、facts、引文ID、审阅结论和原始响应均不改。冲突、缺内层字段、重复键和真正截断仍拒绝。升级前已付费的final若只因这类格式失败，final_revalidation.revalidate可默认只读预检，并在绑定摘要后零模型调用恢复同job。每次仍执行原有runtime.finalize全部来源／双语／数量／审阅校验；不合格就不写入。原失败响应、data、诊断和状态保存在私有paper_analysis_final_revalidations；原调用账本逐行保留，成功结果持久化及语言缓存不增加费用。该恢复不是再次审阅或代理改稿；普通未来任务在提供商适配器内自动完成这类无损结构兼容。
