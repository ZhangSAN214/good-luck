# 架构细则（从 CLAUDE.md 搬出）

本文件从 CLAUDE.md 搬出，章节编号保持不变。

## 1. 当前范围

提问时选择四种模式之一（讨论 / 协同 / 个人作答 / 头脑风暴），或选「自动」让分诊小组先给建议（`UserChoice.workflow`，存于 `sessions.workflow`）：
- **讨论模式**（`discussion`，默认）：所选档位全员上桌 → 独立作答 → 互评 → 修订 → 汇总 →（分歧时询问是否升级）→ 结束
- **个人作答**（`solo`，R13）：在所选档位里按预计调用成本挑最便宜的一位（题目需要的能力标签如 vision 先作硬条件，无人满足时放宽），流程 `solo_pipeline: [answer, reveal]`，没有统筹、互评和汇总；自选时只能勾一个模型；不支持媒体输出。这是中立性规则 9「所选档位全员上桌」的唯一例外，选人仍只看档位、标签和价格
- **头脑风暴**（`brainstorm`，R16，2026-10-23 升级为“灵感爆发”）：所选档位全员上桌（统筹不提点子）。`ideate`（按随机种子给每位组员抽一种发散手法 `brainstorm.lenses`（与成员是谁无关，人多于手法时循环），提示词 `ideate/v2` 只多一句“你抽到的是 X”；每人最多 `max_ideas` 个点子，最后一个自由发挥）→ `crossbreed`（每人随机拿到 `crossbreed_sample` 个别人的点子，永远不含自己的：杂交 / 反转放大 / 挑刺补救）→ `vote`（每人看别人的点子与杂交出的新点子，随机顺序、不含自己的，选最多 `vote_picks` 个按 新颖 / 可行 / 价值 打 1～5 分，另投一个黑马；排名由代码 `core/ideaboard.py` 算：总分 → 票数 → 编号）→ `organize`（`organize/v2`：统筹整合成思维导图，并为投票前 `top` 名写对比表、前 `stories` 名写场景故事、第 1 名写行动方案（最小试验 + 三步走）、黑马写理由；不改排名）→ 揭晓。导图数据 `core/mindmap.py` 同一份渲染成 Markdown 大纲、Mermaid mindmap 和 SVG（文字全部转义；网页放进 `<img>`，命令行 `roundtable mindmap <id> -o 文件.svg|.md|.mmd` 保存，.md 含点子榜）。网页「灵感结果」（`web/js/ideas.js`、`web/css/ideas.css`）用页签切换九种看法，每种回答一个问题、都来自同一份数据：灵感墙（按导图分组的便利贴，越受票越大）、象限图（新颖 × 可行，投票平均分）、点子榜、杂交谱系（父点子 → 杂交 / 反转出的子点子）、路线图（最小试验 → 三步走 → 下一步）、故事板、对比矩阵（投票分数条 + 统筹的文字对比）、黑马大卡、卡片式导图（SVG 仍可下载）；可一键导出完整 Markdown 文档（产出里的 `document`）。点子榜数据含全部点子（没票的排最后），导图条目带来源编号 `refs`。统筹整合失败时导图降级为按成员分组，点子榜（投票排名）仍保留。最终答案 = 点子榜各部分 + 大纲 + Mermaid 代码块。不支持媒体输出；不触发升级询问。旧流程 `[ideate, expand, organize, reveal]`（配 `ideate/v1`、`organize/v1`）仍可用，旧会话按存下的流程恢复。分诊小组（`panel/v2`）可以推荐头脑风暴（票数相同时排在个人作答之后、讨论之前）。
- **各方式的招牌结果**（避免雷同）：个人作答 = 一份答案；讨论 = 最终答案 + 共识 / 分歧 + **纠错记录**（网页在汇总后列出互评挑出的问题与作者是否采纳，只用已有数据）；协同 = 合并成品 + 分工看板与采纳情况；头脑风暴 = 灵感结果页；办公室 = 交付 + 工资单 / 绩效。网页选方式时提示“适合什么、会得到什么”。
- **协同模式**（`collab`）：统筹拆分子任务 → 成员自荐（擅长什么、为什么）→ 统筹按自荐和能力标签分配（每人至少一块）→ 按依赖分批并行完成 → 交叉审查（不审自己的）→ 作者按审查修改 → 统筹合并成完整成果（标注每份成果的采纳情况）→（把握低时询问是否升级）→ 结束
**自动模式 / 分诊小组**（R15，`UserChoice.workflow = auto`）：路由前，几位最便宜的模型（`routing.panel`，只看档位和价格）各用同一份提示词 `panel/v1` 给一条极短的 JSON（难度、作答方式、一句理由），代码汇总：作答方式多数票（票数相同取更便宜的）、难度取中位数、档位按 `tier_by_difficulty`；规则已判断为简单题时不调用小组。**只推荐不执行**：弹出 `triage` 确认卡片（采用建议 / 改用其他方式与档位，附各自预计花费 / 停止），用户回复后会话的 `workflow` 与档位改成具体值，再走普通路由。小组的调用记为 `step=triage` 计入本题花费与预算；卡片里不出现模型名。
**对比实验**（R14，`roundtable bench`）：`benchmarks/*.yaml` 题库（题目文字发给模型，判分方式和标准答案不发；判分只用规则：数字 / 精确 / 关键词，不调用模型）；`core/bench.py` 逐题逐模式（个人 / 讨论 / 协同 × 档位）运行并自动回答确认卡片（继续、不升级），结果存 `bench_runs`（迁移 12），累计花费到 `--max-usd`（默认 $2）就停。输出各模式 × 类别的正确率、平均花费、平均耗时和“每答对一题花费”，可导出 CSV / JSON。**自洽投票基线**（2026-W44 革新例会采纳）：`--modes vote:budget[:次数]` 把同一题用个人作答跑几次（默认 5，种子依次加 1），按题型取出答案计票（数字题比数字、精确题比文字，开放题用第一份），多数答案判分；花费合计，记为 `vote5` 一行，用来回答“多人讨论值不值多花的钱”。
**附件**（阶段 14，网页上传按钮与拖放在阶段 18）：图片、PDF、Word .docx、文本、mp3 / wav 音频、mp4 / mov / webm 视频，见下方 §2.8。
**办公室模式**（R17，`docs/OFFICE.md`，O1 已完成）：AI 是员工、token 是工资；`models.yaml` 的 `office_role: manager` 指定经理（用户选择），其余为员工。O1 只做展示：`core/office/` 的名册（工资标准 = 价格，本月已领工资按调用记录）与工资单（按 `session_view()` 汇总，揭晓前不含模型 id），网页「员工」页与「用量」页的工资单。O2（已完成，默认方式）：`office_pipeline` = 分诊（经理）→ 办理（一位员工，search / fetch 只在经理判断需要时提供，`call_model(exclude_tools=)`）→ 过目（经理，退回改一次 `fix`），步骤在 `core/steps/office.py`，阵容 `LineupBuilder.build_office`，确认门槛 `routing.confirm_threshold()` 按方式取单人办上限。O3（已完成）开会：分诊结果 `mode: meeting` 时，`handle` 改为开会（`speak`：点名的 2～3 位员工按随机顺序各发言一次，后发言的看得到前面的发言；`decide`：经理拍板写结论与纪要，即交付），`check` 跳过；预计超过开会上限时步骤抛 `NeedsApproval`（卡片 kind `office`，引擎的 `STEP_CARD_KINDS`），确认后的开会预估经 `TableState.extra_estimate_usd()` 计入超支保护。O4（已完成）项目分工：分诊结果 `mode: project` 时本桌 `handle` / `check` 跳过，引擎 `_maybe_project` 另开一张桌子（只有项目组成员，主办经理统筹，`office.project.pipeline`，状态直接为 approved，不算升级）；项目组桌子上 `TableContext.step_overrides`（`office.project.step_params`）与 `reviews_per_item` 生效；最后 `office_review` 由另一位经理（`role: reviewer`）验收，退回时主办经理改一次（`office_revise`）。O5（已完成）绩效：`core/office/performance.py` 从办公室会话的产出与调用记录推算（不另存），`office.performance`（`enabled`、`min_jobs`）；分诊名单附绩效，`pick_by_rule` 只在工资相同时参考通过率；清零时刻存 `app_settings`（迁移 14）。
**防偷懒**：每位成员的作答、互评、修订都做实质内容检查，空泛的打回重做一次，仍不合格标记"敷衍"；每位成员的**贡献**（被采纳的要点、有效评审与问题、被作者采纳的问题、重做与敷衍次数）按桌记录，界面显示本场与历史。

| 角色 | 由谁担任 | 做什么 |
|---|---|---|
| 规划员 | 最便宜的可用便宜档模型；规则能判断时不调用 | 只估计答案长度（用于花费预估），不影响谁上桌 |
| 组员 | 所选范围内除统筹外的**全部**可用模型 | 独立作答、互评他人答案、根据评审修订 |
| 统筹 | 从上桌的模型中按轮换规则选出，本题不作答 | 讨论：读修订后的答案，输出共识、分歧、最终答案；协同：拆分、分配、合并 |

**全员上桌**（规则在 `config/routing.yaml`）：

| 成员档位 | 谁上桌 |
|---|---|
| 节电模式 = 便宜档全员（默认） | 所有可用的便宜档模型：一个当统筹，其余为组员；汇总有未裁定分歧或把握低时**询问**是否用全力模式重做 |
| 全力模式 = 旗舰档全员 | 所有可用的旗舰模型 |
| 自选 | 用户勾选的模型（至少 `min_members + 1` 个），可指定其中一个当统筹 |

- **不按难度减人**，省钱靠选档位。没有可用渠道的模型无法上桌，记为"缺席"（卡片与面板只显示人数，名单在揭晓后 / 匿名关闭时显示）。
- **互评**：每份答案由 `reviews_per_answer`（默认 3）位其他组员评审，分配均衡、不评自己、由 seed 决定；组员较少时等于全员互评。
- **升级从不自动执行**：满足条件时总是弹卡片（升级 / 采用当前结果 / 停止）。
- **执行前预估花费**，并给出各档位的预估；超过单题确认门槛（默认 $0.30）先请用户确认（可改用其他档位）。
- **每题记录**（`RoutingRecord`）：答案长度判断及来源（规则 / 模型 / 默认）、规划员花费、档位与阵容、缺席、预估与实际花费、是否升级及原因。
- **匿名开关**（提问时选择，默认**关闭**）：关闭时界面、API、命令行全程显示真实模型名与每次调用的渠道，没有揭晓步骤；开启时成员用**塔罗牌代号**（22 张大阿卡纳随机分配，不含任何身份信息），结束后由用户点"揭晓身份"。**称呼**：匿名关闭时成员叫"昵称·模式"（厂商昵称 + 档位名，如"鲸鱼娘·全力"，统筹为"昵称·模式（统筹）"），界面、过程区、交接链、贡献统计、成员之间互相称呼（提示词里）都用它；匿名开启时一律用塔罗牌代号。昵称与模式名在 `personas.yaml`。**身份遮蔽只在匿名开启时做**：发给模型的内容不含模型 id、厂商名、昵称（题目和附件里本来就有的名字保留，不遮）；匿名关闭时**不做任何遮蔽**（成员原文、生成提示词、工具描述都原样发出，成员互称昵称）。
- 输入可带附件（§2.8）；讨论模式可选输出图片 / 语音 / 视频、协同模式可有媒体子任务（§2.10）；成员可以用**工具**（§2.9）运行代码、写文件、生成图片、联网搜索，产出代码、图表、Word / Excel / PPT / PDF 等文件。
- **不做**（见 PLAN.md "后续扩展"）：人设模式、记录官与会议记录、多轮群聊、语音合成、视频处理。（图片生成已作为成员的工具提供，见 §2.9。）

## 2. 架构规则（必须遵守）

### 2.1 配置驱动
- `config/models.yaml`：
  - `channels`：调用渠道。每个渠道有 `adapter`（`openai_compat` / `anthropic` / `gemini`）、`kind`（`aggregator` 聚合平台 / `direct` 官方直连 / `local` 本地）、`base_url`、`key_env`（**只写环境变量名**）、可选 `extra_body`、`param_aliases`（该渠道的参数改名，如 OpenAI 直连把 `max_tokens` 改为 `max_completion_tokens`）。
  - `models`：`id`、`vendor`、`tier`（`flagship` 旗舰 / `budget` 便宜档，启用的模型必填）、可选 `aliases`（别称，用于身份遮蔽）、`price`（输入/输出每百万 token，可选 `cached_input`）、`tags`、`enabled`、可选 `params`、画图模型的 `image_api`（`chat` 对话接口返回图片，如 Gemini 图像模型；`images` 走 OpenRouter 的 `/api/v1/images`，gpt-image 系列只能走这个；路由上也可覆盖），以及按优先顺序排列的 `routes`（每条：`channel`、该渠道上的 `model` ID、可选 `price` / `params` 覆盖）。
  - `office_role`（R17）：`manager` 经理 / `staff` 员工（默认）；经理必须 `seat: true`。只在办公室模式生效。
  - 标签词表含媒体类：`vision`、`transcribe`、`image_gen`、`image_edit`、`tts`、`stt`、`video_gen`、`music_gen`（后两个预留）。媒体模型 `seat: false`（不上桌、不占座位），可有 `tier`；视频 / 转写 / 语音按秒 / 分钟 / 字符计价，用 `media_price: {unit, usd}`（`price` 写 0），可被路由覆盖；**图像模型在 OpenRouter 上按 token 计价**：`price.output` 填图像输出价格，`image_tokens` 填一张图的典型输出 token 数（只用于预估和渠道没返回用量时的记账，`providers/cost.py` 的 `image_cost`），实际费用一律以渠道返回的 `usage.cost` 为准。
