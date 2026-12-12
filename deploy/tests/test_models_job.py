"""The models Job's name (templates/models-job.yaml), rendered with helm. A Job's pod can't be
changed once it is made, and the chart keeps a finished models Job for a day
(models.fill.ttlSecondsAfterFinished), so an upgrade that changes anything its pod holds has to
name another Job: otherwise Helm's upgrade fails ("field is immutable"), as it did on the GPU kind
cluster when only the image was new."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

CHART = Path(__file__).resolve().parents[1] / "helm" / "audiocool"


def job(*sets: str) -> dict:
    """The models Job as rendered with base.yaml and ``sets``."""
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    args = ["helm", "template", "ac", str(CHART), "-f", str(CHART / "tests" / "values" / "base.yaml"),
            "--show-only", "templates/models-job.yaml"]
    for s in sets:
        args += ["--set", s]
    done = subprocess.run(args, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    (out,) = [d for d in yaml.safe_load_all(done.stdout) if d]
    return out


def name(*sets: str) -> str:
    return job(*sets)["metadata"]["name"]


# Each of these changes the Job's pod, so each is another Job.
CHANGES = [
    "image.tag=another",
    "image.repository=registry.corp.test/audiocool-desktop",
    "image.pullPolicy=Never",
    "imagePullSecrets[0].name=registry",
    "models.parts={text-reader}",
    "models.speech[0].revision=7c35754d166cca382ad1e53e68b01e7c575f3a1d",
    "models.fill.source=bundle",
    "models.fill.hfEndpoint=https://hf-mirror.corp.test",
    "models.fill.resources.limits.memory=8Gi",
    "nodeSelector.disk=fast",
    "tolerations[0].key=gpu",
]


def test_the_same_values_give_the_same_job():
    assert name() == name()


@pytest.mark.parametrize("change", CHANGES)
def test_a_job_that_differs_in_its_pod_has_another_name(change):
    base, changed = job(), job(change)
    assert base["spec"]["template"] != changed["spec"]["template"], change
    assert base["metadata"]["name"] != changed["metadata"]["name"], change


@pytest.mark.parametrize("change", ["app.threads=4", "host=other.corp.test", "gpu.count=2"])
def test_values_its_pod_doesnt_hold_leave_the_job_that_ran_alone(change):
    assert job(change)["spec"]["template"] == job()["spec"]["template"], change
    assert name(change) == name(), change


def test_the_notes_name_the_job_that_is_made():
    if shutil.which("helm") is None:
        pytest.skip("helm isn't installed")
    notes = subprocess.run(
        ["helm", "install", "ac", str(CHART), "-f", str(CHART / "tests" / "values" / "base.yaml"),
         "--set", "image.tag=another", "--dry-run=client"],
        capture_output=True, text=True, timeout=60)
    assert notes.returncode == 0, notes.stderr
    assert f"job/{name('image.tag=another')}" in notes.stdout
