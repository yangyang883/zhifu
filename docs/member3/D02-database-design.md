# D02 SQLite 与 Repository 设计

默认迁移运行 D01 基线（迁移台账）。连接、事务、迁移执行器为通用实现。七表和两个辅助表只在显式 demo 迁移启用，使用独立合成数据库。FastAPI 现有入口不依赖此数据库。

```mermaid
erDiagram
    DEMO_TRACKS ||--o{ CURRICULA : allows
    CURRICULA o|--o{ STUDENTS : current
    CURRICULA ||--o{ CURRICULUM_RULES : version
    STUDENTS ||--o{ CHAT_SESSIONS : owner
    CURRICULA o|--o{ CHAT_SESSIONS : snapshot
    CHAT_SESSIONS ||--o{ COURSE_RECORDS : scoped_write
    CHAT_SESSIONS ||--o{ PLAN_VERSIONS : scoped_write
    STUDENTS ||--o{ STUDENT_MEMORY : owner
    CURRICULA o|--o{ STUDENT_MEMORY : version
```

| 表 | 主键、归属和限制 |
| --- | --- |
| curricula | 内部整数行 ID。年级、专业代码、方向代码、方案 ID、版本五列唯一且非空。方向必须在 demo_tracks，目录均为合成 |
| students | student_id。保存身份、可空方案行外键、版本和时间戳。绑定以年级和当前版本为条件，学生状态版本递增 |
| curriculum_rules | 方案外键与规则 ID 组合，同一规则可独立存在于各版本 |
| chat_sessions | student_id 与 session_id 组合，保存创建时的方案版本快照。未绑定学生的会话无方案 |
| course_records | 学生、方案版本、课程组合，学生/会话/方案组合外键。user/source 与 simulated 单独记录，demo 阶段禁止 verified |
| student_memory | 学生与 memory_id 组合，可空方案关联。fact、current_plan、simulation 必须有版本。支持三种状态与四种类别，模拟、Mock 和 simulation 类别禁止 confirmed |
| plan_versions | 学生、计划 ID、版本组合。学生/会话/方案组合外键。模拟状态须标记模拟，模拟数据不可被标记 confirmed |

`demo_tracks` 是受控合成方向字典。`demo_seed_runs` 在种子事务末尾记录完成，避免重复插入。课程历史、规则及计划按原行 ID 保留。切换后用新会话记录新版本，旧会话与记录仍在旧版本。Repository 不自动搬运旧课程或审核结论。

## 调用边界

`connect()` 从显式路径或 PATHPILOT_DB_PATH 打开文件，`connect(":memory:")` 创建独立测试库。每次开连接都实际验证外键开关，退出时关闭。所有写方法要求调用方进入 `transaction(db)`。一次事务可以写多个 Repository，异常统一回滚。数据库约束冲突转换为 ConflictError，未找到作用域资源为 ScopeError，其他数据库事务错误为 PersistenceError。错误应传播到事务边界。

迁移用 BEGIN IMMEDIATE 串行化编号检查与执行。逐条执行 SQL，将 DDL 和成功台账同一事务提交，并拒绝脚本自行提交或连接其他数据库。编号及名称重复按成功记录跳过，编号相同但名称不同报错。失败迁移可修正后重试。

| Repository | 接口与缺失返回 |
| --- | --- |
| CurriculumRepository | register_demo_track、add、find、add_rule、rules。find 未命中返回 None，规则操作要求已知五字段键 |
| StudentRepository | add、get、bind。get 缺失为 None。bind 要求期望版本与年级一致 |
| SessionRepository | add、get。始终按学生及会话匹配，缺失为 None |
| CourseRecordRepository | add、list。写入从当前所有者的指定会话取得版本，查询按学生和完整键，无记录返回空列表 |
| MemoryRepository | add、get。写入检查学生及版本，读取需要学生 ID 及相同作用域。省略方案时只读取未绑定方案的记忆 |
| PlanRepository | add、get。写入检查学生和会话方案版本，查询按学生、完整方案键及计划版本，缺失为 None |

```python
from backend.app.db.connection import connect
from backend.app.db.migration_runner import migrate
from backend.app.db.repository import CourseRecordRepository
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.db.transactions import transaction

with connect(":memory:") as db:
    migrate(db, demo=True)
    seed_demo(db)
    courses = CourseRecordRepository(db)
    with transaction(db):
        courses.add("sim-a", "sim-s1", "SIM-EXTRA", source="user", simulated=True)
    print([row["course_code"] for row in courses.list("sim-a", DEMO_KEYS[0])])
```

学生身份由上游可信调用方传入。当前 Repository 验证对象归属，生产认证和记忆/规划状态机仍待后续。

## 待组员2确认

| 项目 | 本轮合成假设与影响 | 后续替换 |
| --- | --- | --- |
| 官方方向字典 | none 代表 demo 无方向，未选择使用未绑定档案。字典外拒绝写入 | 替换 demo 字典，确认导入校验及真实编码映射 |
| 数据来源 | 目录全为模拟，模拟课可保留自填标签，verified 被拒绝 | 经正式数据契约确认后引入来源证据与数据核验机制 |
| 方案版本 | 同一业务 ID 多版本独立存储，记录指向创建时行 ID | 按确认后的版本发行及保留规则制定正式迁移 |
| 转专业适用性 | 仅保留历史，未认定旧课程可计入新方案 | 使用显式课程认定/复核记录，组员2和组员3确认后实施 |