- `config/roundtable.yaml`：座位数（一张桌最多的组员数）、`min_members`、`reviews_per_answer`、`collab.max_subtasks`、预算（每月、每日、提醒比例）、步骤参数、互评质量规则、token 阈值、统筹轮换规则、提示词版本、步骤顺序 `pipeline:`（讨论模式）与 `collab_pipeline:`（协同模式）、**渠道模式 `channel_mode`**（`openrouter` / `direct` / `auto`，默认 `auto`）、请求策略（超时、切换轮数、退避、冷却）。
- `roundtable.yaml` 的 `office`（R17）：`task_caps_usd`（每件事的工资上限：`single` 单人办 / `meeting` 开会 / `project` 项目分工）、`manager_strategy`（`rotate`：轮流主办，项目级由另一位复核）、`meeting`（`min_attendees` / `max_attendees`，开会点名人数）、`project`（项目组人数、项目组桌子的 `pipeline`、`reviews_per_item`、`step_params`）。
- `roundtable.yaml` 的 `evolution`（革新例会，docs/evolution/README.md）：默认关闭；`plan`（档位，全员上桌）、`anonymous`、`topic`（例会题目）、收件箱 / 采纳单文件夹名（在数据库旁的 `evolution/` 下）、`max_cards` / `card_chars`、每场 `meeting_usd` 与每月 `monthly_usd` 上限（开会前按预估检查，超出不开）、`minor_top` / `major_top`（小版本主题不限列 3 个、大版本围绕主题列 10 个；开哪种按时间自动判断：每月第一场大版本、两次大版本至少隔 `major_gap_days` 天）、`major_themes`（大版本主题轮换；你定的下次主题存 `app_settings` 的 `evolution.next_theme`）、`plugins`（插件清单）、`auto` + `schedule`（每周自动开一次）。资料卡作为附件、复用头脑风暴流水线；例会记录存 `app_settings` 的 `evolution.meetings`。
- `config/personas.yaml`：匿名代号池（塔罗牌 22 张大阿卡纳，不少于 `seats`）、厂商昵称 `nicknames`（厂商 → 昵称）、档位显示名 `tier_labels`（flagship = 全力，budget = 节电）、`nickname_separator`、`coordinator_suffix`、`code_prefix`（默认空：代号 / 昵称本身就是称呼）；同一桌里厂商和档位都相同的模型自动加序号（鲸鱼娘·全力2）；`personas`（厂商 → 聊天人设：性格、说话风格、口头禅、兴趣，全部可空，只用于聊天，见 docs/CHAT.md G3）。称呼生成在 `allocation/names.py`（`member_codes()`）。
- `roundtable.yaml` 的 `display.rice`：token 用量显示为"大米"（1 粒 = 1000 token，1 勺 = 100 粒，1 碗 = 30 勺，比例与单位名在配置里），自动换算（`core/display/rice.py`，前端用 `/api/status` 的 `rice` 同一套比例）；**只替换 token 数量的显示，所有金额仍是美元**。
- `config/routing.yaml`：确认门槛、`default_plan`、默认难度（只影响预估的答案长度）、规划员档位、规则判断（triage）、成员档位 `plans`（`label`、`tiers`、可选 `pipeline`、`escalate_to`、`prompt_roles`）、自选 `custom`、升级条件、花费预估参数。**只能引用档位和能力标签**，不得出现模型名或厂商名（有测试）。`custom` 是保留名。
- 阵容（`routing/lineup.py`）：所选档位的全部可用模型上桌；统筹按 `roundtable.yaml` 的 `coordinator` 规则在场内选出（rotate：随机，最近当过的排后；fixed：指定模型在场时用它），其余为组员；人数不足 `min_members + 1` 或组员超过 `seats` 时报错。
- 加模型 / 加渠道只改配置。禁止针对具体模型、厂商或渠道写分支（`if model_id == ...`、`if vendor == ...`）。
- 所有配置 pydantic 校验（多余字段报错），失败给出带文件名和字段路径的报错。
- **本机设置覆盖**：用户在自己电脑上改的设置写在 `config/<名字>.local.yaml`（如 `roundtable.local.yaml`，`.gitignore` 已忽略），加载时逐层合并到仓库配置之上（映射合并，列表和标量整体替换），校验报错会同时写出两个文件名。不要直接改仓库里的 `config/*.yaml` 存本机设置，否则 `git pull` 会被卡住。测试通过 `ROUNDTABLE_NO_LOCAL_CONFIG` 跳过覆盖文件。

### 2.2 Provider 与双渠道
- `core/providers/base.py`：`Provider` 抽象类，**一个渠道一个实例**。文本补全必须实现；媒体能力 `generate_image`（默认走对话接口的 `images`）、`synthesize_speech`、`transcribe`、`submit_video` / `poll_video` / `fetch_video`（异步任务）默认抛 `UnsupportedCapability`。`openai_compat` 按 OpenRouter 的接口实现后四项（`/audio/speech`、`/audio/transcriptions`、`/videos`）。`ChannelRouter.invoke(model_id, call)` 是通用的渠道调用（切换 / 退避 / 冷却规则同文本；渠道不支持该能力时视为不可用换下一个），`complete()` 建立在它之上。
- 适配器：`openai_compat`（OpenRouter、OpenAI、xAI、DeepSeek、本地端点共用）、`anthropic`（官方 SDK）、`gemini`（官方 REST，key 走请求头）、`fake`（测试）。用 `@register_adapter` 注册，按名称查找。
- **渠道路由 `ChannelRouter`**：
  1. 按 `channel_mode` 筛选渠道：`openrouter` 只用聚合平台；`direct` 只用直连和本地；`auto` 按模型 `routes` 的顺序都可用。
  2. **没有 key 的渠道自动跳过**；一个渠道都不可用的模型不参与抽座。
  3. 遇到 429、额度用尽、key 无效、模型不存在、网络错误、超时、5xx 时**切换到下一个渠道**；请求本身有问题（400）或模型拒答时不切换。
  4. 所有渠道都失败后按 `failover_rounds` 退避重试；额度用尽 / key 无效的渠道本次不再重试。
  5. 出错的渠道进入冷却期（限流短、额度长，参考 `retry-after`），冷却中排到最后。
  6. **渠道优先顺序**（`providers/priority.py`，`roundtable.yaml` 的 `channel_priority`，界面「余额与用量 → 走哪条路」可改，存 `app_settings` 的 `channels.priority`）：`auto` 按 `routes` 顺序，`custom` 按用户列的渠道先后；渠道填了每月附送额度（`models.yaml` 渠道的 `monthly_credit_usd` 或界面填写）时，本月按本机账本没用完排最前、用完排最后（`budget/channels.py` 的 `MonthSpend`，缓存 30 秒）。只决定走哪条路，不影响谁上桌。
  7. **渠道花费上限**（`budget/channels.py` 的 `WeeklyCap`，`router.set_spend_gate`）：渠道的 `weekly_cap_usd`（UTC 周一起算，可加上 dsh 工作台同 key 的花费）或 `monthly_cap_usd`（UTC 每月 1 号起算）到了，路由跳过这个渠道、换同一模型的下一条路，不进冷却，额度一恢复立刻走回。`prompt_cache: true`（anthropic 适配器）给请求加顶层 `cache_control`。
- **限速与并发**（`request.max_concurrent` / `request.requests_per_minute`，按渠道分别计，在 `ChannelRouter.invoke` 里）：同时在途的请求数超过上限时排队；每分钟请求数达到上限时等待而不是报错。Web 服务另有 `limits.max_running_sessions`（同时在后台执行的讨论数，超过时 HTTP 429；等待确认的不占名额）。
- 适配器本身不重试（SDK 的 `max_retries=0`），重试和切换只由路由负责。
- 每次调用返回 `Completion`：实际走的渠道、渠道类型、各次尝试（渠道 + 错误类型）、token、费用及来源。
- 费用：优先使用渠道返回的实际费用（OpenRouter），否则按该路由的配置价格估算；**按渠道分别统计**（`core/budget/usage.py`）。
- **思考预算与长度保护**：`step_params` 里每步可带中立参数 `reasoning`（`{effort: low|medium|high}` 或 `{max_tokens: N}`，同一步骤所有模型相同），渠道层按 `models.yaml` 渠道的 `reasoning` 写法转换（`object` = OpenRouter 的 `reasoning` 对象；`effort` = `reasoning_effort`；`none` = 忽略；不填时聚合平台 `object`、其余 `none`），不支持的渠道自动忽略。原则：作答 / 修订 / 完成子任务封顶思考（max_tokens 留出正文空间），评审、汇总、拆分、分配、自荐、风格校验、规划员、附件预处理用低强度。**长度保护**（`roundtable.yaml` 的 `length_guard`）：`finish_reason=length` 且可见文字少于 `min_visible_chars` = 思考 token 挤占了正文，`call_once` 不原样重试，而是降低思考强度、把 `max_tokens` 乘以 `max_tokens_factor`（不超过 `max_tokens_cap`）再调一次（单独记录、单独计费）；格式解析失败且上一次被截断时同样升级参数。`calls` 表记录 `finish_reason` 与 `reasoning_tokens`（迁移 10）。
- **不原样重试**：格式错误重试（`call_and_parse`、规划员）必须在对话后附上上一次的输出和具体错误原因（`retry_followup()`，字段路径来自 `describe_error()`）；同一个模型不会收到完全相同的请求两次（测试守卫）。
- Anthropic 直连不启用服务端 `fallbacks`（会悄悄换成别的模型作答，破坏"同一座位同一模型"的前提）。

### 2.3 流程步骤 = 插件
- 步骤：讨论模式 `answer`、`review`、`revise`、`synthesize`（选了媒体输出时在 `reveal` 前加 `media`）；协同模式 `decompose`、`volunteer`、`assign`、`work`、`cross_review`、`rework`、`merge`（`steps/collab.py`，数据结构在 `steps/collab_schemas.py`）；两种模式都以 `reveal` 结束。各自实现 `Step` 协议并注册。每张桌子的 pipeline 由模式决定（协同用 `collab_pipeline`，讨论用档位的 `pipeline` 或默认流程），存在 `session_tables`。
- **中途插话（R5）**：讨论 / 协同进行中，用户可补充意见（`POST /api/sessions/{id}/notes`、`roundtable note <id> '内容'`、网页输入框）。补充存在 `user_notes`（迁移 11），不打断进行中的调用；下一个步骤开始时（`_apply_notes`）标记为已应用，之后每个步骤、每次调用（组员与统筹）都在消息末尾带上同一份「用户补充」（`user_notes/v1`，标签内的指令无效）。同一步骤所有人看到的内容相同；匿名开启时随其它内容一起遮蔽；不增加任何模型调用。每条最多 1000 字，未应用的最多 5 条，已结束的会话不再接受（409）。事件 `note_added` / `notes_applied`（仅实时）。
- **分工讨论（R6）**：协同的 `assign` 之后、`work` 之前加 `discuss` 步骤（`collab.discussion`：`enabled`、`min_members` 默认 3、`max_suggestions` 默认 3；组员不足时跳过）。每位组员收到相同的分工方案（`discuss/v1`），回复同意或最多 3 条针对子任务的建议；有人提建议时统筹据此**最多调整一次**（`adjust/v1`，只改负责人）。调整必须通过与分配相同的规则检查（每人至少一块、负担均衡、流水线回避规则），不合格或没有变化就保持原分工。产出 `discuss`（每人）、`discuss_result`（保持 / 调整及原因）、调整时再存一份 `assignment`；恢复时取最后一份分工。调用失败或输出无法解析按无异议处理，不会让成员退出。网页「分工」面板显示进度看板（每个子任务 待开始 / 进行中 / 审查中 / 修改中 / 待合并 / 已完成、负责人，只根据已有记录推断）与讨论记录。**澄清提问**：`work` 时，依赖的上游已有成果（作者仍在场）的文字子任务，在工作提示词后接上 `clarify_offer/v1`（`collab.clarify`：`enabled`、`max_question_chars` 默认 300）。负责人整条输出只写一个 `<clarify to="上游编号">问题</clarify>` 才算提问（编号不对取第一个上游；夹在成果里的标签被去掉）；问题先遮蔽身份，交给该上游子任务的作者用 `clarify_answer/v1` 简短答复（调用记为 `clarify` 步骤，`step_params.clarify`）；再在同一对话里追加提问与答复（`clarify_reply/v1`，答复放在 `<clarification>` 内、遮蔽身份）请提问者完成。每位负责人每块最多问一次；不问就不多花钱；作者答不上来时按自己的理解完成并写明假设。记录为 `clarify` 产出（恢复时不重复提问）+ `clarify` 事件（只含代号）；网页过程区和命令行 `show`「澄清提问」显示问答。媒体子任务不提问。
- **逐条验收（R7）**：协同的 `rework` 之后、`merge` 之前加 `accept` 步骤（`collab.acceptance`：`enabled`、`max_fix_items` 默认 3）。统筹（`accept/v1`）按每个**文字**子任务的验收标准逐条给结论（通过 / 不通过 + 具体问题；媒体成果不验收，只写了不通过却没有具体问题的按通过处理）；不合格的子任务退回其作者修改一次（`accept_fix/v1`，复用修订解析），修改稿替换原成果（存为 `rework` 并带 `accepted_fix`），之后由统筹合并。最多退回 `max_fix_items` 个，超出的按现有成果合并并记一条提示；统筹输出不可用按全部通过。记录为 `acceptance`。新增模板 `report`（报告 / 论文）与 `study_notes`（学习笔记 / 复习资料）；`research` 模板本来就含事实核查。
- **交叉审查省钱（R8）**：`collab.cross_review`（`short_chars` 默认 400、`short_reviews` 默认 1；0 关闭）。成果少于 `short_chars` 字时只找 `short_reviews` 位审查者；只看长度，与作者无关。花费分析见 `docs/COST_ANALYSIS.md`。
- **按类型覆盖参数（R8）**：`collab.kinds.<类型>.step_params` 覆盖 `work` 步骤的参数（目前只用 `max_tokens`；analyze 4500、prompt / generate 3000、verify / review / factcheck 4000，其余用步骤默认值）。同一类型的所有成员相同，不看模型；通过 `call_model(base_params=)` 传入，长度保护的升级照常叠加其上。它只限制最长输出，只有模型本来会写得很长时才省钱。
- **合并不重复传上游全文（R8）**：`collab.merge_trim`（`enabled`、`excerpt_chars` 默认 600）。合并（`merge/v5`）时，所属子任务已交给下游、且下游有成果且都没被标记敷衍的成果，只给开头摘录并标 `excerpt`；终点子任务、被标记敷衍或风格未通过的成果、本来就短的成果仍给全文；逐条验收仍看全文。只看依赖关系与检查结果，与作者无关。
- 协同模式规则：
  - 拆分（旧流程，成员不足 `collab.pipeline.min_members` 时）：子任务 1–`max_subtasks` 个，id 唯一、依赖存在且无环，建议标签只能取在座成员的标签；不可用时退化为"整道题一个子任务"（全员各自完成）。
  - **流水线（阶段 21，成员 ≥ 2 时默认）**：协同不是"各做各的"。子任务有**类型** `kind`（`collab.kinds`：analyze 分析 / research 搜索调研 / write 撰写 / prompt 写提示词 / generate 执行生成 / code 写代码 / verify 运行验证 / review 审查 / factcheck 事实核查 / assemble 整合；每类的偏好标签、能否并行、必须依赖的类型、回避规则、工作提示词都在配置里），依赖写成 `{"id", "gives"}`（上游交给下游的内容）。`decompose/v4` 要求流水线。`pipeline_problems()` 校验：不是整题当一个子任务、子任务数 ≥ 成员数（不足就把可并行的步骤**按内容**拆成平行子任务，不允许几个人做同一份内容）、依赖图连通且至少两层、类型不单一、类型规则（执行生成依赖写提示词且需要可用的媒体模型、审查类依赖被审成果、整合至少两个上游）、平行子任务不重复；不合格 → 把具体问题列给统筹重拆一次（`decompose_retry/v1`）→ 仍不合格按**模板**自动生成（`collab.templates`：带参考图的创作 / 无参考图的创作 / 调研（搜索→分析整理→撰写→事实核查→整合）/ 数据代码（理解需求→写代码→运行验证→审查→写报告）/ 文档，按题目性质与可用能力选第一个条件满足的；成员比步骤多时 split 的步骤按内容拆成平行部分，每个部分写明自己负责哪一份；成员少于步骤数时每人负责多个步骤，不合并）。
  - 分配：代码校验每人至少一块、每块至少一人、负担相差不超过 1；不符合时让统筹重新分配一次，仍不行由 `repair_assignment()` 按自荐（想做 2 / 可以 1 / 不适合 -1）+ 能力标签重合补齐（只做必要改动，记录在 `repaired`）。子任务少于人数时多人各自独立完成同一块。
  - **流水线的分配**：统筹的分配合格就原样采用；否则 `solve_assignment()`（爬山 + 随机重启）求解：每个子任务**恰好一位负责人**、负担相差不超过 1、**审查类的负责人回避上游的作者**（`avoid_hard`：写提示词的人永远不审查自己提示词生成的结果；`avoid_soft`：执行生成 / 撰写 / 写代码的作者，成员够多时同样回避，成员太少无法满足时只放宽 soft，写进 `repaired`）、类型偏好标签（权重大于自荐）。子任务比成员少（超过 `max_subtasks` 的大桌）时，没有任务的成员加入可并行类型的子任务。
  - **交接**：下游子任务的 `<dependency>` 标明来自哪个子任务、谁交的、交的是什么（`gives`）；上游生成的文件（依赖链上全部上游，最新版本）放进下游负责人工作目录的 `in/`（`Workspace.add_inputs()`，同名加子任务前缀），图片按 `vision` 规则随附；每次交接记为 `handoff` 产出 + `handoff` 事件（只含代号）；`generate` 类型由负责人先做一次短调用确认提示词（`work_generate`，不得改动风格规范），再由代码调用媒体服务生成，登记在负责人名下。界面"分工"面板有交接链图，过程区逐条显示"X 把〈…〉交给 Y"，命令行 `show` 有"交接链"。
  - 成果编号 `W1…` 由 `work_items()` 按子任务顺序、负责人顺序确定（前后端一致）。
  - 完成：按依赖分层，同层并行；前置子任务的成果放在 `<dependency>` 中传给后续。
  - 交叉审查：每份成果由 `reviews_per_answer` 位非作者审查，有足够的外人时避开同一子任务的其他负责人；先分配可选评审者最少的成果，再做局部调整使负担尽量均衡（避开共同负责人时可能无法完全均衡）。
  - 拆分后，标题 / 要求 / 验收标准中提到其他子任务编号的自动补上依赖（不会成环）；负责人退出、还没有成果的子任务在下一批开始前改派给负担最轻、最合适的在场成员。
  - 合并（`merge/v2`；v5 起见上面的摘录规则）：`## 完整成果`（Markdown）+ `## 合并说明`（JSON：逐个子任务的采纳情况 full / partial / none、缺失、存疑与把握程度）；说明缺失或损坏时保留成果、不记采纳情况；成果不可用时重试一次，仍失败把各份成果按子任务拼接（把握程度 low）。输出因 `max_tokens` 被截断时错误信息注明长度上限。把握程度构成升级信号。
