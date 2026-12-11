# 独立多账号子项目开发设计

## 1. 目标与范围

在仓库根目录新建独立子项目 `xiuxian-multi/`，提供可单独部署的多 QQ 机器人控制台。Web 用户只有 `admin` 和 `owner` 两种角色。管理员可管理全部用户和 bot 档案；每个 owner 对其名下 bot 拥有全部 bot 内容和运行权限。

新子项目使用独立的代码目录、进程、端口、数据库、密钥、日志目录和会话 cookie。数据库只初始化新 schema，不连接、不 ALTER，也不自动导入现有 `xiuxian-web` 数据库。初次部署由管理员创建 Web 用户、QQ 档案并重新填写连接及业务配置。现有用户、密码、任务设置、名单、加密令牌、审计和运行历史不自动转移。若之后需要数据导入，另做明确的文件导出/导入功能，不在首版兼容旧数据库。

本设计覆盖全新项目结构、数据库初始化、运行时管理、API、前端、权限审计、日志、部署及验收。首版每个档案对应一个 OneBot 登录 QQ 和一个目标群；一个 QQ 多群、跨服务器集群调度和旧项目数据库升级不在范围内。`LogCatch` 仍是独立工具。共享按钮能力由 OneBotButtonBridge 提供，每个 QQ 档案需连接到登录了相应 QQ 的 LLBot 插件实例。

## 2. 代码复用与新项目边界

当前 `xiuxian-web` 已有可复用的机器人业务实现。`BotRuntime` 包含一套机器人、OneBot client、任务调度、操作队列和验证码状态，`XiuxianBot` 的可变业务状态存放在实例上；全局 orchestrator 与 feature 定义可复用，因为它们不保存账号运行状态。

首版将当前已维护的 `app/bot`、解析器、验证码识别和 OneBot 客户端实现复制到 `xiuxian-multi/app/`，再在新项目内维护账号隔离逻辑。新项目不得通过 `sys.path`、相对路径或运行时读取旧 `xiuxian-web` 文件来复用代码，部署和升级必须能独立完成。复制代码会形成两份维护分支；每次更新机器人公共业务时，变更记录需说明是否同步到另一子项目。首版不为抽取共享 Python package 而重构旧项目。

新项目使用自己的 FastAPI app、Vue SPA、CLI、环境设置、数据库 migration 和部署说明。OneBotButtonBridge 可继续使用仓库现有插件目录和 Release。新应用使用不同数据库名、APP_SECRET_KEY、监听端口、日志路径以及 session/CSRF cookie 名称，避免与旧应用在同一主机或浏览器域名下冲突。

### 2.1 原项目功能迁移对照

下表按当前 `xiuxian-web` 的后端模块、API 和页面核对首版迁移范围。开发时复制机器人业务模块后，应按表逐行核对功能入口、账号配置归属、运行状态和验收任务。

| 原项目功能 | 原项目位置 | 多账号项目覆盖方式 |
|---|---|---|
| 每日日常：签到、丹药、宗门任务、悬赏令、秘境/秘域 | `app/bot/features/checkin.py`、`pill.py`、`sect.py`、`bounty.py`、`realm.py`、`app/bot/orchestrator.py` | 保留功能检查、单项执行、日常流程、长任务恢复、重试及任务状态；账号级配置和操作按 `account_id` 隔离 |
| 冷却功能：游历、灵田、被传功 | `app/bot/features/youlai.py`、`farm.py`、`beichuangong.py`、`app/bot/cooldown.py` | 保留冷却判断、定时执行、成熟推送、师父 QQ 和任务开关；各账号独立运行 |
| 定时调度与默认状态恢复 | `app/runtime/runtime.py`、`app/bot/orchestrator.py`、`app/tz.py` | 保留每日流程（默认 08:00，可配置）、秘境探索（12:31）、晚间查漏（22:00）、双修（默认 07:30，可配置）、Asia/Shanghai 时区、启动后首次日常、最多 3 次且间隔 5 分钟的重试和日常完成后的默认状态恢复 |
| 坊市监控 | `app/bot/market.py` | 保留收藏物品每 8 分钟巡查、09:00–24:00 活跃时段、0:00–9:00 静默、手动开启立即巡查、连续有货隔轮提醒、管理员 QQ 通知和群内开关；运行数据和开关归各自 runtime |
| 药材自动上架 | `app/bot/herb.py` | 保留背包分页、药材去重、逐项上架、结果校验、间隔、失败跳过和整体操作状态 |
| 双修 | `app/bot/dual.py`、`app/models/orm.py` 中的 `DualPartner` | 保留按名单顺序及次数执行；名单、默认开关、每日时间按账号保存 |
| 自动赠送灵石 | `app/bot/base.py`、`app/models/orm.py` 中的 `GiftWhitelist` | 保留接收码缓存、白名单触发、玩家确认/拒绝、按钮确认、结算回执和超时；缓存及流程状态只属于触发该流程的账号 |
| 自定义定时指令 | `app/bot/custom.py`、`app/models/orm.py` 中的 `CustomCommand` | 每账号保存时间、指令、次数、间隔、启用状态和排序；保留到点执行、配置热更新唤醒及启动时不补发已错过指令 |
| 验证码识别和人工处理 | `app/captcha.py`、`app/bot/base.py`、`app/models/orm.py` 中的 provider/settings | 保留多个 provider、置信度与超时、按钮 action、AI 失败转人工、群聊/私聊通知、等待拦截、过期恢复；按本设计区分系统默认和账号自有 provider |
| OneBot 消息、事件和按钮交互 | `app/llbot.py`、`app/bot/base.py`、`OneBotButtonBridge` | 保留 echo/API 回执、消息队列、原始按钮面板、事件过滤、限速和发送能力；每个连接校验不可变 QQ 并路由到自己的 runtime |
| 运行控制、状态、操作和审计 | `app/runtime/runtime.py`、`app/services/runtime_control.py`、`app/web/api/status.py`、`operations.py`、`users_audit.py` | 保留启动/停止/重载、功能操作、取消与轮询、每日面板、功能状态、近期错误、运行事件和审计；改为显式 account ID 并强制权限过滤 |
| 用户认证、配置和名单 | `app/auth/`、`app/web/api/auth.py`、`config.py`、`lists.py`、`app/services/config_schema.py` | 保留登录、登出、CSRF、强制改密、版本冲突、secret 加密/脱敏、配置校验和名单维护；Web 角色改为 admin/owner 两种 |
| 前端页面 | `frontend/src/views/`、`layouts/AppShell.vue`、`router.ts` | 覆盖运行总览、任务/连接/高级设置、坊市、赠送、药材、验证码、双修、自定义指令、用户、审计和个人密码页面；bot 页面均绑定账号 ID |
| CLI 与部署运维 | `app/cli.py`、`DEPLOY_BAOTA.md` | 保留新项目的 migrate、check-db、bootstrap、独立部署、备份恢复和排障流程；JSON 导入旧单账号配置不属于首版，沿用“以后另做显式导入”的范围决策 |

### 2.2 原项目配置字段归属核对

新项目需将原项目 `FIELD_DEFS`、名单行和验证码设置逐一映射到以下归属。新增或删除字段时同时更新配置 schema、UI 元数据、校验、数据库 schema 和本表。

| 原项目字段或数据 | 新项目归属 |
|---|---|
| `ws_url`、`access_token`、`group_id` | 当前 bot 的账号设置；令牌仍加密，读取只返回是否已配置 |
| `self_qq` | 创建 Owner 时写入 `BotAccount.login_qq`，返回 UI 时只读展示，不进入可写配置字段 |
| `bot_qq`、`admin_qq`、`master_qq`、`captcha_notify_mode` | 账号设置，分别用于 bot 消息过滤、群内操作授权/通知、传功提醒和验证码通知方式 |
| `default_state`、`realm_type`、`manual_secret_realm`、`manual_secret_realm_notice` | 账号设置 |
| `task_checkin_enabled`、`task_pill_enabled`、`task_sect_enabled`、`task_bounty_enabled`、`task_realm_enabled`、`task_youlai_enabled`、`task_farm_enabled`、`task_beichuangong_enabled` | 账号设置 |
| `daily_hour`、`dual_time`、`dual_cultivation`、`market_monitor`、`auto_gift_enabled` | 账号设置；其中市场和双修运行时开关仍可独立于持久默认值切换 |
| `send_interval`、`api_timeout`、`reply_timeout`、`reconnect_initial_seconds`、`reconnect_max_seconds` | 账号设置 |
| `captcha_ai_enabled`、`captcha_click_action`、验证码 timeout/confidence、provider 来源 | 账号验证码设置；账号 AI 首次关闭，运行时 provider 可来自 admin 默认集合或账号自有集合 |
| `debug` | 账号级 bot 日志级别，修改只影响当前账号 |
| `bot_auto_start` | 映射为 `BotAccount.auto_start`，不重复保存为普通业务字段 |
| `log_file`、`log_backup_days` | 移出 bot 配置，映射为管理员管理的本地日志路径、轮转及保留策略 |
| 双修名单 `(dao_id, count)`、赠送白名单 `qq`、自定义指令 `(time, command, count, interval, enabled, sort_order)` | 每行都加 `account_id`，配置版本和排序约束均按账号隔离 |
| provider `(name, api_key, base_url, model, enabled, sort_order)` | 分别存于账号自有集合或系统默认集合；密钥加密，endpoint 按管理员出口规则校验 |

