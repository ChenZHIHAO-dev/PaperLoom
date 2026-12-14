# 单次连贯解读运行步骤

默认`ANALYSIS_WORKFLOW=narrative`，全库受控开发保持`ANALYSIS_ENABLED=false`。保留已选模型、密钥、双语、thinking、stream和900秒等待，输入／输出应用上限留空。实际生成规则来自`narrative.py`与`policies/narrative.md`，不是模型自己读取skill。环境更改需重建后端容器运行环境，源码／提示词改动通过宿主挂载热更新。实际私有地址和凭据不写入文档或日志。

从项目根执行，按机器替换docker compose／docker-compose。PAPER_ID、DAILY_CAP使用当前已授权值，日额是公私共享UTC请求额度，不是每篇追加费用：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP
```

预览无下载／排队／模型调用。只有当前任务授权真实单篇试验时才运行：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --single-part --allow-abstract --run
```

默认新任务一次生成双语四项并基本检查后保存，没有自动第二审阅或修正。正文专项验收省略allow-abstract；该参数仅允许真实取得／解析失败后的完整摘要，不允许节选。已有同材料成功缓存复用；失败／未知中断不通过重复命令、重启、改日额或切语言隐式增加请求。

验收正文连贯、方法／实验讲清、中文默认／英文同事实、范围真实、相关原文与持久缓存、失败可读、刷新／重开／切语言零调用。先用离线提供商与浏览器样例检查机制；测试数据不得写入真实论文的成功缓存。真实内容只按实际收到的模型返回报告，不人工改稿冒充自动成功。新状态ai_generated，不是严格事实核验。

## Legacy two-phase maintenance

以下原说明专属于显式`ANALYSIS_WORKFLOW=legacy_review`和历史任务维护，不是默认单次流程，也不授予新增付费调用。保留旧失败、来源修正、授权范围与账本；原两次限制、digest恢复和跨模型入口按其原约束执行，不将旧未合格文本重标为新成功。

### 仅API自动闭环的受控单篇运行

从项目根目录执行。按当前机器使用`docker compose`或`docker-compose`。PAPER_ID、JOB_ID与DAILY_CAP替换为真实值；DAILY_CAP是已授权的公私共享UTC日上限，不是给每篇追加的额度。

配置在服务器私有`.env.local`：`ANALYSIS_AUTO_REVIEW=true`、`ANALYSIS_BILINGUAL=true`；保留已选`ANALYSIS_THINKING=true`及整篇输入／省略输出Token上限。受控单篇保持`ANALYSIS_ENABLED=false`，避免全库启动。环境修改后按项目部署说明重建后端，先保存恢复备份。不要把密钥或完整环境文件输出到聊天。

只读预览（不下载、不排队、不收费）：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP
```

已有授权时执行单篇：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --single-part --allow-abstract --run
```

该命令自动完成一次生成＋一次全量来源审阅与必要修正，无需review-file。即便初稿通过程序检查也执行第二次。全文专项验收应省略`--allow-abstract`；该参数只在正文确实获取失败后允许完整原摘要回退，不允许节选，也不把摘要记为全文成功。`--single-part`在收费前拒绝分块计划；新流程本身也有此保护。

等待时记录具体阶段、api_progress及attempt是否已发；预算用完只处理未发送阶段，不再执行已完成或不确定的阶段。任务失败后不要换job、换日期、改策略或用旧repair/retry入口绕过最多两次。不得追加第三次API作为审核或格式修补。不可解析／截断／网络失败保留真实记录，不盲重发。

用户明确要求改进规则后重新验收，且代码／提示词已实质修正时，使用独立维护入口，不修改旧任务。先不加`--run`只读预览，确认父任务、规则hash、完整材料和两次日额；已有本次授权时再运行：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --new-validation-of FAILED_PARENT_JOB_ID --validation-reason 'Authorized changed-rules acceptance after implementation improvements'
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --new-validation-of FAILED_PARENT_JOB_ID --validation-reason 'Authorized changed-rules acceptance after implementation improvements' --run
```

该入口不开放给浏览器／调度器；每个父任务永久仅一次child，child不能再作为父任务。规则未变化、材料或基础模型配置变化、全库分析开启、旧任务未失败、额度不足两次都会拒绝。原因只进入内部审计，不作为模型修正意见；旧响应和费用保留。重复命令复用同child，失败／跨日／重启均不新开一轮。总费用应分别报告旧轮和新轮，不能把新轮叫作旧任务内的第一次修正。

内部诊断包可只读导出：

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.preflight --paper PAPER_ID --job JOB_ID --output /tmp/source-review-pack.json
```

