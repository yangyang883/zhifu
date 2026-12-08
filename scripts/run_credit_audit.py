"""CreditAudit 命令行样例：对指定培养方案执行一次学分审核并输出 RC4 JSON。

示例：
  python scripts/run_credit_audit.py --curriculum uibe-2025-080910T-none --all --practice-credits 28
  python scripts/run_credit_audit.py --curriculum uibe-2024-080910T-none --courses CMP330,BDT102 --practice-credits 28
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from backend.app.audit import audit_credit  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="CreditAudit 调用样例")
    ap.add_argument("--data", default=str(REPO / "data" / "curriculum_target.json"))
    ap.add_argument("--curriculum", required=True, help="curriculum_id")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="把该培养方案全部课程视为已完成")
    group.add_argument("--courses", help="逗号分隔的已完成课程代码")
    ap.add_argument("--practice-credits", type=float, default=None)
    ap.add_argument("--external-credits", type=float, default=0.0)
    ap.add_argument("--simulated", action="store_true")
    args = ap.parse_args()

    bundle = json.loads(Path(args.data).read_text(encoding="utf-8"))
    curriculum = next(
        (c for c in bundle["curricula"] if c["key"]["curriculum_id"] == args.curriculum), None
    )
    if curriculum is None:
        raise SystemExit(f"curriculum not found: {args.curriculum}")

    if args.all:
        codes = [c["code"] for c in curriculum["courses"]]
    else:
        codes = [c.strip() for c in args.courses.split(",") if c.strip()]

    result = audit_credit(
        curriculum,
        codes,
        practice_credits=args.practice_credits,
        external_credits=args.external_credits,
        simulated=args.simulated,
    )
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
