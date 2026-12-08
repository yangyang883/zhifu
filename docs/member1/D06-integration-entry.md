# 集成阶段 · 真实 AI 调用入口与依赖说明

对应组员3 的集成任务第 1 项：「提供 e4eabb6 对应的真实 AI 调用入口及依赖配置」。

## 一、入口

| 层 | 位置 | 说明 |
| --- | --- | --- |
| 最薄入口（脚本） | `scripts/member1/real_qwen_probe.py` | 不依赖 pytest，直接跑；配置自检、dry-run、8 轮对话、异常联调 |
| 代码入口（库） | `IntentParser(mode="qwen", provider=QwenProvider(cfg))` | 后端集成时用它，不要复制脚本里的逻辑 |
| HTTP 层 | `ai/provider.py` | `POST {base_url}/chat/completions`，OpenAI 兼容 |
| 组装层 | `ai/prompts.build_messages()` | 唯一构造 messages 的函数，脚本与解析器共用 |

最小调用示例：

```python
from ai.provider import ProviderConfig, QwenProvider
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext

cfg = ProviderConfig.from_env()          # 自动读仓库根 .env
with QwenProvider(cfg) as provider:
    parser = IntentParser(mode="qwen", provider=provider)
    result = parser.parse("这周先别排早八", context)   # TurnContext 由后端组装
```

`mode="mock"` 与 `mode="qwen"` 走**同一套** `apply_resolution` 与 schema 校验，
差别只在「结构从哪来」。所以 mock 下通过的行为，真实模式下不该有语义偏差——这也正是
第 6 项真实验证要证明的事。

## 二、依赖配置

`requirements.txt` 新增 **`httpx>=0.28,<1`**。

此前它只写在 `requirements-dev.txt` 里，而 `ai/provider.py` 在**模块顶层** `import httpx`，
`ai/intent_parser.py` 又连带 import 它。所以按 `requirements.txt` 部署的环境里，
**连 mock 模式都会 `ImportError`**，不只是真实调用跑不起来。集成分支目前仍是旧版
`requirements.txt`（无 httpx），合并本分支后自动修复。

## 三、凭据

只放 `.env`（`.gitignore` 第 2 行已忽略），模板见仓库根 `.env.example`：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `QWEN_BASE_URL` | 是 | DashScope 兼容模式要带 `/v1`，provider 会拼 `/chat/completions` |
| `QWEN_MODEL` | 是 | 建议 `qwen-plus`（稳定支持 `response_format=json_object`） |
| `QWEN_API_KEY` | 是 | `sk-…`；`ai/provider.py` 的 `mask_secret()` 会掩掉所有落盘位置 |
| `QWEN_TIMEOUT` | 否 | 默认 30；异常联调会临时覆盖成 0.01 制造超时 |
| `QWEN_TEMPERATURE` | 否 | 默认 0，意图解析要确定性 |

`load_dotenv()` 从当前目录向上找 `.env`，**不覆盖已存在的系统环境变量**——所以 CI 里
用系统变量注入即可，不必造文件。

自检（不联网）：

```bash
python scripts/member1/real_qwen_probe.py --check
```

## 四、集成本轮修掉的两个接线缺口

这两处不是新增功能，是「真实模式下跑不通」的缺陷。

### 1. 真实调用没把上下文发给模型

`IntentParser._from_qwen` 原来只 `build_messages(text)`。模型看不到当前培养方案、生效偏好、
上一轮待澄清，于是：

- 「确认那条早八偏好」无从指认目标；
- 多轮局部修改退化成单轮。

mock 路径靠 `apply_resolution` 兜住了这些，真实路径没有这层兜底。现改为
`build_messages(text, context=render_turn_context(context))`。

### 2. `render_turn_context` 不渲染 `pending_memory`

后端把候选 ID 下发到 `TurnContext.pending_memory` 后，渲染器没输出这一行，模型只能编 ID。
现已补一行：

```
待确认记忆：memory_id=mem-abc12345，avoid_early_class=true（来源 user，scope=long_term）
```

配合 D5 的 `resolution` 第 6 步（只认上下文里的 ID、核对 key），「确认」才可能真的执行。

两条都有测试锁住：`tests/test_real_call_wiring.py`（6 项）。

## 五、8 轮真实对话脚本

`--turns` 默认跑全部 8 轮，覆盖组员3 关心的几件事：

| # | 输入 | 验证点 |
| --- | --- | --- |
| 1 | 我们专业大二下要修哪些课 | 查询类不产生变更 |
| 2 | 以后都尽量别给我排早八 | 长期偏好：只提案 + 待确认 |
| 3 | 这周先别排早八 | 本轮约束不得升长期 |
| 4 | 确认这条早八偏好 | 需 `pending_memory`；ID 取自第 2 轮真实产出 |
| 5 | 换成2025级数据科学 | 只给身份线索，目标由 Resolver 回填 |
| 6 | 我 DS201 挂了 | 学业事实候选 |
| 7 | 早八和周五都不行 | 两键歧义应转澄清 |
| 8 | 把那条早八偏好删掉 | 无 ID 必须澄清 |

第 4 轮的 `memory_id` 是脚本生成的（后端建库时由 `uuid5` 出，AI 侧无从得知），
但 **key/value 取自第 2 轮模型的真实输出**，不是预置记录。这一点在报告的 `note` 里写明。

落盘 `artifacts/member1-real-qwen/turns.jsonl`，每轮含：模型名、Prompt 版本与指纹、
`latency_ms`、脱敏 messages、脱敏响应、错误码。`report.md` 是汇总表。

## 六、异常联调

```bash
python scripts/member1/real_qwen_probe.py --errors
```

三个场景都是**真实 HTTP**，不是 mock 注入：

| 场景 | 构造方式 | 期望 |
| --- | --- | --- |
| 超时 | `timeout=0.01` | `E-QWEN-TIMEOUT` |
| 无效 Key | `api_key=sk-invalid-000000` | `E-QWEN-HTTP`（401） |
| 不存在的模型 | `model=no-such-model-xyz` | `E-QWEN-HTTP`（4xx） |

「输出非法」场景靠真实模型产生（例如不给 JSON 模式时的围栏输出），
`extract_json_object` 负责截取、`INVALID_JSON` 负责拒绝半成品——这条不造假注入，
否则证明不了真实链路的容错。

## 七、仍需组员3 配合

1. **`ChatContext` 加 `pending_memory` 可选键**（形状见 `D05-rulings.md` 第 B 条）。
   不加也能跑，但确认类语句只能一直澄清。
2. 第 2 项任务（生成→确认→召回→删除全链路）里，**记忆候选的 ID 由你建库时生成**，
   然后随上下文下发；AI 侧不会再自己造 ID。