包保留初稿与第二次final analysis并区分不可用响应；不输出提供商原始报文、思考或私有笔记，不调用finalize或模型，不改任务状态。默认stdout仅摘要，--output只能新建文件。用`docker compose -f compose.dev.yaml ps -q backend`获取CONTAINER_ID，再按需传出到忽略目录：

```sh
mkdir -p .local
docker cp CONTAINER_ID:/tmp/source-review-pack.json .local/source-review-pack.json
```

验收页面四项是否实质讲清方法和实验，原文引用能定位、所有数字及其含义一致，中文默认／英文同事实、原题和引文不变；刷新、重开、语言切换和后端重启继续读同一结果。验收代理发现问题应如实报告，不能手工修正文案后仍称“仅API两次通过”。当前source_reviewed旧校对版可保留阅读，但不等同于新流程自动成功样本。

### 已确认权限修复后的受控恢复

本地预览只检查材料、配置和预算，不验证云端授权。模型目录可查询也不证明Key已获推理权限。先由维护者确认云端服务和白名单修复，再使用显式维护入口；普通GET／定时任务／smoke.run不会自动恢复。

    docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --recover-provider-auth AUTH_FAILED_JOB_ID --validation-reason 'Maintainer confirmed provider access was corrected'
    docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --recover-provider-auth AUTH_FAILED_JOB_ID --validation-reason 'Maintainer confirmed provider access was corrected' --run

只接受初始认证／模型或IP限制失败，且旧任务恰有一个failed attempt0、没有任何模型正文／usage／未知模型响应。保留旧任务和原费用记录；为恢复后生成＋审阅另建最多两请求child，预留两次共享额度。每个父任务仅一个child，不能开链，重复或跨日不增加机会；原因只进内部审计，不发给模型。该入口不以改变提示词hash伪造新授权，也不恢复有输出、内容拒绝或不确定中断的任务。地域地址修正可接受，同模型／材料及其他基础策略仍必须一致。

### 完整初稿仅因容器格式失败：续原定审阅

不要为纯格式问题再次生成。先确认原任务只有一个failed attempt0，错误为invalid_model_response，原始提供商finish_reason=stop，且新parse_public_content能够无损恢复完整四项／实验条件。普通新任务已在提供商适配器自动进行同样的确定性归一化；下面仅用于升级前已付费且尚未发送第二阶段的任务。

```sh
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --resume-parsed-draft JOB_ID --validation-reason 'Lossless container normalization; continue original unsent source review'
docker compose -f compose.dev.yaml exec -T backend python -m app.analysis.smoke --paper PAPER_ID --max-calls DAILY_CAP --resume-parsed-draft JOB_ID --validation-reason 'Lossless container normalization; continue original unsent source review' --expected-digest PREVIEW_RECOVERY_DIGEST --run
```

默认预览严格只读、不建表、不预留额度、不联网；先检查ready、同一job、normalization操作、diagnostic_count和remaining budget。apply必须绑定刚才预览的digest并在事务内复核。仅为原定attempt1预留一次共享额度，原attempt0费用记录不变；原失败响应／data／诊断和操作原因保存在私有paper_analysis_format_recoveries中。内容和原始响应逐字保留，审阅请求仅含原始API初稿、现有程序诊断和全部冻结原文，不含维护原因或开发代理语义意见。初稿不会直接发布。

同一任务只能续尚未发送的review。已发送、失败、未知中断、完成、重复命令或跨日均不获得第三次机会。创建审计后的重复命令可使用最初preview digest；首次apply前任务变化仍拒绝旧digest。材料、模型、规则变更或不完整初稿均拒绝。未发送的review因本地构建失败终止时可以释放其预留，不释放真实／不确定已发记录。

### 长耗时传输配置

