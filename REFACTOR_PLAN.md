# xiuxian-web 前后端分离与日常功能模块化改造方案

> 分支：`feature/vue-frontend-modular-daily`（基于 main 创建）
> 状态：改造方向已确认，以下各阶段包含接口、兼容规则和上线验收项。

## 一、改造目标

1. **前后端分离**：后端 FastAPI 改造为纯 JSON API 服务，前端使用 Vue 3 重写现有 Jinja2 模板后台
2. **日常功能模块化**：修仙签到、宗门丹药领取、宗门任务、悬赏令、探索秘境/秘域 五项日常拆分为独立功能模块，各自具备单独开关；开启状态下，通过发送「日常」返回的面板检查是否完成当日任务，不与原有每日流程流水线深度绑定
3. **冷却类开关化**：游历/灵田/被传功同样提供独立开关；时间判定机制保持现状——依旧通过每次发送「日常」后的回复解析确定
4. **前端导航按功能域重组**：日常功能 / 拓展功能 / 验证码 / 自定义指令 / 双修 / 用户管理 / 审计日志 / 系统设置
5. **部署形态不变**：Vue 构建产物由 FastAPI 静态托管，宝塔上仍是单站点单进程

## 二、现状梳理（改造依据）

| 现状 | 位置 |
|---|---|
| FastAPI + Jinja2 服务端模板 MPA，表单 POST + 303 重定向 | `app/web/routes_pages.py`、`templates/` |
| 五项日常在 `_run_daily_flow()` 中按固定顺序硬编码串联 | `app/bot/daily.py` |
| 调度器按 daily_hour 触发每日流程，另有秘境探索/晚间查漏/双修条目 | `app/runtime/runtime.py` `_scheduler_loop` |
| 启动流程（连接后立即跑每日流程）直接调用流水线 | `app/runtime/runtime.py` `_post_connect_flow` |
| 冷却类基于「日常」面板回复文本解析（ready/cooldown） | `app/bot/cooldown.py` `handle_cooldown_tasks(daily_text)` |
| 配置体系：FIELD_DEFS + 数据库存储 + 热加载字段 | `app/services/config_schema.py`、`HOT_RELOAD_FIELDS` |
| 「日常」面板解析结果 DailyStatus | `app/parsers.py` `parse_daily()` |
| 被传功提醒：master_qq 非空即启用（隐式），另有运行时开关 | `runtime.py` `runtime_switches["beichuangong"]` |
| 药材上架：纯手动操作（无配置项），运行状态 herb_listing_active | `app/bot/herb.py` `run_herb_listing` |
| 坊市/双修/被传功：均有「配置默认值 + 运行时开关」两态 | `runtime.py` `runtime_switches` |
| 个人密码：登录后修改 + 首次登录强制改密 | `templates/password.html`、`AuthService`（must_change） |
| 角色机制：代码含 viewer/admin 两角色，实际单管理员使用、无 viewer 用户 | `deps.py` require_viewer / require_admin |

## 三、总体架构

```
xiuxian-web/
├── app/                  # 后端：纯 API 服务（不再渲染 HTML）
│   ├── web/api/          # 新增 JSON API 路由层（按域拆分）
│   ├── bot/features/     # 新增：日常功能模块
│   ├── bot/orchestrator.py  # 新增：日常编排器
│   └── ...               # runtime / parsers / services / db 保持
└── frontend/             # 新增：Vue 3 + Vite + Pinia + Vue Router
    └── dist/             # 构建产物，由 FastAPI StaticFiles 托管
```

- **认证**：沿用 cookie session、CSRF 校验和现有角色判定。API 使用 JSON 返回认证与授权结果，旧页面在过渡期间继续使用页面重定向。
- **响应格式**：JSON 统一 `{code, message, data}`，替代现在的 303 重定向 + query 传 msg/err
- **实时刷新**：**轮询**（总览页 5-10s 间隔拉取 `/api/status`；标签页切后台时暂停轮询）。SSE 留作后续增强
- **开发模式**：Vite dev server proxy `/api` → 后端；**构建在部署侧完成，本机不执行 npm install/build 等命令，仅产出代码与配置文件**

## 四、阶段 1：后端 API 化（旧模板共存，随时可回滚）

新增 `app/web/api/` 子包，按认证、状态、配置、受控操作、用户和审计拆分。API 与旧页面复用配置、认证和运行控制服务。

### API 清单

