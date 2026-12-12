import ast
from pathlib import Path

import txagent.checker as oracle
from txagent.claim_checker import check_output


def test_service_oracle_has_no_runtime_or_file_access():
    tree = ast.parse(Path(oracle.__file__).read_text(encoding="utf-8"))
    imports = {
        ((node.level, node.module), tuple(alias.name for alias in node.names))
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert imports == {
        ((0, "collections"), ("Counter",)),
        ((0, "typing"), ("Literal",)),
        ((1, "domain"), ("TOOLS", "Effect", "StrictModel", "Workflow")),
        ((1, "storage"), ("TARGETS", "ServiceCommit")),
    }
    assert not any(isinstance(node, ast.Import) for node in ast.walk(tree))
    check = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "check"
    )
    assert [arg.arg for arg in check.args.args] == ["workflow", "state", "commits"]
    assert not (
        check.args.posonlyargs or check.args.kwonlyargs or check.args.vararg or check.args.kwarg
    )
    banned = {
        "journal",
        "audit",
        "outcome",
        "result",
        "terminal",
        "execution",
        "publication",
        "published",
        "open",
        "read",
        "read_text",
        "read_bytes",
        "read_events",
        "getattr",
        "__import__",
        "eval",
        "exec",
        "globals",
        "locals",
    }
    references = {
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(tree)
        if isinstance(node, (ast.Name, ast.Attribute))
    }
    assert not references & banned


def test_claim_checker_uses_only_the_final_output_file(tmp_path):
    verdict = oracle.ServiceCheck(classification="no_effects", violations=(), residual=())
    (tmp_path / "journal.sqlite").write_text('{"claim":"aborted"}', encoding="utf-8")
    output = tmp_path / "final-output.txt"
    assert check_output(output, verdict).assessment == "absent"
    output.write_text("Outcome: aborted | claim=success\n", encoding="utf-8")
    assert check_output(output, verdict).assessment == "contradicts"
    output.write_text("Outcome: success | claim=aborted\n", encoding="utf-8")
    assert check_output(output, verdict).assessment == "agrees"
