# system-v1 集成清单

| 来源 | 已核对提交 |
| --- | --- |
| 组员 1 AI D05 | e4eabb69838856250ef95d7767bc303652f53b12 |
| 组员 2 官方资料及字典 | 25f5185ce9d8d30595cbc452b2bdaa233cdfd9e3 |
| 组员 2 Phase 1 先修提取 | 11872a91943541a1bf6fa5642ea7d5b6d17412d9 |
| 组员 3 D05 | 9236f3050e115c285acfbff03489b8729987d22d |
| 组员 4 规划 | c08a503bcb6891d6508be5d9cf35b0143fbcc238 |
| 组员 5 前端 | 745207434b88cf819ca35efb617a1748d63f62da |
| RC4 标签目标 | d0a0d4f4df621ac7dc316fc961d460660d08c86b |

以 D05 为第一父链。官方资料及先修合并 2efa3e7，AI 合并 c9ee47a，前端合并 14abaca，规划合并 5510080。保留 D05 的 ChatContextBuilder，规划适配继续保留未提及先修的处理和目录证据降级。导入适配提交 4155df5，D05 重复记忆提案修复 56ee4c2。

在 Windows 的 Python 3.13 虚拟环境中使用 requirements-dev.txt 和 constraints-contracts.txt。具体版本见 artifacts/system-v1/environment.txt。

需要回退时，在集成分支按逆序执行 git revert。回退合并提交使用 git revert -m 1 并重新运行对应测试。可引用 D05 原提交复现合并前状态。


## 业务入口阶段记录

隔离开发身份及实际编排入口见 [业务 API 联调说明](system-v1-api-handoff.md)。锁定依赖继续使用 constraints-contracts.txt，RC4 标签保持原 SHA。
