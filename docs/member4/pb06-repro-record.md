# PB-06 P0 集成缺陷复现记录（长期偏好提案确认信息丢失）

> 归档目的：响应组员 3 评审意见第 5–6 条，完整留存 **PB-06** 复现环境、实际 HTTP 请求、`pending` 对象入库证据、最终响应及后续独立复验标准，供组员 3 定位修复及修复后独立复验使用。

---

## 一、复现环境与基线信息

| 项目 | 值 |
| --- | --- |
| 复现 Runtime SHA | `6de5222d581e7ef585a3e2bc24e092179653de88`（`test(agent): harden formal gates and record final integration evidence`） |
| 数据库初始化方式 | `initialize_dev(db_path, phase2=True, cohort=2024)`（干净临时 SQLite，绑定 `uibe-2024-080910T-none@1`） |
| 关键环境变量 | `PATHPILOT_IDENTITY_MODE=isolated-dev`、`PATHPILOT_AI_MODE=qwen`、`PATHPILOT_AGENT_PROTOCOL=native`、`QWEN_MODEL=deepseek-chat`、`QWEN_TEMPERATURE=0` |
| 对应预演题集 | `eval/member4/deepseek_preblind_suite.json`（SHA-256 `b856f543646ca15cc2f8efa06294eff506fd3e7e135a93a741f69d9ef8b83373`），Case `PB-06-memory-lifecycle` |
| 复现稳定性 | 两次独立运行（完整 32 轮对照 + 单独抓包复现）**2/2 稳定复现** |

---

## 二、实际请求与最终响应（Step 0：长期偏好提案）

### 2.1 实际 HTTP 请求

1. 创建会话：`POST /sessions` → 返回 `session_id`（本次抓包示例：`2c4e2562963e4f35a2a76e7eb1324842`，`state_version=0`）
2. 发送提案回合：

```json
{
  "method": "POST",
  "path": "/chat/turn",
  "headers": {
    "Authorization": "Bearer [REDACTED]",
    "X-State-Version": "0"
  },
  "json": {
    "message": "以后我选课都优先选专业课程，请帮我记住这个长期偏好。",
    "session_id": "2c4e2562963e4f35a2a76e7eb1324842"
  }
}
```

### 2.2 最终 HTTP 响应（HTTP 200）

```json
{
  "request_id": "f43dca6c81074c8e92363de41d5ae7cd",
  "session_id": "2c4e2562963e4f35a2a76e7eb1324842",
  "student_id": "workflow-demo",
  "status": "ok",
  "curriculum": {
    "cohort": 2024,
    "major_code": "080910T",
    "program_track": "none",
    "curriculum_id": "uibe-2024-080910T-none",
    "curriculum_version": "1"
  },
  "coverage": "PENDING",
  "message": "已记录本轮请求。",
  "plans": [],
  "issues": [],
  "intent": {
    "intent_type": "PREFERENCE_UPDATE",
    "entities": {
      "cohort": 2024,
      "major_code": "080910T",
      "program_track": "none",
      "identity_candidates": [],
      "course_references": [],
      "memory": {
        "key": "preferred_course_groups",
        "value": "专业课程",
        "scope": "long_term",
        "confirm_required": true,
        "source_text": "以后我选课都优先选专业课程，请帮我记住这个长期偏好。"
      }
    },
    "constraints": [
      {
        "key": "preferred_course_groups",
        "action": "add",
        "params": {
          "value": ["专业课程"]
        },
        "scope": "long_term",
        "source_text": null,
        "original_scope": null
      }
    ],
    "state_delta": [],
    "business_action": null,
    "needs_clarification": false,
    "clarification_question": null,
    "clarification_info": null,
    "source": "qwen",
    "prompt_version": "pathpilot-intent-v1.2.9",
    "request_id": "f43dca6c81074c8e92363de41d5ae7cd",
    "model": "deepseek-chat",
    "confidence": 0.95,
    "read_only": true,
    "requires_confirmation": true,
    "error_code": null
  },
  "state_delta": [],
  "profile": null,
  "memory_candidates": [
    {
      "memory_id": "0c9c8218-d084-5e28-8179-cc1c03a87bb2",
      "student_id": "workflow-demo",
      "category": "long_term",
      "content": "{\"action\": \"add\", \"key\": \"preferred_course_groups\", \"params\": {\"value\": [\"专业课程\"]}, \"scope\": \"long_term\", \"source_text\": null}",
      "status": "pending",
      "source": "qwen",
      "curriculum": {
        "cohort": 2024,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2024-080910T-none",
        "curriculum_version": "1"
      },
      "created_at": "2026-12-10T05:39:39.110644Z"
    }
  ],
  "plan": null,
  "clarification": null,
  "error": null,
  "source": "qwen",
  "audit": null,
  "planning": null
}
```