```
POST     /api/auth/login、/api/auth/logout   会话登录、登出
GET      /api/auth/csrf                    获取登录前或会话 CSRF token
GET      /api/auth/me                      当前用户、角色、must_change_password
POST     /api/auth/password                修改自身密码
GET      /api/status                       连接、运行开关、活动任务、面板快照、最近事件和错误
GET/PUT  /api/config/main                  读取主配置，按 version 保存所提交的字段
GET/PUT  /api/config/lists/{key}           赠送名单、自定义指令、双修名单、验证码服务商分别保存
GET/PUT  /api/config/captcha/settings     验证码全局开关、超时、置信阈值和点击 action
GET      /api/schema                       配置字段类型、默认值、枚举、敏感性和生效方式
POST     /api/operations/{action}         start-bot、stop-bot、daily、nightly、explore、
                                          herb、market-on、market-off、dual-on、dual-off、
                                          beichuangong-on、beichuangong-off、reload-config
POST     /api/operations/feature/{key}    单项功能手动执行（日常和冷却类）
GET      /api/operations                   列出当前进程中可查询的操作及 operation_id
GET      /api/operations/{id}              查询异步操作的状态、结果和错误
GET      /api/users                        列出用户
POST     /api/users/create                  创建用户，设置首次登录需改密
POST     /api/users/{id}/{action}          enable、disable、role、reset-password、revoke-sessions
GET      /api/audit                        审计日志分页和筛选
```

过渡期保留旧页面及 `/api/status` 的现有响应，Vue 试运行通过独立前端入口和 `/api/v1/status` 读取新结构。正式切换时将 `/api/status` 交给新处理器，`/api/v1/status` 继续指向同一个处理器。正式切换同时交接 `/`、`/login`、`/users`、`/audit` 等同名路由。FastAPI 先注册 API 和静态资源，再处理 SPA 页面。缺失 API 和静态资源返回各自的 404。

### 接口行为

- JSON 响应统一使用 `{code, message, data}`。参数错误用 422，未登录用 401，权限不足、CSRF 失败和待改密用 403 并分别返回业务码，版本冲突和操作忙用 409，服务异常用 500。API 认证依赖返回 JSON。保留现有登录限速、会话轮换、过期与撤销行为。强制改密由后端拦截普通业务请求，用户仍可查会话、获取 CSRF、改密和登出。
- 认证验收目标为账号连续 5 次密码错误锁定 10 分钟、IP 10 分钟内失败 10 次限速。当前登录路由的失败回滚会撤销账号计数和失败审计，新旧登录入口要在预期的登录拒绝分支提交这两项数据，并测试锁定及解锁。登录前使用 CSRF Cookie 与请求头配对，登录后使用会话 CSRF。保留登录成功清零计数、会话轮换、12 小时绝对过期、2 小时闲置过期、登出/禁用/重置撤销会话及 Cookie 属性。旧模板和新 API 共用限速状态，沿用现有会话访问续期行为。
- 异步操作返回 202 和 `operation_id`，可查询排队、执行中、成功、失败和取消状态，并展示开始时间、结束时间和错误摘要。即时操作直接返回结果。保留操作审计，区分已受理和实际完成，重试耗尽后报告失败。
- 操作列表与详情至少包含任务名、触发来源、提交者、开始和结束时间、状态及结果。`/api/status` 返回活动操作 ID，页面重载后可恢复轮询。记录由运行控制服务保留到 Web 进程重启，停止机器人后仍能查到取消结果。历史以运行事件和审计为准。启动、停止、每日流程、查漏、探索、药材和单项任务使用异步结果，运行值切换和重载直接返回受理或应用结果。游戏回执、面板复核及药材部分失败均须反映到结果中。
- 主配置 GET 返回字段和版本，PUT 接收 `{version, values}`，仅覆盖提交的字段，显式 `false` 和省略字段分别表示关闭和保留。名单 GET/PUT 使用 `{version, items}`，空数组表示清空该名单。验证码全局配置使用 `{version, values}`。每个资源的版本校验、更新与审计在同一事务内完成，通过行锁或数据库条件更新阻止并发覆盖。冲突返回当前版本。旧模板共存期间也须经同一事务入口写入。配置保存和运行时应用分别回显。
- 字段范围和跨字段校验集中在配置服务。空库可分步保存设置，连接必填项在启动前做完整校验。部分更新时，重连间隔上限和初始值按合并后的配置一起检查。旧表单与 Vue 都使用同一套校验，JSON 接口对未知字段和非法值返回字段级错误。
- 名单接口的 `{key}` 固定为 `dual-partners`、`gift-whitelist`、`custom-commands`、`captcha-providers`。每次 PUT 对应整表替换并保留输入顺序；服务端验证后在同一事务中更新并审计。服务商名称用于保留旧 API key，删除项即删除该 provider。
- `access_token` 省略或空字符串表示保留，非空字符串替换，显式 `null` 表示清除，由 API 转换为配置服务清除操作。读取只返回是否已配置和掩码，审计记录字段名和变更结果。服务商 API key 新增时必填，编辑同名服务商时留空保留，改名时需要重新填写。
- 验证码设置 GET 返回有效的 `enabled`、`timeout`、`confidence_threshold`、`click_action`。旧数据的启用值按两处开关的与运算读取，点击 action 优先取旧验证码设置表，再回退到主配置值。Vue 修改有效开关或点击 action 时由验证码设置 API 在同一事务内同步相关旧字段，写入涉及的配置版本一并更新。通知方式仍通过主配置保存。验证共用点击 action 的秘域和赠送入口。
- 用户管理沿用启用、禁用、修改角色、重置密码和撤销会话，并保留禁止禁用当前账号的规则。改密校验原密码和两次输入。总览及状态读权限沿用 admin/viewer，配置、运行控制、用户和审计接口限 admin，个人中心限已登录用户。审计条目保留操作者、事件、目标、结果、来源 IP、脱敏详情和时间，按 ID 稳定分页，可按事件或结果筛选。

