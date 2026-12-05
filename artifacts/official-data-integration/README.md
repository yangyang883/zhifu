# 正式资料接入证据

- 远程来源 main 经 ls-remote 核验为 c6e918b13664cbc208829839ad5c03077c6a7aeb，路径 data/curriculum-source/。实际引入资料的提交历史仍待 Git pack 成功接收。
- 接入开发分支为 codex/member3-official-data。remote-index.json 从固定 SHA 获取，登记 2024 级 22 项、2025 级 23 项。source-audit.json 记录可读缓存的实测页数、长度、哈希、缺失项及 PDF/文本比对状态。PDF 表格对齐和扫描内容需人工复核。
- 正式结构化输入仍待业务方交付。暂存导入器以合成输入验证。正式业务表、规则审核及规划没有正式数据激活。
- 原 D02 基线见 d02-baseline.txt。最新分支全量结果见 pytest.txt。RC2 的 8 个真实 HTTP 场景及 Schema 快照见 ../contracts-v3-rc2/。Vue 生产构建通过（Vite 6.4.6，10 个模块，546 ms）。