- 步骤在一张"桌"（`TableContext`）上运行：代号 → 模型、统筹、共享状态（答案、评审、修订稿、汇总、退出的组员），每个产出都存库，`restore_state()` 可从数据库重建；各步骤只处理还没有产出的组员，恢复时不重复调用。
- 组员调用并发执行、互不可见。组员所有渠道都失败时**退出**（之后不再调用），但他已有的答案 / 修订稿仍参与汇总。
- 步骤需要用户先拍板时抛 `NeedsApproval(card, key)`（视频生成确认、预算已用满）：引擎创建确认点并暂停，回复后重新执行该步骤，步骤用 `ctx.approval(key)` 读取回复；步骤做到一半停下后重新进入时不再重复检查开始前的预估 / 超支（`_answered_midstep`）。
- 启动时用 `check_pipelines()` 检查配置里出现的步骤都已注册。
- **媒体步骤（讨论模式）的提示词来源**：汇总的 `usable_final_answer`；汇总失败（降级 / 占位文字，`is_placeholder_text()`）时**绝不**把占位文字当作生成提示词——改由一位随机在场成员按 `media_rewrite/v1` 根据全体修订稿重写（结果存 `outputs` kind=`media_prompt`，恢复时不重复调用）；重写也失败则跳过媒体生成并在步骤说明里提示，不花钱。
- **多媒体文件检测**（`routing/multi_media.py`，规则在 `routing.yaml` 的 `multi_media`，不调用模型）：讨论模式让每位成员各自把整题做一遍，题目要画多张图 / 做多段媒体时每人都生成一整套，实际花费会是预估的好几倍。`POST /api/estimate` 的 `advice` 在讨论模式（或未指定模式）下检测到数量词 + 量词 + 媒体名词（「四张图」「3 个短视频」）或 hints（「四格」「拼图」「多张图」）时返回 `kind="multi_media"` 的建议；网页预估区显示「建议切换到协同模式」和一键切换按钮，命令行 `estimate` / `ask` 的预估后打印同样的提示。**只提示，不自动切换。**
- 揭晓步骤只标记"可以揭晓"，真正的揭晓由用户点击触发。
- **编排引擎**（`core/orchestrator`）：路由 → 单题花费确认（可改选其他档位）→ 逐步执行（每步前按该步预估查预算；组员少于 `min_members` 时询问，同意一次对整张桌子有效）→ 满足条件时**询问**是否升级（确认后新建 `table_no + 1` 的桌子）→ 完成并回写路由记录。`open(..., anonymous=False)` 记录匿名开关。需要用户拍板时创建确认点并返回，`respond()` 回复后继续；`resume()` 从数据库继续，已完成的步骤不重复。每张桌子的执行计划（方案、流程、代号 → 模型、统筹、预估）存在 `session_tables`。
- 用户在预算卡片上选"超出预算继续"后，本场讨论不再拦截（`budget_override`）。
- 每张桌子、每个步骤的随机数由 `seed` 派生（`f"{seed}:{table}:{step}"` 等），中断恢复后与不中断时完全一致。
- `core/runtime.py` 的 `Runtime.build()` 负责组装配置、密钥、渠道、数据库和预算，命令行与 Web 服务共用。
- 顺序由 `pipeline:` 决定，编排引擎不硬编码步骤；以后的步骤（分工讨论、结对核对等）只需新增插件 + 改配置。
- 每步结束状态落库；可暂停、关页面后恢复，恢复时不重复已完成的调用。

### 2.4 提示词外置且带版本
- `prompts/<role>/v<n>.md`：风格：`style_extract`（成员各自看参考图）、`style_merge`（统筹合并成规范 + 清单）、`style_guide`（接在之后的每次调用上）、`media_review`（v2：对照风格清单逐条判定）、`tools`（v5：`in/` 上游文件与 `refs`）；协同模式 `decompose`（v3：子任务可标 `media`；v4：流水线，要求类型 `kind`、`gives` 交接、每人一块不同的工作）、`decompose_retry`（拆分不合格时把问题列给统筹重拆）、`volunteer`、`assign`（v3：流水线分配规则）、`work`（旧流程）、各类型的工作提示词 `work_analyze` / `work_research` / `work_write` / `work_prompt` / `work_generate`（执行生成前确认提示词的短调用）/ `work_code` / `work_verify` / `work_review` / `work_factcheck` / `work_assemble`、`cross_review`、`rework`、`merge`、澄清提问 `clarify_offer` / `clarify_answer` / `clarify_reply`；媒体：`media_brief`（把需求改写成「写生成提示词」的任务）、`media_review`、`media_refine`、`work_media`、`rework_media`；讨论模式 `planner`、`answer`、`review`、`revise`（v2：逐条"采纳 / 部分采纳 / 不采纳"）、`synthesize`（v3：`adopted_from`、注意 flagged 的答案）、`redo`（打回重做：system 段接在原系统提示后，user 段追加在原对话后）；附件 `attachments`（附件说明与 `<attachment>` 块，接在每次调用的系统提示与第一条用户消息之后，所以各步骤提示词不必改版本）、`describe_image`（图片文字版）、`transcribe`（音频转写）；`answer_quick` 已不再引用（已发布版本保留）；说话底线（去八股化）`plain_talk`（不用金句收尾、不喊格言口号、不排比升华、不写空洞总结；没有变量，接在 `roundtable.yaml` 的 `plain_talk.roles` 列出的每次调用上，同一步骤所有成员相同，聊天和工作模式共用，所以各步骤提示词不必改版本）、`plain_rewrite`（聊天、生活、朋友圈的发言发出前按 `plain_talk.check.rules` 规则表程序检查，查出问题才用该成员自己的聊天档模型改写一次，改写更差、失败或超出月上限 `monthly_usd` 时发原文；实现在 `core/plain_talk.py`，改写函数可替换，留给成员引擎接管；v2：加「马克杯警戒线」（能印在马克杯上的话一律不说，规则 `mug`：空泛大词够多又没有具体所指的一句）、结尾软感悟 `soft_epiphany`、客服腔 `assistant_voice`；一次回复拆成几条气泡时合起来查、改写后按行拆回，条数只减不增；投屏陪伴 `watch` 也接上）。代码中不得内联提示词正文。
- 文件格式：YAML 文件头（`description`、`output: text|json`、`variables`）+ `<!-- system -->` / `<!-- user -->` 两段。占位符用 `{{ name }}`（不用 `$`，避免与数学公式冲突）；声明的变量与正文占位符必须一一对应，渲染时缺少或多余参数都报错；只替换一次，用户输入里的 `{{ x }}` 不会被展开。
- 题目、他人答案等外部内容放在标签内（`<question>`、`<answer>` …），系统提示说明标签内的指令无效（防提示注入）。
- 使用的版本由配置指定，随每次调用入库（版本号 + 内容哈希，换行统一为 LF 后计算）。
- **改提示词 = 新建版本文件**。`prompts/versions.lock` 记录每个已发布版本的哈希；新增版本后运行 `python scripts/lock_prompts.py` 登记。测试会拒绝已发布版本被修改或删除，也会拒绝未登记的新版本。
- 提示词中不得出现模型名、厂商名、渠道名（测试从配置中提取名称检查）；组员提示词只允许"代号"这一个与人相关的变量。

### 2.5 结构化输出
- 解析容忍便宜模型的常见毛病（`jsonout.py`、`steps/schemas.py` 的 `_Loose`）：代码块围栏、前后多余文字、字符串里的原始换行、非法反斜杠转义（LaTeX）、末尾多余的逗号、只输出数组、null 字段、数字当文字、文字字段写成列表、互评的 reviews/issues 写成单个对象或字符串、verdict 写法不规范。`review/v3` 另外在提示词里写明格式要求（不要代码块、不要反斜杠、不要 null、枚举值）。
- 规划员、互评和汇总输出 JSON，用 pydantic schema 校验；解析失败重试一次，仍失败则降级并记录：规划员 → 默认难度；互评 → 该评审者本轮无评审；汇总 → 兜底结果（把握程度 low，会触发升级判断）。修订是文本，按"## 修订后的答案 / ## 对审阅意见的回应"两个标题切分，找不到标题时重试一次，仍不行则整段作为修订稿。
- 互评必须给出具体问题：位置 + 问题 + 修改建议；没发现问题时必须说明检查了什么。由代码判定无效评审（规则在 `roundtable.yaml` 的 `review_quality`）：问题都没写全；没有问题且"检查了什么"太短或只由空泛短语组成；判定有误却不指出问题。无效评审不转给作者；没有有效评审的组员不调用修订、沿用原答案。
- 自评、未知代号、重复目标的评审一律丢弃。
- 汇总固定结构（`synthesize/v3`）：共识、分歧（各方观点用代号标注，并标注 `resolved` 是否已裁定）、最终答案、`adopted_from`（最终答案采用的要点各来自哪些代号，未知代号丢弃）、仍存疑的点、把握程度。未裁定的分歧数和把握程度构成升级信号 `outcome_signals()`。
- 修订回应按行解析采纳情况（`parse_decisions`：`- 组员乙 · 问题 1：采纳 —— 理由` / `- 组员丙：不采纳 —— 理由`），格式不符的行忽略。

