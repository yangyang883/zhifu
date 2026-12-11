"""用历史真实模型输出回放课程代码接地闸门（组员1）。

不调模型，只读 `artifacts/member1-agent-model/qwen-evidence.json` 里 qwen-plus 的真实
`direct` 回答，跑一遍 `ai.grounding.ground_answer`，留下"闸门开/关"的逐字对照。
这样证据是同一段真实模型输出，不是构造样本。

    python scripts/member1/grounding_replay.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ai.grounding import course_codes, ground_answer  # noqa: E402

SOURCE = Path("artifacts/member1-agent-model/qwen-evidence.json")
TARGET = Path("artifacts/member1-agent-model/grounding-replay.json")


def main() -> int:
    evidence = json.loads(SOURCE.read_text(encoding="utf-8"))
    cases = [item for item in evidence["evidence_allowlist_run"]
             if item.get("case") == "direct" and item.get("answer")]
    if not cases:
        print("no direct answer in", SOURCE)
        return 1

    rows = []
    for item in cases:
        answer = item["answer"]
        # 直答用例没有调用任何工具，授权集合为空——只有用户原话里的代码才算数。
        result = ground_answer(answer, allowed_codes=course_codes(""))
        rows.append({
            "provider_response_id": item.get("provider_response_id"),
            "latency_ms": item.get("latency_ms"),
            "evidence_ids": item.get("evidence_ids"),
            "raw_codes": sorted(course_codes(answer)),
            "dropped_codes": list(result.dropped_codes),
            "withheld_blocks": result.withheld_blocks,
            "raw": answer,
            "grounded": result.text,
        })

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps({
        "source": str(SOURCE), "model": evidence.get("provider"), "rule": "course code must be in this turn's evidence",
        "cases": rows,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    for row in rows:
        print("---", row["provider_response_id"])
        print("raw codes   :", row["raw_codes"])
        print("dropped     :", row["dropped_codes"], "blocks:", row["withheld_blocks"])
        print("raw tail    :", row["raw"][-160:].replace("\n", " / "))
        print("grounded tail:", row["grounded"][-160:].replace("\n", " / "))
    print("saved:", TARGET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
