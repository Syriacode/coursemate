import importlib.util
from pathlib import Path

# infra/ is not a Python package, so load the file by its path
_path = Path(__file__).parents[1] / "infra" / "check_plan.py"
_spec = importlib.util.spec_from_file_location("check_plan", _path)
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)

MY_IP = "203.0.113.7/32"


def resource(address, after, actions=("create",)):
    return {
        "address": address,
        "type": address.split(".")[0],
        "change": {"actions": list(actions), "after": after},
    }


def firewall(name, port, cidrs=(), groups=()):
    rule = {
        "protocol": "tcp",
        "from_port": port,
        "to_port": port,
        "cidr_blocks": list(cidrs),
        "security_groups": list(groups),
    }
    return resource(f"aws_security_group.{name}", {"ingress": [rule]})


def good_plan(**changes):
    """A safe plan; pass app=, db=, database= or budget= to replace one resource."""
    parts = {
        "app": firewall("app", 8000, cidrs=[MY_IP]),
        "db": firewall("db", 5432, groups=["sg-app"]),
        "database": resource("aws_db_instance.db", {"publicly_accessible": False}),
        "budget": resource("aws_budgets_budget.monthly", {"limit_amount": "5"}),
    }
    parts.update(changes)
    return {"resource_changes": [part for part in parts.values() if part is not None]}


def test_good_plan_passes():
    assert policy.check_plan(good_plan()) == []
    # a resource that is being deleted is not judged
    gone = resource("aws_db_instance.old", None, actions=["delete"])
    assert policy.check_plan(good_plan(extra=gone)) == []


def test_postgres_open_to_an_address_range_fails():
    plan = good_plan(db=firewall("db", 5432, cidrs=[MY_IP]))

    assert policy.check_plan(plan) == [
        "aws_security_group.db: Postgres is open to an address range"
    ]


def test_anything_open_to_the_internet_fails():
    plan = good_plan(app=firewall("app", 8000, cidrs=["0.0.0.0/0"]))
    assert policy.check_plan(plan) == [
        "aws_security_group.app: ingress is open to the whole internet"
    ]

    # the same hole written as a separate rule resource
    rule = resource(
        "aws_vpc_security_group_ingress_rule.web",
        {"ip_protocol": "tcp", "from_port": 8000, "to_port": 8000, "cidr_ipv4": "0.0.0.0/0"},
    )
    assert policy.check_plan(good_plan(extra=rule)) == [
        "aws_vpc_security_group_ingress_rule.web: ingress is open to the whole internet"
    ]


def test_public_database_fails():
    plan = good_plan(database=resource("aws_db_instance.db", {"publicly_accessible": True}))

    assert policy.check_plan(plan) == ["aws_db_instance.db: the database is publicly accessible"]


def test_missing_or_large_budget_fails():
    assert policy.check_plan(good_plan(budget=None)) == [
        "no aws_budgets_budget: every deploy needs a cost alarm"
    ]

    large = resource("aws_budgets_budget.monthly", {"limit_amount": "50"})
    assert policy.check_plan(good_plan(budget=large)) == [
        "aws_budgets_budget.monthly: budget is above $10"
    ]