以下与原项目行为的差异属于本次已确认的产品决策，开发和验收需按新设计执行。旧配置中 `self_qq` 与实际 OneBot 登录号不符时会被自动改写，新项目拒绝该连接且保留绑定 QQ；旧项目验证码 AI 默认开启，新 bot 按设计默认关闭；旧 JSON 配置可通过 `import-json` 导入，新项目首版不导入旧配置；旧项目 `viewer` 角色改为能完整管理自身 bot 的 `owner`，取消网页角色变更入口；旧的单账号 API、URL 和全局单 runtime 行为由新项目账号化 API 替换。

## 3. 核心设计

### 3.1 账号档案与配置

新增 `BotAccount` 作为档案身份和生命周期元数据，建议字段如下：

| 字段 | 含义 |
|---|---|
| `id` | 主键，内部使用，不把 QQ 号作为主键 |
| `name` | 控制台显示名称，例如“主号”或“材料号” |
| `owner_user_id` | 唯一 owner 用户；创建 owner 时与挂机 QQ bot 一对一绑定 |
| `enabled` | 档案是否可启动，禁用档案必须处于停止状态 |
| `auto_start` | Web 服务启动后是否自动启动该档案 |
| `login_qq` | 创建 owner 时填写的挂机 QQ，建档必填，创建后不可修改 |
| `created_at` / `updated_at` | 创建和更新时间 |
| `deleted_at` | 软删除时间，保留审计与运行历史 |

全新 schema 使用 `BotAccountSetting` 与 `BotAccountSettingValue` 保存账号设置和乐观锁版本。配置行按 `account_id` 关联档案。管理员仍可管理已禁用档案；启动和业务操作仅对已启用档案开放。账号 A 保存或重载任何业务设置都不能改变账号 B 的设置或运行行为。

连接字段通过账号设置保存 `ws_url`、`access_token`、`group_id`、`bot_qq`；登录 QQ 以 `BotAccount.login_qq` 为唯一存储值，设置接口映射为 `self_qq`。以下机器人行为设置均按档案保存，不能放在全局配置中：

- 每日流程各任务开关，包括签到、丹药、宗门任务、悬赏、秘境/秘域、游历、灵田和传功。
- 日常和冷却任务调度参数，包括每日执行小时、双修时间、双修开关、默认状态、自动探索类型及相关手动接管开关。
- 账号身份相关配置，包括管理员 QQ、师父 QQ、小小机器人 QQ、验证码通知对象和通知方式。
- 坊市监控、自动赠送及其启用状态、账号名单和其它账号业务名单。
- 消息限速、OneBot API 超时、游戏回复超时、重连间隔、验证码行为参数和该 bot 的 debug 日志级别。
- Web 服务启动时是否自动启动该档案。该值属于档案元数据 `auto_start`，语义上仍是账号独立设置。

新增字段以新项目 `FIELD_DEFS` 为准。机器人行为配置与进程部署设置分开。bot 日志目录、单文件轮转上限、轮转保留份数或天数、系统日志目录及对应轮转策略、全局输出级别和允许的 provider endpoint 等由 `SystemSetting` 保存；owner 可独立修改自己 bot 的 debug 级别。日志初始化在 Web lifespan 中执行一次；日志路径和轮转策略变更需 Web 重启。

新增运行时配置必须有明确归属：影响游戏行为和该 bot debug 级别的字段放账号设置；档案名称、不可变 owner/登录 QQ、启用和自动启动属于账号元数据；bot/system 日志目录、轮转上限与保留策略、全局系统日志级别、provider endpoint 策略属于系统设置。新项目使用自己的 `SecretBox` 与 `APP_SECRET_KEY` 加密凭据，查询接口只返回配置状态和脱敏值。Owner 可修改自身 bot 的连接地址、access token、目标群和全部游戏业务设置，但不能修改绑定 QQ。只有 admin 可改变 owner 归属、管理用户或修改系统设置。

`login_qq` 是登录身份的唯一写入来源。管理员创建 owner 用户时必须填写挂机 QQ，并在同一事务中建立 owner 用户及对应 bot 档案。一个 owner 只拥有一个 bot；未删除档案的 `owner_user_id` 与 `login_qq` 都有唯一约束。为允许软删除后复用 QQ，MySQL schema 需用生成列 `active_login_qq = IF(deleted_at IS NULL, login_qq, NULL)` 并对该列建立唯一索引，不能直接对历史 `login_qq` 建全局唯一约束。管理员删除 owner 时同时软删除其 bot，保留历史日志和审计，并允许该 QQ 绑定到新创建的 owner。配置 API 和客户端使用 `self_qq`，读取时映射到 `login_qq`。任何角色均不能修改 `login_qq`。WebSocket URL 可以重复，各端点必须分别回报档案绑定 QQ。更换挂机 QQ 时，由管理员创建新的 owner 用户和档案。

### 3.2 按档案隔离的业务数据

除外部 AI provider 凭据外，所有有序名单和业务配置归属到 `account_id`，避免不同 QQ 的业务配置互相覆盖：

- 双修名单 `dual_partners`
- 自动赠送白名单 `gift_whitelist`
- 自定义定时指令 `custom_commands`
- 验证码 AI 开关、超时、置信度阈值和按钮 action

AI provider 采用“管理员可选默认配置 + 账号可选自有配置”的模式。管理员可以不配置默认 provider，也可以配置一套默认 provider。现有 provider 支持多个启用项交叉判定，默认配置按 provider 集合保存，以保留此能力。

- 管理员配置的默认 provider 集合属于系统级设置，只有管理员可增删、改密钥和更换服务。
- 每个账号有自己的 `captcha_provider_mode`，取值为 `default` 或 `custom`，并独立配置验证码 AI 开关和识别参数。
- 配置了默认 provider 时，每个账号都可以自行选择使用默认集合，或切换为并维护本账号的自有 provider 集合。账号不使用 AI 时可关闭 AI，不强制选择 provider。
- 未配置默认 provider 时，账号可先保存自有配置。启用 AI 或切换来源时校验所选集合至少有一个已启用且配置完整的 provider，并返回明确的字段错误。其它日常设置仍可独立保存。
- 账号自有和系统默认 provider 都通过服务端出口策略校验。管理员可批准公共 HTTPS 服务或明确登记自建 HTTPS 服务。出口层需约束实际连接目的地，拒绝未经批准的私网、回环、链路本地及云 metadata 地址，并禁用自动重定向。Owner 可以填写自己的 endpoint 和 key，但不能把应用服务器作为任意内网代理。
- 新 bot 使用 schema 中的游戏设置默认值，不复制其它 bot 配置。验证码 AI 初始关闭，Owner 可选择 default/custom 并填写自身 provider 后启用。
- 默认 provider 凭据变更只影响选择 `default` 的账号。自有 provider 只属于对应账号。两类凭据均加密保存，查询接口只返回配置状态和脱敏信息。

管理员新增、修改或清空默认 provider 后，只更新选择 `default` 的在线 bot。使用 `custom` 的 bot 不重载，也不受默认 provider 不可用影响。清空默认 provider 不自动替 bot 改为 `custom`，控制台提示 admin 和受影响 owner 选择自有配置或关闭 AI。

账号侧验证码设置响应包含默认服务可用性、当前 provider 来源和 AI 生效状态。默认服务暂不可用时沿用现有人工处理和通知流程，机器人连接继续运行。切换 provider 来源时保留自有 provider 配置，切回后可继续使用。默认 key 只由系统管理员管理，档案 API 不返回其值或掩码。修改 provider 的 endpoint 时必须重新提交该 provider 的 key，不能按名称沿用旧 key 并发送到新地址。验证码开关、参数、通知方式和 provider 来源需在一次配置事务中校验和提交，避免当前验证码页连续 PUT 导致部分保存。

因此 AI provider 配置不再整体共享。唯一可被多个账号引用的是管理员明确提供的默认 provider 集合；各账号的选择、AI 开关、行为参数和自有 provider 都相互独立。

所有列表的 `sort_order` 唯一约束改为 `(account_id, sort_order)`。列表保存仍使用配置版本乐观锁，检查版本和替换列表须在同一事务内完成。

### 3.3 用户、账号归属与权限

Web 用户恰有 `admin` 与 `owner` 两种角色，不提供 viewer、operator、公开注册或自助申请。用户使用管理员创建的 Web 用户名和密码登录，不增加 QQ 扫码/OAuth。认证流程需包含登录失败限速、密码哈希、服务端会话创建/撤销、CSRF 校验、首次登录强制改密和禁用用户立即失效；不能在客户端保存长期认证凭据。

- `admin` 首位账号由 bootstrap 创建；现有 admin 可继续创建 admin 或 owner、管理全部用户和 bot、配置系统默认 AI provider 与 endpoint allowlist、查看全局审计与全局/分账号 bot 日志，并执行所有 bot 和系统操作。新管理员不绑定 bot。
- `owner` 由 admin 在创建用户时产生。创建表单必须填写该 owner 的挂机 QQ，后端在同一事务创建 owner 用户和唯一 bot 档案。Owner 可修改自己 bot 的名称、连接地址与 token、目标群、所有任务与调度设置、名单、通知、AI provider 来源与自有 key、bot debug 级别，并启动、停止和执行所有 bot 操作；挂机 QQ 只读不可修改。
- owner 不能修改注册时绑定的登录 QQ、转移 bot 所有权、管理用户、查看其它 owner 的 bot，或修改系统级默认 provider、endpoint allowlist 和全局日志设置。
- 一个 owner 恰好拥有一个 bot，一个 bot 恰好归属一位 owner。管理员创建的角色固定，不提供 admin/owner 互相转换；禁用最后一个有效 admin 被拒绝。需要更换挂机 QQ 时，由 admin 创建新的 owner 和 bot 档案，不提供改 QQ 或直接换绑接口。

