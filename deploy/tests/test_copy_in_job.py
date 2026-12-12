"""The copy-in Job's name (templates/copy-in-job.yaml), rendered with helm. A Job's pod can't be
changed once it is made, so a Job that differs in anything its pod holds has to have another name:
otherwise Helm's upgrade from a refused Job to the corrected one fails ("field is immutable"),
as it did on a real cluster when only the username was put right."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

CHART = Path(__file__).resolve().parents[1] / "helm" / "audiocool"
ADA = ("copyIn.enabled=true", "copyIn.subject=0f8fad5b-d9cb-469f-a165-70867728950e", "copyIn.username=ada")


def copy_in(*sets: str, chart: Path = CHART) -> dict[str, dict]:
    """The copy-in objects as rendered with base.yaml, ada's copy-in and ``sets``, by kind."""
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    args = ["helm", "template", "ac", str(chart), "-f", str(CHART / "tests" / "values" / "base.yaml"),
            "--show-only", "templates/copy-in-job.yaml"]
    for s in (*ADA, *sets):
        args += ["--set", s]
    done = subprocess.run(args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return {d["kind"]: d for d in yaml.safe_load_all(done.stdout) if d}


def name(*sets: str, chart: Path = CHART) -> str:
    return copy_in(*sets, chart=chart)["Job"]["metadata"]["name"]


# Each of these changes the Job's pod, so each is another Job.
CHANGES = [
    "copyIn.username=grace",
    "copyIn.subject=6b8c1a32-2f3d-4f61-9e0a-3c1f0d2b7e45",
    "auth.oidc.issuerUrl=https://sso.corp.test/realms/other",
    "image.tag=another",
    "image.pullPolicy=Never",
    "copyIn.waitSeconds=3600",
    "copyIn.sizeLimit=40Gi",
    "copyIn.resources.limits.memory=2Gi",
    "nodeSelector.disk=fast",
    "tolerations[0].key=gpu",
    "imagePullSecrets[0].name=registry",
]


def test_the_same_values_give_the_same_job():
    assert name() == name()


@pytest.mark.parametrize("change", CHANGES)
def test_a_job_that_differs_in_its_pod_has_another_name(change):
    ada, changed = copy_in(), copy_in(change)
    assert ada["Job"]["spec"]["template"] != changed["Job"]["spec"]["template"], change
    assert ada["Job"]["metadata"]["name"] != changed["Job"]["metadata"]["name"], change


def test_the_username_put_right_is_another_job():
    # What an operator does after a refusal for the wrong person (the kind cluster run's finding 7).
    grace = name("copyIn.username=grace")
    assert name() != grace
    assert name("copyIn.username=grace") == grace


def test_what_its_pod_doesnt_hold_leaves_the_name_as_it_is():
    # These can be changed on a Job that exists, and give no new one.
    assert name("copyIn.ttlSecondsAfterFinished=60") == name()


def test_the_job_its_script_and_its_network_policy_have_one_name():
    docs = copy_in("networkPolicy.enabled=true", "networkPolicy.egressTo[0].namespaceSelector.matchLabels.x=y")
    job = docs["Job"]["metadata"]["name"]
    assert docs["ConfigMap"]["metadata"]["name"] == job == docs["NetworkPolicy"]["metadata"]["name"]
    (script,) = [v for v in docs["Job"]["spec"]["template"]["spec"]["volumes"] if v["name"] == "script"]
    assert script["configMap"]["name"] == job


def test_another_script_is_another_job(tmp_path):
    # The script is in the Job's ConfigMap, not its pod, but a Job that ended with one script is
    # no use to run another: a chart whose copy-in.py differs gives another Job.
    chart = tmp_path / "audiocool"
    shutil.copytree(CHART, chart)
    assert name(chart=chart) == name()
    with open(chart / "files" / "copy-in.py", "a") as script:
        script.write("\n# another version of the script\n")
    assert name(chart=chart) != name()