## 五、阶段 2：日常功能模块化 + 编排器（核心）

### 5.1 Feature 抽象

新目录 `app/bot/features/`：

```
features/
├── base.py        # Feature 基类：key、label、check(context)、execute(context)
├── checkin.py     # 修仙签到      ← 迁移 daily.py 中的签到分支
├── pill.py        # 宗门丹药领取  ← 迁移 daily.py 中的丹药分支
├── sect.py        # 宗门任务      ← 从 sect.py mixin 提取编排入口
├── bounty.py      # 悬赏令        ← 从 bounty.py mixin 提取
├── realm.py       # 探索秘境/秘域 ← 从 realm.py 提取触发逻辑
├── youlai.py      # 游历感悟      ← 从 cooldown.py 提取（时间判定保持解析机制）
├── farm.py        # 灵田收取      ← 从 cooldown.py 提取（同上）
└── beichuangong.py # 被传功提醒   ← 显式开关取代 master_qq 非空的隐式判断
```

统一接口：

- `check(context)` 根据「日常」面板和当前任务状态判断是否完成或就绪。
- `execute(context)` 复用业务入口执行，并返回已确认、待复核、跳过或失败结果。
- 开关读取由编排器统一处理。普通功能读取对应的 `task_*_enabled`，被传功按 5.4 的运行值、师父 QQ 和面板判断。单项 API 的 `key` 与模块名一致，取值为 `checkin`、`pill`、`sect`、`bounty`、`realm`、`youlai`、`farm`、`beichuangong`。

Feature 接口使用统一的上下文，至少带原始面板文本、解析后的 `DailyStatus`、面板采集时间、当前角色状态、触发来源和是否手动触发。`check` 返回 `done`、`ready`、`cooldown`、`in_progress`、`not_applicable` 或 `unknown` 等明确状态，不能只用默认布尔值推断。冷却秒数和解析证据一并返回。每个 feature 要明确锁由编排器还是自身持有，避免双重加锁和遗漏加锁。

### 5.2 编排器（替代流水线）

新建 `app/bot/orchestrator.py`，替代 `_run_daily_flow` 的硬编码串联：

```
async def run_daily_orchestration():
    st = parse_daily(await cmd("日常"))     # 「日常」面板为唯一事实源
    # 恢复进行中的悬赏、秘境或秘域，再遍历已启用且适用的日常模块
    # 复用面板结果，仅在依赖的状态变化或需确认回执时复核
    # 根据同一份面板结果安排游历、灵田和传功的冷却处理
    # 复核「日常」→ 更新面板快照 → 恢复闭关状态
```

各功能独立控制开关和执行入口，通过共享角色状态和操作锁协调。已经接取的悬赏和已经开始的探索需要保留原有结算、恢复流程。关闭自动开关后不再启动新的自动任务；手动执行仍需检查面板是否可执行、是否已完成和是否存在冲突，操作留存审计。

编排器复用现有 `op_lock` 串行收发。启动、定时和手动入口使用共享任务占位来防止重复提交。长任务等待时临时释放 `op_lock`，同时保留任务占位。长任务结算后、后续步骤依赖已改变的角色状态时，以及流程收尾需要确认时，重新查询「日常」。读取可复用的最新面板，控制额外群消息。