使用 `BotAccount.owner_user_id` 一对一绑定，不建 `BotAccountUser` 权限关联表。所有 account API 统一检查当前用户是 admin 或该 bot 的 owner。每个请求验证用户有效状态和当前绑定；禁用 owner 后其会话撤销且后续请求立即拒绝。其 bot 默认保持运行，由 admin 决定停止或另行建档处理，避免用户停用直接中断游戏操作。已受理操作继续归属 bot，admin 可查看并停止。

Web 角色 `admin` 与群内 `admin_qq` 是独立权限。`admin_qq` 只授权对应 bot 的群聊管理指令，不能登录网页或管理其它 bot；owner 可编辑自己 bot 的 `admin_qq`。

档案业务设置中的 `admin_qq` 和 `bot_qq` 只影响该档案的通知、群聊指令和游戏回执。多个账号监听同一群时，同一条群消息可能在多个端点分别上报，每份 `self_id` 都会匹配各自连接，所以它只校验事件来自哪条连接，不足以单独证明消息发给了哪个 QQ。群聊管理指令、任务完成推送、秘域接管和验证码应通过结构化 at 段中的精确 QQ 号或账号自身正在等待的任务状态判定归属。昵称回退仅在同群唯一且事件来源明确时使用。赠送接收码只在该档案有匹配玩家的未过期 pending request 时缓存，确认和结算还须匹配当前赠送双方及流程阶段。无法确定归属时忽略消息，并在对应操作超时后提示人工核对。

### 3.4 运行时注册表

把 `RuntimeControlService.runtime` 改为 `runtimes: dict[int, BotRuntime]`，并用 `stopping_accounts: set[int]` 记录正在停止的档案。禁止以 QQ 号或 WebSocket 地址替代稳定档案 ID 作为运行时 map key。

控制服务提供面向档案的方法：

- `start_account(account_id)`：加载并校验该档案配置，验证启用状态及登录号，建立独立 `BotRuntime` 并启动。
- `start_and_wait(account_id)`：仅等待所选客户端连接，不阻塞其他账号生命周期。
- `stop_account(account_id)`：取消该 runtime 的所有调度、操作和后台任务，再关闭它自己的 WebSocket。
- `reload_account(account_id, actor, source_ip)`：比较该档案配置并只更新或受控重连对应 runtime。
- `get_runtime(account_id)`、`list_statuses()`：集中处理不存在、禁用、已启动和停止中的状态。
- `shutdown_all()`：Web lifespan 关闭时并发停止所有已启动 runtime，并等待所有关闭任务完成。

启动某个档案失败或断线不得停止其他档案。删除档案前必须先停止其 runtime。账号列表中的运行状态由本进程的 runtime registry 实时派生，不将在线状态当作数据库持久状态。

当前客户端在握手后立即设置 `online`，而 `get_login_info` 在后续协程执行。改造需区分传输已连接与业务已就绪。每次初连和自动重连均要先接收 API echo 以完成身份校验，通过后才能接收业务事件、放行发送、启动调度或向 UI 报告在线。握手超时保持可停止的重连状态，身份不符关闭该连接并显示配置错误。连接或群身份变更时，先阻止新任务、取消并等待旧任务，再切换配置。旧连接的 echo、队列、按钮面板、赠送、验证码和任务等待随旧连接清理。排队操作绑定提交时的档案和运行实例，停止或重连后旧操作取消，避免取到新 runtime 继续执行。

### 3.5 并发、操作与事件

每个 `BotRuntime` 继续拥有独立的队列、`op_lock`、调度器、冷却任务、验证码状态和 WebSocket。控制层的互斥检查改为 `(account_id, operation_name)` 范围，同一档案的冲突任务仍拒绝，两个不同档案可并行。

操作记录增加 `account_id`，查询和取消都必须作用于该档案。首版操作记录仍可保留在进程内，但必须按账号和时间做上限清理，避免长期运行后无界增长；部署为单 Web 进程，服务重启后记录清空。若未来需要跨进程或重启保留，再将 operation store 持久化到数据库。

运行事件和 bot 日志记录必须带 `account_id`。管理员的全局 bot 日志页汇总所有账号的 bot 日志，并按 QQ、bot 名称、时间、级别筛选；管理员也可单独查看某个账号的日志。Owner 的日志页只显示本人 bot 的日志，服务端强制过滤 account_id。登录、Web 启动、数据库和 CLI 等系统日志单独存储且只对 admin 显示，不混入 bot 日志。每个 runtime 维护自己的近期错误快照，状态接口不使用共享 logger 汇总所有账号错误。日志查询分页并限制时间范围；数据库日志按配置清理，本地文件按轮转与保留策略清理。

当前每个 runtime 都把错误处理器挂到公共 `xiuxian` logger，多个账号会收到其他账号的错误。实现时应为 runtime 创建 child logger 或给 error handler 加 account filter，并确保异常记录、状态摘要和日志上下文包含档案 ID、配置显示名及 QQ 尾号，不记录 access token。

文件日志由进程级 logging setup 统一初始化。每个 bot 账号单独写入 `logs/xiuxian-multi/bots/{account_id}.log`，不得把多个账号合并写入同一个本地 bot 日志文件；轮转副本沿用 account ID 文件名前缀。文件名使用内部 account ID，不使用可变名称或用户输入的 QQ。每条结构化记录包含 `account_id`、登录 QQ、bot 名称、时间、级别、logger 和消息。每个账号的文件独立执行大小轮转或时间轮转，并配置单文件上限、保留份数/天数、压缩和清理规则；一个账号的高频日志不能触发删除另一个账号的日志。系统日志写入独立的 `logs/xiuxian-multi/system/system.log`，应用相同的轮转与保留规则。所有本地日志文件均须有轮转策略，且总目录空间有上限和磁盘占用监控。

数据库 `bot_logs` 是 Web 日志查询的结构化索引来源，按账号、时间和级别索引本地记录；`system_logs` 保存系统日志查询记录。文件是本地排障日志，数据库是控制台筛选和分页来源，两类存储分别配置保留策略。数据库日志写入通过有界队列和独立 worker 执行，不能阻塞事件循环或 bot 任务；队列满、文件写入失败或数据库短时不可用时记录可观测的错误计数并保持 bot 运行，文件和数据库各自继续接收可用的记录。数据库保留策略按时间清理并支持管理员配置保留天数。文件 handler 按 `account_id` 缓存，创建 runtime 时确保 handler 存在，账号软删除时在生命周期锁保护下关闭并清理其活跃 handler，服务关闭时关闭全部 handler；轮转、写入和 handler 回收需并发安全。Admin 有全局 bot 日志视图，可汇总所有账号并筛选，也可进入任一账号的独立日志视图。Owner 查询时服务端固定为本人账号，不能通过请求参数跨账号。系统日志仅 admin 可查询。日志路径和轮转/保留策略属系统设置；Owner 修改自己 bot debug 只调整该 runtime logger，不影响其他 bot 或 Web 日志。

### 3.6 启动和重启

档案元数据 `auto_start` 控制服务启动时是否拉起对应账号。Web lifespan 查询所有 `enabled AND auto_start` 档案并逐个启动，某个档案配置不完整时只记录该档案失败，不阻断其他档案和 Web 服务。设置启动并发上限或按序启动，避免多个账号同时连接和同时执行启动日常造成瞬时请求峰值。

运行时连接类字段更改仍触发受控重连，但只重连当前档案。任务配置热更新同理。档案名称变更不需要重连。档案禁用或软删除需要先停止，再保存状态。

日程沿用现有业务时区 Asia/Shanghai。当前自定义指令使用宿主机 `datetime.now()`，改造时接入同一业务时钟并在非上海时区的主机上回归。首版保留每日流程默认 08:00（账号可调）、秘境探索 12:31、晚间查漏 22:00、双修默认 07:30（账号可调）和坊市每 8 分钟巡查且 09:00–24:00 活跃的时点/周期，账号独立保存可配置的调度字段和开关。普通断线重连已就绪的同一 runtime 保留当日执行记录和开关，启动日常只在首次就绪触发。连接或群配置变更后重新读取目标账号的游戏面板，避免沿用旧任务回执。

保存时区分持久默认值、账号开关和一次性运行开关。坊市监控和双修的持久默认值按现有界面语义在下次启动读取，网页和群聊的即时开关在当前账号内生效。修改名单或通知设置不得覆盖这些即时开关。关闭某个自动任务时，其后续定时入口、被动推送和已排队的自动任务均须检查该账号的新配置。已发出的游戏指令按现有结算逻辑收尾。

### 3.7 管理员与 Owner 全流程