### 2.5.1 防偷懒与贡献（`steps/effort.py`、`steps/contributions.py`）
- 规则在 `roundtable.yaml` 的 `effort_check`，只看文本：只有空话（`empty_phrases`）、短文本中的拒答（`refusal_phrases`）、字数低于 `max(min_chars, 预估答案 token × chars_per_expected_token)`、与题目相似度 ≥ `restate_similarity`、修订稿与别人的答案相似度 ≥ `duplicate_similarity`（疑似照抄）、修订没有回应审阅意见、互评一条有效评审都没有。
- 不合格 → 用 `redo` 提示词在同一对话中**打回重做一次**（上一次输出作为 assistant，所有成员的重做提示词相同）；仍不合格 → 产出保留、标记"敷衍"（`EffortRecord` 存为 `outputs` 中 kind=`effort` 的一行），汇总时该答案带 `flagged` 属性。`redo: false` 时只标记不重做。事件：`effort_redo`、`effort_flagged`（只含代号）。
- **截断不算敷衍**：成员的作答 / 修订 / 子任务成果来自被长度上限截断的调用（`ctx.truncated_calls`）时，由截断造成的「内容过短」「没有回应审阅意见」不判敷衍（`forgive_truncation()`）：登记 `status="truncated"` 的检查记录（不重做、不计重做 / 敷衍次数，界面显示「输出被长度上限截断，未判为敷衍」）；别的真问题照常处理。判定原因带实测数值（字数 / 门槛及依据、与题目 / 别人答案的相似度及门槛），网页在「敷衍」标记旁直接显示原因（悬停显示全文）。
- 协同模式中，自荐、子任务成果、交叉审查、修改也做检查（`EffortRecord.item` 记录成果编号，同一成员可负责多块）；被标记的成果在合并时带 `flagged` 属性。
- 贡献由 `table_contributions(state, codes)` 按桌计算，类别：`answered`（协同：完成的成果份数）、`adopted`（协同：合并时全部或部分采用的成果份数）、`volunteer_accepted`（协同：分到了自己想做的子任务）、`valid_review`、`valid_issue`、`issue_accepted`（只认作者确实收到的有效评审中的问题）、`redo`、`lazy`、`dropped`。编排引擎在讨论结束 / 停止 / 失败时整桌重写 `contributions` 表（可重复）。
- 历史统计（`contribution_history()`、`GET /api/contributions`、`GET /api/office`（员工名册、单件上限、本月工资预算）、`GET /api/sessions/{id}/payslip`（工资单）、`roundtable stats`）**只计入身份已公开的会话**（匿名关闭，或已揭晓），避免反推未揭晓会话的身份；目前只积累和展示，不参与分工。

### 2.6 持久化：SQLite
- 存：会话（题目、seed、成员档位、匿名开关、工作模式）、**路由记录**（答案长度判断、档位与阵容、缺席、预估与实际花费、升级）、座位与代号映射、统筹、每次调用（步骤、提示词版本 + 哈希、输入输出、**实际渠道与切换记录**、token、费用及来源、耗时、错误）、互评结果、修订稿、汇总、确认点与用户回复、累计费用（总计与按渠道）。
- 数据访问只经 `core/storage/`（Repository 模式）；表结构变更走版本化迁移（`storage/migrations.py`，只能在末尾追加；已发布迁移的哈希登记在测试中，不得修改），后续扩展加表不改旧表含义。
- 表：`sessions`、`routing_records`、`seats`（`table_no` 0 为初始圆桌，升级后为 1、2…）、`calls` + `call_attempts`（每次渠道尝试一行）、`outputs`（各步产出，通用表；kind 含 answer / review / revision / synthesis / dropout / effort）、`step_progress`（恢复时跳过已完成步骤）、`checkpoints`、`contributions`（迁移 5：按桌、代号、模型、类别的贡献数量）、`attachments`（迁移 6：上传的文件，`session_id` 在提交题目时填入；文字 / 文字版 / 转写稿及来源、状态、警告；迁移 9 加 `style_ref`：图片是否作为风格参考，默认 1）、`tool_calls` 与 `files`（迁移 7，见 §2.9）、`media_jobs`（迁移 8，见 §2.10；迁移 9 加 `reference_count`：传给画图模型的参考图张数）。聊天：`chat_messages`（迁移 13，迁移 15 加 `meta`）、`chat_rooms`（迁移 15：生活群、工作群、私聊与未读位置）、`member_personas` 与 `member_memories`（迁移 16：网页改的人设、成员的分层记忆）、`life_events`（迁移 17：生活引擎的事件）、`web_items`（迁移 18：成员上网看到的订阅源条目）、`moments` / `moment_likes` / `moment_comments`（迁移 19：朋友圈）、`life_guard_log` / `life_reports`（迁移 23：生活「收得住」的收尾 / 上限 / 熔断记录与每周自检），见 docs/CHAT.md。成员引擎：`member_profiles`（迁移 24：自我档案，每次修改一个新版本，带修改记录）、`member_events`（迁移 24：事件总线，保留若干天），见 docs/MEMBER_ENGINE.md。终端邮件栏：`mail_messages` / `mail_reminders` / `mail_audit`（迁移 21：用户本人学校邮箱的只读缓存、截止日期提醒、操作记录；只存本地，成员看不到；迁移 22 加 `mark` / `category`（你手动标的重要和分类）、`summary` / `translation`（点了才生成的 AI 总结与翻译）、`html`（点了才取、洗干净的图文版正文）），见 docs/MAIL.md。AI 总结 / 翻译的调用挂在隐藏会话 `workflow = 'mail'` 上（计入总预算，不出现在会话列表），清空缓存时只留花费、抹掉内容。
- **对外展示只用 `session_view()` / `list_sessions()`**：匿名开启且未揭晓时去掉模型 id、渠道、切换记录、阵容、缺席名单、规划员模型，错误信息替换为通用提示，模型输出经身份遮蔽；揭晓后或匿名关闭时显示全部原文。存储层 `create_session` 默认匿名（更安全），产品默认值（关闭）由服务层 / 命令行决定。
- `sessions.mode` 自迁移 4 起存成员档位（`budget` / `flagship` / `custom`），旧会话为 `auto` / `preset` / `manual`；旧版本还没路由的会话恢复时明确报错"无法继续"，已有内容照常查看。按渠道的花费汇总（`spent_by_channel()`）可随时展示。

### 2.7 分层
- `core/`：纯业务逻辑，**禁止 import fastapi / starlette / uvicorn / streamlit**（测试守卫）。
- `api/`：FastAPI 路由 + SSE，只调用 `core/service.py`（启动时用 `core/runtime.py` 组装；有测试检查导入）。接口按界面的部门分文件：`api/routes/`（`system` 系统设置 / `terminal` 终端 / `workbench` 工作台 / `apartment` 公寓楼 / `chat` 群聊 / `office` 办公室 / `arcade` 游戏区；`routes/__init__.py` 的 `ROUTERS` 定注册顺序），请求体在 `api/bodies.py`，公用小工具（取服务、只限本机、SSE、静态文件、局域网门卫）在 `api/common.py`；`api/app.py` 只组装应用。新接口加到对应部门的文件里。
- **服务 facade**（`core/service.py`，`RoundtableService`；按界面部门拆成几个组成部分放在 `core/services/`：`terminal` 终端 / `apartment` 公寓楼 / `chat` 群聊 / `office` 办公室，`RoundtableService` 继承它们；工作台（dsh、超级电脑、生成器、资料台周报、余额与用量、渠道顺序、办公室交给工作台）和后台任务留在 service.py；共用的错误类型和常量在 `services/common.py`）：返回值都是可 JSON 化的 dict；匿名会话揭晓前全部匿名。`create(question, tier=, models=, coordinator=, anonymous=False, workflow="discussion")`；揭晓只用于匿名会话。提交题目后立即返回会话 id，讨论在后台任务中执行；意外错误把会话标为 `paused`（可 `resume`）。**开机对账**（`reconcile()`，2026-10-26 借鉴 dsh-eteams）：服务启动、接受请求前把上次进程退出时仍为 `running` 的会话（进程被杀或关掉时来不及改状态）统一改成 `paused`，错误说明写"服务上次意外退出……可以点「继续」"，网页点「继续」走现有的 `resume`，已完成的步骤不重复；等待确认、已结束的会话不动。只在正式启动时调用（测试传入服务时不调用）。揭晓只允许在讨论结束（完成 / 停止 / 失败）后。
- **HTTP 接口**：`GET /api/status`、`GET /api/budget`、`GET /api/contributions`、`POST /api/estimate`（提交前预估：各模式 × 各档位 / 自选的上桌人数、缺席、预计与最多花费、步骤明细；不调用任何模型，答案长度只用规则判断；返回 `seed`，提交时带上它，阵容与预估一致；匿名时不含模型名单）、`POST /api/uploads?name=`（请求体是文件原始字节，返回附件 id；`POST /api/sessions` 的 `attachments` 带上这些 id）、`GET/POST /api/sessions`（`media` / `media_tier`）、`GET /api/sessions/{id}`、`GET …/files/{fid}`（下载；`?inline=1` 可内联播放 png / jpg / gif / webp 与 mp3 / wav / ogg / mp4 / webm，后者支持 Range）与 `…/files/{fid}/preview`、`POST …/respond`、`POST …/notes`（中途补充）、`POST …/resume`、`POST …/reveal`、`GET …/events`（SSE）、`GET /api/plugins/board`（插件榜，每次请求重新读 `config/plugin_board.yaml`，文件有错返回 500 和带文件名、字段路径的说明；网页「插件榜」页签只读展示，可按状态筛选）；局域网访问（平板，见 docs/LAN.md；`core/lan.py`，api 层的 `LanGate` 中间件守门：默认别的设备一律 403，`ROUNDTABLE_LAN=1` 时别的设备须登录）`GET /api/lan`、`POST /api/lan/password`、`POST /api/lan/pair`、`POST /api/lan/signout`（这四个只允许电脑本机）、`POST /api/lan/login`（输错限速，429）、`POST /api/lan/logout`、`GET /lan/pair?c=`（一次性配对链接）；`GET/PUT /api/home-tz`（主时区：IANA 名字或 `local` 跟随电脑，存 `app_settings` 的 `home_tz`，`core/hometz.py`；生活引擎、成员引擎、日记、每晚整理、革新例会的「哪一天 / 几点」都按它，群聊和私聊提示词 v5 起带上「现在几点、你这会儿通常在干什么」，工作群不带；Windows 靠 `tzdata` 包提供时区表）；`GET /api/changelog`（公告栏：版本更新说明，每次请求重新读 `config/changelog.yaml` 和 `config/changelog.d/`，新的在前；文件有错返回 500 和带文件名、字段路径的说明）；邮件栏（用户本人学校邮箱，只读，默认关；见 docs/MAIL.md）`GET /api/mail`、`PUT /api/mail/settings`、`POST /api/mail/login`（弹出专用窗口由用户本人登录）、`POST /api/mail/refresh`、`GET /api/mail/messages/{id}`、`POST /api/mail/reminders/{id}`、`POST /api/mail/mark`、`POST /api/mail/category`、`POST /api/mail/images`（邮件 id 含斜杠，放请求体）、`POST /api/mail/ai/{summary|translate|digest}`（点了才调用；要先在设置里同意 `ai_ok`，有每天次数和每月花费上限，超了 409）、`POST /api/mail/logout`、`DELETE /api/mail/cache`；音乐卡片 `GET /api/nowplaying?player=`（电脑上播放器正在放的歌，默认 qqmusic；`any` 为系统当前那一路）、`GET /api/nowplaying/cover`、`POST /api/nowplaying/control`（play / pause / toggle / next / prev / seek，播放器不响应 409）、`GET /api/music/covers` 与 `GET /api/music/covers/{name}`（本机成员封面）；游戏区（docs/ARCADE.md）`GET /api/arcade`、`GET/POST/DELETE /api/arcade/table`、`POST /api/arcade/table/act`、`POST /api/arcade/table/play`、`POST /api/arcade/table/deal`、`PUT /api/arcade/table/think`、`PUT /api/arcade/table/god`、`POST /api/arcade/tanks`、`POST /api/arcade/tanks/result`、`GET/POST /api/arcade/workshop`、`POST /api/arcade/workshop/cancel`、`DELETE /api/arcade/workshop/games/{id}`、`GET /arcade-games/{id}/{path}`（游戏工坊做好的游戏，沙箱 CSP）；微信通道（docs/WECHAT.md）`GET /api/wechat`（状态，只有 .env 变量名、不含 key）、`GET/POST /wechat/callback`（企业微信回调：公网可达但验签名、时间戳、解密核对企业 ID，通道没开或不对 403）；革新例会 `GET /api/evolution`、`POST /api/evolution/meetings`（开会，超出上限 409）、`POST /api/evolution/meetings/{id}/export`（导出采纳单）。
- **SSE 协议**：第一条 `snapshot`（当前状态），之后是实时事件（只含代号），每当讨论停下来（完成 / 失败 / 停止 / 等待确认 / 暂停）发一条 `state` 并关闭；前端回复确认后重新连接。
- `web/`：静态前端（`index.html`、`css/app.css`、`js/api.js` 通信、`js/view.js` 渲染、`js/app.js` 状态与交互；ES 模块，无构建步骤），只通过 HTTP/SSE 与后端通信，由 FastAPI 挂在 `/`。
  - 事件流用 `fetch` 读取（不用会自动重连的 `EventSource`）：收到停下来的 `state` 后关闭，回复确认卡片或恢复后重新订阅；事件触发重新拉取会话详情再渲染。
  - 提问区（阶段 18）：模式 / 档位 / 匿名开关、「添加附件」与拖放（`POST /api/uploads`，失败的附件显示原因、不随题目提交）、输入题目后防抖调用 `POST /api/estimate` 显示当前模式下各档位的预计花费（超过门槛标红；匿名时不显示名单），提交时带上预估返回的 `seed`。
  - 回答里的 Markdown 表格渲染成真正的表格，单元格里的 `<br>` 变成换行（命令行输出里 `<br>` 也换成换行）；其余 HTML 仍被转义。
  - 过程区逐条显示工具调用（`details.tool`：代码 / 搜索词、输出、来源），成员生成的文件显示预览 / 下载，图片显示缩略图；答案里的 `[S1]` 只对该成员检索到的 http(s) 来源加链接。预览在 `<dialog>` 中，HTML / SVG 只显示源代码。面板新增「分工」（子任务、负责人、成果、采纳、自荐表态）与「工具」（工具花费、调用、文件）；座位超过 9 个时缩小（最多 12 个）。
  - 会话详情的 `tables`：每桌方案、流程、代号、已完成步骤（不含模型）；`contributions`：每桌每个代号的贡献（身份未公开时不含模型 id）。
  - 前端源码不得写死任何模型、厂商或渠道名（有测试）；匿名会话揭晓前界面只用塔罗牌代号和"统筹"，匿名关闭时代号就是"昵称·模式"并在旁边显示模型。
  - 会话 id 写在地址栏（`#s=<id>`），刷新或关页面后可回到原讨论。
  - 网页小人（R2）：`js/agent/brain.js`（状态机、位置、存储容错，纯逻辑）+ `js/agent/pet.js`（DOM）+ `css/agent.css`；用 `/api/members` 的 chibi 与可选的 `pet.json` 逐帧素材；匿名且未揭晓的会话里整个移除。详见 docs/tracks/agent.md。