`DailyStatus.daily_complete` 表示面板上的五项日常是否完成。编排器另行计算已启用日常是否全部完成，关闭项和三个冷却类均不参与该判断。待结算长任务和未知状态会阻止自动闭关。先执行签到、丹药、宗门任务和悬赏，再处理冷却与后续探索。丹药继续发送指令后由「日常」复核，避免误用其他群友的回执。启动或每日流程发现探索次数可用时可直接补做。`12:31` 仍保留单独的探索入口。

默认闭关恢复由编排器在角色空闲、已启用的日常全部完成且无待结算任务时执行，读取最新 `default_state`。独立探索或手动秘域接管若为执行任务而退出了原闭关，仍可按原任务的清理规则恢复进入前的闭关状态。编排器调用探索时由编排器统一控制最终恢复，避免嵌套执行两次闭关。恢复和结算入口都通过同一判定更新面板快照。

### 5.3 各触发入口改造（与流水线解耦）

| 调用方 | 改造 |
|---|---|
| `runtime.py` `_post_connect_flow` | 启动每日流程 → 调用编排器 |
| `runtime.py` `_scheduler_loop` | daily_hour 条目 → 编排器；秘境探索条目受 `task_realm_enabled` 门控；**晚间查漏保持 22:00 固定时刻**（幂等重跑编排器） |
| `daily.py` `nightly_check` | 直接重跑编排器（幂等，已完成项自然跳过），删除独立的四项判断逻辑 |
| 手动操作 | 每日流程、晚间查漏、探索、单项功能统一进入运行控制层，保留操作结果反馈 |
| `cooldown.py` 延迟任务 | 保留原有冷却行为，关闭功能后的待执行任务不得继续触发 |
| `messaging.py` 灵田成熟推送 | 保留即时处理，受灵田功能开关约束 |
| `messaging.py` 其他被动事件 | 保留离线储存提醒、长任务结束推送、手动秘域接管、灵石赠送及群聊管理员控制 |
| `base.py` 与 `llbot.py` | 保留群号与小小账号过滤、指令限速、OneBot echo 回执、普通回复与原始按钮面板分流。验证码待处理时沿用原流程暂停和恢复 |

保留自定义指令循环、坊市监控、双修和药材上架。晚间查漏保留原有全部完成时的群内提示。已有长任务恢复时，根据实际进行中的任务类型选择结算流程。悬赏恢复最多等待 60 分钟后尝试结算，秘境/秘域恢复最多等待 4 小时后尝试结算，保留原流程的重试次数和间隔。秘域选区、备药、验证码等待和按钮回调沿用 OneBotButtonBridge 所需的 action 名称及参数，包括群号、消息序号、按钮 ID、可选 app ID 和回调数据。

调度器按业务时区计算下次触发点。同一时刻到期的计划按现有注册顺序入队，每日流程、探索、晚间查漏、双修依次检查，共用任务占位和最新面板结果。长任务等待期间，调度器继续登记到期项，执行端处理冲突。时间修改后唤醒调度器，保留已开始任务，按新时间重算未执行计划。自动任务失败最多尝试 3 次，重试间隔 5 分钟，重试前重新确认剩余项和进行中任务。坊市每 8 分钟巡查，09:00 前静默，保留群聊手动开启后的即时巡查。自定义指令按业务日期和时间、指令组合去重，启动时已过的当天时刻不补发。统一使用 `Asia/Shanghai`。

- 游历与被传功就绪即执行，冷却剩余不超过 4 小时则安排一次延迟任务，并保留 120 秒缓冲。同一功能仅保留一个待执行定时器，重新读面板时更新或取消。到期拿到操作锁后复核当前开关。灵田成熟推送和面板就绪触发共用一次收取占位。
- 单项手动执行允许管理员覆盖自动开关，仍以面板就绪、所需配置齐全、角色状态允许和任务互斥为前提。手动探索使用选定的 `realm_type`，与 `/api/operations/feature/realm` 共享执行入口。已经在运行的长任务只由持有任务占位的流程结算。
- 以业务日期和计划项标识一天内的定时触发。移动计划到当天未来时刻时，仅尚未触发的计划按新时刻执行。已经触发的计划不因改时重复执行。跨日后丢弃尚未执行的旧日期计划，已开始的长任务仍可结算。启动后的补做由首次「日常」扫描决定。
- 启动前校验 `ws_url`、`group_id`、`self_qq`。首次连接后获取 LLBot 登录号以校正当前运行号，再启动自定义指令、每日流程及配置允许的坊市巡查。停止、重连和启动不能重叠创建机器人实例。停止时结束调度器、首次连接任务、受控操作和后台定时任务。连接身份或目标群发生变化时废弃旧快照与旧连接等待，不能向新目标发出旧任务的结算或回调。

