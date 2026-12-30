# The automated tests

Part of the record of [how AudioCool was tested](../EVALUATION.md): the suites and checks that come
with the code. They show that the code does what it is meant to, with stand-ins for the models;
they say nothing about how accurate a model is.

| Suite | What runs | Data |
|---|---|---|
| Phone: `./gradlew testDebugUnitTest` | 186 tests on the JVM under Robolectric, the screens included | made by the tests |
| Phone, when given the engines, files or a desktop ([DEVELOPMENT.md](../DEVELOPMENT.md#tests)) | five of those tests' classes, skipped otherwise: four run the real recognizer and speaker models, the comparisons of [speech on the phone](speech-recognition.md#on-the-phone) and [who said what on the phone](voices.md#on-the-phone) among them, and one the phone's sync against a running desktop | AMI, a TED talk |
| Desktop: `.venv/bin/python -m pytest -m "not slow"` in `desktop/` | tests with a fake engine and stand-ins for the summary, speaker and voiceprint models and for the hybrid engine's parts; in the last run on record the suite passed with 1746 tests ([A team suggested by the people named in a meeting](teams.md#a-team-suggested-by-the-people-named-in-a-meeting)) | made by the tests |
| Desktop, the one slow test | the phone's calls end to end with the real default model | the JFK clip |
| Desktop, in a real browser: `tools/session_check.py`, `tools/record_check.py`, `tools/meeting_check.py`, `tools/talkover_check.py` | a session's page, the Record page and a meeting recorded from a browser, gone through in headless Chrome; the Stats tab's figures for who started while somebody else spoke, and the transcript's marks | drawn meetings, made by the tools; an invented meeting, with a tone for each person |
| Desktop, signed in, in a real browser: `tools/signin_check.py`, `tools/sharing_check.py`, `tools/voice_profiles_check.py`, `tools/cluster_check.py`, `tools/two_people_check.py`, `tools/signup_check.py`, `tools/signin_look_check.py` | what each person's pages offer; teams and sharing; the ways a person sounds in the voice library; a person's whole way through a deployment, and two people at once, one recording, against a cluster or a stand-in; people signing up and an admin letting one in and turning one away, against a cluster; Keycloak's sign-in pages in AudioCool's look, light and dark | invented people, the JFK clip |
| The chart and its scripts: `helm unittest deploy/helm/audiocool`, and `pytest deploy/tests` with the desktop's Python | the chart's renders and refusals; the copy-in script, the kind cluster's config and the GPUs it keeps, the device plugin's pinning, `host-setup.sh --check`, a kept instance's folders, logins, lockout and teams and the rename of its realm (with stand-ins for docker, kubectl and Keycloak), the packer and the kind scripts' package mode; the login theme against the app's stylesheet and icon, its JAR, and the ConfigMap and sum that give it to the kind cluster's Keycloak | made by the tests |
| The chart on a kind cluster: `deploy/kind/check.sh`, `check-copy-in.sh`, `check-gpu.sh` | sign-in, people kept apart, teams and shared meetings through the whole stack, and Keycloak's admin API kept from the realm's people; the pods, the volume, the network; a library moved in; the GPUs in the pod, and Pandemonium on a meeting given to `check-gpu.sh` | invented people, the JFK clip, a made-up library; the meeting, of the one who runs it (not in the repository) |

**Marks.** Automated, and written by agents. The browser checks are not part of the suite: they
need Chrome and are run before a change to those pages is committed. Nor are the kind cluster's
checks, which need a cluster ([the chart's README](../../deploy/helm/audiocool/README.md#trying-it-on-this-machine)).

## See also

- [desktop/README.md, "Tools"](../../desktop/README.md#tools): what each of the browser checks does, and what it
  needs.
- [The chart's README, "Tests of the chart"](../../deploy/helm/audiocool/README.md#tests-of-the-chart): the chart's tests and the deploy scripts' tests, one
  by one.
- The runs of the browser and cluster checks on record:
  [Signing in, through a browser](teams.md#signing-in-through-a-browser),
  [The chart, on a kind cluster](deployment.md#the-chart-on-a-kind-cluster),
  [Sign-up at a deployment's domains](teams.md#sign-up-at-a-deployments-domains-on-keycloak-and-a-kind-cluster),
  [Sign-in pages in AudioCool's look](teams.md#sign-in-pages-in-audiocools-look),
  [Teams kept in Keycloak](teams.md#teams-kept-in-keycloak-on-a-kind-cluster),
  [Meetings shared](teams.md#meetings-shared-on-a-kind-cluster),
  [Keycloak's admin API kept from the realm's people](teams.md#keycloaks-admin-api-kept-from-the-realms-people-on-a-kind-cluster)
  and [Speaker by speaker and summaries, in a cluster](gpu.md#speaker-by-speaker-and-summaries-in-a-cluster).