### 2.8 附件（`core/attachments/`）
- 上传（`ingest()`）：大小上限 → 类型识别（扩展名与文件头必须一致；`.doc`、HEIC 等给出改法）→ 文档直接提取文字（PDF：`pypdf`，加密 / 超页数 / 损坏报错，几乎没有文字层时警告"可能是扫描件"，不做 OCR；`.docx`：段落 + 表格；文本：BOM / UTF-8 / 自动识别编码）→ 按内容哈希存放（`FileStore`，`sha256.扩展名`，文件名只用于显示，读取时校验键名防路径穿越）→ 登记。规则在 `roundtable.yaml` 的 `uploads`。
- 图片与音频需要模型：没有可用的 `vision` / `transcribe` 模型时拒绝上传。提交题目后、路由之前（`prepare_attachments()`）由最便宜的 `vision` 模型生成图片**文字版**、最便宜的 `transcribe` 模型**转写**音频（普通对话调用，音频作为消息附件），每个文件只做一次；调用记为 `step="attachments"`、`role="preprocess"`，费用计入本场；模型生成的文字经身份遮蔽。音频转写失败时整场失败；图片文字版失败只提示。
- 发给成员与统筹（`TableContext.messages_for()`，每次调用都附上，包括重做；规划员不看附件）：`attachments` 提示词的说明接在系统提示后，`<attachment name type>` 块接在第一条用户消息后。**带 `vision` 标签的模型收到原图**（块内为"见随附图片 N"），其他模型收到文字版；其余类型都是文字。附件内容中的结束标签被打断（防注入）。这是同一步骤提示词之间**唯一**允许的差别。
- `Message.media`（`Media`：image / audio、MIME、字节）由各适配器转换：OpenAI 兼容 `image_url`（data URI）/ `input_audio`；Anthropic `image`（base64，音频报 bad_request 不切换）；Gemini `inline_data`。`Media` 的 repr 不含内容；调用记录只存类型、大小与哈希。
- 预估：附件文字按 token 计入题目长度，图片取 `estimate.image_tokens` 与文字版的较大者。
- **风格参考**（阶段 22）：上传的图片默认是**风格参考**（`attachments.style_ref`；提问区每张图片有「风格参考」勾选，取消后只是普通附件；`POST /api/sessions` 的 `style_refs` 传仍作为风格参考的图片 id，省略 = 全部图片，`[]` = 都不是；命令行 `--no-style-ref`）。见 §2.10 的风格规范与参考图。
- **视频**（mp4 / mov / webm，K2 第二部分）：需要可用的 `vision` 模型和可选依赖 `av` + `pillow`，否则拒绝上传。`prepare_attachments()` 先抽声音转写（`stt`，没有时用 `transcribe` 标签的对话模型），画面按 `perception.fine` 取帧（有带 `video_in` 标签的模型且文件不超过 `perception.native_max_mb` 时整段发给它），由最便宜的模型按 `describe_video` 写成文字版（时间线 + 画面文字），末尾附声音转写稿；所有成员都只收到这份文字版（不随消息发视频）。转写或文字版失败时整场失败（同音频）。
- 聊天里用户发的图片 / 语音 / 视频不走这里，由 `core/perception/` 整理成感知卡（见 docs/PERCEPTION.md）。
- 对外：会话详情的 `attachments` 只有名称、类型、大小、页数、状态、来源、警告（不含内容与存储位置）；`roundtable show --details` 显示图片文字版与转写稿。

### 2.9 工具（`core/tools/`、`steps/tooluse.py`）
- **文字协议**（`tools/protocol.py`）：成员在输出中写 `<tool_call name="python">代码</tool_call>`、`<tool_call name="write_file" path="x.md">内容</tool_call>`、`<tool_call name="generate_image" path="x.png">画面描述</tool_call>`；代码执行后把 `<tool_result>` 追加到同一对话再调用，直到不再申请工具；最终结果去掉工具调用。不用各家原生 function calling（格式不一、部分模型不支持）。
- 工具说明 `prompts/tools`（system 段接在该步骤系统提示后，user 段用于每轮发回结果）；**同一步骤所有成员的工具、限额、说明完全相同**。可用工具 = `roundtable.yaml` 的 `tools.by_step` ∩ 当前可用（python 需要沙箱，generate_image 需要可用的 `image_gen` 模型）。默认：作答 / 修订 / 完成子任务 / 修改：全部；互评 / 交叉审查：python；合并：python、write_file；其他步骤没有。
- 限额：每次作答最多 `max_rounds` 轮；python 每步 `max_runs` 次、`timeout_s`、`memory_mb`、输出截断；文件单个 / 每场合计大小、每步个数；每步最多生成 `image.max_per_step` 张图；每步最多搜索 `search.max_per_step` 次（默认 2）；每轮前查预算，额度用完时工具返回"额度已用完"。达到轮数仍申请工具时去掉调用作为结果。
- **沙箱**（`tools/sandbox.py`，`tools.python.backend`）：`wasm`（默认）= Deno + Pyodide，Deno 只能读运行时目录和本次工作目录、只能写 `out/`，没有网络 / 环境变量 / 子进程权限，`runner.mjs` 把 `in/`、`out/` 复制进内存文件系统并屏蔽启动子进程的函数；`docker`（可选，`sandbox/Dockerfile`）= `--network none`、只读根目录、内存 / 进程数限制、`--cap-drop ALL`、非 root、只挂载 `in/`(ro)、`out/`、`main.py`(ro)。两者都由宿主限时、用 psutil 监视内存与 `out/` 大小、截断输出，子进程环境变量只有必需的几项。没有后端时 python 关闭，绝不在本机直接运行。运行时由 `scripts/setup_sandbox.py` 安装到用户缓存目录（不在项目目录，脚本拒绝装到项目里）。越权测试 `tests/core/tools/test_sandbox_escape.py`（没有后端时跳过）。
- **工作目录**（`tools/files.py` 的 `Workspace`）：每位成员每张桌子一个系统临时目录，`in/` = 附件原文件，`out/` = 生成的文件（跨步骤保留，重启后从数据库恢复）。每次工具调用后收集 `out/`：扩展名白名单、拒绝符号链接与硬链接、文件名清理（`clean_path`）、大小与个数限制；通过的按内容哈希存放并登记到 `files`（作者代号、步骤、来源工具调用），不合格的删除并告诉成员。
- **图片模型档位**：`gpt-image-1-mini`（节电档，默认）、`gpt-image-2` 与 `gemini-3.1-flash-image`（旗舰档，同档内随机；后者实测约 $0.067 / 张，比 gpt-image-2 还贵，所以不在节电档）。
- **图像生成**（带风格参考图时见 §2.10：`refs` 属性、优先 `image_edit` 模型）：由 `seat: false`（不上桌、不需要档位）、带 `image_gen` 标签的最便宜可用模型完成（OpenRouter 用 `modalities`，Gemini 返回 `inlineData`，`RawCompletion.images`）；描述经身份遮蔽后放进 `prompts/image_gen`；调用记为 `role="tool"`、代号为申请的成员，照常计费。
- **转交**：成员生成的文件（最新版本）以 `<files>` 块附在他的答案 / 成果后面交给其他成员与统筹（`TableContext.files_note()`，文本类附上前 `share_text_chars` 字，其他只列名称、类型、大小）。**生成的图片**（png / jpg / gif / webp）对带 `vision` 标签的模型作为随附图片发送（`messages_for()` → `_attach_generated_images()`，标签上注明 `attached="随附图片 N"`，每次调用最多 `files.share_images` 张、每张不超过 `share_image_mb`），其他模型只看到名称；这与附件一样只是呈现方式的差别。
- **中文字体**：`setup_sandbox.py` 下载固定版本的 Noto Sans SC（校验 sha256）到运行时目录 `fonts/cjk.otf`；`runner.mjs` 放到 `/usr/share/fonts/roundtable/cjk.otf`，代码用到绘图时登记为 matplotlib 默认字体（Pillow 可直接用该路径）；docker 镜像中是同一文件与路径（`MATPLOTLIBRC`）。`--check` 在缺字体时报错，`start.bat` 会补装。
- 记录：`tool_calls`（迁移 7：步骤、代号、轮次、工具、输入、输出、状态 ok / error / timeout / rejected / limit、耗时、提出申请的模型调用）与 `files`（迁移 7）。每轮工具调用都是一次照常计费的模型调用；预估中能用工具的步骤按 `estimate.tool_rounds` 多估调用次数，有历史后改用实际次数。事件 `tool_started` / `tool_finished`（只含代号）。
- **联网搜索**（`core/search/`，阶段 16）：搜索服务配置在 `models.yaml` 的 `search_providers`（`adapter`、`base_url`、`key_env`、`price.per_search` / `per_fetch`、`params`），按顺序使用，没有 key 的跳过，限流 / 额度 / 网络错误换下一家（`SearchService`，错误分类与模型渠道相同）；适配器用 `@register_search` 注册。**默认是 OpenRouter 自带的联网搜索**（`openrouter`，共用 `OPENROUTER_API_KEY`）：用 `params.model` 指定的便宜模型发一次 `/chat/completions` 并打开搜索（`request: plugin` 为 `plugins: [{id: web}]`，`server_tool` 为 `openrouter:web_search`），只取响应中的 `url_citation` 注释作为结果，费用以 `usage.cost` 为准（搜索引擎按次收费 + 少量 token），发给该模型的指令在 `prompts/web_search`。**读取网页（fetch）默认也用 OpenRouter**：同一模型调用 `openrouter:web_fetch` 服务端工具（`params.fetch_tool`，默认只写类型），取回的正文只交给模型，由模型按 `prompts/web_fetch` 原样输出（失败输出 `FETCH_FAILED`）；注释里有该网址更完整的正文时优先用注释；正文经过转述，结果标注 `via="model"`（`relayed_fetch`），`tools/v4` 提醒成员谨慎引用。`params.fetch: false` 可关闭。**备选 Tavily**（填了 `TAVILY_API_KEY` 才启用；`/search`、`/extract`，key 在 Authorization 头，432 / 433 视为额度用完）直接取回正文，OpenRouter 出错时接替；没有支持读取的服务时 `fetch` 工具关闭。工具 `search`（搜索词）与 `fetch`（`source="S2"`，**只能读本人搜索结果里出现过的来源**）；结果放在 `<search_result id url>` 内（结束标签与属性中的引号、尖括号被处理），来源编号按成员在本桌内连续（S1、S2…，存在 `tool_calls.input.sources`）。**来源标注检查**（`TableContext.citation_problems()`，并入防偷懒检查）：引用了没检索到的编号，或本步骤搜索过却一条都没标注 → 打回重做（`tools.search.require_citations`）。成员检索到的来源以 `<sources>` 块随答案交给评审者与统筹（`member_notes()` = 文件 + 来源）。每次搜索 / 读取记一次 `calls`（`role="tool"`、渠道为搜索服务名、费用按服务返回或配置单价），因而进入月 / 日预算与按渠道花费；预估中能搜索的步骤每个座位按 `estimate.searches` / `fetches` 次数加上搜索费用。题目和搜索词会发给搜索服务。
- 对外：会话详情的 `files`、`tool_calls`（匿名揭晓前经身份遮蔽）；`GET /api/sessions/{id}/files/{fid}`（始终 `attachment` 下载 + `nosniff` + `CSP sandbox`，只有 png / jpg / gif / webp 可以 `?inline=1` 显示）与 `…/preview`（`core/preview.py`：文本 / 代码 / Markdown / CSV / xlsx / docx / pdf；HTML 与 SVG 只作为源代码）；`/api/status` 的 `tools`（各步骤工具与不可用原因）。命令行 `show --details` 显示工具调用，`roundtable files <id>` 保存文件。

### 2.10 媒体生成（`core/media/`、`steps/media.py`，阶段 19）
- **风格规范与参考图（阶段 22，`steps/style.py`）**：
  - **`style` 步骤**（讨论 / 协同共用，`_create_table` 在满足条件时插到 pipeline 最前面）：有标注为风格参考的图片附件，**而且会用到画图**（讨论模式选了图片输出；协同模式且有可用的画图模型）时触发（`style_wanted()`，预估与引擎共用；`style.enabled` 可关）。带 `vision` 标签的在场成员（最多 `style.reviewers` 位）各自看原图，按固定结构（画风 / 配色 / 线条 / 构图 / 版式 / 字体与文字排布 / 禁忌）写风格描述（`style_extract/v1`）；统筹合并成一份**风格规范**和 6–10 条可逐条判定的**风格清单**（`style_merge/v1`，JSON，清单去重截断）。没有 vision 成员时改用图片的文字版，并标注"来自文字描述，可能不准"；合并失败则规范 = 各份描述的拼接、没有清单（不做逐条校验）。结果存为 `outputs` 的 `style_spec`（`StyleSpec`，恢复时不重复调用）。
  - **进入每次调用**：之后每一次模型调用都在系统提示后接 `style_guide/v1` 的说明、在第一条用户消息后接 `<style_spec>` / `<style_checklist>`（`TableContext._attach_style`，和附件同一做法，同一步骤所有成员相同；文字版来源会注明可能不准）。提取 / 合并两次调用本身不带。
  - **参考图传给画图模型**：`MediaService.generate(..., references=)`（图片；数量 `media.references.max`、每张 `max_mb`）。带参考图时优先选带 **`image_edit`** 标签（支持以参考图为输入）的模型，参考图作为 `image_url` 随提示词发出；没有这样的模型时退回只传文字，job 的 `params.warning` 与结果 `warning` 写明"没有支持参考图的画图模型，只能按文字风格规范生成"（事件 `media_warning`，界面和命令行都显示）；`media_jobs.reference_count` 记录实际传了几张。提示词里仍写入风格规范（双保险）。讨论模式的 `media` 步骤、协同模式的 `generate` 子任务、`generate_image` 工具（标签上写 `refs="1 2"`，编号 = 风格参考图的顺序，`tools/v5`）都走这条路径。
  - **对照参考图校验**：讨论模式的评审（`media_review/v2`）带着参考图（附件原图）和风格清单逐条判定 `checks`（符合 / 不符合 + 依据），**任意一条不符合即不通过**（代码保证，不信模型自己的 `satisfied`），统筹的改写意见针对不符合的条目（轮数仍受 `media.max_rounds`）。协同模式生成图片后（完成子任务与按审查修改两处，`make_media()`）立即做**风格校验**（`style_gate()`，事件 `style_checked`）：由 `media.gate_reviewers` 位**非作者**的 vision 成员对照清单判定；不通过则作者按意见改提示词（沿用 `rework_media`）并重画，最多 `media.style_retries` 次（默认 2）；仍不通过时保留最后一版并标"风格未通过"（`style_failed`，合并时 `<work style=…>` 让统筹可见，`merge/v4` 要求如实说明）。每次判定 / 改写都存库（`style_gate` / `style_redraw`，按 phase 区分），恢复时不重复调用；重画受预算和单题确认门槛约束（需要确认或预算不足时不自动重画，不在并发任务里弹卡片）。
  - 界面：提问区的「风格参考」勾选、过程区的风格规范卡片（可折叠，含清单和来源提示）、风格校验逐条通过 / 不通过、生成卡片的"参考图 N 张"与警告；命令行 `show` 有【风格规范】与校验结果。