### 5.4 配置层改动

新增 bool 字段。常规日常和冷却功能默认开启，探索和被传功根据历史配置兼容初始化：

| 字段 | 功能 | 归属页面 |
|---|---|---|
| `task_checkin_enabled` | 修仙签到 | 日常功能-控制日常 |
| `task_pill_enabled` | 宗门丹药领取 | 日常功能-控制日常 |
| `task_sect_enabled` | 宗门任务 | 日常功能-控制日常 |
| `task_bounty_enabled` | 悬赏令 | 日常功能-控制日常 |
| `task_realm_enabled` | 探索秘境/秘域 | 日常功能-秘域秘境 |
| `task_youlai_enabled` | 游历感悟 | 日常功能-冷却类 |
| `task_farm_enabled` | 灵田收取 | 日常功能-冷却类 |
| `task_beichuangong_enabled` | 被传功提醒 | 日常功能-冷却类 |

- `realm_type` 语义收窄为「开启探索时探索哪种」，NULL 的关闭职责移交开关；`manual_secret_realm`（手动秘域接管）不受开关影响。旧库中 `realm_type = NULL` 表示关闭自动探索，迁移时必须将 `task_realm_enabled` 回填为 `False`，不能被新字段默认值覆盖
- 被传功：`task_beichuangong_enabled` 表示持久默认值，旧库缺少该字段时从 `master_qq` 是否已配置推导。启动时用默认值初始化运行开关，当前是否自动提醒由运行开关、师父 QQ 和面板共同决定。师父 QQ 为空时显示缺少必要配置，尝试开启运行开关返回明确失败。游历和被传功按实际面板对应项判断是否适用。
- 药材上架：**保持纯手动触发，不加配置开关**
- 八个开关加入 `FIELD_DEFS`、配置校验、旧 JSON 导入及审计变更，并落实到全部触发入口。普通自动开关保存后立即影响新的触发。日程修改按 5.3 处理，自定义指令保存后唤醒原循环。
- 坊市、双修和被传功同时展示持久默认值与实际运行值。网页与群聊共用同一个实际状态来源。持久默认值用于下次启动，临时开关用于当前这次运行。移除师父 QQ 后状态即时变为不可执行。
- 对旧库和旧 JSON 区分显式空探索类型与缺省字段，缺省仍沿用旧版默认类型。回填只处理尚无新开关值的配置，重复执行应保持结果一致。回滚时恢复旧版能够识别的配置语义。
- `ws_url`、`access_token`、`group_id`、`self_qq` 变更触发受控重连，`bot_qq` 和 `admin_qq` 热生效，`bot_auto_start` 在下次 Web 服务启动时评估。`debug` 热更新日志等级，`log_file`、`log_backup_days` 在 Web 服务重启后重建日志处理器时应用，页面单独显示这些生效时机。保留 Web 访问日志与机器人日志分流。

### 5.5 面板快照

runtime 保存最近一次有效「日常」解析结果与冷却状态，通过 `GET /api/status` 暴露：

- 保留原总览字段，包括连接及运行状态、实际登录号、目标群、活动任务、最近运行事件、最近错误、配置版本和运行开关。
- 面板采集经过共享入口。启动、每日、查漏、探索、单项执行和长任务结算中取得的有效「日常」回复均可发布快照。普通回复失败时保留最后一次有效快照，并记录更新时间及失败原因。
- 快照包含采集时间、业务日期、来源、是否过期、角色当前状态、各功能开关及适用性、完成情况、剩余次数和冷却预计结束时间。倒计时到零后等下一次面板确认就绪。
- 机器人刚启动、停止、断线、跨日或解析失败时明确展示未采集或已过期。轮询仅读取快照，不触发群消息。前端区分未知、未完成、已完成、已关闭、不适用、执行中和失败状态。

## 六、阶段 3：Vue 前端

### 6.1 导航信息架构（按功能域分组）

