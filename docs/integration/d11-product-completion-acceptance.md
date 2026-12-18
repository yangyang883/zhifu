# PathPilot D11 个人学业决策闭环验收

日期为 2026-12-11（Asia/Shanghai）。开发分支为 `codex/member3-d11-product-completion`，起点为 D10 冻结提交 `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c`，验收源码为 `4e6f4612e6ec35acd288efa650a8543e0f48f1d8`。D11 的开发回归与 D10 正式独立实验各自保留。当前未更新统一发布候选。

| 范围 | 状态 | 依据及限制 |
| --- | --- | --- |
| 组合问句覆盖 | PASS | D10 两个工具都返回成功。该请求的接地裁掉两段，证据复核只收到一个段落，记录未显示超时或截断，因此可定位到综合后的接地阶段。D11 支持在同批登记独立需求、标记检索目标，并在事实审查后补入未覆盖的可核验目录字段与规则原文。未取得依据的标签给出限制。模型正文不参与业务确认。真实初轮暴露了模型把自报通过与目录引用混写的问题，随后的回归和真实浏览器验证封住了该写法。 |
| 官方知识与毕业规则 | PARTIAL | 隔离库中按完整键核查 14 个官方方案，两届分别初始化时均已导入并激活，文件及页范围来自各方案的已核验条目。14 个方案覆盖均为 PARTIAL。专业合订 PDF 的检索限该专业已抽取条目，同届通识通修使用既有专册。逐门必修、未收录分类及其他缺失条件保留未知。 |
| 个人档案与修读记录 | PASS | 以当前服务端身份及方案记录 PASSED、FAILED、IN_PROGRESS，可查、改、删。仅可录入当前目录课程，学分来自目录，重复记录按同一课程合并。长期偏好展示仅取确认记录。发展目标、能力、困难通过显式操作保存为个人自述。年级和专业来自绑定，方案切换沿用原授权流程。 |
| 学业诊断与推荐反馈 | PASS | 个人自查复用 CreditAudit，并显示目录已通过及在修学分、类别规则、必修缺口、未知证据和下一步。USER_DECLARED 参与个人自查和推荐筛选，正式核验仍只使用 VERIFIED；SIMULATED 不计入个人自查。完整毕业资格受正式成绩和已验证规则覆盖限制。 |
| 个人参考规划 | PASS | 工作台使用实际 Planner。参考草稿归属当前身份及方案，支持保存、历史列表、继续调整、CSV、升版与从旧版恢复为新草稿版本。正式规划历史继续读取既有 PlanRepository。历史草稿的恢复不产生正式授权。 |
| 长期发展路径管理 | PARTIAL | 保留分阶段生成与多轮调整，并在工作台增加入口。单独保存路线、持久化阶段进度为 TODO。 |
| 冻结与安全回归 | PASS | RC4 OpenAPI、Schema、Tag 和现有正式确认流程保持原位。内部接口有所有权、状态版本及事务保护。隔离开发身份仍只用于开发验证。 |

## 运行证据

- 实际浏览器记录 13 条 HTTP 操作，其中 6 条由真实 Qwen 响应。参考草稿保留第 1、2、3 版，正式规划为零。真实 Edge、Vue、FastAPI/Uvicorn、文件型 SQLite、Native 与真实 DashScope `qwen-plus`。[接口回执](../../artifacts/system-v1/d11-product/browser.json) · [Native 调用日志](../../artifacts/system-v1/d11-product/native.log) · [最终状态](../../artifacts/system-v1/d11-product/state.json)
- [课程及规则覆盖矩阵](../../artifacts/system-v1/d11-product/curriculum-coverage.json) · [组合问句截图](../../artifacts/system-v1/d11-product/compound.png) · [自查诊断截图](../../artifacts/system-v1/d11-product/diagnosis.png) · [参考草稿截图](../../artifacts/system-v1/d11-product/draft.png)
- Python 730/730，Planner 14/14，Vue 类型检查与生产构建通过，Vitest 9/9，Edge 12/12（常规 10 项，两种独立后端 2 项）。[Python](../../artifacts/system-v1/d11-product/pytest.txt) · [Planner](../../artifacts/system-v1/d11-product/planner.txt) · [Vue](../../artifacts/system-v1/d11-product/build.txt) · [Vitest](../../artifacts/system-v1/d11-product/vitest.txt) · [Edge](../../artifacts/system-v1/d11-product/e2e.txt)

D11 暂未新增可据以补齐覆盖的官方材料。未验证的先修、开课安排和正式成绩继续标为未知。个人修读建议与教务正式选课继续分开。D11 验收证据不计入组员 4 的 D10 盲评、科学对照或消融成绩。
