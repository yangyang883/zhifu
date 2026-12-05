"""PathPilot AI 意图层（组员1）。

模块划分：
- `ai.errors`        错误码字典（抽取自 AlgoVerse，按学业规划域扩展）
- `ai.provider`      Qwen 兼容 API Provider（抽取自 AlgoVerse，接口不变）
- `ai.intent_schema` intent-v1 意图契约（本体，含双届身份与切换澄清）
- `ai.prompts`       版本化意图 Prompt（D2：四类操作 + 三条澄清，内容指纹可复验）
- `ai.cross_major`   跨专业/跨届课程代码禁令（提示词与校验器共用同一段规则）
- `ai.adapters`      到 `backend/app/contracts/v3.py` 的单向投影

约定：本包不写数据库、不改公共契约、不调用规划与规则引擎。
"""

AI_PACKAGE_VERSION = "pathpilot-ai-0.1.0"