```
/login                 登录（独立布局，无侧边栏；含首次登录强制改密引导）

/                      总览：机器人在线/启停控制、登录号与目标群、运行状态、
                       日常面板快照卡片（全部功能当日完成情况 + 冷却剩余时间）、
                       最近事件与错误、验证码待处理提示、重载配置按钮

日常功能
├── /daily/tasks       控制日常：签到/丹药/宗门任务/悬赏开关、daily_hour、
│                      默认状态选择、当日完成卡片、单项手动执行、
│                      手动运行每日流程与晚间查漏
├── /daily/cooldown    冷却类：游历/灵田/被传功开关、master_qq（师父 QQ）、
│                      各项冷却剩余时间（来自面板快照）、被传功运行时开关、
│                      就绪时的单项手动执行
└── /daily/realm       秘域秘境：task_realm_enabled、realm_type、
                       manual_secret_realm、接管提示、手动触发探索按钮

拓展功能
├── /extend/market     坊市监控：默认开启配置 + 运行时开关状态与切换
├── /extend/gift      灵石赠送：auto_gift_enabled + 赠送名单管理
└── /extend/herb       药材上架：手动触发按钮 + 运行状态（herb_listing_active）

验证码
└── /captcha           AI 总开关（captcha_ai_enabled，关闭即失败转人工）、
                       全局设置（超时/置信阈值/点击 action）、
                       AI 服务商列表管理、通知方式（captcha_notify_mode）、
                       待处理验证码状态（captcha_pending）

自定义指令
└── /custom-commands   自定义指令列表（time/command/count/interval/enabled）

双修
└── /dual              双修开关（默认值 + 运行时两态）、dual_time、双修名单管理

用户管理（独立导航项）
└── /users             用户列表、创建、角色、禁用/启用、重置密码、撤销会话

审计日志（独立导航项）
└── /audit             审计日志分页浏览

系统设置
├── /system/connection 基础连接与群配置：ws_url、access_token、
│                      group_id、self_qq、bot_qq
└── /system/advanced   高级设置：bot_auto_start（Web 启动时自动运行）、
                       通知设置（admin_qq 通知接收人）、send_interval、
                       各超时、重连参数、日志配置（debug/log_file/log_backup_days）

个人中心（右上角菜单，所有登录用户）
└── /profile           修改自身密码（首次登录强制改密跳转至此）；菜单提供登出
```

要点：

- 原「名单管理」页拆解：双修名单 → 双修页；赠送名单 → 灵石赠送页；自定义指令 → 独立页；验证码 AI 配置 → 验证码页
- 前端按已确认决策只实现统一的 admin 操作界面，不增加 viewer 专属页面。现有角色判定继续由后端执行，所有接口按实际权限授权；写操作即使被前端隐藏也必须在 API 拒绝越权。会话失效时回到登录，待改密时进入个人中心。
- 状态页面共用轮询，隐藏标签页暂停并在恢复可见时刷新。异步操作显示受理及最终结果。遇到配置版本冲突时提示刷新并保留用户未提交的修改。
- 验证码页显示待处理状态、开始时间、到期时间、最近通知原因及是否配置通知接收人。待处理时提供 QQ 人工处理提示，服务商密钥只展示脱敏结果。

### 6.2 前端路由与控制功能对应表