1. 运维人员为新项目准备数据库服务器账号和密钥，运行 `migrate` 创建缺失的项目数据库并安装或升级 schema，再运行 `bootstrap` 创建管理员，随后启动单实例 Web 服务；健康检查确认数据库标记、schema 版本和运行锁有效。
2. 管理员登录后创建 Owner，在同一事务内提交 Web 用户、唯一且不可变的挂机 QQ、bot 档案和初始连接配置；重复用户名或活跃 QQ 时整体拒绝创建，不留下半成品。
3. Owner 首次登录修改临时密码后进入唯一绑定 bot。Owner 可修改 bot 名称、连接和业务内容，但 QQ 只读；管理员可在账号列表进入任意 bot，并在系统设置中维护默认 AI、endpoint allowlist 和日志策略。
4. 保存连接配置时先做字段、密钥和版本校验，再提交配置；运行中的 bot 仅重载本账号。随后用 `get_login_info` 校验登录 QQ，通过后进入业务就绪并启动本账号任务。配置已保存但重载失败时明确显示“未应用”和重试操作。
5. 运行期间每个账号独立处理连接、日常调度、手动操作、事件、名单、验证码和 AI provider。管理员可总览全部账号，Owner 只访问自身 bot；冲突任务、事件回执、运行错误和状态均按 account ID 隔离。
6. 日志写入各自账号文件和结构化查询库；系统日志独立保存。管理员可查询全局/单 bot bot 日志及系统日志，Owner 只能查询自身 bot 日志。所有本地日志文件执行独立轮转，数据库日志按独立保留策略清理。
7. 禁用 Owner 时撤销 Web 会话，bot 继续运行并由管理员管理；禁用 bot 时先停止 runtime，停止失败则保留启用状态。删除 Owner 时先有序停止 bot，再原子软删除 Owner 与档案、撤销会话并保留历史日志和审计，释放的 QQ 可绑定到新 Owner。
8. 升级前备份新数据库与日志目录，应用本项目 migration 并检查恢复流程。真实 LLBot 账号切换按停旧连接、启新连接、验证 QQ 与按钮插件、必要时按相反顺序回退执行。

## 4. 新项目数据库初始化

`xiuxian-multi` 使用独立数据库，默认建议数据库名为 `xiuxian_multi`，实际连接由新项目自己的 `.env` 指定。启动检查必须确认当前 schema 属于 `xiuxian-multi`，并拒绝将现有 `xiuxian-web` 单账号数据库当作新项目数据库直接使用。

首个版本的 `migrations/001_init.sql` 从空库创建完整 schema，包含：

- `app_users`、`web_sessions` 和 `audit_logs`，role 限定为 `admin`/`owner`；CLI bootstrap 只创建初始 admin。
- `bot_accounts`，保存名称、不可变 login_qq、唯一且非空 owner_user_id、enabled、auto_start 和软删除时间；通过 `active_login_qq` 生成列只约束未软删除档案的 QQ 唯一性。
- `bot_account_settings` 与 `bot_account_setting_values`，按账号保存版本化游戏配置及加密连接令牌。
- 双修名单、赠送白名单、自定义指令和验证码设置，表中都带非空 `account_id` 外键，排序唯一键按 `(account_id, sort_order)` 建立。
- `account_captcha_ai_providers` 与 `system_captcha_ai_providers`，分别存账号自有集合和管理员可选默认集合，密钥均加密。
- `system_settings` 与 `system_setting_values`，保存系统默认 provider 版本、bot 与系统日志路径/轮转上限/保留设置和出口策略配置；bot debug 级别放账号设置。
- 带 `account_id` 的 `runtime_events` 和 `bot_logs`，按账号、QQ、时间和级别建立索引，不保存 secret；`system_logs` 独立保存系统日志记录，不伪造账号归属。日志表均配置按时间清理策略，本地日志文件另按账号轮转。
- `app_metadata` 产品标记，固定 `product_name = 'xiuxian-multi'`，由 `check-db` 与 Web 启动共同校验。
- `schema_migrations` 记录本子项目已应用的 schema 版本。

开发期间维护一份当前完整的 `001_init.sql`，不为尚未部署的阶段拆分 `002` 等增量文件。新安装运行一次 `migrate`，命令会在 database 不存在时创建 database 并应用完整 schema；已有开发测试库再次运行同一命令时，只创建缺失或更新过的身份保护触发器。部署时 database 为空，同一命令直接建立完整 schema。创建 database 所需的 MySQL `CREATE` 权限只在 database 尚不存在时使用；database 已存在时不要求该权限。随后用 `bootstrap` 创建管理员，再启动服务、登录并建档。无标记但已有表或产品标记错误时，migrate、Web、`bootstrap` 和其它写入口停止操作并报告原因。给新项目分配独立数据库用户，不要将本项目指向 `xiuxian-web` 数据库。

首次使用由管理员重新创建 Web 用户、QQ 档案和业务设置。如后续需要批量转移配置，可另行设计显式文件导入。旧项目的数据和凭据留在其原数据库。

## 5. API 设计

统一采用显式 account ID 路径，避免请求依赖隐式的当前账号状态。所有写操作都要求 CSRF 校验，并检查 admin 角色或该 bot 的 owner 绑定。

| 方法和路径 | 作用 |
|---|---|
| `POST /api/auth/login` | 使用用户名和密码建立会话；首次登录标记强制改密 |
| `POST /api/auth/logout` | 撤销当前会话并清除会话 cookie |
| `GET /api/auth/me` | 返回当前用户角色、状态和是否需要首次改密 |
| `POST /api/auth/password` | 首次登录或用户主动修改自己的密码 |
| `GET /api/auth/csrf` | 获取写请求所需 CSRF token |
| `GET /api/accounts` | 管理员读取所有档案，Owner 读取本人档案 |
| `GET/POST /api/admin/users` | 检查用户状态和绑定档案，创建管理员或在同一事务中创建 Owner 与 Bot |
| `POST /api/admin/users/{id}/active` | 启用或停用用户。停用时撤销会话 |
| `POST /api/admin/users/{id}/password` | 重置临时密码并要求下次登录改密 |
| `POST /api/admin/users/{id}/revoke-sessions` | 撤销指定用户的全部 Web 会话 |
| `GET/PATCH/DELETE /api/accounts/{id}` | 读取档案。Owner 可改名称，管理员可改名称、启用状态和自动启动。仅管理员可删除档案 |
| `GET /api/accounts/{id}/config/schema` | 读取字段元数据、脱敏 secret 状态和生效方式 |
| `GET/PUT /api/accounts/{id}/config` | 按档案版本读取和保存设置，写入后返回运行时应用结果 |
| `GET/PUT /api/accounts/{id}/lists/{key}` | 读写档案专属名单，版本冲突返回 `409` |
| `GET/PUT /api/accounts/{id}/captcha` | 验证码选项、provider 来源和可用状态 |
| `GET/PUT /api/accounts/{id}/providers` | 查看脱敏状态和维护档案自有 provider |
| `GET /api/accounts/{id}/status` | 读取连接身份、运行开关和错误 |
| `GET/POST /api/accounts/{id}/operations` | 读取近期操作，或用 action 发起启停、日常、探索、药材、运行开关、重载和单项功能 |
| `GET /api/accounts/{id}/operations/{operation_id}` | 查询该档案的异步操作结果 |
| `POST /api/accounts/{id}/operations/{operation_id}/cancel` | 取消该档案正在运行的异步操作 |
| `GET /api/accounts/{id}/events` | 查询档案近期运行事件 |
| `GET /api/accounts/{id}/logs` | 查询单档案日志 |
| `GET /api/admin/logs/bots` | 查询全局 Bot 日志，可按 qq 筛选 |
| `GET /api/admin/logs/system` | 查询系统日志 |
| `GET /api/admin/audit` | 查询全局审计记录 |
| `GET/PUT/DELETE /api/captcha/providers` | 管理系统默认 provider 集合，读取时返回脱敏状态 |
| `GET/PUT /api/admin/system-settings` | 管理日志路径、轮转、保留和 provider 域名名单 |
| `GET /api/admin/log-storage` | 查询实际日志路径、磁盘占用和队列状况 |

管理员创建 Owner 的 API 必须将用户与 bot 在一个数据库事务内创建，并强制首次改密。创建请求中的挂机 QQ 必填且唯一，成功后存入 `BotAccount.login_qq`，任何档案更新 API 都不能更改它。账号列表按 admin 全量、owner 自有 bot 返回。服务端从 URL 路径取得 account ID，Owner 访问他人 bot 返回 `404`，避免档案 ID 枚举。配置 API 移除登录 QQ 更新字段，对包含 `login_qq` 的写请求返回 `422`。Owner 可更新自己 bot 的名称、连接和业务设置；admin 管理用户生命周期和 bot 删除。删除 Owner 时持有账号级生命周期锁并先停止 bot runtime，只有停止成功后才在同一事务软删除用户与档案并撤销会话；停止失败时不提交删除并返回 `409`。QQ 在保留历史记录的同时可重新分配给新建 Owner。配置响应标记入库版本和 runtime 应用结果。配置持久化与 runtime 重载分成可追踪步骤，配置事务提交后即使重载失败也保留已保存版本，并向调用者返回明确的应用失败状态和重试入口，不能显示为已生效。

业务 API 通过 `/api/accounts/{id}/...` 定位档案并执行权限检查，不提供隐式默认档案。Owner 只能访问其唯一绑定的 bot；admin 可访问全部 bot。账号运行页只读取当前档案事件，登录等系统日志由 admin 的系统日志页查看。

当前 API 使用同步 SQLAlchemy Session。异步路由读完请求后，不得在 event loop 上直接执行阻塞数据库 IO；将整段同步事务和 Session 创建/关闭交由线程池执行，或迁移到 async driver，禁止把同一个 Session 在线程与 event loop 之间共享。不能在持有数据库事务或行锁时等待 WebSocket/机器人操作。

审计 detail 记录 `account_id`、挂机 QQ、bot 名称、actor、action 和更改字段，绝不记录 secret 明文。Owner 只查看自己 bot 的运行操作和 bot 日志；全局审计、admin/owner 用户与 bot 创建、系统默认 provider 和 endpoint 管理只允许 admin。

## 6. 前端交互设计

