"""Policy check for a Terraform plan: refuse unsafe infrastructure before it is applied.

Usage: terraform show -json tfplan > plan.json && py check_plan.py plan.json
"""

import json
import sys
from pathlib import Path

DB_PORT = 5432
MAX_BUDGET_USD = 10
ANYWHERE = {"0.0.0.0/0", "::/0"}

# the three ways Terraform can describe a rule name their address ranges differently
SOURCE_KEYS = (
    "cidr_blocks",
    "ipv6_cidr_blocks",
    "prefix_list_ids",
    "cidr_ipv4",
    "cidr_ipv6",
    "prefix_list_id",
)


def _ingress_rules(change: dict) -> list[tuple[dict, dict]]:
    """The incoming rules of one resource, each with its "known after apply" markers."""
    kind = change["type"]
    after = change["change"].get("after") or {}
    unknown = change["change"].get("after_unknown") or {}
    if kind == "aws_vpc_security_group_ingress_rule":
        return [(after, unknown)]
    if kind == "aws_security_group_rule" and after.get("type") == "ingress":
        return [(after, unknown)]
    if kind != "aws_security_group":
        return []
    if unknown.get("ingress") is True:  # the whole list is unknown
        return [({}, {"cidr_blocks": True})]
    rules = after.get("ingress") or []
    markers = unknown.get("ingress") or [{}] * len(rules)
    return list(zip(rules, markers, strict=False))


def _sources(rule: dict) -> list[str]:
    """Every address range or prefix list the rule lets in."""
    found = []
    for key in SOURCE_KEYS:
        value = rule.get(key)
        if value:
            found.extend(value if isinstance(value, list) else [value])
    return found


def _is_unknown(markers: dict) -> bool:
    for key in SOURCE_KEYS:
        value = markers.get(key)
        if value is True or (isinstance(value, list) and True in value):
            return True
    return False


def _covers_db_port(rule: dict) -> bool:
    protocol = str(rule.get("protocol") or rule.get("ip_protocol") or "")
    if protocol == "-1":  # every protocol, every port
        return True
    low, high = rule.get("from_port"), rule.get("to_port")
    if low is None or high is None:
        return True  # can't tell, so assume it does
    return low <= DB_PORT <= high


def check_plan(plan: dict) -> list[str]:
    """The problems in a plan (the parsed `terraform show -json` output). Empty means it passes."""
    problems = []
    budgets = 0
    for change in plan.get("resource_changes", []):
        if change["change"]["actions"] == ["delete"]:
            continue  # going away, so it can't be unsafe afterwards
        address = change["address"]
        after = change["change"].get("after") or {}

        for rule, markers in _ingress_rules(change):
            sources = _sources(rule)
            if _is_unknown(markers):
                problems.append(f"{address}: ingress source is not known until apply")
            elif ANYWHERE.intersection(sources):
                problems.append(f"{address}: ingress is open to the whole internet")
            elif sources and _covers_db_port(rule):
                problems.append(f"{address}: Postgres is open to an address range")

        if change["type"] == "aws_db_instance" and after.get("publicly_accessible"):
            problems.append(f"{address}: the database is publicly accessible")

        if change["type"] == "aws_budgets_budget":
            budgets += 1
            limit = float(after.get("limit_amount") or "inf")
            if limit > MAX_BUDGET_USD:
                problems.append(f"{address}: budget is above ${MAX_BUDGET_USD}")

    if budgets == 0:
        problems.append("no aws_budgets_budget: every deploy needs a cost alarm")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: py check_plan.py plan.json", file=sys.stderr)
        return 2
    # utf-8-sig also reads a file that starts with a byte-order mark
    problems = check_plan(json.loads(Path(argv[0]).read_text(encoding="utf-8-sig")))
    for problem in problems:
        print(f"POLICY FAILED: {problem}")
    if problems:
        return 1
    print("policy ok: no open database, nothing open to the internet, budget alarm present")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