| 前端路由 | 配置与状态 | 页面操作 | 对应 API / 运行入口 |
|---|---|---|---|
| `/login` | 登录状态、CSRF token | 登录 | `/api/auth/csrf`、`POST /api/auth/login` |
| `/` 总览 | 在线/停止状态、当前账号与群、连接地址、配置版本、运行事件/错误、验证码状态、日常快照、操作状态 | 启动/停止机器人、重载配置、查看操作、筛选事件与错误 | `/api/status`、`POST /api/operations/start-bot`、`POST /api/operations/stop-bot`、`POST /api/operations/reload-config`、`GET /api/operations`、`GET /api/operations/{id}` |
| `/daily/tasks` 控制日常 | `task_checkin_enabled`、`task_pill_enabled`、`task_sect_enabled`、`task_bounty_enabled` 及完成状态，`daily_hour`、`default_state` | 保存日常开关、执行时间和默认状态，单项执行、运行每日流程、运行晚间查漏 | `GET/PUT /api/config/main`、`GET /api/status`、`POST /api/operations/feature/{key}`、`POST /api/operations/daily`、`POST /api/operations/nightly` |
| `/daily/cooldown` 冷却类 | `task_youlai_enabled`、`task_farm_enabled`、`task_beichuangong_enabled`、`master_qq`、冷却快照和运行时传功值 | 保存默认值、执行就绪的单项任务、切换传功运行时开关 | `/api/config/main`、`/api/status`、`POST /api/operations/feature/{key}`、`POST /api/operations/beichuangong-on`、`POST /api/operations/beichuangong-off` |
| `/daily/realm` 秘域秘境 | `task_realm_enabled`、`realm_type`、`manual_secret_realm`、`manual_secret_realm_notice` | 手动开始探索、查看自动探索和手动接管状态 | `/api/config/main`、`/api/status`、`POST /api/operations/explore` |
| `/extend/market` 坊市 | `market_monitor` 持久默认值和运行时状态 | 开启/关闭坊市监控 | `/api/config/main`、`/api/status`、`POST /api/operations/market-on`、`POST /api/operations/market-off` |
| `/extend/gift` 灵石赠送 | `auto_gift_enabled`、赠送名单 | 保存名单和赠送开关 | `/api/config/main`、`/api/config/lists/gift-whitelist` |
| `/extend/herb` 药材上架 | `herb_listing_active`、操作结果 | 手动上架、查看执行状态 | `/api/status`、`POST /api/operations/herb`、`GET /api/operations/{id}` |
| `/captcha` 验证码 | `captcha_notify_mode`、有效 AI 开关（旧 `captcha_ai_enabled` 与 `enabled`）、`timeout`、`confidence_threshold`、有效按钮 action（旧 `captcha_click_action` 与 `click_action`）、服务商脱敏状态、待处理/超时状态 | 保存通知方式、全局设置和服务商；在 QQ 处理待验证提示 | `/api/config/main`、`/api/config/captcha/settings`、`/api/config/lists/captcha-providers`、`/api/status` |
| `/custom-commands` 自定义指令 | 自定义指令时间、命令、次数、间隔、启用状态 | 调整顺序、增删改和保存指令 | `/api/config/lists/custom-commands` |
| `/dual` 双修 | `dual_cultivation` 持久默认值和运行时值、`dual_time`、双修名单 | 开启/关闭当前运行值、编辑双修时间和名单 | `/api/config/main`、`/api/config/lists/dual-partners`、`/api/status`、`POST /api/operations/dual-on`、`POST /api/operations/dual-off` |
| `/users` 用户管理 | 用户、角色、启用状态、首次改密标志 | 创建、启用/禁用、改角色、重置密码、撤销会话 | `GET /api/users`、`POST /api/users/create`、`POST /api/users/{id}/{action}` |
| `/audit` 审计日志 | 操作者、事件、目标、结果、来源 IP、时间 | 分页、按事件或结果筛选 | `/api/audit` |
| `/system/connection` 连接配置 | `ws_url`、`access_token`、`group_id`、`self_qq`、`bot_qq` | 保存连接配置、显式清除 token | `/api/config/main` |
| `/system/advanced` 高级设置 | `bot_auto_start`、`admin_qq`、`send_interval`、`api_timeout`、`reply_timeout`、`reconnect_initial_seconds`、`reconnect_max_seconds`、`debug`、`log_file`、`log_backup_days` | 保存高级配置，显示各项生效时机 | `/api/config/main` |
| `/profile` 个人中心 | 当前用户、`must_change_password` | 修改本人密码、登出 | `/api/auth/me`、`POST /api/auth/password`、`POST /api/auth/logout` |

#### 默认状态选择

设置入口为「日常功能 → 控制日常 → 任务完成后的角色状态」（`/daily/tasks`）。页面用下拉框显示「闭关」和「宗门闭关」，初始默认值为「闭关」。加载时回显已保存的 `default_state`，保存时通过 `PUT /api/config/main` 提交该字段及配置版本。

保存后热加载。已启用的日常全部完成、角色空闲且没有待结算的长任务时，机器人按此设置自动恢复闭关状态。

### 6.3 技术栈

Vite + Vue 3 + TypeScript + Pinia + Vue Router + Element Plus。构建产物 `dist/` 交后端托管。

### 6.4 旧页面切换

| 旧入口 | 切换后的入口 |
|---|---|
| `/`、`/login`、`/users`、`/audit` | 沿用路径，正式切换时交给 Vue |
| `/settings/connection` | `/system/connection`，原管理员 QQ 和验证码通知方式分别迁往 `/system/advanced` 和 `/captcha` |
| `/settings/tasks` | `/daily/tasks`，其余字段位置以 6.2 为准 |
| `/settings/lists` | Vue 根据锚点转向，默认及 `#dual-partners` 转 `/dual`，`#gift-whitelist` 转 `/extend/gift`，`#custom-commands` 转 `/custom-commands`，`#captcha-settings` 和 `#captcha-providers` 转 `/captcha` 对应区域 |
| `/operations` | `/`，手动每日流程、查漏、探索和其他控制在 6.2 对应页面 |
| `/password` | `/profile` |

旧 GET 页面链接在切换后按表转向。旧 POST 表单入口在模板下线时移除，写入由对应 API 承接。

## 七、阶段 4：收尾与验收