长耗时请求可配置ANALYSIS_STREAM=true；兼容端点以SSE持续接收，仍只在完整stop和[DONE]后执行格式／内容校验，不向页面展示半成品。usage使用最后有效的累计统计，不把分片累加；思考字段仅消费后丢弃，原始可见回答及已有partial审计仍私有保存。ANALYSIS_TIMEOUT_SECONDS接受5..3600秒；长正文可按提供商能力配置1800秒。流式总截止时间之外，连接／单次静默读取最长60秒，可见内容1MiB、单行／事件256KiB、总传输64MiB有界；这些是传输安全边界，不是应用Token上限。提供商在同次请求改返JSON可直接处理，不重发。独立provider_timeout固定原因与其他连接失败分开；失败仍计共享额度且不自动重试。传输开关不改材料／模型／语义策略或增加任何调用机会。该支持目前只有离线验收，Pro真实流式成功尚未验证。

保持全库开关关闭；先完成离线校验和请求形状预检。真实任务已发两次后，打开stream或延长等待不会重置次数，也不会自动重发。原定review已超时且可能计费时，先保留失败与原初稿，再向维护者说明额外请求的费用不确定性；没有明确新增授权不调用第三次。不得通过更换日期、transport或job冒充仍是原两次预算。

### 明确换模型后，仅复用已付费初稿审阅一次

维护者明确更换模型并授权额外一次审阅时，可用review_transfer.transfer复用旧API初稿。仅接受完整正文、旧初稿完整且原审阅因连接／等待失败而无任何输出或用量的任务；目标模型必须不同，正文及语义规则不变。默认只读，apply绑定源行和策略摘要；私有paper_analysis_review_transfers保留来源／目标与原因，原任务和账本不改。新任务seed0标记no_network及reused_no_network，0／0仅表示本轮没有重新生成，旧Pro用量仍在原账本；只为phase1预留一次实际调用。公开draft_origin说明初稿模型，最终model为审阅模型。不得把逻辑阶段2／2说成这轮发了两次请求，也不得把跨模型追加算进旧两次预算。失败、重启、跨日或切换传输参数不增加新机会；禁止转移链、覆盖已有目标缓存及普通浏览／调度器自动转移。本地构建审阅失败且未发送HTTP的seed也不被旧账本迁移补记为收费。普通新论文仍使用一次生成＋一次审阅。

这是独立维护函数，不是普通失败重试选项。先使用当前get_settings()配置调用transfer(settings, PAPER_ID, SOURCE_JOB_ID, reason=内部授权说明, max_calls=已有共享日额)取得transfer_digest；默认不写库或联网。确认本次用户已明确授权跨模型额外请求后，才用同一函数加apply=True、expected_digest=该摘要。当前受控入口要求ANALYSIS_STREAM=true和ANALYSIS_TIMEOUT_SECONDS=900。授权说明不进入模型输入或公开页面。精确请求只含旧初稿、现有程序诊断与完整冻结原文；不加入开发代理语义意见。

### 已返回final仅有容器格式错误，零调用恢复

公开审阅响应还兼容完整review容器误置analysis.review的格式错误：仅在root无review、已有checks／issues完整且移出后analysis仍为四项＋四类条件时提升到root.review；可以与单个根闭合符补齐组合，原字符串、facts、引文ID、审阅结论和原始响应均不改。冲突、缺内层字段、重复键和真正截断仍拒绝。升级前已付费的final若只因这类格式失败，final_revalidation.revalidate可默认只读预检，并在绑定摘要后零模型调用恢复同job。每次仍执行原有runtime.finalize全部来源／双语／数量／审阅校验；不合格就不写入。原失败响应、data、诊断和状态保存在私有paper_analysis_final_revalidations；原调用账本逐行保留，成功结果持久化及语言缓存不增加费用。该恢复不是再次审阅或代理改稿；普通未来任务在提供商适配器内自动完成这类无损结构兼容。

默认调用revalidate(settings, PAPER_ID, JOB_ID, reason=内部说明)只读取得revalidation_digest；ready且现有授权允许恢复缓存时，才加apply=True与expected_digest执行。入口无模型、下载、预算预留或重试路径；部署时可硬拦service.generate/provider.build_opener以验证零网络。独立来源核对用于开发样本验收，不是API输入或部署依赖。