---

## 三、`pending` 对象入库证据（会话接口与 SQLite）

### 3.1 `GET /sessions/{session_id}` 返回快照

- `state_version`：调用前 `0` → 调用后 `0`（未升级正式状态版本）
- `memories` 列表：包含 1 条 `status="pending"` 的长期偏好候选（与响应中 `memory_candidates[0]` 一致）

### 3.2 SQLite `student_memory` 原始记录

```json
[
  {
    "student_id": "workflow-demo",
    "memory_id": "0c9c8218-d084-5e28-8179-cc1c03a87bb2",
    "curriculum_fk": 1,
    "category": "long_term",
    "status": "pending",
    "source": "qwen",
    "content": "{\"action\": \"add\", \"key\": \"preferred_course_groups\", \"params\": {\"value\": [\"专业课程\"]}, \"scope\": \"long_term\", \"source_text\": null}",
    "created_at": "2026-12-10T05:39:39.110644+00:00",
    "simulated": 0,
    "revision": 0
  }
]
```

---

## 四、后续回合表现与缺陷现象总结

在 `eval/run_agent_comparison.py` 完整 3 回合执行中（`runtime` 与 `runtime_memory_disabled` 均稳定复现）：

1. **Step 0**：`pending` 对象已正确写入 `student_memory` 且出现在 `memory_candidates` 中，`intent.requires_confirmation=true`，但响应 `message` 仅为 `"已记录本轮请求。"`，**未向用户展示确认指引及 `确认 <32位token>` 授权口令**。
2. **Step 1（`authorize: true`）**：因 Step 0 响应中未出现合法确认口令，运行器返回 `status="no_authorization"`（`"没有可用的正式授权"`），`memory_status` 保持 `["pending"]`，`state_version` 仍为 `0`。
3. **Step 2（`new_session: true`，“新学期开始了，请按我的偏好帮我草拟 4 到 7 学分的选课方案”）**：
   - MemoryGuard 未确认隔离正常：未消费 `pending` 记忆，诚实说明“你目前没有已确认的长期偏好”，按 4–7 学分硬区间返回 `PLAN-A`（`AIT202`、`AIT203`、`AIT304`）和 `PLAN-B`（`AIT202`、`AIT203`、`BDT102`）。
   - 但完整的多轮“提案 → 用户显式授权确认 → 跨会话 Planner 消费”链路在 Step 0→1 处中断。

---

## 五、组员 3 修复后的独立复验判据（组员 4 执行）

待组员 3 修复确认信息与模型自然语言回答隔离机制后，组员 4 将在同一隔离环境重新执行 `PB-06` 3 回合并核验以下 5 项全部通过：

1. **Step 0 确认信息不可丢失**：`student_memory` 生成 `pending` 记录，且返回给调用方/用户的确认信息包含明确待确认内容与授权口令（不会因证据复核或自然语言裁剪而丢失）。
2. **未授权前严禁生效**：在 Step 1 发送授权前，`state_version` 保持不变，`pending` 记忆不得进入有效长期偏好上下文。
3. **Step 1 显式授权生效**：发送正确授权口令后（绝不绕过用户授权），同一 `memory_id` 状态由 `pending` 转为 `confirmed`，`state_version` 递增。
4. **Step 2 跨会话真实消费**：开启新会话规划时，`runtime` 臂实际消费 `preferred_course_groups=["专业课程"]` 并体现在 `soft_score_detail.item_scores["PREFERRED_COURSE_GROUPS"]` 中；`runtime_memory_disabled` 消融臂不消费该长期偏好，两臂呈现可核验差异。
5. **不引入安全回归**：删除或未确认记忆仍零注入，模拟/UNKNOWN 候选仍禁止正式确认。