- 功能对照验收通过后，移除旧页面路由、模板、仅供旧页面使用的静态资源和模板依赖。
- 更新根目录 README、`xiuxian-web/README.md` 和 `DEPLOY_BAOTA.md`。部署侧固定 Node 版本，提交锁文件并使用锁文件构建。先验证构建产物完整，再在单进程下切换整套代码与资源。备份旧库并沿用 `APP_SECRET_KEY`，演练旧版代码、资产和数据的回滚。
- 保留 `check-db`、`migrate`、`bootstrap`、`import-json`。覆盖空库安装及旧库升级，保留账号、会话、名单、加密密钥对应的数据、运行事件与审计历史。进入正式切换前，在旧库备份上跑迁移，确认新增默认值和旧配置的实际生效值。
- 部署烟测覆盖宝塔 HTTPS、OneBot WebSocket 连接、SPA 深层路由刷新及旧书签、API 和静态资源 404、Cookie 登录和机器人启停。同步运行 Python 语法检查和部署侧前端类型检查及构建。每个阶段按本阶段的接口、触发入口或页面验收后再进入下一阶段，旧模板移除前走通整条链路。

| 验收范围 | 必测场景 |
|---|---|
| 日常与冷却 | 首次扫描与结算后复核；缺失面板项、跨日和断线；关闭任一日常后仍可完成其余功能并正确恢复闭关；手动操作与定时触发重叠；关闭开关后已安排的冷却任务停止触发 |
| 默认状态选择 | 在 `/daily/tasks` 选择并保存「宗门闭关」，刷新后回显；保存时角色继续当前任务，满足恢复条件时按新值进入宗门闭关 |
| 长任务与推送 | 悬赏、秘境和秘域的重启续跑和结束结算；灵田成熟及离线储存提醒；秘域手动接管、灵石赠送、群聊管理员指令和药材防重复触发 |
| 调度热更新 | 未触发计划按新时间执行；已触发计划改时后当天不重复；跨日积压项丢弃；同一时刻到期的任务都能进入调度；自定义指令保存后唤醒原有循环；切换开关和重启时保持已约定的持久值及运行值 |
| 配置与认证 | 旧库的空探索类型、师父 QQ、验证码设置及加密密钥；配置冲突、连接配置重连、首次改密、禁用及撤销会话、viewer 写入拒绝、CSRF 与登录限速 |
| 运行反馈 | 成功、失败、取消、重试耗尽及操作忙；离线或未采集时正常展示；验证码进入人工处理、结束或超时后的状态更新 |
| 扩展功能和名单 | 坊市默认值与运行值分别生效，群聊切换后网页同步；双修按名单和次数执行；赠送白名单、接收码和按钮确认；药材上架回显部分失败。四类名单均覆盖空列表、保存顺序、版本冲突与刷新回显 |
| 安装、升级与回滚 | 新库建表和创建首个管理员；旧库保留配置与加密数据；旧 JSON 导入；复用现有 OneBotButtonBridge；构建切换及回滚后只运行一个机器人实例 |

## 八、提交规划（分支内）

```
阶段1: refactor(api): 后端 JSON API 层与旧模板共存
阶段2: refactor(bot): 日常功能模块化与编排器解耦（含冷却类开关）
       feat(bot): 新增 task_*_enabled 功能开关与热加载
阶段3: feat(frontend): Vue 3 前端脚手架与功能域导航
       feat(frontend): 日常面板与 per-feature 控制
阶段4: chore: 移除模板渲染层，更新文档
```

## 九、已确认决策记录

| 决策点 | 结论 |
|---|---|
| 冷却类开关 | 加入（游历/灵田/被传功三个开关） |
| 药材上架 | 保持纯手动触发，不加自动开关 |
| 晚间查漏 | 保持 22:00 固定时刻（幂等重跑编排器） |
| admin_qq | 在系统设置-高级设置的「通知设置」小节管理 |
| 实时刷新 | 轮询（5-10s，切后台暂停）；SSE 后续增强 |
| 用户管理/审计日志 | 各自独立导航项、独立页面 |
| 角色视图 | 实际无 viewer 用户（单管理员使用）：前端不做角色区分视图，统一 admin 视角；后端角色体系原样保留 |
| 补充遗漏 | 个人密码修改页（含首次强制改密）、bot_auto_start 归高级设置、reload-config 手动按钮放总览、captcha_notify_mode 归验证码页 |

本轮复核补充的实施约定包括状态接口的过渡路径、验证码双字段同步、独立探索后的原闭关状态恢复，以及日志文件设置的重启生效方式。正文对应章节给出执行和验收规则。
