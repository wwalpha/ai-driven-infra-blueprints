"""Terraform placement, composition, lexical safety and scoped regression fixtures."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from support.it_case_receipt import it_case
from support.validator import project as project
from support.validator import write as write
from utils.project_targets import effective_environment, load_target_directory
from validation.terraform import module_directory, root_directory


@it_case
def check_cli():
    terraform = shutil.which("terraform")

    if not terraform:
        raise RuntimeError(
            "Terraform CLI unavailable: integration verification did not run"
        )
    if terraform:
        with project() as root, tempfile.TemporaryDirectory() as data:
            # One shared Module receives a naming input from each independently selected Root.
            account = "123456789012"
            common = dict(
                awsAccountId=account, awsRegion="ap-northeast-1", iacEngine="terraform"
            )
            targets = [
                dict(common, environment="dev"),
                dict(common, environment="stg", envAlias="stage"),
            ]
            write(
                root / "project.json",
                json.dumps(dict(projectName="test", targets=targets)) + "\n",
            )
            module = module_directory(root, account) / "example"
            module.mkdir(parents=True)
            write(module / "variables.tf", 'variable "value" { type = string }\n')
            write(
                module / "main.tf",
                'resource "terraform_data" "example" { input = var.value }\n',
            )
            for env, expected in (("dev", "dev"), ("stg", "stage")):
                target = load_target_directory(root, env, account, include_naming=True)
                directory = root_directory(root, (target["environment"], account))
                assert directory == root / f"infra/{account}/terraform/{env}"
                directory.mkdir(parents=True)
                write(
                    directory / "main.tf",
                    'module "application" {\n  source = "../modules/example"\n  value = var.value\n}\nvariable "value" { type = string }\n',
                )
                value = effective_environment(target)
                write(directory / "terraform.tfvars", f'value = "{value}"\n')
                for args in (
                    ["fmt"],
                    ["fmt", "-check"],
                    ["init", "-backend=false", "-input=false"],
                    ["validate"],
                    ["console"],
                ):
                    result = subprocess.run(
                        [terraform, *args],
                        cwd=directory,
                        input="var.value\n" if args == ["console"] else None,
                        capture_output=True,
                        text=True,
                        env={
                            **os.environ,
                            "TF_DATA_DIR": str(Path(data) / env),
                            "CHECKPOINT_DISABLE": "1",
                        },
                    )
                    assert result.returncode == 0, result.stdout + result.stderr
                    if args == ["console"]:
                        assert json.loads(result.stdout) == expected
            result = subprocess.run(
                [terraform, "fmt", "-check", "-recursive", str(root)],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0, result.stdout + result.stderr
