# Installing and hosting

Installing AudioCool and hosting it: the chart on a kind cluster, an instance people keep, a package
for a network without the internet, and the desktop's own packages. Part of [how AudioCool was
tested](../EVALUATION.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/checks-hosting-dark.svg">
  <img src="../figures/checks-hosting-light.svg" alt="Of the checks of installing and hosting, the desktop's packages, the chart on a kind cluster, the secrets kept off command lines, the instance people keep and the cluster made from the package alone passed. Without the models the package leaves out, two things failed: reading a meeting's screen, and naming a voice (500).">
</picture>

- The chart, on a CPU-only kind cluster with the real proxy, Keycloak and ingress, kept people apart
  through the whole stack and moved a library into a person's space; from stage 1d on, none of the
  realm's six secrets was on a program's command line ([The chart, on a kind
  cluster](#the-chart-on-a-kind-cluster)).
- An instance people keep kept every login, library and file through pods deleted, the node
  restarted or killed and the cluster made again ([An instance people
  keep](#an-instance-people-keep-on-a-kind-cluster)).
- A cluster made from the package alone, its node cut off from the internet, passed on a CPU and on
  a GPU; without the models the package leaves out, reading a meeting's screen failed and naming a
  voice answered 500 ([A package for a network without the
  internet](#a-package-for-a-network-without-the-internet)).
- PyAV 19.0.2 changes nothing the desktop does with sound, where 19.0.0 aborts on a custom channel
  layout, and the image's locks take each package from one index ([The desktop's
  packages](#the-desktops-packages)).

> [!NOTE]
> The sections these entries name in the chart's README are now pages under `docs/deploy/`: [the
> instance people keep](../deploy/kept-instance.md), [moving a library in](../deploy/operations.md)
> and [the way in](../deploy/access.md).

## The desktop's packages

**In short.** Raising PyAV from 19.0.0 to 19.0.2 changed nothing the desktop does with sound (the
fast suite 880 then 881 passed, the browser checks the same), and 19.0.0 aborted on a custom channel
layout; the new locks take each package from one index with the same versions. Data: the JFK clip,
the sound the tests make, and PyPI's and PyTorch's indexes. Marks: agent-run, 11 December 2026;
automated tests added; not agent-checked; not person-checked.

<details><summary>The full entry</summary>

**Question.** (1) Whether raising PyAV from 19.0.0 to 19.0.2 changes anything the desktop does
with sound. PyPI withdrew 19.0.0 and 19.0.1 ("Memory corruption (double free) when decoding
audio with custom channel layouts"), and 18.1.0 for the same fault. (2) Whether the image's lock
files can take each package from one index alone, PyTorch's or PyPI, and still install the very
same files. (3) Whether an environment made the repository's way (`run.sh`) has everything the
tests need with sign-in on.

**Data.** The JFK clip (`desktop/tests/data/jfk.m4a`, public domain), for the one test with a real
model. Tones, an AIFF in 7.1 and the other sound the tests make. PyPI's and PyTorch's package
indexes, for what they serve and what they have withdrawn.

**Method.** On one Linux machine (64 cores, two NVIDIA GPUs), in this checkout's own environment.
(1) PyAV's changelog from 19.0.0 to 19.0.2 was read for anything the desktop's sound code relies
on. The fast suite (`-m "not slow"`) ran on 19.0.0, and again on 19.0.2 with a new test; then the
slow tests, and the browser checks `session_check.py`, `meeting_check.py` and `record_check.py`.
The new test (`test_audio.py`, `test_decodes_audio_whose_channels_are_in_a_custom_order`) copies
a layout in an order of its own (`FR+FL`), writes a 7.1 AIFF, and has the desktop probe it, decode
it and store it as a meeting's recording, in a process of its own. It was run against 19.0.0 too,
each half alone. (2) `docker/lock.sh` now resolves each flavour from a small project file whose
sources tie `torch` (and, for CUDA, the `triton` it is built with) to PyTorch's index, marked
explicit, with PyPI the only other index. The old script was first run with the old lock's
versions as constraints, and wrote the old lock files byte for byte. The new one was then run with
the same constraints. Each package's version and hashes were compared between the two. Each lock
was installed into an empty environment by the Dockerfile's own `pip` command (`--require-hashes
--no-deps --only-binary :all:`), followed by `pip check` and an import of the server. Every release
in the locks was looked up in PyPI's JSON API, and PyTorch's own files in its index, for a
withdrawal. (3) A copy of `desktop/` without its environment: `./run.sh test -m "not slow"`, with
nothing put on `PYTHONPATH`.

**Result.** (1) Nothing in the changelog touches what the desktop uses. 19.0.1 mends reference
cycles in side data, motion vectors, index entries and filter pads. 19.0.2 mends the
custom-layout double free, hands an audio encoder's thread count to its resampler, and passes an
output container's options on when it opens; the desktop passes none. Fast suite: 880 passed on
19.0.0 and 881 on 19.0.2 (the new test the one more). Slow: 2 passed on 19.0.2, the default model's
transcript of the clip as before ("And so, my fellow Americans, ask not what your country can do
for you."). Browser checks on 19.0.2: `session_check.py` 324 checks ok, `meeting_check.py` 96 and
`record_check.py` 75, none failing. An earlier agent's run of the code before the change on
19.0.0 had the same counts. The new test passes
on 19.0.2. On 19.0.0 its child process aborted ("double
free or corruption", signal 6), on the copied layout alone and on the 7.1 file alone. (2) Of
the old lock's packages, PyTorch's index had served eleven besides torch: filelock, fsspec,
jinja2, markupsafe, mpmath, networkx, numpy, pillow, setuptools, sympy, typing-extensions, and
for CUDA the fourteen NVIDIA libraries and triton. Each now comes from the one index tied to it.
Every version is the same. Every package has the same hashes, but for three to which PyPI adds
files: jinja2 and setuptools (their source archives), and markupsafe (other platforms' wheels).
The old lock's one markupsafe file is PyPI's only wheel for the image's platform. PyTorch's triton
3.4.0 has no file in common with PyPI's, which is why triton stays on PyTorch's index. Both locks
installed with the Dockerfile's command, with nothing broken and the server importing; the CUDA
one saw a GPU. No release in the new locks is withdrawn; the old lock's PyAV 19.0.0 was the only
one. (3) The new environment had PyAV 19.0.2, PyJWT 2.15.1 and cryptography 51.0.1: 886 passed,
2 skipped (two tests that need the repository's history or the phone's source, absent from a copy).

**Caveats.** The image itself was not built: the machine has no container runtime yet. So the
locks were installed by the image's own command into a plain environment, not in the image.
The CUDA lock was imported, not run. The browser checks and the slow tests ran once. The CPU
image was built later on another machine, and the CUDA lock installed there in the image's own
base image ([The chart, on a kind cluster](#the-chart-on-a-kind-cluster)).

**Marks.** Agent-run, 11 December 2026. The new tests are automated: the one above, and
`test_locks.py`, which checks that every package of the locks is hashed and from its own index,
that they pin what `requirements.txt` and `run.sh` name, and that no withdrawn PyAV is pinned or
installed. Not agent-checked, not person-checked.

</details>

## The chart, on a kind cluster

**In short.** On a CPU kind cluster with the real proxy, Keycloak and ingress, each stage-1
candidate kept people apart through the whole stack and moved a library in, and from stage 1d on no
secret was on a command line (stage 1e: `check.sh` 71 ok, `cluster_check.py` 34 ok); the faults the
runs found were fixed. Data: the test realm's three invented people, the JFK clip, and libraries
made up by the checks. Marks: agent-run, 11 and 12 December 2026; agent-checked in part; not
person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the deployment the chart and the container make holds up with the real
programs around it: the image builds from its lock files; oauth2-proxy, Keycloak and
ingress-nginx sign people in and out as the chart sets them up; people are kept apart through
the whole stack; the server loads its models from their volume with no network; one person's
single-user library moves into their space; and none of the test realm's secrets is on a
program's command line, where any account on the machine could read it.

**Data.** The three invented people of the kind harness's test realm (`deploy/kind/realm.json`):
ada, in the users and admins groups; grace, in the users group; mallory, in neither. Their
passwords and the realm's secrets were made by `up.sh`, and made anew for stage 1d's cluster. The JFK clip
(public domain), from Chrome's fake microphone and as a phone's recording. Meetings, a photo and
a single-user library made up by the checks. Parakeet TDT 0.6B v3 at revision `541d1f99…`, from
Hugging Face, carried in as a bundle.

**What ran.** Candidates of the first multi-user stage, before the one committed: each is the
code at commit `3755514` with the stage's changes on top. Four were run, in turn:

- the stage's parts stacked before they were merged;
- *stage 1c*, the parts merged;
- *stage 1d*, stage 1c with the fixes of the code's review;
- *stage 1e*, stage 1d with the fixes of what its run found and of a second review, and the rule
  for a server with no GPU (below, with the two faults its first run found).

The first run found two faults (below), whose fixes were put on top of stage 1c and stage 1d
for their runs. Stage 1d with those two fixes is the base of the candidates after it.

**Method.** One Linux machine (56 cores, shared with other work and busy), in the account's own
rootless docker, with what `deploy/kind/env.sh` and the chart pin: kind v0.33.0 and its node
image for Kubernetes 1.35, ingress-nginx 1.15.1, Keycloak 26.8.2, oauth2-proxy v7.15.6. Plain
HTTP throughout, the ports on 127.0.0.1 only. **CPU only**: that docker gave containers no GPU,
and setting up its GPUs (`host-setup.sh` changes the docker's default runtime) was not done on a
machine whose GPUs and docker other work was using. For each candidate, a fresh cluster, and in
order:

1. the CPU image built from the candidate (`docker build ... --build-arg FLAVOUR=cpu`); for
   stage 1c and stage 1d, the files of `audiocool_desktop` in it compared with the candidate's
   by SHA-256;
2. `helm unittest` and `pytest deploy/tests`;
3. `deploy/kind/up.sh`, then `deploy/kind/check.sh` (`check.py`'s checks of people kept apart
   through the whole stack, and the pods, the volume, the network closed, the models loading
   offline);
4. `deploy/kind/carry-bundle.sh` with the Parakeet bundle, then `check.sh` again, which then has
   Parakeet transcribe the clip in the pod;
5. `desktop/tools/cluster_check.py` against the cluster, in headless Chrome 159, muted, with one
   profile throughout ([Signing in, through a browser](teams.md#signing-in-through-a-browser) has its
   steps);
6. `deploy/kind/check-copy-in.sh`, which moves a made-up library into ada's space with
   `copy-in.sh` and checks what ada and grace then have.

Besides those, short probes against the real proxy, by scripts that are not in the repository:
of three findings of the code's review that had been reasoned from oauth2-proxy's source but not
run (what happens when somebody leaves the users group, what a caller's own `X-Forwarded-Uri`
does, and where a crafted sign-out link sends a browser), and of what somebody the server
refuses gets and what a library sent to the wrong person does. Stage 1c's `up.sh` (again, on its
cluster) and stage 1d's `up.sh`, `check.sh`, `carry-bundle.sh` and `check-copy-in.sh` ran under
`strace -f -e trace=execve`, which writes down every program they start with its arguments; only
the count of command lines holding one of the six secrets was kept, and the trace deleted. The
CUDA lock was installed alone, without building the image or using a GPU: by the Dockerfile's
own `pip` command, in its own base image (by digest), into a folder deleted afterwards.

**Results.** The harness's scripts, run by run:

| Step | The parts stacked | Stage 1c, with the two fixes | Stage 1d, with the two fixes |
|---|---|---|---|
| CPU image | built, 1.86 GB | built, 1.86 GB | built, 1.86 GB: PyAV 19.0.2, PyJWT 2.15.1, cryptography 51.0.1, torch 2.8.0+cpu, user 10001 |
| `helm unittest` | 94 passed | 109 passed | 120 passed |
| `pytest deploy/tests` | not recorded | 68 passed | 73 passed |
| `up.sh` | up in 178 s | up in 164 s | up in 173 s |
| `check.sh` | 69 ok, 1 failed | 70 ok, 0 failed | 70 ok, 0 failed |
| `carry-bundle.sh` | carried in | carried in, 49 s | carried in, 52 s |
| `check.sh` again | 70 ok, 1 failed | 71 ok, 0 failed | 71 ok, 0 failed |
| `cluster_check.py` | 31 ok, 0 failed | 31 ok, 0 failed | 31 ok, 0 failed |
| `check-copy-in.sh` | stuck, then 5 ok | 5 ok, 0 failed, in 24 s | 5 ok, 0 failed, in 22 s |

The two faults the first run found, both of the harness and the chart's script, not of the
server: (1) `check.sh` failed one check on a healthy cluster, as an earlier check has grace's
phone send a meeting under the id of ada's on purpose, and the later one took grace's own meeting
of that id for ada's; it now tells them apart by their words. (2) The copy-in Job waited for the
word to copy with an empty file not counting, while the README, `copy-in.sh` and the Job's own
log say to give it with `touch`, which makes an empty file: so the Job waited, with the server
stopped, until a word with something in it was given by hand, and then copied. It now takes an
empty file, and a test gives the word with `touch`. With the fixes, `check-copy-in.sh` went
through in 22 to 24 s.

What `cluster_check.py` showed, the same on all three: nobody signed in is sent to Keycloak, and
the page's API answers 401. Ada signs in with her password and lands on AudioCool as herself.
She records 26 s from the fake microphone, and the transcript comes from Parakeet on the pod's
CPU, with "country" in it. Her phone, with her own pairing code, sends a meeting with a photo,
and her page shows it. Sign out ends at Keycloak's sign-in form, as the proxy ends Keycloak's
session too; Back shows nothing of hers, and a wrong password gets nowhere. Grace, on the same
browser, gets nothing of ada's from the API's lists, search, ada's ids, the pages or the
browser's cache. Mallory gets her password right and is refused.

**Somebody who leaves the users group.** Grace signs in and takes her pairing code and an agent
token; she is taken out of the users group at Keycloak and signs in again in a fresh browser.

| | The parts stacked: the proxy filtering by group | Stage 1d: the proxy lets in whoever signs in, the server filters |
|---|---|---|
| Her new sign-in | 403 from the proxy at its callback: it never reaches the server | through the proxy; 403 from the server ("your account isn't allowed to use this AudioCool") |
| Her pairing code and agent token, at once | 200 and 200 | 401 and 401 |
| The server's log | nothing | her code and token stop, as her browser sign-in was refused |
| The browser session she had before | 200 until the proxy renews it (240 s), then 403 and its cookie taken away | 200 until the proxy renews it (240 s), then 403 from the server |
| Her code and token about 330 s after she left | still 200 and 200 | still 401 and 401 |

Put back in the group, she signs in again and her code answers 200 again (stage 1d). So the
chart no longer gives the proxy the group to check, as the server can stop the codes only of a
refusal it sees.

**A caller's own `X-Forwarded-Uri`**, nobody signed in. On the parts stacked, with
`--reverse-proxy` on, the header took a request for `/ui/api/sessions`, `/` or
`/ui/api/admin/accounts` past the proxy's sign-in when it named a path the proxy lets through
(`/api/x`, `/mcp`), and the server answered: 401 every time, as its own check held. The proxy
warned at start that it believed every caller's `X-Forwarded-*` headers. On stage 1d, with
`--reverse-proxy` off, the proxy answered those requests itself, as it does without the header
(401, or the way to sign in), and gave no warning; sign-in, sign-out and the phone's routes
worked as before.

**A crafted sign-out link** (stage 1c and stage 1d): with grace signed in,
`/oauth2/sign_out?rd=/%7Bid_token%7D` signs her out and sends her browser to `/` followed by her
ID token, as the chart README says. Given to the server every way it takes a token (as a bearer
on `/api/v1/sessions` and on `/mcp`, and as `X-Forwarded-Access-Token` on `/ui/api/info`), that
ID token gets 401 each time; her access token, as a control, 200. The token was never printed and
the redirect not followed.

**The proxy's arguments** (stage 1d): the proxy starts with every argument the chart gives it,
and `--scope=openid profile email` is one argument in the running pod.

**Secrets on command lines.** Stage 1c's `up.sh` started 104 programs, of which three had
secrets among their arguments, all six of the realm's secrets between them. Stage 1d's `up.sh`,
`check.sh` twice, `carry-bundle.sh` and `check-copy-in.sh` started 559 programs, and none had
one. With the stage 1d cluster running, none of the six was on the command line of any of the
machine's processes (some 3,300); a made-up value put on a command line as a control was found
the same way.

**A library sent to the wrong person** (stage 1d): `copy-in.sh` with ada's subject and grace's
username. The Job said whose the space was, refused, and ended having copied nothing; the server
was never stopped.

**Found by the stage 1d run**, and still in that candidate:

- The refused copy-in left its Job in the release, and the packed library in the harness's
  state folder. The next try, with the right username, was refused by Helm ("field is
  immutable"), as the corrected Job had the failed one's name. Taking the Job out by hand
  (`helm upgrade ... --reuse-values --set copyIn.enabled=false`) let `check-copy-in.sh` pass
  again, 5 ok.
- Mallory, refused by the server after a correct password, gets a line of plain text with no way
  to sign out, while her proxy session lasts (up to `oauth2Proxy.cookieExpire`, 12 hours): on a
  browser people take turns at, everybody after her gets the same line until somebody clears
  its cookies or knows the sign-out address. `cluster_check.py` has nobody sign in after her.
- When grace was in no group at all, Keycloak left the groups out of her token, and the server's
  log gave her refusal as a provider set up wrongly.
- The admin's list of accounts didn't show that grace's code and token had stopped, or why.

**The CUDA lock**, installed alone (stage 1c): 91 packages, as many as the lock pins, none
refused for a hash not in the lock; `pip check` found nothing broken; torch 2.8.0+cu128, PyAV
19.0.2, PyJWT 2.15.1, cryptography 51.0.1; `python -m audiocool_desktop --help` ran. 7.3 GB, in
148 s.

**Stage 1e, on the CPU cluster** (12 December 2026). Stage 1e is stage 1d with the fixes of the
findings above, the rule for a server with no GPU (only the recorder's own jobs wait), the fixes
of a second review of the code, and the Record page's capture as it was then. Its run went as
stage 1d's did, on a fresh cluster (`down.sh`, then `up.sh` with new passwords), with three more
probes: what somebody in neither group meets after signing in, as `cluster_check.py` now has
somebody sign in after her; a copy-in refused and then put right; and two people at once with a
real speech model. Every step that the wrapper runs under `strace` was traced, as for stage 1d.

The first run found two faults of the candidate (and a comment in `deploy/kind/values.yaml`
that named an option `up.sh` doesn't have), and it was run again, whole and on a fresh cluster,
with their fixes:

- `check.sh`, started the moment `up.sh` ended, got 503 from ingress-nginx for every request from
  outside (10 failed, and the checks of people kept apart could not start). The proxy's pod had
  been ready for four seconds, and until it was the ingress's log had said the proxy's Service
  had no endpoint; its first answer that was not 503 was to the next request from outside, two
  minutes later. `up.sh`
  now waits until the ingress hands `/healthz` on (`wait_entrance` in `deploy/kind/env.sh`, up to
  180 s) before it says the cluster is up.
- In the probe of somebody leaving the users group, grace signed in, was taken out of the group
  and was refused within one second, as the probe does it. The browser she had first signed in
  with then made her pairing code and agent token work again at once (200 and 200, where stage 1d
  had 401 and 401), until the proxy renewed its token four minutes later and she was refused
  again. Its token named the users group and had been issued in the same second as the refused
  one, and a token's time of issue is in whole seconds: the server took it for one issued after
  the refusal. A token of the same second as the refused one no longer ends a refusal.

The image's `audiocool_desktop` files were compared with the candidate's by SHA-256 (51 files,
the same). Run again with the two fixes:

| Step | Stage 1e, with the two fixes |
|---|---|
| CPU image | built, 1.86 GB |
| `helm unittest` | 144 passed |
| `pytest deploy/tests` | 115 passed |
| `up.sh` | up in 171 s |
| `check.sh` | 70 ok, 0 failed |
| `carry-bundle.sh` | carried in, 54 s |
| `check.sh` again | 71 ok, 0 failed; Parakeet transcribed the clip in the pod with no network |
| `cluster_check.py` | 34 ok, 0 failed |
| `check-copy-in.sh` | 6 ok, 0 failed, in 24 s |
| `two_people_check.py` | 67 ok, 0 failed |

What `cluster_check.py` showed, besides what it showed of stage 1d: Parakeet's transcript on
the pod's CPU had "country" in it. Mallory, refused after her correct password, is shown a page
that says so with a Sign out on it, which goes where the page's own Sign out goes; with it her
sessions end, and the next visit asks for a password. Ada then signs in on the same browser, and
is ada: the refused sign-in before keeps nobody out (the stage 1d finding is mended). The probe
of the same, which asks as a script does and not as a browser, still gets the one line of plain
text, as every request that isn't a browser's page does; through her proxy session every page,
script and API route answers 403, and the proxy's sign-out ends her session.

**Somebody who leaves the users group** (stage 1e with the fixes): her new sign-in is refused by
the server, her code and token answer 401 at once and throughout, still 401 about 330 s later,
and the browser session she had before gets 200 until the proxy renews it (240 s), then 403. The
server's log now gives her refusal as somebody in no group at all
("the token has no 'groups' claim, and other tokens for 'audiocool' have had it: they are in no
group at all (Keycloak then leaves the claim out)"), not as a provider set up wrongly, and says
her code and token stop. The admin's list of accounts gives when she last signed in through the
browser, when her sign-in was refused, and when her code and token would lapse by days. Put back
in the group, she signs in again and her code answers 200.

**A library sent to the wrong person** (stage 1e): `copy-in.sh` with ada's subject and grace's
username. The Job said whose the space was and refused, nothing of the library reached ada's
space, and the server was never stopped. `copy-in.sh` then took its Job out of the release again
and deleted the packed library: no copy-in Job, ConfigMap or NetworkPolicy was left in the
namespace, the release was deployed with `copyIn.enabled` false, and nothing was left in the state
folder. The next try, with the right username (`check-copy-in.sh`), went through with nothing done
by hand: 2 of 2 meetings in ada's space, none in grace's, and the Job and the packed library gone
again (the stage 1d finding is mended).

**The proxy** (stage 1e): the probes of a caller's own `X-Forwarded-Uri` and of a crafted
sign-out link gave what they gave on stage 1d: 401 for every request that named a path the proxy
lets through, and an ID token that gets 401 every way the server takes a token, against 200 for
the access token.

**Secrets on command lines** (stage 1e): `up.sh`, `check.sh` twice, `carry-bundle.sh` and
`check-copy-in.sh` were traced, in both runs; in none did a program start with one of the six
secrets among its arguments.

**Two people at once, on the processor.** The owner's rule for a server with no GPU is that while
one person records, only that person's own jobs wait, and everybody else's go on, even if the live
text lags. `desktop/tools/two_people_check.py` ran against the CPU cluster with Parakeet carried in
(`models.speech` its one model; the server with `app.threads` 2 and no CPU limit), in two headless
Chromes 159, muted, one profile each, signed in at once through the real proxy and provider. Ada's
fake microphone played the JFK clip (`desktop/tests/data/jfk.m4a`, 11 s, public domain) again and
again; each upload was that clip as a WAV with a different length of silence after it. The tool's
header gives its steps. It started with the server's pod just restarted (the copy-in before it),
so grace's first job loaded the model. Results, of one run on one busy machine (56 cores, load
about 27), by the tool's own watch of the pages (to a poll's half second) and, in brackets, the
server's log:

- Grace's first job, with nobody recording: 8.2 s (8.3 s, of which 4.5 s loading Parakeet).
- While ada recorded, grace uploaded the clip twice. Both her jobs ran and were done while ada
  still recorded: 2.7 s and 3.9 s (4.2 s and 4.1 s; each loaded Parakeet for a job of its own,
  beside the live text's, with one of the processor's two threads), 6.5 s from her upload to the
  last one over. While one waited, her Jobs page said how many were ahead of it.
- Ada's own upload, made while she recorded, waited until she stopped, and her pages said it
  waited. She stopped, her recording became one meeting 26.4 s long (26.2 s by the tool's clock),
  and her recording's job and her upload's ran then: 5.1 s and 3.1 s (5.4 s and 2.8 s).
- Ada's live text, with grace's jobs beside it: each line was on her page a median of 2.9 s after
  the end of what it says, 5.2 s at most (8 lines); the server said its text ran a median of
  2.3 s behind, 4.0 s at most (51 readings). With nobody else's jobs beside it, on another
  machine, it was 1.0 s and 1.8 s ([Live text](speech-recognition.md#live-text)): not measured here alone.
- The clip's words: ada's live text read "My fellow Americans. Ask not! What your country can do
  for you. Ask what you can ...". All five transcripts, ada's two and grace's three, were
  Parakeet's on the pod's CPU and had "country" in them. The four of the uploads began "And so, my
  fellow Americans, ask not what your country can do"; ada's recording, from Chrome's fake
  microphone, began "My fellow Americans, ask not what your country can do for you", as
  `cluster_check.py`'s recordings have on every cluster run.
- Grace was told nothing of ada's recording: her API answers, her Record page and the live state
  a recording of hers starts in were as with nobody recording, her jobs said nothing of where they
  ran, and ada's stream and meetings were 404 to her by id. Afterwards each found only their own
  meetings, jobs and voices, in their API answers, search and pages, and by id.
- Memory: the server's container (limit 6 GiB) reached a peak of 2.47 GiB (`memory.peak` of its
  cgroup, read after the run; the pod had started 4 minutes before it, and had not restarted),
  with the live text's Parakeet and a job's own Parakeet loaded at once. The figure counts the
  page cache of the files the container read, model files included; in the run of the last
  candidate, below, it was 0.95 GiB.

**Caveats (stage 1e).** As for the runs before, and: the candidate is not the code committed (its
last changes were to tests and the docs). The two-people run was made once; its times are of one
busy machine, where a job loading a model of its own and the live text shared two threads, and the
first job's time includes loading the model. What the phone does against a signed-in server has not
run (out of scope this round, and no phone was paired with the cluster); nor have TLS, a Gateway
API route, a cluster that really has no internet, two people recording at the same time, and more
than two people at once.

**Marks (stage 1e).** Agent-run, 12 December 2026, by an agent that ran the harness's own scripts
through the same wrapper as for stage 1d, the probes (neither in the repository), and
`two_people_check.py`, holding the cluster to itself while they ran; the same agent read the
ingress's and the server's logs to find the two faults' causes, and made the fixes, each with a
test that fails without it. `helm unittest`, `pytest deploy/tests` and the desktop's tests are
automated. Not agent-checked: no second agent has gone over this run. Not person-checked.

**On the GPUs, stage 1e** (12 December 2026). The `cuda` image of stage 1e built on the GPU
agent's cache in 1 s: only the server's own layers ran, as its locks were unchanged (7.83 GB).
`up.sh --gpu` with it, on the GPU cluster made earlier, failed in Helm: the models Job was named
by its models and its fill settings alone, but its pod holds the image, and a Job's pod can't be
changed ("field is immutable"). As the chart keeps a finished models Job for a day, every upgrade
to a new image within a day of the last fill failed this way, after the server had already been
rolled to the new image. The Job is now named by a hash of its pod as well, as the copy-in Job is;
`up.sh --gpu` then upgraded the release in 45 s, and the new Job checked the full models volume
(8.51 GB) in 29 s. `check-gpu.sh`, `check.sh`, `cluster_check.py` and `two_people_check.py`
with real speech on a GPU did not run: in the three hours that followed, every GPU of the
machine was in other people's use or held by another server, and none was taken from them. Two
people at once with real speech models on a GPU is still not measured. (`check.sh` and
`check-gpu.sh` ran later on stage 1e as committed: see the end of [The server on a GPU, in a
cluster](gpu.md#the-server-on-a-gpu-in-a-cluster).)
Marks: agent-run (the build and the upgrade); the Job's naming is automated
(`deploy/tests/test_models_job.py`, `tests/models_test.yaml`). Not agent-checked, not
person-checked.

**The last candidate, again** (12 December 2026). With the fixes of the second review, the CPU
cluster's release was upgraded to an image of the last candidate and run through the same wrapper
again, every harness script traced: the image built (the server's own layers), `helm unittest`
147 passed, `up.sh` upgraded the release in 54 s, `check.sh` 71 ok, `cluster_check.py` 34 ok,
`check-copy-in.sh` 6 ok, and the refused copy-in went as before (refused, nothing left behind, the
next try through). No program started with one of the six secrets among its arguments. Both
images' `audiocool_desktop` files (51) were the candidate's, by SHA-256. `two_people_check.py`
now also checks that a job already running when somebody starts to record goes on, that no job
goes back to the queue or shows its progress go back, that the number ahead in a person's API
answers is right, that a job beside a recording shows only the phases it shows with nobody
recording, and that the live text keeps up with the whole recording: 79 ok, 0 failed. Grace's
first job, with nobody recording, took 7.3 s (loading Parakeet included). While ada recorded,
grace's two uploads took 3.9 s and 2.7 s, and a longer one of hers, already running when ada
began, 16.2 s; all three were done while ada still recorded. Ada's two jobs took 5.1 s and 2.5 s
once she stopped. Each line of her live text was on her page a median of 2.7 s after the end of
what it says, 3.7 s at most (4 lines); the server said a median of 1.6 s, 3.9 s at most (28
readings). The server's container reached 0.95 GiB (`memory.peak`; the pod had started a minute
before the run). On the GPU cluster only what runs without the server: the `cuda` image built
(1 s), and `up.sh --gpu` read the GPU the cluster was made with from its node and refused another
choice before it changed anything; the release was left as it was, with no server pod. Its
pod was not started, as the cluster's GPU had another server of ours on it, one other people use.
Marks: agent-run; not agent-checked, not person-checked.

**Caveats.** The candidates are not the code committed: what this records is the stage as it
was before its last changes. On the CPU cluster only; what ran on a GPU is in [The server on a
GPU, in a cluster](gpu.md#the-server-on-a-gpu-in-a-cluster): two people's jobs on the GPUs, the summary
model's mounts and the summary model on a second GPU have not run on a cluster. `host-setup.sh --check` found everything it checks present
but the free space, less than the 100 GB it asks for (the CPU runs used about 10 GB);
`host-setup.sh` itself was not run, as the account's rootless docker was there already. One
node, plain HTTP, no TLS, no Gateway API route; the NetworkPolicies stand in for a cluster with
no internet. Phones are stood in for by the checks' requests, and no real phone paired with the
cluster. Each run was made once; the times are of one busy machine.

**Marks.** Agent-run, 11 December 2026, by an agent that ran the harness's own scripts through a
wrapper of its own, and the probes, neither in the repository. `helm unittest` and
`pytest deploy/tests` are automated. Agent-checked only in part: the probes of the proxy
confirmed, by running it, what agents reviewing the code had read in oauth2-proxy's source, and
the count of secrets had a control. Not person-checked.

</details>

## An instance people keep, on a kind cluster

**In short.** A kept instance kept every login, password, library and file through pods deleted,
`up.sh` run again, the node restarted and killed, and the cluster made again from its folders; a new
login signed in once with a one-time password and chose its own, and 30 wrong passwords locked a
login out. Data: logins and a library made up for the checks, and an AMI excerpt. Marks: agent-run,
15 December 2026; agent-checked in part; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the kind setup's kept mode (`AUDIOCOOL_KIND_KEEP`, the chart README's "An
instance people keep") keeps what people have through what a machine does to it: the logins and
their passwords in Keycloak's own database, each person's library, the settings and the models,
through pods deleted, `up.sh` run again, the node restarted and killed, and the cluster taken
down and made again from the folders; whether a login made with `deploy/kind/login.sh` signs in
once with a password nobody chose and is then asked for its own; and whether wrong passwords
lock a login out for a while.

**Data.** Logins made up for the checks with `login.sh add`, and the three invented people of
the test realm. A library of two sessions made by `check.py --make-library` with the JFK clip
(public domain), moved into a made-up login's space with `copy-in.sh`. A 120-second excerpt of
AMI meeting IS1009a (CC BY 4.0, not in this repository; four people speak in it) for
`check-gpu.sh`.

**Method.** On 15 December 2026, a kind cluster made by `deploy/kind/up.sh --gpu --summaries
--hybrid --pandemonium` with `AUDIOCOOL_KIND_KEEP` naming a folder on another disk than the
node's images, one RTX A5000 given by its UUID, and the cuda image built from commit `2642acd`.
The scripts were this change's, as they stood before its last two changes (the folder written
down as the cluster's only after the secrets are made; a folder inside
`AUDIOCOOL_KIND_NODE_DATA` refused), which have tests and no run on a cluster.

- `deploy/kind/check.sh` and `check-gpu.sh` with the excerpt, and `check-copy-in.sh`.
- A made-up login with the two-session library, checked after each of: Keycloak's pod deleted;
  the server's pod deleted; `up.sh` run again; `docker restart` of the node; `down.sh` and then
  `up.sh` with the same folder and state folder; and `docker kill` of the node, then
  `docker start`. Each time it signed in with the password it had (a script went through the
  sign-in pages as a browser does), and its subject, its sessions and the SHA-256 of every file
  of its space were compared with those before.
- A first sign-in in headless Chrome (muted) on another machine of the network, through an
  HTTPS proxy in front of the cluster: two made-up logins, one of them an admin, each with the
  one-time password from the file `login.sh add` wrote.
- Two full rounds of a person's whole way through the deployment from that browser (the check
  of "The server on a GPU, in a cluster", from another machine), as ada and grace; and again
  after this change was merged with the next section's.
- The lockout: wrong passwords typed into Keycloak's sign-in form for one made-up login until
  it was refused, twice.

**Result.**

- `check.sh` passed (55 checks and its GPU checks' 4, 0 failed), and `check-gpu.sh` with the
  excerpt (4 and 7 checks, 0 failed): the hybrid told 4 voices apart, and its transcript of 40
  lines gave lines to all 4. `check-copy-in.sh` failed the first time, waiting out its timeout for
  a server pod left `Failed` when the node had been restarted (the kubelet came back before the GPU
  was offered); `copy-in.sh` and `up.sh` now delete such pods, and it passed (4 of 4).
- After each of the six, the made-up login signed in with its password, had the same subject,
  2 of 2 sessions, and 6 of 6 files the same. The first run of the step after `docker restart`
  failed in the check's own wait, which had not waited for the pods; run again, it passed.
  After `docker kill` the API server answered in 20 s, Keycloak's log said the realm was
  already there and its import was skipped, every login of the realm had the id and the admin flag
  it had before, the server's pod had its GPU, and one server pod was left `Failed`.
- First sign-in: Keycloak asked for the name and email, then for a new password, both at the
  link's own address; the Record page opened; the admin's settings answered 200; the login with
  a library had its 2 sessions and the other none; the chosen password then signed in with
  nothing asked, and the one-time password no longer did (32 checks, 0 failed). The check's
  first run failed, as it expected the password form first.
- The two rounds passed (66 checks, 0 failed; 216 s and 196 s), and after the merge again (66
  checks, 0 failed; 209 s and 192 s). `check.sh` and `check-gpu.sh` with the excerpt passed again
  then too (55, 4, 4 and 7 checks, 0 failed).
- The lockout: read back from the running Keycloak, `bruteForceProtected` true, not permanent,
  30 failures, waits from 60 s to 900 s, the same after `up.sh` was run again. The login was
  refused after 30 wrong passwords, its right password too while it was locked out;
  `login.sh list` said so; it was let in after `login.sh unlock`, and the second time by
  itself after 61 s.

**What was not measured.** The machine restarted; docker's daemon restarted; a cluster with a
second GPU; a database made new with the lockout set from its first start (the cluster's was
made before `login.sh guard` was written, and set by it afterwards); the longer waits of the
lockout; a mail server, so each login's email is the person's word (oauth2-proxy is told to
take it unverified, and the server uses no email that isn't verified); TLS inside the cluster;
more than one node. Each step was run once.

**Marks.** Agent-run, 15 December 2026, by the agent that wrote the change; the scripts of the
steps are not in the repository. Agent-checked in part: a second agent ran the two rounds, the
first sign-in and the `docker kill` step itself, and ran the suites. Not person-checked.

</details>

## A package for a network without the internet

**In short.** A cluster made from the package alone, its node with no route to the internet, passed
on the CPU and on a GPU (`check.sh`: 57 checks each); without the models the package leaves out, a
meeting's screen could not be read and naming a voice answered 500. Data: the JFK clip, a
three-minute AMI excerpt and drawn screens. Marks: agent-run, 15 December 2026; agent-checked in
part; not person-checked.

<details><summary>The full entry</summary>

**Question.** Whether the package `deploy/airgap/pack.py` writes is all a machine needs: a
cluster made from it alone, with its node unable to reach the internet, with the server on a
CPU and on a GPU; and what the server does without the models a package leaves out.

**Data.** The JFK clip (public domain). A three-minute excerpt of AMI meeting ES2004a (the mix
of the headset microphones, from 270 s; CC BY 4.0, not in this repository; four people speak
in it). Four pictures of a meeting's screen drawn by `desktop/tests/teams_frames.py`, with
invented names. The test realm's three invented people.

**Method.** On 15 December 2026. The package was written from this change's scripts on commit
`2642acd` (`--with-changes`), with the two images built from that commit, `--parts
summaries,pandemonium` and Parakeet TDT 0.6B v3 at revision `541d1f99…`: 59 files, 39.68 GB,
none larger than 12 GB. It was copied to another folder, checked there against its
`SHA256SUMS`, made read-only, and its source unpacked beside it; everything below ran from that
copy, with `AUDIOCOOL_KIND_PACKAGE` naming it and none of the machine's own kind, kubectl or
helm on the path.

- As soon as kind had made the node, its default routes were taken away (IPv4 and IPv6), and
  the cluster's Service addresses given a route on the node's own link: without any route the
  API server could not reach ingress-nginx's admission webhook. A check before and after each
  stage asked from the node and from a pod for a registry, Hugging Face, PyPI and a public
  address, and for an image the package doesn't hold.
- Stage 1: `up.sh` with the cpu image, then `check.sh`.
- Stage 2: `up.sh --gpu --summaries --pandemonium` with the cuda image on one RTX A5000, then
  `check.sh` and `check-gpu.sh` with the excerpt.
- At both stages a script, not in the repository, went through the server's features as ada by
  the browser's API: Settings, a recording with live text and the screen's pictures, an import
  of the excerpt, the voices told apart, a voice named, and the People page.

**Result.**

- Stage 1 passed (`check.sh`: 57 checks, 0 failed): the volume held Parakeet alone, every file
  as pinned, and it transcribed the clip with no network. Every line of the cut's check held:
  no address answered from the node or from a pod, and an image the package doesn't hold could
  not be pulled.
- Stage 2 passed (`check.sh` 57 checks and its GPU checks' 4, `check-gpu.sh` with the excerpt
  4 and 4, 0 failed): the volume held
  the summaries, Pandemonium and Parakeet, every file as pinned; Parakeet and the summary model
  ran on the GPU; Pandemonium told 4 voices apart in the excerpt, of the 4 who speak in it; the
  recap was written. The cut held after it.
- Stage 1 was run again from the package's last source, and passed; stage 2 ran on the source
  before the last changes to it (the texts of the package's README, and an empty list of parts
  given to helm as `null`), and was not run again.
- Both stages were run once more by a second agent from the package as it was then placed, its
  source commit `3829341`. A first try, with commit `5eef982`'s source, stopped in stage 1:
  `carry-bundle.sh` took the models Job's pod, which had ended well a moment before the Job was
  marked complete, for one that had failed (`3829341` is that fix, with tests). With the fix, stage
  2 passed (`check.sh` 57 checks and its GPU checks' 4, `check-gpu.sh` 4 and 4, 0 failed;
  Pandemonium told 4 voices apart in the 120-second excerpt of IS1009a of the section above, of the
  4 who speak in it), and stage 1 passed (57 checks, 0 failed) on its second run: the first stopped
  in kind's own making of the cluster, the API server not answering within its minute. The cut's
  check held before and after each. The features were not gone through again.
- Tries that failed, and what was changed: the node's list of images did not have Keycloak's
  yet just after its import (`env.sh` now waits up to a minute); `up.sh`'s own `models.parts`
  outranked the package's values, so the models Job waited for parts the package hasn't
  (`up.sh` now sets the package's after them); an empty list of parts given as `{}` was refused
  by the chart's schema; and once the API server did not answer within kind's minute, with
  nothing changed.
- Without the models left out (the text reader, the voiceprint model, Qwen3-ASR, the hybrid's):
  the server offered Parakeet alone, and Settings refused the others (400). Live text ran (7
  lines on the CPU, 11 on the GPU) and the import was transcribed (26 lines; on the GPU 40
  lines of 4 voices, with a recap). On the CPU the voices could not be told apart (400, as on
  any deployment without a GPU). **Two things failed badly.** A recording with a meeting's
  screen got a screen-reading job that ended in an error, the text reader's model not being
  there, and the slides job said the slides' words could not be read. And naming a voice with
  "remember" answered 500, while the People page still said the voice library was on; matching
  a meeting's voices against the library started no job. The package's README says each of
  these; the server was not changed.

**What was not measured.** A cluster with its own registry, ingress and identity provider (the
README's case (a)): `host-setup.sh` with a package has unit tests only. A machine that really
has no internet: only the node was cut off, and the machine's docker, which could still reach
the internet, had images of the package's already. The package carried to another machine. A
kept instance (the section above) made from a package: the two were not tried together.
The bundles made twice are not the same byte for byte.

**Marks.** Agent-run, 15 December 2026, by the agent that wrote the change; the scripts that cut
the node off and went through the features are not in the repository. People's reference: the
number of speakers, from AMI's annotation. Agent-checked in part: a second agent ran
both stages once more from the final package, and the suites. Not person-checked.

</details>