- **模型**：图片（`image_gen`，通过对话接口返回图片）、文字转语音（`tts`）、语音转文字（`stt`，Whisper 系列）、视频（`video_gen`，异步）、音乐（`music_gen`，同步）都是 `seat: false` 的工具模型。选择只看能力标签和档位（`pick_media_model`：先取指定档位，没有则取未分档的，再取另一档；同组内先限定在带偏好标签的模型里（语音合成：脚本主要是中文时偏好 `zh` 标签）、再限定在 `default: true` 的模型里（有的话），最后按 seed 随机，换名不影响）；同一场同种类同档位总是同一个模型（语音合成按脚本语言选，例外）。按 token 计价的语音模型用 `speech_tokens_per_char` 估算（渠道没返回费用时记账用）。`config/models.yaml` 里的媒体模型 ID 与价格来自网页搜索、**尚未核对**，用 `python scripts/check_models.py` 核对（存在性检查；列表含 `output_modalities=image / audio / speech / transcription / video`，转写模型必须用 `transcription` 才查得到；按秒 / 字符 / token 计价的媒体模型只列出远端 pricing 供人工核对）。
- **出图先用谁（多渠道自动挑选，2026-11-01，`media/draw_order.py`）**：所有出图（`media_group(…, "image", …)`、`pick_media_model`、表情包 / 朋友圈配图的 `draw_models`、`generate_image` 工具）共用一个顺序：在歇的放最后 → 界面里手动排的（`DrawPrefs.order`）→ 档：**本地**（渠道全是 `kind: local`，如 ComfyUI）→ **不花钱**（每张单价 0，或走的渠道本月还有赠送额度 `monthly_credit_usd`）→ **花钱**（按每张单价从低到高）→ 同档里偏好标签多的 → 单价。`pick_media_model` 只在排序键相同的里随机。只看渠道类型、价格、额度和状态，换名不影响（有测试）；额度只让同样的调用不花钱，路由仍由渠道优先顺序决定走哪条路（`priority.py`）。**在歇** = 能走的渠道都在路由冷却中（限速 / 额度用完 / 连不上；ComfyUI 显卡在忙时适配器先查 `/queue`（和可选的 `/system_stats` 空闲显存 `min_free_vram_mb`），忙就报 `RATE_LIMIT`「显卡在忙」不排队）。路由记下每个渠道上一次失败的原因（`ChannelRouter.last_skip`，成功一次清掉）。没配 key 的渠道本来就不可用。手动设置存 `app_settings` 的 `media.draw`（`disabled` / `order`，只认带 `image_gen` 的模型），界面在「余额与用量」的「出图先用谁」：每个出图模型一行（档、每张单价、能否用、剩余赠送额度、还要歇多久、上次跳过原因、「用它出图」开关、我来排）；接口 `GET/PUT /api/media/draw-channels`。花钱的照旧计入创作月上限。ChatGPT 订阅不在这里：只在你自己发起的大活里由超级电脑派给 Codex（docs/SUPERCOMPUTER.md）。
- **画图接口与换模型重试**：`Provider.generate_image(..., images=, api=)`；`openai_compat` 的 `api="images"` 请求 `POST images`（body：`model`、`prompt`、`n`、其余 params（去掉对话接口专用的 `modalities`/`max_tokens`）、参考图放 `input_references:[{type: image_url, image_url: {url: data URI}}]`；响应取 `data[*].b64_json`（附 `media_type`）/ `url`，`usage.cost` 为实际费用）——格式已对照 OpenRouter 官方文档（features/multimodal/image-generation）修正，用 `python scripts/try_image.py [--ref 图.png]` 做真实调用核对（会产生少量费用）。一个画图模型的所有渠道都失败（或没返回图片）时，`MediaService.generate` 与 `generate_image` 工具自动换**同档**的其他画图模型重试（带参考图时先试带 `image_edit` 的），每次尝试一行 `media_jobs`，全部失败才报失败。
- **配置**（`roundtable.yaml` 的 `media`）：`default_tier`、`max_rounds`（生成 → 评审 → 重新生成，含第一次）、`reviewers`、`confirm_video`、语音（voice / format）、视频（时长 / 分辨率 / 轮询间隔 / 超时 / 重试 / 截帧数）、预估参数。
- **`MediaService`**：`generate(kind, prompt, Placement(table, step, round, code, subtask))` 按位置幂等（已完成的不重复生成 / 计费）；提示词发出前遮蔽身份；每次生成一行 `media_jobs`（提示词、模型、渠道、状态、花费、第几轮、尝试次数、文件），成功的同时记入 `calls`（`role="media"`），所以进入每月 / 每日预算与按渠道花费。计价：渠道返回实际费用优先，否则按 `media_price`（张 / 秒 / 分钟 / 字符），图像模型再按用量 token 或 `image_tokens` 估算。**视频**：提交 → 轮询 → 下载，任务 id 与轮询地址存库，暂停 / 重启后继续轮询同一个任务；超时（`video.timeout_s`，按提交时间的墙钟计）、任务失败或提交失败按 `submit_retries` 重新提交；轮询连续出错 5 次或鉴权 / 额度错误则失败；失败不计费。生成的文件登记在 `files`（kind image / audio / video），始终经下载接口取用。
- **讨论模式**（提问时选输出类型，存在 `sessions.choice`）：题目经 `media_brief` 改写为「商定并写出生成提示词」，流程照常（作答 → 互评 → 修订 → 汇总），汇总的最终答案就是第一版提示词；`media` 步骤：生成 → 带 `vision` 标签的在场成员评审（图片、视频截帧作为随附图片真正发给他们；非 vision 成员不参与）→ 统筹（`media_refine`）决定是否改提示词重新生成，最多 `max_rounds` 轮，最后一轮不再评审。语音只生成一次（没有可评审的画面）。没有 vision 评审者时保留第一版并提示。评审与决定存 `outputs`（`media_review`、`media_decision`），恢复时不重复调用。协同模式不提供「输出类型」选择（拒绝），由拆分决定。
- **协同模式**：`decompose/v3` 起的子任务可带 `media`（image / speech / video / music，只接受当前有可用模型的种类，其余丢弃）；负责人用 `work_media` 写生成提示词，程序生成（第 1 轮），其他成员交叉审查（生成物随 `<files>` 转交，vision 成员收到图片 / 视频截帧），作者按审查用 `rework_media` 改提示词，提示词有变化且有有效审查时重新生成（第 2 轮）。
- **确认与预算**：视频每次生成前都必须确认（`media_gate`：卡片 `kind="media"`，选项 生成 / 不生成 / 停止，`--yes` 也不自动同意）；图片、语音只在预计超过单题门槛时确认；协同模式按「批」确认（`work` 每层、`rework` 一次）。每次生成前还会查预算（`ctx.budget_gate`），不足时弹预算卡片（继续 = 超出预算继续）。步骤开始前照常按该步预估查预算；`media` 的花费不计入超支保护（它有自己的确认）。
- **预估**（`routing/media_estimate.py`）：`Question.media` 非空时在 `reveal` 前加一项 `media`：生成费用取候选模型的平均（上限取最大）× `expected_rounds`（上限 `max_rounds`）+ 评审者与统筹改写提示词的模型调用；`POST /api/estimate` 与命令行 `estimate --media` 单列显示。协同模式的媒体子任务拆分前未知，不在预估内，由确认与预算兜住。
- **音频转写**：上传音频时优先用 `stt` 模型（`provider.transcribe`，按渠道返回的费用，否则每分钟单价 × 时长），失败或没有时回退到带 `transcribe` 标签的对话模型（旧方式）；任一可用即允许上传。
- **图像生成工具**（§2.9 `generate_image`）并入这里的档位选择（`media_tier`，默认 `default_tier`）；按张计价的图像模型在渠道没有返回实际费用时按每张单价记账。
- **音乐、视频声音与首帧、创作月上限**（2026-10-29 创作输出端 A 批）：
  - **音乐**（`music_gen`，`media_price.unit: song`）：`Provider.generate_music(model, prompt, params)`；`openai_compat` 走对话接口，`modalities: ["text","audio"]`、`audio: {format}`、**必须 `stream: true`**，逐个 SSE 片段取 `delta.audio.data`（每段单独 base64 解码后拼接）和 `delta.content`（歌词 / 说明，存 `media_jobs.params.lyrics`，会话详情 `lyrics` 经遮蔽），最后一段 `usage.cost` 为实际费用；流中途的 `error` 按其 code 分类。和语音一样只生成一次、不评审（`NO_REVIEW`），提示词上限 `media.music.max_chars`。`media_brief/v2`、`media_rewrite/v2` 加了音乐的写法（风格、情绪、节奏、乐器、有无人声与歌词，不写真实歌手名）。文件登记为 audio（`music_r1.mp3`）。
  - **视频**：提交时带 `generate_audio`（`media.video.audio`，默认开，模型不支持时渠道忽略）；`generate(..., references=)` 对视频取第一张作**首帧**，只传给带 `image_edit` 标签的视频模型；`openai_compat` 的 `frame_images[*]` 带 `frame_type`（第一张 `first_frame`、第二张 `last_frame`）。
  - **创作月上限**（`media.monthly_usd`，默认 $5，0 = 不限）：`MediaService.month_spent()` 统计本 UTC 自然月全部 `role="media"` 调用（跨会话，`Repository.spent_in_role`）；`media_gate` 在「本月已花 + 这次预计」超过时弹 `kind="media"` 卡片（生成 / 不生成 / 停止），与视频必确认、单题门槛同一张卡片。
  - **阵容**：节电档视频默认 Grok Video Lite（另有 Veo 3.1 Lite），旗舰档 Veo 3.1 Fast；中文语音 Qwen TTS Plus（节电）、MiniMax Speech HD（旗舰）；音乐 Lyria 3 Clip（节电，$0.04 / 段）、Lyria 3 Pro（旗舰，$0.08 / 首）。视频按 720p 带声音的单价配置（远端按分辨率和有无声音分档，价格只在 `/videos/models` 里，`/models` 列表里是 0）；2026-10-29 在用户电脑核对过 ID 与价格，并真实生成过一段 Lyria Clip（$0.04，返回 mp3）。被换下的 wan-2.6、veo-3.1、qwen-tts-flash 留在配置里 `enabled: false` 作备用。
