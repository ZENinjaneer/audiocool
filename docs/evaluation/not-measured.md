# What is not measured

What no figure of [how AudioCool was tested](../EVALUATION.md) shows, stated plainly so that none
is taken for more than it is. Each item links to the entry that says more.

## Every figure

- **No figure has been checked by a person.** Every one is an agent's run, and some an agent's
  check too ([the marks](../EVALUATION.md#who-did-the-testing-and-who-checked-it)).
- **Many runs can't be repeated from this repository alone.** The scripts of the speech
  recognition on AMI, of the voice studies, of every word-time entry, of talking at once, of the
  music laid under meetings and of the GPU hold's runs are kept outside it, and so are those of
  several probes of the kind clusters; each entry says which.
- **Most runs were made once**, and most figures have no interval. Repeated: the word-time study
  of AMI on ICSI's meetings, and the one against known boundaries on the rest of LibriSpeech's
  `test-clean` and its `test-other` ([Word times](word-times.md)); one meeting, eleven times with
  the GPU held and six without ([A GPU held for the server](gpu.md#a-gpu-held-for-the-server)).
  95 % intervals are given for the change to speech detection and the newer systems of December
  2026 ([Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop)), for
  [Pandemonium's speakers for the hybrid](speech-recognition.md#pandemoniums-speakers-for-the-hybrid),
  for [a voice heard another way](voices.md#a-voice-heard-another-way), and in every word-time
  entry.

## Speech and voices

- **The newer recognizers in the app.** Of Cohere Transcribe 2.0, SE-DiCoW, DiCoW v3.3 and their
  combination, only the combination is in the app (the hybrid engine) and was run as its jobs run
  ([The hybrid, as the app runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it)); the
  others were run through the benchmark's own scripts only. No model that would restore case and
  punctuation to the DiCoW models' text was tried.
- **The hybrid on meetings none of its models was trained on.** It has run on all 75 of ICSI's
  meetings
  ([Word times for the hybrid, on the rest of the ICSI meetings](word-times.md#word-times-for-the-hybrid-on-the-rest-of-the-icsi-meetings)),
  but its diarizer's card lists ICSI and AMI's training and development meetings among its
  training data, and SE-DiCoW's lists AMI without naming a part
  ([Word times for the hybrid, on more of AMI](word-times.md#word-times-for-the-hybrid-on-more-of-ami),
  [on AMI's training meetings](word-times.md#word-times-for-the-hybrid-on-amis-training-meetings)).
- **Why Cohere's timing pass leaves a repeating stretch without times**, and whether timing such a
  stretch another way would mend the two recordings where B and C made more errors than A for it
  ([Word times for the hybrid, on AMI's training meetings](word-times.md#word-times-for-the-hybrid-on-amis-training-meetings)).
- **Separating voices that speak at once.** No model that splits a recording into one voice each,
  or picks one known voice out of it, was run; only recognizers that write each speaker from a
  diarization ([Meetings, on the desktop](speech-recognition.md#meetings-on-the-desktop)).
- **Words by one model and voices by another**: how long the two jobs take, and how much of a
  transcript is left without a voice.
- **The TED-LIUM figures are older than the current speech detector**
  ([One speaker, on the desktop](speech-recognition.md#one-speaker-on-the-desktop)).
- **The rule by which the desktop names a known voice** on its own diarized voices, on real
  telephone lines and through a real call's processing.
- **Rooms**: several people at one tile of a recorded meeting, told apart by voice.
- **Ways of sounding on real voices**: how often a person's voice starts a way of its own in real
  meetings, how often the line between the bands reads a real telephone line or dial-in wrongly,
  measured on the app's own diarized voices, how samples, which now add up within a way only,
  change who is recognized, and how the band reads for a voice of a recording of two channels heard
  mixed, measured on the channel that carries it (the study's recordings are of one)
  ([Voices that sound different](voices.md#voices-that-sound-different)).
- **The diarizer's count of speakers**: right in 14 of the 16 AMI test meetings is its
  [card](https://huggingface.co/nvidia/Nemotron-3-Diarization)'s figure, not measured here
  ([docs/desktop/engines.md](../desktop/engines.md)).

## Talking at once

- **With the app's other engines.** The places were measured on the `hybrid` engine's jobs and on
  the benchmark's outputs it is built from, not on Pandemonium's, Qwen3-ASR's with the speaker
  engine's turns, or the phone's ([Talking at once](talking-at-once.md#talking-at-once)).
- **"Louder" in a meeting recorded in a browser**: not given, so not measured.

## Summaries, slides and screens

- **The summaries' accuracy**, on the phone and on the desktop.
- **Names read from a real screen recording**, of Google Meet or of Microsoft Teams.
- **Slides found in a real meeting recording**: how many are found, missed or made up, how close
  their times and boxes are. The thresholds of `desktop/audiocool_desktop/slides.py` have only been
  scored on drawn meetings
  ([Slides from a screen video](summaries-and-slides.md#slides-from-a-screen-video)).

## Recording in the browser

- **The notice that most of the sound isn't speech, on a real computer**: a window or the screen
  shared with all of a Windows computer's sound while music plays, and a room recorded on a
  laptop's microphone. It was measured only on AMI's meetings with music laid under them, at three
  levels made by scaling them ([Sound that isn't speech](recording.md#sound-that-isnt-speech)).
- **A silent share on a real computer**: what a Windows computer's Chrome or Edge gives for a window
  or the screen shared with the system's sound while the meeting plays through a device that isn't
  the default output, and how long a meeting app's sound is nothing at all while a meeting runs.
  The warning was checked only against a silent track made in the page
  ([A meeting's sound that is nothing at all](recording.md#a-meetings-sound-that-is-nothing-at-all)).
- **The Record page's capture on a real computer**: how much a Windows laptop's Chrome or Edge
  loses through the old graph, whether the new capture is whole there, what a muted microphone's
  track hands over in Chrome, and Safari at all. The runs are on Linux, with timer slack standing
  in for Windows' timers
  ([Every sample from the Record page](recording.md#every-sample-from-the-record-page)).
- **The two channels of a meeting recorded in a browser, put in step**: how often the lag between
  them is found, and how much of the echo the one track the models hear leaves, or of the person
  recording it takes away. The thresholds are reasoned and tested on generated sound only
  (`desktop/tests/test_channels.py`). An open corpus made for echo cancellation, with the far end's
  sound beside the microphone's, would be one way to measure them.

## Deployments and GPUs

- **Live text with the default model on a GPU**, but in a cluster, with the JFK clip again and
  again and another person's jobs beside it ([Live text](speech-recognition.md#live-text)).
- **The server's memory with the hybrid engine over a whole long meeting** (its GPU's is measured:
  [The hybrid, as the app runs it](speech-recognition.md#the-hybrid-as-the-app-runs-it)): in a
  cluster, only the excerpt's and the first minutes of one 49.5-minute meeting
  ([Speaker by speaker and summaries, in a cluster](gpu.md#speaker-by-speaker-and-summaries-in-a-cluster)).
  Nor the hybrid with its container held at its memory limit, the kernel taking page cache back.
- **A deployment beyond one machine's kind clusters.** The chart has run on kind clusters with the
  real proxy, provider and ingress
  ([The chart, on a kind cluster](deployment.md#the-chart-on-a-kind-cluster),
  [Sign-in, teams and sharing](teams.md)), and on one GPU
  ([The server on a GPU, in a cluster](gpu.md#the-server-on-a-gpu-in-a-cluster)), one person
  recording while another's jobs went on among it, and the summary model and Pandemonium on that
  one GPU with the speech model, on one excerpt. Not tried on any cluster: two GPUs for one pod, a
  GPU's memory running short while other programs use it (the wait for room is tested with
  stand-ins only), TLS, a Gateway API route, a machine that really has no internet (a kind node cut
  off from it has run from a package alone:
  [A package for a network without the internet](deployment.md#a-package-for-a-network-without-the-internet)),
  an instance people keep through the machine's own restart
  ([An instance people keep, on a kind cluster](deployment.md#an-instance-people-keep-on-a-kind-cluster)),
  two people recording at the same time, and a real phone paired with a deployment (nor has a phone
  run against a signed-in server at all).
