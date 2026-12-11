# PathPilot 第二轮官方知识接入验收

验收日期 2026-12-11。产品代码提交 `3cbca38610f4484ab03085885039501420445ba2`，分支 `codex/p0-native-launch`。本次使用隔离开发学生身份及合成问题经真实 Qwen 联调。会话、数据及规划结果属于验收环境。

## 实际运行与迁移

| 项目 | 核验结果 |
| --- | --- |
| Vue 及代理 | [4182 产品地址](http://127.0.0.1:4182/)，目录 `C:/Users/y1878/Desktop/自然语言处理大作业/.integration/p0-native/frontend`，相对路径 `/api` 经 Vite 代理到 `127.0.0.1:8012` |
| Uvicorn | 同一工作树的 `backend.app.business_http:app`，入口为 `NativeAcademicAgent`，模式 `qwen`，实际模型 `qwen-plus` |
| SQLite | `C:/Users/y1878/Desktop/自然语言处理大作业/.integration/p0-native/.venv/pathpilot-local.sqlite`，由 `PATHPILOT_DEV_DB` 指定。培养方案版本为 `1`，第二轮咨询来源迁移为 `11` |
| 隔离与备份 | 使用 SQLite 在线备份到同目录 `pathpilot-pre-round2.sqlite`。迁移前后 `integrity_check=ok`。会话、对话状态、修读、规划版本、学生和长期记忆的逐表行摘要一致。真实验收随后按正常入口增加合成会话与授权回执 |
| 其他工作树 | 主工作树的受控夹具是两套模拟方案。历史集成工作树留有官方资料和导入记录。当前有效的14套数据已经在产品 SQLite 的 `official` 暂存区，本次无需从另一库搬数据或重建学生库 |
| Git 远端与冻结基线 | 本轮仅推送 `codex/p0-native-launch`。完成推送时另外观察到 `origin/main` 与 `origin/integration/system-v1` 均已推进至 `458b39476192b32e5ff0d49846e1f34e423d009e`，其父提交之一仍为 D10 冻结版本 `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c`。另一个父提交包含 Phase 1 样本与 Mason 项目变更，不属于本次产品 SQLite 和验收。远端 RC4 Tag 解引用仍为 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。公共 RC4 契约无改动 |

当前学生五字段绑定为 `2024 / 080910T / none / uibe-2024-080910T-none / 1`。14套均来自真实官方材料，覆盖状态均为 PARTIAL。实际校验了7个激活目录的暂存内容指纹；其余7套2025级目录留在暂存范围，未变更当前学生届别或绑定。完整键、文件和状态见[SQLite 迁移后清单](../../artifacts/integration/official-knowledge-round2/database-after-migration.json)。

| 年级 | 专业 | 方向 | 专业课程行数 | 激活状态 |
| --- | --- | --- | ---: | --- |
| 2024 | 030101T+080910T | none | 93 | 已激活 |
| 2024 | 080717T | none | 37 | 已激活 |
| 2024 | 080910T+020303 | none | 28 | 已激活 |
| 2024 | 080910T | none | 34 | 已激活 |
| 2024 | 080910T | 数字贸易实验班 | 120 | 已激活 |
| 2024 | 110209W | none | 53 | 已激活 |
| 2024 | 120102 | none | 141 | 已激活 |
| 2025 | 030101T+080910T | none | 93 | 暂存 |
| 2025 | 080717T | none | 34 | 暂存 |
| 2025 | 080907T | none | 34 | 暂存 |
| 2025 | 080910T+020303 | none | 68 | 暂存 |
| 2025 | 080910T | none | 47 | 暂存 |
| 2025 | 080910T | 数字贸易实验班 | 155 | 暂存 |
| 2025 | 120102 | none | 48 | 暂存 |

985 条专业课程中，按完整方案键与课程代码检查没有重复；不同方案重复出现的课程各自保留。2024同届原始结构化目录有330条，2025有305条，每届内部无重复代码。当前方案读工具保留专业目录的同代码记录优先级，筛除无法依据当前身份判断适用的来华留学生公共基础目录后得到324个可查询代码。2025同专业同方向离线检索范围去重后为344个代码。

## 通识通修和第二轮来源

- **原文与解析。** 本地2024通识通修 PDF 20页、2025 PDF 18页，原件散列均与已审清单一致。PyMuPDF 可检索原件，两份既有文本和结构化课程清单均可用。跨格换行导致部分课程组、子模块映射仍为空，不能按类别完成毕业审核。没有重新下载这两份文件。
- **实际漏答。** 修复前 4182 的组合问题已经调用 `search_rules`，读到专业、通识及通修的数值，随后综合回答降级为片段；同届课程结构化目录也未接入课程查询工具。第一轮修复后的实测又捕获到 Qwen 把专业课程总计58学分写成“专业必修”。代码从原方案正确页核对完整分项后才产出必修小计，校验模型陈述中的类别与数值，并保留有页码的分项结果。当前方案专业课程58，表内两类专业必修共45（31+14），通识14，通修70。PDF原文只支持课程教学计划和分类，关于两个类别的教育定位仍宜视作解释。
- **接入。** 18条来源按官方 URL 去重，7条有经过核阅的原件页段或网页摘要，11条暂保留入口或历史索引。两份已核验 PDF 均被归档，入库时校验 SHA-256。A01 2019版学位办法按历史原件引用，适用条款在第5页第八条，现行性待核验。本轮从官网取得此前未归档的 A04 2022年8号综测 PDF，适用范围见第5页第二十条，学院制定细则见第4页第十五条。两者均只用于咨询。A02/A03 是较早版本的官方学籍及学生管理网页。A05/A06 是通知，B03 是仅限2025级参考的教务处动态。A06可定位两份2025办法的文号和附件名，正文仍缺。其余索引不生成条文。 [2019版学位办法](https://xxgk.uibe.edu.cn/docs/2020-06/20200602112909141780.pdf) · [2022年8号综测原件](https://xgb.uibe.edu.cn/docs/2022-08/5e9a2fa04fef4020a01803f76bc8c724.pdf) · [2025年9号和14号附件所在通知](https://teachingcenter.uibe.edu.cn/tzgg/abbd27d5f54b4ad682916fd5b82e5073.htm)
- **上线范围。** 新来源通过只读 `search_policies` 提供文件、版本、条款或PDF页、适用范围及未知说明。索引、旧政策和通识查询扩展不进入确定性 CreditAudit、Planner 或记忆授权。目录激活与 PARTIAL 同时展示在学业档案。共同目录命中保留其届别和原文证据；专业目录和政策页不会替代实际开课、先修或完整学位规则。

## 联调状态

| 能力 | 状态 | 真实证据 |
| --- | --- | --- |
| 当前绑定和目录 | PASS | 4182 档案显示已激活、部分核验。SQLite 校验产生日志和完整五字段清单。 |
| 专业与通识通修组合、课程学分 | PASS | 真 Qwen 联调搜两类资料，返回 45／14／70 和原文定位。课程复验确认 GED200 国家安全教育为通识课程1学分，CMP330 程序设计基础为专业课程4学分。 |
| 课程组、子模块和完整毕业条件 | PARTIAL | 同届原文可查，当前 CreditAudit 实际输出 PARTIAL。课程组映射、部分先修、实践认定及现行政策仍有 UNKNOWN。 |
| 历史学位办法、正式综测原件、附件缺失 | PASS | 浏览器返回 A01、A04 和 A06 的文件定位及限制。A01现行性和2025附件正文均未声明已核验。 |
| 政策的正式规则激活 | BLOCKED | 第二轮来源零条进入确定性审核。现行性、适用届别或正文不足的资料列在[剩余官方原件清单](official-knowledge-round2-material-gaps.md)。 |
| 推荐、实际规划与条件修改 | PASS | 真实 Qwen 调用 `recommend_courses`、`plan_semester`。真实候选可对比并展开计算依据。一次复验发现 Qwen 将保留未知项的候选称为“合规”，已补充校验和回归。最终代码实测首次 HTTP 502 且无规划结果，另起会话重试返回 200。两个16学分候选的 CREDIT_BOUNDS 为 PASS，目录完整性、先修和时间检查为 UNKNOWN。 |
| 模型输出可靠性 | PARTIAL | 一条真实规划表达返回 502，后续调用恢复。失败与重试均保留。 |
| 长期记忆 | PASS | 修复前真实软学分偏好请求 502，原链把长期学分目标交给不支持这一长期键值的二次意图解析。修复后 Native 受控提出候选，后端独立校验长期、软目标和数值，再走原授权。浏览器确认后新会话调用 `confirmed_preferences`，同一申请记录在 Planner 中生效，删除后重算恢复默认。授权凭据未进入交付物。 |

[修复前 HTTP 记录](../../artifacts/integration/official-knowledge-round2/before.json) · [真实知识浏览器记录](../../artifacts/integration/official-knowledge-round2/knowledge.json) · [真实记忆浏览器记录](../../artifacts/integration/official-knowledge-round2/memory.json) · [脱敏 Native 工具轨迹](../../artifacts/integration/official-knowledge-round2/tool-trace.txt) · [真实授权回执摘要](../../artifacts/integration/official-knowledge-round2/memory-receipts.json) · [最终条款及模型错误记录](../../artifacts/integration/official-knowledge-round2/final-smoke.json) · [硬学分复验的实际规则结果](../../artifacts/integration/official-knowledge-round2/planner-hard-bounds.json)

[组合查询](../../artifacts/integration/official-knowledge-round2/combined.png) · [文件与页码](../../artifacts/integration/official-knowledge-round2/evaluation.png) · [当前档案](../../artifacts/integration/official-knowledge-round2/profile.png) · [待授权偏好](../../artifacts/integration/official-knowledge-round2/pending.png) · [Planner 消费](../../artifacts/integration/official-knowledge-round2/planner.png)

## 回归

Python 737 通过，Planner 独立评测14通过，Vue 类型检查及生产构建通过，Vitest 10通过。Edge 工作台10通过，另外两项需分别启动 Mock API 和缺少模型配置的 API，均用独立文件 SQLite 执行通过。验收同时保留了模型漏答、证据拒绝和 UNKNOWN 等真实结果；另保存了最终代码上的真实模型校验失败，以及模型错误时无结构化规划结果的记录。
