# PathPilot

面向 2024、2025 级的学习规划助手。初始工作台使用虚构培养方案，覆盖状态为 PENDING。

## 本地启动

契约 RC 使用 Python 3.13.4 和 Node.js 24.22.0。在仓库根目录运行。

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
python -m pytest -q
python -m uvicorn backend.app.main:app --reload
```

另开终端，使用 Node.js 22 启动前端：

```powershell
cd frontend
npm install
npm run dev
```

打开 Vite 输出的地址，分别选择两届演示方案并发送消息。API 文档位于 http://127.0.0.1:8000/docs。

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

当前样例为 2024 信息学院及 2025 人工智能与数据科学学院，共 10 套培养方案、703 门课程。原文未提及先修，所有课程保持 `UNMENTIONED/PENDING`。从仓库根目录运行；省略 `--apply` 可执行只读验证。

```powershell
python scripts/extract_course_prereq.py --college info
python -m backend.app.db.importer data/course_prereq.sample.json --source-root data/curriculum-source --db local-phase1.sqlite --apply
python -m pytest -q tests/test_phase1_import.py
```

旧英语学院样例保存在 `data/course_prereq.english.sample.json`，仅用于历史回归；可用 `python scripts/extract_course_prereq.py --college english` 重新生成，不会覆盖信息学院样例。

遇到源文件哈希错误时，核对 --source-root 与分支上的 PDF 文件。遇到方案键冲突时，核对方案版本和证据变更。/chat/turn 当前仍为演示入口。阶段记录见 [system-v1 验收](docs/integration/system-v1-acceptance.md)。