管理员用户管理页可创建 admin 或 owner。创建 admin 时填写用户名和临时密码；创建 Owner 时填写用户名、临时密码、挂机 QQ、bot 名称、OneBot endpoint、token 和目标群，提交后原子创建用户与 bot。QQ 创建后始终只读，角色创建后不可互换。管理员可管理所有用户和 bot；Owner 可编辑本人 bot 的名称、其它业务内容、连接配置、AI 设置、日志级别及运行操作。

Admin 登录后可选择全部 bot。Owner 登录后直接进入本人 bot 的控制台。总览、连接、任务配置、名单、验证码 AI、bot 日志和操作页均绑定唯一 `accountId`。URL 使用 `/accounts/:accountId/...`，后端再次校验 owner 绑定；Owner 修改 URL 访问其它 bot 时拒绝并引导回自己的 bot。

用户管理和创建 Owner 的入口只对 admin 显示。系统默认 AI provider、endpoint allowlist、全局日志路径和保留设置只由 admin 管理。Owner 可为自己 bot 选择 default/custom、维护自有 provider、修改 bot debug 级别并查看自身日志。管理员日志页可以查看跨 QQ 的汇总或筛选单个 bot；Owner 日志查询由服务端强制固定到绑定 QQ。

Pinia runtime store 以 `accountId` 参数执行 refresh、submit 和 waitFor。轮询只刷新当前档案，切换档案时 abort 旧请求，清理旧的 status 和 operations，避免上一个档案响应覆盖当前视图。跨档案状态概览可在账号列表单独加载，不与所选账号的详细状态混用。

`frontend/src/api.ts` 增加 PATCH、DELETE 支持并沿用 CSRF。操作结果轮询使用提交时的档案 ID，切换档案或退出登录时取消旧请求和计时器。Owner 登录后直接打开绑定 bot；admin 进入管理面板并选择 bot。账号权限错误只清理档案页面并刷新账号列表，会话过期时走现有登录流程。日志导航对 admin 提供全局 bot 日志、单账号 bot 日志及系统日志，对 Owner 只提供本人 bot 日志。

停止、删除和禁用使用确认对话框。切换账号不自动停止其它档案。账号启动失败时在该档案卡片展示错误和重试入口，不能把别的在线账号显示为全局已停止。管理员的日志设置页显示 bot 日志按账号保存的目录模板、单文件轮转上限、保留份数/天数，以及系统日志对应设置和当前磁盘占用；修改后提示需重启生效。

## 7. LLBot 部署与按钮插件

每个档案配置可访问的 OneBot v11 正向 WebSocket URL 和令牌。部署可以使用多台 LLBot、同一台 LLBot 上多个独立 OneBot endpoint，或经网络代理提供的不同 endpoint，具体以 LLBot 能否同时保持多个账号在线为准。

若两个子项目同时部署，分别配置站点域名或端口。切换某个 QQ 时，先在原项目关闭该号的自动启动并停止其机器人，再在新项目启用并验证连接。回退时先停用新项目中的该档案，再启动原项目。两套数据库分别管理。

秘域按钮、赠送确认和验证码点击需要 OneBotButtonBridge 运行在对应连接实际落到的 LLBot 实例上。插件会校验当前登录 UIN，所以不能把账号 A 的连接路由到 QQ B 的插件实例。上线检查应调用 `get_login_info` 并与档案 `self_qq` 对照。OneBot 登录号不一致时该档案连接失败并告警，不应静默改写档案身份，避免重连到错误账号。

## 8. 安全、容量与失败隔离

- 使用新项目独立的 `SecretBox` 加密 access token；任何运行与安装流程都不读取或解密旧项目数据库中的 secret。
- 日志、事件、API 错误和审计 detail 不输出 access token 或验证码 AI key。
- 连接 URL 不允许嵌入用户名、密码或 token query；凭据只存入加密字段并使用 Authorization header。捕获 SDK/连接异常时对已知 secret 做脱敏，避免错误文本回显 key。
- 单档案配置错误、连接失败、运行时任务异常和停止超时均应局部处理。
- 每个档案一个 WebSocket 和一套调度任务。增加账号会按账号数线性增加连接、定时任务和可能的长等待协程；部署文档应给出建议账号数及资源观察指标。
- 启动每日流程应做轻微错峰或可配置启动抖动，避免多个账号同时向同一游戏服务发送操作。
- 验证码进程使用有界执行池和请求超时，限制同时执行的 provider 调用数。实现时记录容量基线，再决定是否需要部署级账号数或 provider 条目数上限。
- 首版运行单个 xiuxian-multi Web 进程。Web 进程在启动运行时前取得新数据库的 advisory lock，维护到所有运行时关闭。执行 schema 变更的 `migrate` 命令使用相同锁，避免运行中变更 schema 或启动另一个运行实例。
- 运行时管理操作使用 `asyncio.Lock` 或每档案锁保护 start/stop/reload，避免 API 并发重复创建 runtime。
- 记录当前运行账号数、排队或超时的 AI 请求量，供部署者核对负载。

## 9. 实施阶段

### AI 执行与进度记录规则

- 开始实现前先检查当前分支、工作区差异、仓库 `AGENTS.md` 和相关代码，保留用户已有改动。所有实现继续在当前功能分支完成。
- 按任务 ID 和依赖顺序实施。任务可以拆成更小提交，但不得因代码已写就勾选完成。
- 只有交付内容完成，任务列出的检查通过，并且本设计第 10 节相关验收项满足时，才把对应 `[ ]` 改成 `[x]`。
- 检查失败时保持 `[ ]`，在任务项下追加 `阻塞原因`、失败命令或复现步骤、已确认的影响和下一步。不要用通过的局部检查代替整体验收。
- 每个阶段结束时，更新本文任务状态并报告已完成/未完成的任务 ID、改动文件、实际执行的检查结果和阻塞项。未实际执行的检查标记为“未运行”，不得写成通过。
- 阶段 E 的真实部署、真实 QQ 登录或对外发布属于外部操作，除非用户明确授权，不把它们当作普通代码检查自动执行。

状态约定为 `[ ]` 待处理或未通过，`[x]` 已完成且有检查证据。任务下方可附检查记录，写明执行的命令或人工核验步骤及结果。

### 阶段 A：独立项目骨架与全新数据库

这一阶段建立独立的启动环境、数据模型和配置服务，供阶段 B 的运行时直接使用。

- [x] **A1 项目骨架**：建立独立 Python package、FastAPI app、Vue frontend、测试与启动入口。用户模型只接受 `admin`/`owner` 两个角色。检查从 `xiuxian-multi/` 自身即可安装、启动和构建，不依赖 `xiuxian-web` 工作目录或 Python import path。
  - 检查记录：项目 `.venv` 安装 requirements 成功；`npm ci --offline --no-audit --no-fund`、`npm run typecheck`、`npm run build` 均通过。连接隔离 MySQL schema 后由 `python run.py` 启动成功，`GET /api/health` 返回 `xiuxian-multi`，首页返回 200。未连接 OneBot。
- [x] **A2 部署隔离**：建立独立 `.env.example`、监听端口默认 8810、`logs/xiuxian-multi/bots/{account_id}.log` 与 `logs/xiuxian-multi/system/system.log`、独立 APP_SECRET_KEY、`xiuxian_multi_session`/`xiuxian_multi_csrf_preauth` cookie 名称和默认数据库名 `xiuxian_multi`。检查两个控制台同时打开时 cookie、端口和日志不会相互覆盖，账号日志文件不会混写。
  - 检查记录：设置测试验证 8810、独立数据库名和 cookie 默认值；隔离日志测试验证两个 account_id 各写自己的文件，system 日志独立。MySQL 启动检查确认服务只监听 8810，未发起 OneBot 连接。B5 仍需补齐日志压缩、数据库队列及保留策略。
- [x] **A3 空库 schema**：新增 `migrations/001_init.sql`，从空 MySQL 5.7 创建系统、档案、账号设置、名单、provider、审计、事件、bot 日志和系统日志表及 `xiuxian-multi` 产品标记。检查业务表从创建时即按 account_id 隔离，系统日志独立存储，active_login_qq 仅对活跃档案唯一，产品标记错误时不写数据库，重复执行安装检查不会生成重复 bootstrap 管理员。
  - 检查记录：MySQL 5.7.44 空库 migration 建立 16 张表；重复运行 migrate 无重复写入；验证有效 QQ 唯一、软删除后可复用；对无标记及错误产品标记的隔离库运行 migrate 均拒绝且未新增表。
- [x] **A4 bootstrap 与数据库检查**：实现 `migrate`、`check-db`、`bootstrap` 命令。检查空库可初始化、已有管理员时重复 bootstrap 被拒绝、所有新建 secret 可解密、错误数据库或 schema 版本给出明确提示。
  - 检查记录：MySQL 上首次 bootstrap 成功，重复 bootstrap 被拒绝；check-db 验证账号 token 密文可解密；未知 schema 版本 999 被拒绝。命令使用本项目独立数据库配置。
- [x] **A5 新档案初始化**：创建档案时按新 schema 默认值初始化，不复制另一档案配置。首个账号不固定 ID，连接必填项和业务设置均从 UI 新建；验证码 AI 初始关闭。
  - 检查记录：`python -m unittest discover -s tests -v` 使用 SQLite 内存库创建两份不同 QQ 的新档案，验证账号默认值、绑定 QQ 和验证码 AI 初始关闭。阶段 D 补验收通过。使用 FastAPI 构建页面和 Vite Mock 各创建两份档案并检查独立 ID、只读 QQ 和必填连接字段。第一份档案修改 debug 后，第二份仍保持默认值、配置版本为 1、验证码 AI 为关闭。
