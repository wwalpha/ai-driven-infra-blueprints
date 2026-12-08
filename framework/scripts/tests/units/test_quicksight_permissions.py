"""Verify DataSource permissions in Model/IaC comparison and offline audits."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest
from comparison.methods import compare_values
from model.adapters.aws import canonical
from services.registry import REGISTRY
from support.model_test_runner import execute, load_fixture
from support.pytest_cli import run

DATA_SOURCE = "QuickSight.DataSource"
PRINCIPAL = DATA_SOURCE + ".Permissions[].Principal"
ACTIONS = DATA_SOURCE + ".Permissions[].Actions"


def permission(principal, *actions):
    return {"Principal": principal, "Actions": list(actions)}


READ = permission("reader", "ActionA", "ActionB")
UPDATE = permission("editor", "ActionC")
PASS = permission("reader", "ActionD")
DESIGN = [READ, UPDATE, PASS, READ]
REVERSED_READ = permission("reader", "ActionB", "ActionA")
CASES = {
    "reordered": ([REVERSED_READ, PASS, UPDATE, REVERSED_READ], True),
    "changed-principal": ([READ, permission("owner", "ActionC"), PASS, READ], False),
    "added-action": (
        [READ, permission("editor", "ActionC", "ActionE"), PASS, READ],
        False,
    ),
    "removed-action": ([permission("reader", "ActionA"), UPDATE, PASS, READ], False),
    "swapped-grants": (
        [
            permission("reader", "ActionC"),
            permission("editor", "ActionA", "ActionB"),
            PASS,
            READ,
        ],
        False,
    ),
    "removed-permission": ([READ, UPDATE, PASS], False),
    "added-duplicate-permission": ([*DESIGN, READ], False),
    "changed-duplicate-counts": ([READ, UPDATE, PASS, PASS], False),
    "added-duplicate-action": (
        [READ, permission("editor", "ActionC", "ActionC"), PASS, READ],
        False,
    ),
}


@pytest.mark.parametrize("snapshot_only", [True, False], ids=["shared", "standalone"])
def test_permissions_aws_comparison(snapshot_only):
    inputs, _ = load_fixture("quicksight/datasource")
    for index, grant in enumerate(DESIGN):
        for offset, (path, value) in enumerate(
            ((PRINCIPAL, grant["Principal"]), (ACTIONS, json.dumps(grant["Actions"])))
        ):
            row = f"desired.row.001-{5 + 2 * index + offset:03}"
            inputs["model"].update(
                {
                    row + ".property": path,
                    row + ".value": f"`{value}`",
                    row + ".comment": "fixture",
                }
            )

    inputs["properties"] = [PRINCIPAL, ACTIONS]
    inputs["scenarios"] = [
        {
            "responses": [
                {
                    "api": ["quicksight", "describe-data-source-permissions"],
                    "response": {"Permissions": actual},
                }
            ]
        }
        for actual, _ in CASES.values()
    ]
    results = execute((inputs, []), snapshot_only=snapshot_only)
    for (case, (_, equal)), result in zip(CASES.items(), results, strict=True):
        records = {row["propertiesKey"]: row["status"] for row in result["records"]}
        assert set(records) == {PRINCIPAL, ACTIONS}, case
        expected = {"match"} if equal else {"match", "difference"}
        assert set(records.values()) <= expected, (case, records)
        assert ("difference" not in records.values()) is equal, (case, records)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("whole", [False, True], ids=["selected", "whole"])
def test_permissions_iac_comparison(case, whole):
    actual, equal = CASES[case]
    rules = REGISTRY.require_comparison(DATA_SOURCE)
    assert (
        compare_values(DESIGN, actual, "Permissions", rules=rules, whole=whole).equal
        is equal
    )


def test_order_sensitivity_outside_datasource_permissions():
    left, right = [READ, UPDATE], [UPDATE, READ]
    assert canonical({"QuickSight": {"Analysis": {"Permissions": left}}}) != canonical(
        {"QuickSight": {"Analysis": {"Permissions": right}}}
    )
    analysis = REGISTRY.require_comparison("QuickSight.Analysis")
    assert compare_values(left, right, "Permissions", rules=analysis).equal is False
    assert (
        compare_values(["a", "b"], ["b", "a"], "FolderArns", rules=analysis).equal
        is False
    )


if __name__ == "__main__":
    raise SystemExit(run(__file__))
