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
