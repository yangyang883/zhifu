# 测试账户与运行配置对齐（组员1 → 组员3）

目标：让两边的 `Arrearage` 差异变成可比较的事实，且**密钥不在群聊、不进入 Git**。

## 1. 自查（各自在本机跑，不要互传 Key）

```bash
python scripts/member1/qwen_env_doctor.py --live --json > my-env.json
```

输出结构（节选）：

```json
{
  "config": {
    "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "endpoint_shape_ok": true,
    "model": "qwen-plus",
    "api_key": {"present": true, "sha256_12": "57af1abce408", "length": 117, "looks_like_dashscope_key": true}
  },
  "problems": [],
  "live": {"status_code": 200, "class": "OK", "advice": "真实调用可用"}
}
```

`sha256_12` 是密钥指纹：能判断"是不是同一把 Key"，但不能反推密钥。

## 2. 比对

```bash
python scripts/member1/qwen_env_doctor.py --peer their-env.json
```

三种结论对应的动作：

| 比对结果 | 含义 | 动作 |
| --- | --- | --- |
| 指纹相同 + 一边 `ARREARAGE` | 同一把 Key，额度在某一环境被耗尽或未生效 | 充值/换资源包；确认两边 `base_url` 的业务空间一致 |
| 指纹不同 | 用的不是同一把 Key | 各自在本地 `.env` 填同一账户的 Key，**不要贴在群里** |
| `base_url` 或 `model` 不一致 | 端点区域/模型不同 | 统一为 `…/compatible-mode/v1` + `qwen-plus` |

## 3. 配置怎么传

- 只传**变量名和取值**（`QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_TIMEOUT=30`、`QWEN_TEMPERATURE=0`），
  不传 `QWEN_API_KEY` 的值；
- 每人在仓库根放自己的 `.env`（`.gitignore` 已忽略，模板见 `.env.example`），
  `ai/provider.py::load_dotenv()` 只补位**未设置**的变量，系统环境变量优先；
- 群里只贴 `d09-env-doctor.json`（无密钥）或它的 `sha256_12`。

## 4. 业务侧变量（只影响联调，不影响模型连通性）

```
PATHPILOT_DEV_DB=<本地 sqlite 路径>
PATHPILOT_DEV_TOKEN=<32 字节以上的开发令牌，本地随机生成>
PATHPILOT_IDENTITY_MODE=isolated-dev
PATHPILOT_AI_MODE=qwen
PATHPILOT_AGENT_PROTOCOL=native   # 正式产品默认；json 仅作兼容对照
```

## 5. `Arrearage` 的两类常见误判

1. **真欠费**：`400` + 正文含 `Arrearage` / `insufficient_quota`，与代码无关，充额度即可；
2. **`response_format=json_object` 被误判**：`400` 且正文提示 JSON 模式要求 system prompt 含 "json"。
   这类在 `classify()` 里归为 `JSON_MODE`，不是欠费——本机真实调用正常，D07 已澄清过一次。

若 doctor 报 `NETWORK`：先查代理（本项目此前遇到过 `CONNECT tunnel failed, response 502`），
它会让任何账户都表现为"不可用"。
