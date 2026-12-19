# PathPilot

面向 2024、2025 级的学业规划助手。工作台默认连接业务 API，业务 API 默认启用 Qwen 原生 Agent。

## 学生工作台

首页支持注册、登录、上传课表或成绩单截图、核对课程和按模块查看学分。收录 2024 级信息学院、2025 级人工智能与数据科学学院及相关双学士项目，共 15 套专业与方向方案。首次启动自动初始化 SQLite 数据库。账号、课程和规划会话按学生与方案隔离。

Windows PowerShell 在仓库根目录运行以下命令（已在 Python 3.12 验证）。

```powershell
py -3.12 -m venv .venv
& .venv/Scripts/python.exe -m pip install -r requirements.txt
& .venv/Scripts/python.exe -m uvicorn backend.app.student_http:app --host 127.0.0.1 --port 8000
```

另开终端运行 `cd frontend`、`npm ci`、`npm run dev`，打开终端打印的网址并注册。默认数据库是仓库根目录的 `pathpilot-students.sqlite`，可用 `PATHPILOT_DEV_DB` 指定持久化路径。正式部署请通过同源 HTTPS 代理 `/api`，设置 `PATHPILOT_SECURE_COOKIES=1`，并备份数据库。

没有模型密钥时，截图使用随依赖安装的 RapidOCR 在后端本机识别。勾选并确认已通过的课程后才计入学分。可设置 `PATHPILOT_OCR_MODE=local` 固定使用本地识别。需要云端视觉识别和规划对话时，将 `.env.example` 复制为 `.env` 并填写相应 Qwen 配置。云端视觉接口使用 `QWEN_VISION_MODEL`，可复用文本模型服务的密钥和地址。

环图展示课程学分。模块明细链接到本专业、本届的 PDF 页码。各子模块在所属大类内统计，实践教学、课程替代及分层要求需结合原文另行核对。补充目录可用 `python scripts/build_student_catalog.py` 从随库 PDF 重建。

## 历史开发工作台

仓库根目录使用 Python 3.13。第一次运行先把 `.env.example` 复制为本地 `.env`，填写 `QWEN_BASE_URL`、`QWEN_MODEL` 和 `QWEN_API_KEY`。

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
$env:PATHPILOT_DEV_DB = Join-Path (Get-Location) 'pathpilot-dev.sqlite'
$env:PATHPILOT_IDENTITY_MODE = 'isolated-dev'
$env:PATHPILOT_DEV_TOKEN = python -c 'import secrets; print(secrets.token_hex(32))'
$env:PATHPILOT_DEV_TOKEN
python -m backend.app.business_http --db $env:PATHPILOT_DEV_DB --phase2
python -m uvicorn backend.app.business_http:app --host 127.0.0.1 --port 8000
```

另开终端，使用 Node.js 24 启动前端。

```powershell
cd frontend
npm ci
npm run dev
```

打开 Vite 输出的地址，将本机生成的开发令牌填入网页。令牌只保存在浏览器当前会话。Vite 默认把 `/api` 代理到 8000 端口。正常业务启动使用 `backend.app.business_http:app`，D01 历史演示验证使用 `backend.app.main:app`。可在页面右上角明确选择本地演示模式。

## 模块分工

| 负责人 | 目录 | 职责 |
| --- | --- | --- |
| 组员 1 | ai/ | 意图识别与模型接入 |
| 组员 2 | data/ | 培养方案、来源与覆盖核验 |
| 组员 3 | backend/app/、db/migrations/ | 共享契约、API、持久化与集成 |
| 组员 4 | planning/ | 规划接口与求解 |
| 组员 5 | frontend/ | 工作台与可视化 |

候选发布与跨组验收见 [C1–C11 决策与验证](docs/contracts/C1-C11-decisions.md)。

[初始 V3 契约](docs/contracts-v3.md)

## 信息学院 Phase 1 数据暂存

当前样例为 2024 信息学院及 2025 人工智能与数据科学学院，共 11 套培养方案、752 门课程（含乔治梅森中外合作办学项目）。原文未提及先修，所有课程保持 `UNMENTIONED/PENDING`。从仓库根目录运行；省略 `--apply` 可执行只读验证。

```powershell
python scripts/extract_course_prereq.py --college info
python -m backend.app.db.importer data/course_prereq.sample.json --source-root data/curriculum-source --db local-phase1.sqlite --apply
python -m pytest -q tests/test_phase1_import.py
```

旧英语学院样例保存在 `data/course_prereq.english.sample.json`，仅用于历史回归；可用 `python scripts/extract_course_prereq.py --college english` 重新生成，不会覆盖信息学院样例。

遇到源文件哈希错误时，核对 --source-root 与分支上的 PDF 文件。遇到方案键冲突时，核对方案版本和证据变更。Phase 1 仅暂存；本地业务启动使用上述 Phase 2 初始化。阶段记录见 [system-v1 验收](docs/integration/system-v1-acceptance.md)。

## Windows 本机 Native 工作台

在 PowerShell 7 中，从所选集成工作树的根目录准备依赖。

```powershell
py -3.13 -m venv .venv
& .venv/Scripts/python.exe -m pip install -r requirements.txt -c constraints-contracts.txt
npm.cmd --prefix frontend ci
```

将 `QWEN_BASE_URL`、`QWEN_MODEL=qwen-plus` 和 `QWEN_API_KEY` 配置在仓库根目录的私有 `.env`，或通过 `-QwenEnvFile` 指定现有私有配置。启动后访问脚本输出的地址，默认为 http://127.0.0.1:4182/。

```powershell
./scripts/start-native.ps1
./scripts/start-native.ps1 -Action Restart
./scripts/start-native.ps1 -Action Stop
```

首次诊断可加 `-CheckQwen`。端口冲突时请停止原预览，或传入 `-WebPort` 和 `-ApiPort`。此入口只监听本机，使用隔离开发身份和独立 SQLite。浏览器默认进入真实 Native 工作台，Vite 为同源浏览器请求代加本地开发凭据。日志和数据库位于 `.venv`。模型请求失败时页面会显示业务错误，可检查 Qwen 配置并重新启动。
