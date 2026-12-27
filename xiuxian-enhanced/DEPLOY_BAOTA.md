# xiuxian-enhanced 部署说明

适用场景为单进程 Python Web 服务、一个管理员、一个挂机 QQ、一个目标群和一个独立云端 MySQL 数据库。

## 1. 准备项目

上传整个 \`xiuxian-enhanced/\` 目录到服务器。生产环境不需要上传 \`frontend/\` 源码和 \`node_modules/\`，但需要上传已经构建好的 \`webui/\`。

安装依赖：

\`\`\`bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
\`\`\`

## 2. 创建目标数据库并同步源库

在云端数据库服务中创建新的 utf8mb4 数据库和应用账号。由源数据库导出 SQL，再传输到服务器导入目标库：

\`\`\`bash
mysqldump --single-transaction -u <源库用户> -p <源库名> > source_backup.sql
mysql -h <目标库地址> -u <目标库用户> -p <目标库名> < source_backup.sql
\`\`\`

导入文件只用于部署，不要放进项目仓库。

## 3. 配置环境变量

在项目根目录创建 \`.env\`：

\`\`\`ini
DB_HOST=<目标数据库地址>
DB_PORT=3306
DB_NAME=<目标数据库名>
DB_USER=<目标数据库用户>
DB_PASSWORD=<目标数据库密码>

APP_SECRET_KEY=<源项目使用的同一密钥>

WEB_HOST=127.0.0.1
WEB_PORT=8800
ENVIRONMENT=production
TRUST_PROXY_HEADERS=1
\`\`\`

复用源库时必须使用相同的 \`APP_SECRET_KEY\`。换密钥会导致旧的加密 token 无法解密。

## 4. 检查数据库

\`\`\`bash
.venv/bin/python -m app.cli check-db
\`\`\`

检查通过后再启动服务。若提示缺少迁移，先备份目标库，再执行：

\`\`\`bash
.venv/bin/python -m app.cli migrate
.venv/bin/python -m app.cli check-db
\`\`\`

## 5. 初始化或复用管理员

目标库已经同步源库数据时，直接使用源项目管理员账号登录。全新空库时创建单个管理员：

\`\`\`bash
.venv/bin/python -m app.cli bootstrap
\`\`\`

增强版不提供创建第二个账号的控制台入口，非管理员角色也不能登录。

## 6. 切换机器人

1. 源项目关闭 \`bot_auto_start\` 并停止机器人。
2. 确认源实例不再连接该挂机 QQ。
3. 启动增强版 Web 服务。
4. 登录「连接配置」，核对 OneBot 地址、目标群、挂机 QQ、小小机器人 QQ 和辅助机器人 QQ。
5. 设置悬赏策略和秘域策略优先级。
6. 先确认日志中的连接和面板读取正常，再启动机器人。

两个项目不能同时控制同一个挂机 QQ。

## 7. 运行与构建

启动：

\`\`\`bash
.venv/bin/python run.py
\`\`\`

前端构建：

\`\`\`bash
cd frontend
npm install
npm run typecheck
npm run build
\`\`\`

项目必须单进程运行，不要使用多 worker。数据库备份、SQL 导出和 \`.env\` 不进入仓库。

## 8. 回滚

停止增强版，恢复源项目的机器人自启动或手动启动源项目。目标数据库和源数据库相互独立，增强版运行期间产生的配置修改不会自动写回源库。
