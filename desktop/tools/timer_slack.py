"""Runs a command with Linux timer slack set for it: its timers wake up as much as that late, as
on a computer whose timers are coarse (Windows wakes a timer on its own tick, 15.6 ms apart, unless
a program asks for finer). The slack is kept by the command and by every thread and process it
starts. For Chrome's --renderer-cmd-prefix, so that only the browser's page processes get it,
while its fake microphone, in another process, keeps time:

    --renderer-cmd-prefix="<python> tools/timer_slack.py"

or on its own: ``timer_slack.py command args...``. TIMER_SLACK_NS in the environment sets the
slack (default 15 600 000, 15.6 ms). With TIMER_SLACK_LOG set to a file, each process started
says there what it got, a line of "pid slack-ns" (a sandboxed page process's own /proc files
can't be read from outside). Linux only.
"""

import ctypes
import os
import sys

PR_SET_TIMERSLACK = 29
DEFAULT_NS = 15_600_000


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ns = int(os.environ.get("TIMER_SLACK_NS", DEFAULT_NS))
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_TIMERSLACK, ns, 0, 0, 0) != 0:
        sys.exit(f"timer_slack: prctl(PR_SET_TIMERSLACK) failed: {os.strerror(ctypes.get_errno())}")
    log = os.environ.get("TIMER_SLACK_LOG")
    if log:
        with open(log, "a") as f:
            f.write(f"{os.getpid()} {open('/proc/self/timerslack_ns').read().strip()}\n")
    os.execv(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
