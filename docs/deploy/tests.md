# Tests of the chart and the deployment scripts

The tests of the Helm chart, the kind scripts and the airgap packer, and how to run them. The phone
app's are in [Developing AudioCool](../DEVELOPMENT.md), the desktop's in [Developing AudioCool
Desktop](../desktop/development.md).

## The chart

```sh
helm unittest deploy/helm/audiocool        # the helm-unittest plugin
helm lint deploy/helm/audiocool -f deploy/helm/audiocool/ci/full-values.yaml
helm template t deploy/helm/audiocool -f deploy/helm/audiocool/ci/full-values.yaml >/dev/null
```

The unit tests are the suites in `deploy/helm/audiocool/tests/`. Helm 4's `lint` reports a
template's `fail` only as a line of its log: the `template` line is the one that fails.

## The scripts, without a cluster

```sh
desktop/.venv/bin/python -m pytest -p no:cacheprovider deploy/tests -q
```

They need no docker, cluster or internet: the tests give the scripts stand-ins of their own. Tests
that render the chart are skipped without `helm` on the path, one without `kubectl`, and one
without the NVIDIA Container Toolkit's files.

<details><summary>What each file tests</summary>

| File | What it tests |
|---|---|
| `test_kind_scripts.py` | the cluster's config with and without the GPUs, the device plugin's pinning, what `host-setup.sh --check` says of the subordinate ids and free space, what `copy-in.sh` leaves behind when the Job refuses or fails, and that every `up.sh` option the docs name is one it takes |
| `test_kind_gpus_kept.py` | the GPUs chosen for the node (`AUDIOCOOL_KIND_GPUS`) and kept by a cluster; when `down.sh` empties the node's folders on another disk |
| `test_kind_kept.py` | an instance people keep: its folders, no known password, `login.sh` |
| `test_kind_logins.py` | the realm's logins, from `logins.json` or a file of one's own |
| `test_kind_pairing.py` | pairing off: `up.sh --no-pairing`, and what `check.py` checks of it |
| `test_kind_rename.py` | the realm's name, and `rename-realm.sh` |
| `test_keycloak_theme.py` | the sign-in pages' theme, its JAR, and how the kind cluster mounts it |
| `test_airgap.py` | the packer, and the kind scripts run from a package |
| `test_copy_in.py`, `test_copy_in_job.py` | the chart's copy-in script and its Job's name |
| `test_models_job.py` | the models Job's name |
| `test_chart_settings.py` | the chart's `values.schema.json` against the server's own checks of its settings |
| `test_review_deploy.py`, `test_review_fixround.py` | the behaviour reviews of the chart, the proxy and the kind harness asked for |

</details>

## On a cluster

The checks of a running kind cluster are scripts, not tests ([Check that it
worked](kind.md#check-that-it-worked), [GPUs](kind-reference.md#gpus)). The checks of people kept
apart, and of a library moved in, also run without a cluster, against a server started here with
sign-in on; they need PyJWT and cryptography, which the desktop's environment has. `--pairing off`
starts it with pairing off:

```sh
desktop/.venv/bin/python deploy/kind/check.py --local desktop --clip desktop/tests/data/jfk.m4a [--pairing off]
```

What has run on real clusters is in the record:

- [The chart, on a kind cluster](../evaluation/deployment.md#the-chart-on-a-kind-cluster)
- [An instance people keep](../evaluation/deployment.md#an-instance-people-keep-on-a-kind-cluster)
- [The package](../evaluation/deployment.md#a-package-for-a-network-without-the-internet)
- [The server on a GPU, in a cluster](../evaluation/gpu.md#the-server-on-a-gpu-in-a-cluster)
- [The engines and summaries, in a
  cluster](../evaluation/gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)
- [Phone pairing turned
  off](../evaluation/teams.md#phone-pairing-turned-off-and-the-statistics-for-admins-alone-on-a-kind-cluster)

## See also

- [Try AudioCool on one machine with kind](kind.md): the cluster the checks run against
- [A package for a network without the internet](airgap.md): the packer
