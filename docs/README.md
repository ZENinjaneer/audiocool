# AudioCool's documentation

Every page, by what you came to do. Each does one job and links to the others.

## Use the phone app

- [AudioCool](../README.md): what it is, how to install it
- [Features](FEATURES.md): everything the phone app does

## Use AudioCool Desktop on your computer

- [AudioCool Desktop](../desktop/README.md): what it is, in one page
- [Run it](desktop/run.md): install, start, pair your phone
- [Record a meeting](desktop/recording.md) in the browser, with its sound and screen
- [The library](desktop/library.md): import, find, move and delete meetings

## Run it for a team

- [Host it on a server](desktop/hosting.md): addresses, HTTPS, without phones, a container
- [Sign-in](desktop/sign-in.md) and [each person's space](desktop/spaces.md)
- [Sharing](desktop/sharing.md), [teams](desktop/teams.md) and [sign-up](desktop/sign-up.md)
- [GPUs on a server](desktop/gpu.md) shared with other work

In Kubernetes, with [the chart](../deploy/helm/audiocool/README.md):

- [Install it](deploy/install.md), then [the way in](deploy/access.md),
  [models](deploy/models.md), [GPUs](deploy/gpus.md) and [Keycloak](deploy/keycloak.md)
- [Operations](deploy/operations.md): moving a library in, renaming the realm
- [Try it with kind](deploy/kind.md) on one machine;
  [an instance people keep](deploy/kept-instance.md)
- [Without the internet](deploy/airgap.md): a package to carry in

## Understand how it works

- [The speech models](desktop/models.md): which, and why
- [Speaker by speaker](desktop/engines.md): the hybrid and Pandemonium, their limits
- [Who is who](desktop/voices.md): how a voice gets a name
- [Talking at once](desktop/talking-at-once.md), [the recap](desktop/recap.md) and
  [slides](desktop/slides.md)
- [What it does not do](desktop/limitations.md)

## Look something up

- [Settings](desktop/settings.md): every option, variable and settings key
- [The phone API](desktop/api-phone.md), a contract, and [the web UI's routes](desktop/api-web.md)
- [Agents (MCP)](desktop/agents.md) and [the tools](desktop/tools.md)
- [The chart's values](deploy/values.md) and [the kind scripts](deploy/kind-reference.md)

## See what was tested

- [How AudioCool was tested](EVALUATION.md), at a glance
- [The data](evaluation/data.md), [what is not measured](evaluation/not-measured.md),
  [the automated tests](evaluation/automated-tests.md)
- [Speech recognition](evaluation/speech-recognition.md), [word times](evaluation/word-times.md),
  [voices](evaluation/voices.md), [talking at once](evaluation/talking-at-once.md),
  [summaries and slides](evaluation/summaries-and-slides.md), [recording](evaluation/recording.md)
- [Installing and hosting](evaluation/deployment.md), [GPUs](evaluation/gpu.md),
  [sign-in, teams and sharing](evaluation/teams.md)

## Work on it

- [Developing AudioCool](DEVELOPMENT.md): building the app, its tests, releases
- [The desktop's code](desktop/development.md): its tests, and where things are
- [Tests of the chart](deploy/tests.md) and its scripts

## How these pages are kept

They follow one plan: `desktop/tests/test_docs.py` fails when a link or a section the code names
goes stale, a page is off this map, or one grows too long.

- **One job a page**, the conclusion first, a picture where the subject has a shape, and numbers
  as graphs titled with their finding.
- **Shown, folded, cut**: what the page's job needs is shown, the complete reference folded,
  history and repetition cut.
- **One home a fact**: options in [Settings](desktop/settings.md), chart values in
  [the chart's values](deploy/values.md), measurements in the record.
- **The same words and sections** everywhere: *What you need*, *Steps*, *Check that it worked*,
  *See also*.
- **The code is the truth**: a page changes with the code it describes, and code names it from
  the repository's top (`docs/desktop/engines.md`, "The hybrid").
- **Open data only**: a measurement is an entry of the record with its data's source and licence,
  the method, the result and who or what checked it; nothing from a private recording.