- [x] **A6 空库安装与恢复演练**：用隔离空库完成建库、`migrate`、`check-db`、`bootstrap` 和恢复演练。验证误指向旧项目样本库时拒绝写入。用服务层或测试夹具验证建档；浏览器首次使用流程在 E1 核验。
  - 检查记录：隔离 MySQL 5.7.44 schema 完成 migrate、check-db、bootstrap、双账号服务建档及密文检查；使用 mysqldump 恢复到独立空库，核对产品标记、3 个用户和 2 个 bot；无标记旧 schema 写入拒绝。三个临时 schema 已清理。未接入 OneBot。
- [x] **A7 档案配置与名单服务**：实现账号级读写、版本冲突检查、凭据加密和名单事务。用两套测试档案验证设置、名单排序、版本及密文写入互相独立。
  - 检查记录：`python -m unittest discover -s tests -v` 验证 account_id 隔离、版本冲突、登录 QQ 不可变、名单隔离、provider endpoint 变更必须重新填写 key，以及 token 密文存储。通过。
- [x] **A8 用户创建与 AI 配置服务**：实现 admin-only 的 admin 用户创建，以及 Owner 与 bot 原子创建和一对一绑定；创建 owner 时必须填写挂机 QQ 且不可更改，角色创建后不可互换。实现账号自有 provider 与系统默认集合。验证重复 QQ、重复 owner 拒绝以及 admin/owner 的访问边界。
  - 检查记录：MySQL 验证 owner/bot 一对一唯一、QQ 唯一及软删除后复用；SQLite 测试验证活跃 admin 才能创建用户、owner 不能管理系统 provider 或其他账号、provider key 加密与脱敏、endpoint 变更重新填写 key、验证码 provider 来源校验。API 权限回归和 endpoint allowlist 属于后续阶段。

阶段 A 完成条件为 A1–A8 全部 `[x]`，并完成空库安装与恢复演练。

### 阶段 B：多实例运行时与生命周期

依赖阶段 A 的 A1–A8。运行时只消费所属档案配置和已选用的系统设置。

- [x] **B1 业务复用与运行实例注册**：将 `app/bot/`（含八个 feature：checkin、pill、sect、bounty、realm、youlai、farm、beichuangong）、parsers、captcha、llbot 和 runtime 业务复制到新项目并建立按档案 ID 索引的运行实例。逐项核对日常、晚间查漏、单项功能、秘域按钮接管、自动赠送、坊市、药材、双修、被传功和自定义指令。检查两个档案各有独立的 `BotRuntime`，重复启动同一档案被拒绝，并能在不部署 `xiuxian-web` 的环境独立运行。
  - 检查记录：47 项离线测试通过。验证独立 runtime、同档案重复启动拒绝、8 个日常 feature 均分发到其所属 bot，秘域地区选择和按钮回调参数、合成赠送码归属、业务方法可用。测试未建立真实 WebSocket。
- [x] **B2 并发生命周期**：为 start/stop/reload 加账号级并发保护。检查 A 启停不锁住 B，同一档案并发 start/stop/reload 不产生重复 WebSocket 或悬挂任务。
  - 检查记录：离线测试验证不同档案并行启动、同档案并发 start 唯一 runtime、start 与 stop/reload 交错串行、A 重载不影响 B，以及 runtime 停止回收连接和调度任务。
- [x] **B3 连接身份和群事件路由**：首次连接及每次重连通过 `get_login_info` 后才进入业务就绪。验证重复配置 QQ、身份不符、异常 `self_id`、断线时请求停止，以及双端点分别收到同一条群事件。验证重名昵称、相近 QQ 号、无目标回执和并行赠送时只有归属明确的档案处理。
  - 检查记录：mock WebSocket 验证首次及重连身份校验、错误登录 QQ 不就绪、异常 `self_id` 忽略、断线 API 请求失败、同群合成事件分别投递给两个客户端。SQLite 验证重复登录 QQ 拒绝。赠送事件测试覆盖近似 QQ 字符串与有/无明确目标时的账号内归属。
- [x] **B4 任务和配置隔离**：连接重载、热配置、功能执行和操作冲突均限定到档案。检查旧连接的在途操作取消、普通重连保留当日进度、手动开关不被无关保存覆盖、自定义指令在业务时区准时执行。变更 A 的连接只重连 A，B 的日常任务和队列继续运行。
  - 检查记录：离线测试验证 A 连接热重载后 B 的在途任务与连接仍正常、传输重连保留账号日常面板、验证码取消不调用 OneBot API、无关配置变更保留 runtime 手动开关，以及业务时区计划时间。
- [x] **B5 事件与日志隔离及轮转**：在 lifespan 初始化进程级日志一次；每个 account_id 独立写入本地 bot 日志文件，system 日志独立文件；两类文件均执行配置的轮转、保留与压缩，DB 日志通过有界后台队列写入并按独立保留策略清理。检查一个账号的高频日志不会写入或轮转另一个账号文件，数据库或文件日志故障不阻塞 bot 任务，运行中多账号写入安全，删除账号与服务关闭时 handler 正确回收，日志和事件不含 access token 或 AI key。
  - 检查记录：离线测试验证账号和 system 日志分流、两类文件压缩轮转、目录容量及过期归档清理、DB 日志有界队列满时丢弃计数、DB 写入失败后继续处理、DB 历史日志清理、凭据脱敏和 runtime handler 回收。同步文件系统 I/O 在 OS 级永久阻塞情形不属于此 mock 测试覆盖。
- [x] **B6 自动启动和关闭**：按各档案 enabled/auto_start 逐个启动，失败局部隔离；Web 关闭时回收所有 runtime。检查单档案配置错误不阻断其它账号及 Web 服务，shutdown 后没有未回收连接任务。
  - 检查记录：离线测试验证账号启动失败局部隔离、disabled 与 auto_start 组合过滤、BotRuntime 任务回收和 FastAPI lifespan shutdown 调用 runtime 回收及进程锁 release。
- [x] **B7 默认 provider 热更新**：管理员默认 provider 变更后仅重建/更新选择 default 的在线档案。检查 custom 档案不重载；清空默认时受影响账号状态可见且不会悄悄切换 provider。
  - 检查记录：SQLite 测试验证默认 provider 热更新只作用于选择 default 的账号。清空默认后 runtime 状态显示 provider unavailable，配置来源仍为 default，未回退到其他 provider。
- [x] **B8 AI 并发资源**：实现有界请求执行池和超时。检查双账号同时遇到验证码时各自可处理或转人工，慢请求不拖住 WebSocket，账号停止或连接更换后不会应用旧请求结果。
  - 检查记录：离线测试验证双账号合成验证码并发且 API 回调各自隔离、慢请求超时不阻塞 asyncio、并发容量不足时拒绝并回收已提交工作、请求取消后不应用旧结果。
- [x] **B9 单进程运行**：Web 与 `migrate` 使用同一数据库锁。验证服务运行时拒绝第二个实例和并发 schema 变更，连接失锁时回收运行实例，正常停机后可重新取得锁。
  - 检查记录：MySQL Docker 验证运行中的 Web 持锁时拒绝 `migrate` 和第二个 Web 实例，原 Web health 正常。离线模拟锁丢失会触发 runtime 关闭。直接连接本机 MySQL 3007 的检查验证同一 advisory lock 拒绝并发持有，释放后成功重新取得。

阶段 B 完成条件为 B1–B9 全部 `[x]`，并行双账号生命周期检查通过。

### 阶段 C：API、权限与审计

依赖 A 和 B。所有账号 API 通过统一授权依赖，不允许路由遗漏 account scope 检查。

- [x] **C1 管理员和 Owner 创建 API**：仅 admin 创建 admin 或 owner。创建 Owner 时表单要求 Web 用户名、临时密码、QQ、bot 名称及初始连接配置，同事务创建 AppUser(owner) 和 BotAccount；admin 用户只创建 AppUser(admin)。首次登录必须改密码。验证公开注册不存在、QQ 必填唯一、数据库及所有 API 阻止改 QQ、角色不能互换、唯一 owner/bot 绑定。
  - 检查记录：ASGI/SQLite 回归验证管理员建档、Owner 首次改密、登录 QQ API 写入拒绝；MySQL 5.7 独立临时库验证 role 与 login_qq 触发器拒绝更新且原值不变。临时库已删除。
- [x] **C2 Bot API 与配置**：admin 可管理所有 bot，owner 可修改自己 bot 的所有可变配置，包括 ws_url、token、group_id、任务、名单、provider 和 bot debug。检查 login_qq 字段不可写、越权 owner 访问其它 id 返回 404、secret 只写不读、CSRF 和版本并发冲突正确。
  - 检查记录：SQLite 服务回归验证配置版本冲突、secret 加密/脱敏、名单按账号保存；ASGI 回归验证越权 404、login_qq 不可写、CSRF 缺失拒绝及名单版本冲突。
- [x] **C3 默认 provider API**：实现仅 admin 可读写/清空默认 provider。Owner 无权修改系统默认；admin 或 owner 可读写 owner bot 自有 provider。审计不泄漏 key；所有 endpoint 遵循出口策略，改变 endpoint 要求重新填写 key。
  - 检查记录：ASGI/SQLite 回归验证管理员可写默认 provider、allowlist 外 endpoint 拒绝、key 不出现在响应、系统默认读写由管理员依赖保护；服务回归验证 endpoint 改变需重新填写 key、provider 存储加密并按 scope 隔离。未发起 provider 网络请求。