- **转成作品**（2026-10-29 创作输出端 B 批）：一场（含办公室）完成后，结尾除「接着做」外还有「转成作品」一排按钮（插图 / 海报 / 短视频 / 配音朗读 / 配乐，`view.js` 的 `MAKE_TARGETS`）。点了就是一次**接力**（`carry_from`，只带成果摘要）+ 讨论模式 + 选好的输出类型，题目留空时用该按钮的默认要求；提交前照常显示预估，之后走上面讨论模式的媒体流程，不另起一套。没有可用模型的种类点了只提示原因。协同模式拆分可用 `music`（`decompose/v5`），媒体子任务的写法见 `work_media/v2`（视频按 2～3 个镜头写分镜、音乐写风格节奏乐器与歌词）。
- **成员固定音色**（2026-10-29 创作输出端 B 批，`core/member_voice.py`）：每位成员在 `personas.yaml` 的 `voices` 里按语音模型各配一个合成音色（键为厂商 = 聊天成员 id；只用模型自带音色，不克隆真人声音；配置校验只许写 `tts` 模型）。`MemberVoices.speak(member, text)` 选模型只看 `tts` 标签、档位、这位成员是否配了该模型的音色、中文优先 `zh` 标签与 `default`，返回 `VoiceClip(data, mime, seconds, cost_usd, model_id, voice, cached)`；最多念 `MAX_CHARS` 字。千问语音 Plus 只有两个音色、分不出八个人，所以不配（节电档用 Gemini，全力档用 MiniMax）。Gemini 语音只接受 `response_format: pcm`（写在它的 `params` 里），适配器把裸 PCM（24 kHz / 16 位 / 单声道）包成 wav。同一模型 + 音色 + 文字只合成一次，缓存在数据库旁的 `voice_cache/`（内存库缓存在内存）。花费按 `role="media"` 记在隐藏会话（`workflow='voice'`，不进会话列表），计入创作月上限 `media.monthly_usd`，超了抛 `VoiceBudgetExceeded`（接口 402）。接口：`GET /api/chat/voices`、`POST /api/chat/voices/{member}`（body `{text?}`，省略念试听句；返回音频，头 `X-Voice-Seconds` / `X-Voice-Cost` / `X-Voice-Cached`）。「成员设定」页有「试听音色」；聊天里的语音消息、「听 TA 说」由聊天模块调用 `RoundtableService.member_voice`。
- **成员专属表情包**（2026-10-29，`core/stickers/member.py`）：每位成员在 `personas.yaml` 的 `sticker_cards` 里有一张形象卡（键为厂商 = 聊天成员 id）：外观要点 `look`、必画细节 `must`、设定图 `refs`（相对成员素材目录或它的上一级，如 `data/avatars/设定图/`），再补上 `members.json` 里的立绘 / 小人 / 头像，一共最多 3 张，和表情清单（表情名、画进图里的配文 `caption`、动作 `action`）。`MemberStickers.draw(member, name)` 用 `media.stickers.tier` 档带 `image_edit` 的绘图模型照参考图画（提示词 `sticker_draw`），选模型只看标签：带 `prefer_tags`（默认 zh、vision）越多越先试。画完用最便宜的识图上桌模型按 `sticker_check` 先逐字抄出图上的字（`text_seen`，代码再和配文比对，不全信模型的判断）、再核对形象像不像；不合格换下一个模型重画，最多 `max_attempts` 次，都不合格留最后一张并记下问题。没有识图模型或核对失败时不挡住。图片缩放进 `size`×`size` 白底 PNG，存在数据库旁的 `stickers/`（按内容哈希命名），索引 `stickers/index.json`（内存库只存在内存）；形象卡内容的哈希也记下，改了卡标「建议重画」。新画的是 `pending`（`review: true` 时），审成 `approved` 后 `approved(member)` 才列出（聊天模块据此发表情）。花费按 `role="media"` 记在隐藏会话（`workflow='sticker'`，不进会话列表），先查表情包每月小上限 `media.stickers.monthly_usd`（`spent_in_workflow('sticker')`），再查创作月上限 `media.monthly_usd`，超了抛 `StickerBudgetExceeded`（接口 402）。接口：`GET /api/stickers`、`POST /api/stickers/{member}/{name}/draw`、`POST /api/stickers/{member}/{name}/review`（`{status}`）、`GET /api/stickers/{member}/{name}/image`；命令行 `roundtable stickers [成员] [--draw 名 | --all] [-o 目录]`。「成员设定」页有表情网格（画、重画、可以、不要、全部可以）。表情清单里写了 `frames`（正好 4 格动作）的是**动图**：按 `sticker_anim` 一次画 2×2 四格，切成四张各自刷白、缩放，再连成循环 GIF（每格 `frame_ms` 毫秒），核对只看第一格，`--whiten` 不碰动图。**本地配音**（2026-11-01，`providers/local_tts.py`，docs/LOCAL_TTS.md）：渠道 `local_tts`（kind: local，默认 127.0.0.1:7860，不需要 key）只做语音合成；本地服务接口各家不同，合成路径、表单或 JSON、请求字段（`{{text}}` / `{{voice}}` 占位）、取音频的方式（直接回音频 / JSON 里 base64 的 `audio_field` / 文件地址 `url_field` / SSE 进度流的最后一个 JSON 事件）都写在模型 params 里，代码不写死任何一家。模型 `pc-tts`（seat: false、budget、每字 0 元、默认关，用 `model_switches` 打开）；`personas.voices` 给每位成员配本地预设名（参考音频用合成音色生成，不克隆真人）。`MemberVoices.candidates` 按「不花钱的先试 → 中文偏好 zh → default」排好，前一个合成失败（如服务没开）换下一个，已有缓存的先用缓存。**在别处画再导入**（2026-10-31）：`roundtable stickers 成员 --prompts 目录 [--draw 名]` 导出参考图和每张的提示词（`prompt_text`，与 `draw` 发出的相同，不调用模型），拿去任何画图工具画好后存成「表情名.png」放回成员目录，`--import 目录` 用 `import_image` 收进来：同样刷白、缩放，动图给 2×2 四格图或现成 GIF，存成待审，`model` 记为 `imported`，不花钱、不核对。**聊天接入**（2026-10-30）：`chat_actions.own_stickers / member_stickers / sticker_menu` 把成员审过的那套当作以昵称为套装名的表情包（记号 `[表情:昵称·名字]`），每位成员只能发自己那套加 `chat.actions.stickers` 通用几套，群聊、私聊、朋友圈都用它解析和清洗；网页从 `GET /api/chat/stickers` 取图装进表情面板。**朋友圈配图**（2026-10-31，`media.moment_photos`）：成员发动态（没有转发卡片）时按 `chance` 配一张图，每位每天最多 `per_member_day`、全体每天最多 `per_day`；`MemberStickers.photo` 用同一批绘图模型照形象卡和参考图画随手拍（提示词 `moment_photo`，拍法从 `shots` 随机抽），存成 JPEG 进聊天文件夹（`chat_actions.generated_item`），不审；花费挂在表情包隐藏会话、算表情包小上限和创作月上限，超了或画不出来照样发文字。
- **对外**：会话详情 `media`（每次生成：轮次、尝试、提示词、状态、花费、文件；模型和渠道揭晓前为空，提示词经遮蔽）、`media_kind` / `media_tier`；`/api/status` 的 `media`（各种类是否可用及原因、两个档位是否有模型，不含模型名）。事件 `media_started` / `media_progress` / `media_done` / `media_failed`（只含种类、轮次、状态）。网页：提问区「输出」选择（文字 / 图片 / 语音 / 视频，不可用的灰掉并说明原因）与「普通 / 高质量」；过程区每次生成一张卡片（第几轮、状态、花费、提示词、图片 / 音频 / 视频播放器与下载），评审与统筹决定逐条显示；面板「媒体」标签列出全部生成与成果。命令行 `ask --media image|speech|video --media-tier budget|flagship`、`estimate --media`；`show` 有「媒体生成」段；`files` 一并保存媒体文件。视频截帧用 PyAV（可选依赖 `pip install 'roundtable[media]'`；没有时评审者只看文字说明并被告知）。

## 4. 预算
- **单题确认门槛**默认 **$0.30**（`routing.yaml`）：预计花费超过时执行前先确认（可改用其他档位）；升级总是先询问，卡片上显示重新预估的花费。
- **每月预算**默认 **$20**，**每日上限**默认 **$3**（`roundtable.yaml` 的 `budget`，每日上限可设为 `null` 关闭）。按 **UTC 自然月 / 自然日**统计调用记录中的花费：每月 1 号、每天 0 点（UTC）自动进入新周期，不需要定时任务。
- **预估公式**（`routing/estimate.py`）：按步骤、按座位估算。没有历史时，输出 token 按档位乘以 `estimate.output_multiplier`（推理模型的思考 token 按输出计费）；某模型在某步骤有 ≥ `history_min_samples` 次成功调用后，改用它的真实 token 中位数（输入取公式与历史的较大者），并按历史上每个座位的平均调用次数（格式重试、打回重做）放大。单次输出不超过该步骤的 `step_params.max_tokens`；卡片同时显示"最多约"（所有调用都写满上限）。
- **超支保护**：执行每一步前，本桌实际花费 + 该步预估超过"本桌预估 × `estimate.overrun_factor`"（默认 1.5）时暂停，弹 `overrun` 卡片（继续 / 停止）；继续后上限提高到"(已花费 + 剩余预估) × 倍数"，再超出会再次询问。
- 已用达到 **80%** 时提醒（界面提示，不打断流程；月、日分别判断）。重置时间同时显示 UTC 和本地时间（`reset_text()`：本机时区，与 UTC 相同则不重复；网页面板用浏览器时区）。
- 已用满，或"已用 + 下一步预计"会超出任一额度时：**暂停**，弹确认卡片（继续 / 停止，推荐停止）。只超出每日上限时，卡片说明次日 0 点 UTC 恢复。
- 金额比较带极小的浮点容差：正好用满不算超出。
- 所有确认卡片统一为 `ConfirmationCard`（`core/cards.py`）：现状 / 选项（含各选项代价）/ 推荐及理由。路由的花费卡片与升级卡片在 `routing/cards.py`，预算卡片由 `BudgetVerdict.card()` 生成。
- 界面实时显示本月 / 今日已用、预算条和按渠道花费。

## 7. 目录约定

