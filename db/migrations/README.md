# SQLite 迁移

`001_d01_baseline.sql` 建立迁移记录表，重复执行时保留首次记录。D01 测试仅通过 Python `sqlite3` 在内存数据库执行脚本。FastAPI 启动时不连接数据库。

| D02 拟建表 | 归属和约束 |
| --- | --- |
| curricula | 完整五字段方案键唯一，记录来源与覆盖状态 |
| students | student_id 主键，允许尚未绑定方案 |
| course_records | 归属学生及方案版本 |
| curriculum_rules | 归属方案版本，规则标识在版本内唯一 |
| student_memory | 归属学生，学业事实关联完整方案键，维护类别与生命周期 |
| chat_sessions | session_id 主键，关联学生，保留会话方案与修订版本 |
| plan_versions | 计划标识和版本组合唯一，关联学生及方案，模拟版本独立标记 |

业务迁移确定外键后，每个连接开启 `PRAGMA foreign_keys=ON`。迁移执行顺序按编号递增。