- [x] **C4 用户与生命周期管理 API**：实现 admin 查看所有用户、禁用/启用、重置密码、撤销会话、启停/删除任意 bot。检查禁用 owner 后其会话立即撤销但 bot 是否停止由 admin 单独决定；禁止角色互换，不能禁用最后一个有效 admin。
  - 检查记录：ASGI/SQLite 回归验证 Owner 禁用后现有会话立即失效、最后一个 admin 禁用被拒绝、管理员禁用/删除 bot 时先进入账号生命周期控制并停止对应 runtime；测试使用控制器 mock，无 OneBot 连接。
- [x] **C5 状态和操作 API**：将 status、异步操作、功能执行和历史记录按 account ID 隔离。检查用户不能通过修改 path、operation ID 或 payload 跨账号读取或操作。
  - 检查记录：路由统一使用 account scope 依赖；ASGI/SQLite 回归验证改 account path 和跨账号 operation ID 均返回 404。启停与功能操作经 `RuntimeControlService` 的账号级锁调度。
- [x] **C6 新 API 路由完整性**：确保 `/api/accounts/{id}/...` 覆盖档案配置、运行操作和历史记录，不存在隐式默认档案。检查未指定 account ID 的业务请求一律不执行。
  - 检查记录：检查全部 API 路由，档案配置、名单、验证码、provider、状态、事件、日志、运行操作及操作轮询均显式接收 account ID；仅全局管理 API 不带账号 ID。
- [x] **C7 API 权限回归**：覆盖 admin、owner、另一个 owner、禁用 owner、无效登录、登录失败限速、CSRF 和撤销会话。验证 owner 只能访问绑定 bot、不能更改 QQ；admin 可以访问所有 bot 和全局日志。
  - 检查记录：完整离线回归 56 项通过、1 项跳过。覆盖 admin、两个 Owner、禁用用户、无效登录与 10 次失败限速、CSRF、撤销会话、QQ 不可变、跨账号 404、全局日志权限及 provider key 脱敏。跳过项是依赖 `TEST_MYSQL_*` 环境变量的 advisory lock 回归；阶段 B 已有 3007 端口 advisory lock 实测记录。
- [x] **C8 系统设置与日志 API**：实现 bot/system 日志路径、轮转上限、保留规则及 provider endpoint allowlist 的读取/保存，使用系统级独立版本且仅 admin 可修改。提供 admin 全局 bot 日志、单账号 bot 日志、系统日志和 owner 本账号日志查询。检查 owner 不能读系统日志或改全局日志设置，更新自身 bot debug 不影响其它账号。
  - 检查记录：ASGI/SQLite 回归验证系统设置读取/保存使用独立 version、provider allowlist 持久化、Owner 不能读取系统日志或系统设置；日志服务回归覆盖账号分流、系统日志、轮转和保留策略。路径与轮转配置在下次启动时加载。
- [x] **C9 数据库非阻塞**：把 async route/service 中的同步 SQLAlchemy 工作放进独立线程内完成，或采用异步驱动。检查每个 Session 在一个线程内创建、使用、关闭，配置行锁在数据库事务范围内释放，慢查询不会阻塞其它账号状态轮询和操作。
  - 检查记录：async route 的 SQL 查询和事务统一经 `db_call` 在线程池内创建、使用、关闭 Session；认证与账号归属依赖也在线程池执行。生命周期配置加载、自动启动查询、默认 provider 查询和运行事件写入在线程执行。完整 mock 生命周期回归通过。

#### 开发期 schema 文件策略

- 开发期保持一份完整的 `migrations/001_init.sql`，不把未发布阶段拆成 `002` 等增量 SQL 文件。
- `python -m app.cli migrate` 同时用于全新部署和已有开发测试库。前者创建当前完整 schema，后者补齐当前 schema 的身份保护触发器。
- 检查记录：MySQL 5.7.44 临时测试库验证身份保护触发器；本地静态检查覆盖完整 SQL 的触发器分段和 database 创建分支。migrate 整体未连接本机 MySQL 端到端执行。

阶段 C 完成条件为 C1–C9 全部 `[x]`，并通过各权限角色的 API 回归。

### 阶段 D：控制台与用户流程

依赖阶段 C 的 C1–C9。服务端权限是最终控制，前端仅负责呈现正确入口和状态。

- [x] **D1 登录与首次使用**：实现 admin 与 owner 两种登录后流程，Owner 进入自己的 bot，admin 进入管理面板。检查不存在公开注册、owner 创建要求挂机 QQ、首次登录修改密码。
- [x] **D2 用户注册与 Bot 管理 UI**：Admin 可创建 admin 用户，或在一个表单中创建 owner 及挂机 QQ bot，并管理全部用户和 bot。Owner 个人页面将 QQ 只读展示；管理页面无修改 QQ 或角色转换入口，服务端也拒绝改号或改绑。
- [x] **D3 账号路由与选择器**：把 account ID 放入 Vue 路由并接入各档案页面。更新新项目的 `app/web/routes_spa.py`、API 请求方法与操作结果轮询。检查真实构建从服务端直接访问子路由可用，PATCH/DELETE 发送 CSRF，切换档案或退出时旧响应不覆盖页面。
- [x] **D4 账号运行面板**：展示每档案连接、QQ、目标群、错误、验证码状态、每日面板、八项功能状态/冷却、坊市/双修/传功开关、药材和秘域进行状态、近期事件及操作状态；提供经授权的启停、每日/晚间流程、探索、药材和所有单项功能按钮。检查同页面不同档案状态互不覆盖。
- [x] **D5 Bot 内容管理**：Owner 可编辑自己 bot 的所有可变配置、连接地址与 token、任务、调度、名单和通知；admin 可以对所有 bot 执行同样操作。登录 QQ 始终只读。
- [x] **D6 AI provider 选择流程**：Admin 可配置/清除默认 provider；Owner 可为自己 bot 选择 default/custom、关闭 AI 或编辑自有 provider。检查缺少 provider、默认清空、endpoint 校验、修改 endpoint 重新填写 key 和脱敏提示。
- [x] **D7 前端权限与异常状态**：处理 owner 无效/禁用、bot 禁用、连接失败和配置版本冲突。检查 owner 不显示用户管理或系统设置入口，越权访问被拒绝。
- [x] **D8 日志与系统设置 UI**：管理员可查看全体 bot 汇总、按 QQ 筛选、进入单账号 bot 日志及查看系统日志；Owner 仅查看本人 bot 日志。Admin 修改 bot/system 日志路径、单文件轮转上限、保留份数/天数和 endpoint allowlist，并查看磁盘占用；Owner 可调本人 bot debug 且不影响其它 bot。日志目录、轮转和保留策略修改提示重启生效。
- [x] **D9 Mock 模式**：更新 `frontend/mock` 支持 admin 注册 owner+QQ bot、owner 修改自己 bot、日志权限和两类 provider。检查两角色关键流程及越权访问模拟结果。

阶段 D 完成条件为 D1–D9 全部 `[x]`，并通过管理员与 owner 的关键 UI 流程核验。

阶段 D 离线验收记录

- 无头 Chromium 分别访问 Vite Mock 和 FastAPI 的生产构建。验证创建管理员、为 Owner 建档、首次改密、QQ 只读、配置和名单写入、权限拒绝、停用用户撤销会话、系统日志策略保存与深链接直接访问。
- 模拟药材操作回执延迟，在收到回执前从账号选择器切换档案，确认另一个档案不显示该操作。验证跨账号操作查询返回 404、全局日志可按 QQ 筛选、Owner 的系统日志访问被拒绝。
- 使用合成 provider 配置通过 API 验证默认与自有来源、清空默认后的不可用状态、密钥脱敏和修改 endpoint 需重新输入密钥。运行时和日志隔离由本地 SQLite 与模拟 OneBot 回归覆盖。
- 前端类型检查和生产构建通过。Python 回归共 57 项，56 项通过，MySQL 专项 1 项因本轮未配置测试凭据而跳过。真实 LLBot 链路按 E3 单独验收。

### 阶段 E：集成、部署与交付

依赖 A–D。任何未运行或未授权的外部步骤要明确列为待办，不得标为完成。

- [x] **E1 完整回归**：从空库安装到 admin 登录、创建额外 admin 和带 QQ 绑定的 owner、首次改密、owner 登录和编辑自身 bot，覆盖禁用/恢复用户、撤销会话、停止/删除及审计。依据 2.1 和 2.2 对照表核验原项目八项自动化 feature、所有调度、群事件流程、名单、验证码、操作入口和配置字段均有新项目入口或明确的首版范围决策。验证不能修改 QQ/角色、不能读取另一个 owner 的 bot；使用测试端点验证双 bot 并行与故障隔离，并核对每个账号本地日志隔离及轮转、系统日志轮转和管理员日志查询权限。真实 LLBot 验证记录在 E3。
  - 验收记录：在本机 3007 的 MySQL 5.7 临时库完成空库迁移、重复迁移、建管理员、双档案建档、首次改密、配置版本冲突、名单隔离、QQ/角色保护、权限拒绝、停用/恢复、撤销会话、停止和在线删除及审计。备份恢复到独立空库后，核对 2 份档案及 2 项加密值。测试表和用户已清理。
  - 两个回环模拟 OneBot 端点覆盖不同群与同群、登录身份、定向指令、验证码人工等待、并发日常、同档案重复请求冲突、定向取消、断线重连和日志隔离。浏览器核验 Owner 可在总览取消运行中的操作。Python 回归 57 项全部通过，包含 MySQL 进程锁、轮转和回归夹具中的八项功能分发。
  - 按 2.1 与 2.2 核对日常和冷却功能、调度、群指令、名单、验证码、日志与控制台入口。旧版 36 个主配置字段中有 30 个继续归属档案配置，其余 6 个分别映射到只读 QQ、档案自动启动、系统日志策略以及验证码专用设置。旧配置导入按首版范围决策保留为待独立实现。