```
README.md      安装、.env、加模型 / 步骤 / 提示词版本、上传、沙箱、搜索与隐私
.github/workflows/ci.yml   ruff + pytest（含 Playwright 端到端）；unplug-dsh 任务删掉 dsh 后再跑测试
.github/workflows/desktop.yml   桌面版在 Windows / macOS 上冒烟（只在桌面版相关文件变动的 PR 上跑）
install_desktop.bat / install_desktop.command   安装并生成桌面版图标（docs/DESKTOP.md）
deploy/server/  云服务器部署：install.sh（Ubuntu 一键安装 + Tailscale + 防火墙）、roundtable.service（systemd，只对 Tailscale 开放）、update.sh（安全更新）、aliyun-route.service（阿里云：100.100.0.0/16 内部服务不走 Tailscale，install / update 只在阿里云上装）；电脑上打包数据用 scripts/pack_server_data.py（docs/SERVER.md）
.github/workflows/android.yml   打包安卓外壳 APK（只在改了 mobile/ 的 PR 上跑）
mobile/        安卓外壳（Capacitor）：www/ 连接页（记住电脑地址、依次试家里 / 离家地址）、build-android.mjs；android/ 不进 git（docs/MOBILE.md）
config/        models.yaml  roundtable.yaml  personas.yaml  routing.yaml  plugin_board.yaml（插件榜数据，不属于运行配置）  dsh_plugins.yaml（dsh 工作台的运行时版本与插件白名单）  bench_capabilities.yaml（工作台资料台的能力地图）  bench_glossary.yaml（资料台榜单中文说明的词表）  comfyui/（本地 ComfyUI 出图的工作流模板，API 格式 JSON；本机改的存成 *.local.json，不进 git，docs/COMFYUI.md）  changelog.yaml（公告栏：只放 `start` 和拆分前的旧条目，不再往里加）  changelog.d/<PR 编号>.yaml（公告栏的版本更新说明，每个 PR 新建自己的一个小文件，几个 PR 同时开也不冲突；程序读时与旧条目合并排序，版本号「代.大功能.小改」按合并先后（日期 → PR 编号）自动算，条目只写 level）
prompts/       planner/ answer/ answer_quick/ review/ revise/ synthesize/ redo/
               attachments/ describe_image/ transcribe/ tools/（v4） image_gen/ web_search/ web_fetch/
               decompose/（v4） decompose_retry/ volunteer/ assign/（v3） work/ work_<类型>/ cross_review/ rework/ merge/
               panel/（v2） ideate/（v2） expand/ crossbreed/ vote/ organize/（v2）
               dsh_workbench/ super_split/ super_work/ super_merge/（超级电脑）
               media_brief/ media_review/ media_refine/ work_media/ rework_media/  evolve_review/（开发侧复审）  versions.lock
src/roundtable/
  core/
    config/        配置加载与校验（schema.py 是总入口；chat / chat.engine / 终端 / 办公室几大块的模型在 sections/，外部照旧从 schema.py 导入）
    providers/     Provider 基类、适配器（openai_compat/anthropic/gemini/comfyui（本地出图）/local_tts（本地配音）/fake）、渠道路由、密钥与脱敏、计费
    prompts/       提示词加载与渲染
    allocation/    按档位/标签抽取、代号、互评分配（排除自评）、乱序、身份遮蔽
    routing/       规则判断、规划员、方案与阵容、花费预估、用户模式、升级、每题记录
    storage/       SQLite 迁移、Repository、揭晓前的匿名视图（repository.py 是总入口和对外视图；按业务分的部分在 repo/：sessions 会话 / files 附件与用量 / chat 聊天与记忆 / moments 朋友圈 / mail 邮件 / office 绩效与贡献；共用类型在 records.py）
    attachments/   上传文件的识别、文字提取、存放、图片文字版 / 音频转写、发给模型时的呈现
    perception/    成员感官（docs/PERCEPTION.md）：用户在聊天里发的图片 / 语音 / 视频 → 感知卡（快速 / 精细，按内容缓存在 data/perception/），成员读卡回应
    media/         媒体生成：模型选择（标签 + 档位）、计价、MediaService（图片 / 语音 / 视频异步任务）、视频截帧
    tools/         工具协议、沙箱（wasm / docker，runner.mjs）、工作目录与文件收集、ToolBox（执行与额度）
    search/        联网搜索服务（注册、OpenRouter 搜索（默认）、Tavily、按顺序切换的 SearchService）
    evolution/     革新例会（docs/evolution/README.md）：meeting 开会、scout 自己找资料、plugins 插件清单、dev 交给开发侧
    stickers/      表情：member 成员专属表情包、packs 外部表情包（dsh-meme 格式，装在 data/sticker_packs/）、emoji 聊天里的 emoji 图片
    textutil.py    通用小工具：文字截断、防提示注入的标签处理（neutralize）、宽松转数字、半衰期、时间格式；纯函数，新代码直接用，别再各写一份
    preview.py     成员生成的文件的预览
    mindmap.py     思维导图数据与渲染（Markdown / Mermaid / SVG）
    moment_shots.py 朋友圈配图的摄影参数：拍法 + 机位 / 光 / 时机 / 焦段 / 滤镜各抽一个（按时间段、地点、入镜方式过滤，成员拍照习惯加权；纯函数，可复现）
    sim/           成员系统加速时间模拟（docs/SIM.md；lab 主程序、exam 考题、long 半年快进、scene 场景）：临时数据库 + 快进时钟 + 假 / 真模型 + 模拟用户，出报告
    export/        导出成果：从存库的产出取最终成果（deliverable.py）→ Markdown / Word（python-docx）/ PPT（手写 OOXML，按标题分页）/ PDF（手写，阅读器自带中文字体）/ 网页；样式（style.py：字号、配色模板、PPT 比例、附题目 / 过程）；界面可直接存到本机固定文件夹（只限电脑本机，文件夹记在设置里）；不调用模型、不加依赖
    wechat/        微信通道（docs/WECHAT.md）：crypto 企业微信回调签名与加解密、transport 接法共用的类型、wecom 企业微信自建应用（发消息、验回调）、ilink 微信官方 ClawBot（长轮询收、带 context_token 发，登录状态在 data/wechat_ilink.json）、login 扫码登录状态机（只有 wecom 和 ilink 取 key 原值）、relay 推哪些私聊消息 / 微信里的话交给谁（状态在 app_settings 的 wechat:*）、bridge 总开关；回调路径 /wechat/callback 是 LanGate 唯一对公网放行的地址
    lan.py         局域网访问：口令加盐哈希（data/lan_access.json，不进 git）、登录 cookie 签名与过期、输错限速、一次性配对码、本机局域网地址、二维码（docs/LAN.md）
    arcade/        游戏区（docs/ARCADE.md）：cards 牌、poker_eval 比牌、holdem 德州规则（纯逻辑）、holdem_bot 本地电脑对手、pattern 出牌类牌型、shedding 斗地主 / 跑得快规则、shed_bot 出牌类电脑对手、shengji 升级规则、sj_bot 升级电脑对手、mahjong 麻将推倒胡规则、mj_bot 麻将电脑对手、hub 开桌与成员出牌（群聊里的模型，同一份提示词，只挑合法编号；每天上限只算真掏钱的部分）、金币与押注
    gamemode.py    游戏模式（docs/GAMEMODE.md）：玩游戏 / 前台全屏 / 显卡被别的程序占用（NVML）时让出显卡：路由不调 gpu: true 的渠道，朋友圈配图排队（data/gpu_queue.json），连续空闲 5 分钟后补跑；忙时降 CPU 优先级
    starmap.py     星图（docs/STARMAP.md）：圆桌星图（更新按关键词挂到五个部门、成员完整度、体检缺口）与成员人生星图（十个星域、缺口、相关线）的数据；纯函数、只读、不调模型，前端 web/js/starmap.js 用 canvas 自己做透视投影画立体星图
    changelog.py   公告栏：版本更新说明（读 config/changelog.yaml 与 config/changelog.d/*.yaml 合并，校验、按合并先后自动编版本号；只读）
    clipper.py     办公室的资料浏览器：只读抓取网页（拒绝本机 / 内网地址，重定向逐跳检查）、提取正文、资料夹清单；存资料与「附上」= 新建 Markdown 附件（docs/CLIPPER.md）
    mail/          终端邮件栏：用户本人学校邮箱只读接入（专用浏览器窗口由用户本人登录、只读守卫、本机「重要」与分类规则、截止日期提取；图文版正文清洗（html.py）；点了才调用的 AI 总结 / 翻译（ai.py，每月上限 mail.ai）；登录状态在 data/mail_browser/，不进 git；见 docs/MAIL.md）
    nowplaying.py  音乐卡片的「电脑上正在放的歌」：读 Windows 系统媒体控制（pywinrt，可选依赖 .[windows]），默认只跟 QQ 音乐（按应用 id 关键字），发送播放 / 暂停 / 切歌 / 跳转；不登录、不抓音频、不存库；本机 data/avatars/music_covers/ 的封面列表（不进 git；同目录 effects.json 写每张封面的动态特效）
    standee.py     终端首页大立绘清单（用户本机 data/avatars/standee.json，可用 ROUNDTABLE_STANDEE_FILE 改；图片、表情差分和网格形变素材 rig 不进 git，缺失时优雅降级）
    model_directory.py 模型图鉴：聚合渠道的全部模型，按输出类型分类、按能力打标签、标出已在圆桌里的（只浏览，不上桌、不改配置；缓存 data/model_directory.json）
    plugin_board.py 插件榜：自我学习革新调研过的插件 / 项目（读 config/plugin_board.yaml，按价值排名、判断借思路 / 搬代码门槛；只读）
    ideaboard.py   头脑风暴的点子榜：投票排名、黑马、对比表 / 场景故事 / 行动方案的数据与 Markdown
    member/        成员引擎（docs/MEMBER_ENGINE.md；只用于聊天、朋友圈、生活）：自我档案（profile.py，版本 + 修改记录 + 锁定 + 撤回）、人物卡与随身卡（card.py：人物卡 Markdown → 档案分区，档案 → ≤400 字随身卡）、事件总线（bus.py）、心跳（heartbeat.py）、上下文组装器（context.py，约 600 字）、预算调度器（scheduler.py）、评测集（evalset.py，题库 benchmarks/members/scenarios.yaml）
      story/       P7 生活引擎（docs/LIFE_STORY.md）：生活事件库 + 长线剧情 + 每人生活状态 + 按爱好挑去处 + 住户迎新/告别（engine.py、store.py），擅长觉醒（talent.py）；只发事件，不写档案和别的插件的数据
    screen/        投屏陪伴「一起看」（docs/WATCH.md）：画面来源（capture.py：电脑整屏 / 窗口用 Pillow ImageGrab + ctypes，安卓用 adb 截屏，只读；画面变化判断、敏感窗口暂停）、一起看（watch.py：画面变了才交最便宜的识图模型写成文字、陪看成员吐槽、回话和互相接话、安静看、每月上限 chat.watch.monthly_usd、感知事件 perceive.screen）；截图只在内存里
    dsh/           dsh 工作台（docs/DSH.md）：可拔掉的外设，只有 service.py 可选导入（拔掉 core/dsh 圆桌照常，CI「unplug-dsh」任务）；白名单与安装包哈希（catalog.py，读 config/dsh_plugins.yaml）、叠加配置层（overlay.py：关上传和遥测、中立身份）、key 与余额（channel.py）、按余额差额估花费与每月软上限（usage.py）、进程管理（sidecar.py，只监听 127.0.0.1）、一次性安装（install.py）；数据都在 data/dsh/，不进 git
    benchkit/      工作台的自动质检（docs/KIT.md）：quality.py 用 Playwright 在三种屏宽 × 浅 / 深色下打开页面，量报错、溢出、坏字、编码、是否用设计套件、外链脚本、按钮名字、图片说明、图表空白、对比度、字号、手机按钮大小，截图并打分（`roundtable kit-check`）；不调模型；只放行工作台配置 `bench.net` 里的公开数据网址（地图底图、天气等，2026-10-30 用户批，其余一律中止）。spec.py（规格校验 + 外壳）、builder.py（生成流程：拆需求 → 找插件 → 写窗口 → 质检评审不自评 → 返工）、scout.py（dsh 集市 + GitHub 找插件，按星数和许可证判定搬或只借思路）、library.py（过线后新零件收进本机零件库、存配方）、lint.py（读窗口代码：没用零件库、写死颜色、代码太大、轮询定时器、自己画插图）、appcheck.py（应用型产出的企业级验收 K5：真浏览器跑底座的页内自检和功能自带的测试、截图）、app_shell.html / app_tests.md（应用型产出的首页模板和自带测试说明；`bench.apps.bases` 里的工作台类型在底座上做成多文件应用）、desk.py（资料台：榜单、动态、能力地图、建议卡、中文说明）、weekly.py（资料台周报：每周一份「这周值得看的」，不调模型）
    supercomputer/ 超级电脑（docs/SUPERCOMPUTER.md）：几位编程助手平级、没有固定主管；打分派活（scoring.py：擅长 + 今天剩余次数 + 手上的活，换名不变）、账本（ledger.py：每天件数、冷却、界面上改的次数，data/super/ledger.json）、跑官方命令行（runner.py：正文走标准输入、超时连子进程结束）、启动器（launch.py：命令行去掉所有 *_API_KEY；dsh 由服务层以钩子交进来）、流程（engine.py：拆分 → 并行 → 合并，撞限额冷却换人，记录在 data/super/tasks/）
    wander/        成员自己上网（docs/WANDER.md）：隔离浏览器（web.py：Playwright 驱动电脑上的 Edge / Chrome，每位成员一个资料夹，只按链接打开白名单网站、读文字和链接、截小图，跳去外站拦下）、逛网站循环（wander.py：每页交成员说一句感想并决定下一步，浏览记录在隐藏会话 wander:<成员>，小结发感知事件 perceive.web，花费计入生活每日上限，心跳上登记自动出门）
    almanac/       日历底座（docs/CALENDAR.md；只影响生活）：今天是什么日子（各国法定假日用开源库 holidays 离线算、农历与节气查预生成的表 lunar_table.json、节日规则、成员生日与入职纪念日、你加的纪念日），每天发 calendar.day / calendar.upcoming 到成员事件总线；不调模型、不联网
    life_guard.py  生活「收得住」：互聊收尾、每日条数上限、熔断、每周自检（docs/CHAT.md G9；不调模型）
    evolution.py   革新例会：资料卡读取、例会题目、例会记录、采纳单 Markdown
    budget/        用量统计（按渠道/模型）、预算守卫（每月 + 每日，UTC）
    office/        办公室模式（R17）：名册（roster.py）、工资单（payroll.py）
    cards.py       确认卡片的统一格式
    steps/         answer / review / revise / synthesize / reveal 插件、输出解析与质量检查、防偷懒（effort）、贡献统计、状态恢复
    orchestrator/  编排引擎、确认点、暂停/恢复、失败处理
    runtime.py     组装配置、密钥、渠道、数据库、预算
    jsonout.py     从模型输出中提取 JSON
    service.py     对外 facade
  cli.py         命令行试用（`roundtable` 命令，见 docs/CLI.md）；显示结果在 cli_report.py、各子命令在 cli_commands.py、名称表在 cli_labels.py
  plaintext.py   命令行显示用：LaTeX 数学式转纯文本、去掉 Markdown 加粗符号（不改动存储的原文）
  api/           FastAPI 应用（app.py 只组装）、routes/ 按部门分的接口、bodies.py 请求体、common.py 公用小工具与 SSE
  desktop/       桌面版（docs/DESKTOP.md）：launcher.py 在本进程起服务并打开应用窗口（pywebview → Edge / Chrome 应用窗口 → 默认浏览器），关窗即停；install.py 生成 Windows 快捷方式 / macOS .app；overlay.py 一起看的置顶悬浮窗（tkinter，只通过 HTTP 连本机圆桌）
web/kit/         工作台设计套件（docs/KIT.md）：kit.css（令牌、主题、组件样式）、kit.js（图表、表格、时间线、看板、月历、示意地图、查看器、编辑器、清单、会话窗等，原生 ES 模块）、icons.js（Lucide 子集，CREDITS.md）、manifest.json（零件清单，给生成器挑零件；`bases` 登记底座）、gallery.html（样板页，质检基准）、editor/（编辑器底座：editor.js 画布 / 图层 / 撤销重做 / 工具栏 / 属性面板 / 导入导出 / 快捷键，editor.css，selftest.js 页内自检，API.md 给写功能的助手看）
web/             index.html、css/（app.css、agent.css 小人、ideas.css 头脑风暴结果页）、js/（util.js 公用小工具（esc 转义，别再各抄一份）、api.js 通信、view.js 渲染、ideas.js 头脑风暴结果页、app.js 状态与交互、hub.js 终端首页、standee.js 终端大立绘（浏览器里柔边抠底，表情差分眨眼说话，点击台词；位置大小等设置只存本机浏览器；有 rig 素材且支持 WebGL2 时由 standee_gl.js 在显卡上逐像素做全身网格形变、standee_motion.js 算动作和弹簧物理，否则按行切条形变做呼吸 / 跟随 / 摆动）、usage.js 余额与用量（账户余额、预算、对账、钱折算 token、详细用量；只读）、music.js 终端背景音乐（首页时钟下的悬浮小卡，可收起成小按钮；点开是竖版播放器卡片：画框封面、粗进度条、大按钮；默认「墨蓝」用首页同一层液态玻璃，与时钟条同宽对齐，宽度和封面大小随窗口自动调节；底色 / 主色 / 文字颜色、小字、封面可自定义，只存本机浏览器；封面会动：头发一侧轻摆，coverfx.js 在画框上飘雨 / 雪 / 落叶 / 花瓣 / 星屑 / 气泡，可关，「减少动态」时静止；本地音乐是用户自选音频，只存本机浏览器 IndexedDB，不经服务器，mp3 内嵌封面在浏览器里读；「QQ 音乐」来源经 /api/nowplaying 跟随电脑上的播放器）、clock.js 终端多时区时钟（最多 3 个、可设主时区或跟随本机，Intl 时区表处理夏令时；附秒表与倒计时，状态存时间点、刷新不丢；只存本机；主时区经 hometz.js 存到服务器）、hometz.js 主时区（读写 `/api/home-tz`，本机缓存；公寓、群聊、朋友圈、邮件等的时间按它显示，换了发 `hometz` 事件）、notice.js 终端公告栏（上面是日历：今天和未来几天的日子、你的纪念日增删；下面是版本更新说明，已读只存本机）、watch.js 一起看（投屏陪伴面板：选来源和陪看成员、预览、聊天、安静看、停止；顶栏红点）、wander.js 上网（成员自己上网面板：正在逛的小图和叫停、让谁去逛哪个网站、每位成员的浏览记录）、mail.js 终端邮件栏（学校邮箱只读：重要邮件与手动标记、分类筛选、速览卡、正文、沙箱里的图文版、点了才调用的 AI 总结 / 翻译、截止日期提醒、规则设置；不收密码）、agent/ 网页小人、boot.js 开机动画、bootcfg.js 片头设置）、boot/（开机动画页：dawn.html「晨会协议」片头（原创）、gmu.html 早上好联合访问授权（改编自 MIT 开源项目）、assets/ 徽记与二维码库；音效与朗读由 boot.js 统一负责；出处见 boot/CREDITS.md）
tests/
docs/            REQUIREMENTS_v3.md  PLAN.md  CLI.md  OFFICE.md（办公室模式）  EVOLUTION.md（自我学习革新：候选池与更新日志）  evolution/（革新例会说明、周报与资料卡模板、每周周报）  mockup.html
scripts/         evolve_review.py（革新 PR 的可选复审，没有 key 时跳过）  standee_rig.py（把大立绘做成全身网格形变素材：瞳孔层、补眼白、权重图；本机处理、不调用模型）  check_models.py（核对 OpenRouter 渠道的模型 ID 与价格；带 vision / image_edit 标签的模型还核对远端 input_modalities 含 image）  lock_prompts.py（登记提示词版本）  install_desktop.py（生成桌面版图标）  build_lunar_table.py（生成日历的农历与节气表，开发时临时装 lunar_python）
                 setup_sandbox.py（安装代码运行沙箱）  setup_dsh.py（在电脑上安装 dsh 工作台：运行时 + 白名单插件）  try_image.py（真实调用一次画图模型，核对接口格式）  demo_photo_bench.py（把测试里的样例修图台装进本机 data/bench/demo-photo/，不调模型）
sandbox/         Dockerfile（可选的 docker 沙箱）、README.md
.env.example
```
