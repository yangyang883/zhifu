"""测试路径配置（ISSUE-07）：将仓库根目录加入模块搜索路径，支持从任意目录运行规划测试。"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