- [x] **E2 前端构建与后端启动**：执行仓库当前规定的构建、静态检查和服务启动检查。记录命令与结果；失败时修复并重跑。
  - 验收记录：`npm run typecheck`、`npm run build`、`python -m compileall -q app` 和 `git diff --check` 通过。用 `python run.py` 启动单 Web worker，验证 `/api/health`、构建产物深链接及未知 API 的 404 响应。空库测试修复了迁移与最小配置连接池在占用进程锁连接后无法继续获取连接的问题。
- [ ] **E3 LLBot 按钮链路**：在授权的测试环境分别验证每个账号的 OneBot 连接和 OneBotButtonBridge 登录 QQ 绑定。没有实际测试环境时标记“未运行”，不能以代码审查代替实测。
  - 未运行。待具备可登录的双账号 LLBot 环境后，逐档案补测 OneBot 登录 QQ、对应 LLBot 插件版本和实际按钮业务回执。
- [x] **E4 部署文档**：编写新项目空库安装、备份恢复、管理员建用户与建档、AI provider、LLBot 端点、每账号 bot 日志位置、日志轮转/保留/磁盘监控及运行排查。写明两个项目并存时的端口、域名、密钥和同一 QQ 的交接顺序。
  - 文档见 [部署手册](DEPLOY.md)。
- [x] **E5 版本交付检查**：检查差异、文档和 Release notes，确认提交不含真实 `.env`、access token 或 AI key。仅在用户授权发布后创建 tag/Release。
  - 交付说明见 [首版说明](RELEASE_NOTES.md)。已检查阶段 D 提交与阶段 E 待提交范围。本地测试、构建产物、测试库转储和凭据文件均在交付范围之外。发布仍待授权。

阶段 E 完成条件为 E1–E5 全部 `[x]`；需要外部环境或用户授权的项目应记录为未完成，不能用推测结果结项。

### 回归验证环境

| 对应任务 | 验证环境 | 应记录的证据 |
|---|---|---|
| A6 | 隔离的空 MySQL 测试库 | schema 初始化结果、bootstrap 结果、首个档案配置及备份恢复结果 |
| B5、C8、D8、E1 | 至少两个测试 bot 账号和可控日志输出 | 两个 account_id 分别落入各自文件；大小/时间触发轮转、保留清理、系统日志轮转及 API 权限查询结果 |
| B2–B9、E1 | 两个可控 OneBot 测试端点，覆盖不同群和同群两种场景 | 握手和自动重连结果、各端点收到的业务动作、超时与任务取消结果 |
| C7、E1 | 真实 FastAPI 测试实例和测试用户 | admin、owner、另一个 owner、禁用 owner 和撤销会话的响应及数据库写入结果 |
| D3、D9、E2 | 前端目录运行 `npm run typecheck`、`npm run build` 与 `npm run dev:mock`，再由 FastAPI 提供实际构建产物 | 构建结果、直接访问深链接结果、Mock 与真实 API 对齐情况 |
| E3 | 可使用的双账号 LLBot 测试环境 | 各档案实际登录 QQ、按钮插件版本和对应账号的业务回执 |

进度记录可直接放在对应任务下方，例如 `B3 | 待验证 | 双测试端点 | 检查重连后身份变更与同群事件归属 | 未运行`。有环境限制时说明缺少的依赖和覆盖范围。检查分支及文件确认交付，模拟环境与实际 LLBot 分别留证。

### 预计修改面

| 区域 | 主要文件或模块 |
|---|---|
| 项目入口 | `xiuxian-multi/run.py`、`xiuxian-multi/app/main.py`、`xiuxian-multi/app/settings.py` |
| 数据库与配置 | `xiuxian-multi/migrations/001_init.sql`、`xiuxian-multi/app/models/orm.py`、`xiuxian-multi/app/services/config_service.py` |
| 运行时与机器人 | `xiuxian-multi/app/runtime/`、复制并维护的 `xiuxian-multi/app/bot/`、`xiuxian-multi/app/llbot.py` |
| API 与权限 | `xiuxian-multi/app/web/api/`、`xiuxian-multi/app/web/deps.py`、`xiuxian-multi/app/auth/` |
| 运维 CLI 与部署 | `xiuxian-multi/app/cli.py`、`xiuxian-multi/.env.example`、`xiuxian-multi/DEPLOY.md` |
| 前端 | `xiuxian-multi/frontend/`，含账号路由、运行 store、页面、SPA 路由和 Mock API |

## 10. 验收标准

1. 从空数据库安装后可 bootstrap 管理员并创建首个 Owner 与 QQ bot 档案；运行、migration 和备份均不访问 `xiuxian-web` 数据库。
2. 两个档案可同时在线，`get_login_info` 分别匹配各自配置的 QQ。
3. 档案 A 的连接断开、验证码等待、任务错误或停止，不影响档案 B 的连接和调度。
4. 两档案的目标群、任务开关、名单、验证码选项和配置 version 独立。
5. 同档案重复日常操作返回冲突，不同档案的日常操作可并发运行。
6. 更新档案 A 的 WebSocket 地址只重连 A；更新 B 的名单只刷新 B 的注入配置。
7. 删除在线 bot 时先有序停止 runtime；停止失败时不删除。删除成功后软删除保留审计和历史日志，login_qq 可分配给新 owner。
8. 一个档案自动启动失败不阻断 Web 服务及其它档案的启动。
9. 账号选择器、深链接、页面刷新和切换过程不会展示其他档案的旧状态或操作记录。
10. 日志、状态、操作、运行事件和审计均能识别 account ID，且 secret 不出现在响应或日志。
11. 只有 admin/owner 两种角色；admin 管理全部 bot，owner 可完整管理其唯一绑定 bot，越权访问其它 owner bot 返回 `404`。
12. owner 只能由 admin 创建，创建时必须填写挂机 QQ；登录 QQ 创建后不可变，禁用 owner 后其 Web 会话立即撤销。
13. 配置默认 AI provider 时，owner 可为自己的 bot 选择 default/custom，并可关闭该 bot 的 AI；清空默认 provider 后，使用 default 的 bot 有明确不可用状态，不会静默回退。
14. 修改默认 provider 仅更新使用 default 的账号；修改某账号自有 provider 仅影响该账号。
15. 按钮插件对每个启用按钮功能的 bot 都连接到正确 LLBot 登录账号。
16. 部署仍运行单 Web worker，服务关闭时所有 runtime 和 WebSocket 都能有序回收。
17. `check-db` 可验证新项目所有档案设置和系统/账号 provider 密钥。
18. 全新安装与后续 schema migration 的备份、失败恢复和空库副本演练有执行记录。
19. Owner 可填写自有 AI key/endpoint，但只能使用管理员允许的 endpoint；禁止访问服务器本机、未批准内网或 metadata endpoint。
20. Owner 可修改自身 bot 的 OneBot 地址/token 和业务配置，但不能修改注册时绑定的挂机 QQ、删除 bot 或修改系统级设置；admin 的用户与 bot 生命周期操作均有审计记录。
21. 两个端点收到同一条群消息时，即使其 `self_id` 分别匹配各自登录号，也只有实际目标档案消费。日常回执、赠送确认与结算、验证码及群聊指令均覆盖此场景。
22. 改变 provider endpoint 时不能自动把原 key 沿用到新 host；账号验证码设置不能出现 API 已报告失败但部分字段静默提交的状态。
23. Admin 可看所有 bot 日志汇总、按 QQ 筛选及查看单 bot 日志，也可独立查看系统日志；owner 只能查自己 bot 的日志，篡改 account_id 不能越权，也不能查询系统日志。
24. 每个 bot 账号有独立本地日志文件，系统日志使用独立文件；所有文件均按配置轮转、压缩并受保留期限和总空间限制约束，一个账号的轮转不影响其他账号。数据库日志写入故障不会阻塞 bot，日志队列溢出和存储故障有可观察状态。
25. 管理员创建、禁用、恢复、重置密码、撤销会话、删除 owner、修改系统设置和执行全局操作均有审计记录；Owner 的 bot 修改与运行操作可追溯到账号和操作者。
26. admin 可创建额外 admin；admin/owner 角色创建后不能互换；创建 owner 时必须同事务创建绑定 QQ 的唯一 bot；最后一个有效 admin 不能被禁用。

## 11. 决策记录与待实现项

- 主键用内部 account ID，不使用 QQ 号，允许连接身份维护时保留档案历史。
- 账号 ID 从新数据库生成，不保留默认 ID 1，也不映射旧单实例配置。
- 连接、所有任务和调度配置、业务名单、通知与验证码行为选项按账号隔离；管理员可选提供默认 AI provider，各账号可自行使用默认或使用自有 provider。
- 只有 admin 与 owner 两种角色；admin 创建 owner 时必须绑定唯一挂机 QQ，owner 完整管理自身 bot 的可变内容，登录 QQ 永不允许修改。
- Bot 日志同时提供 admin 全局汇总和按 QQ 分离的单 bot 日志；Owner 只能读取自身 bot 日志，独立系统日志只允许 admin 读取。
- 新 API 全部显式使用 account ID，不提供旧单账号 API 兼容路由。
- 本文件是设计文档，不代表数据库/API/前端已经完成多账号实现。

