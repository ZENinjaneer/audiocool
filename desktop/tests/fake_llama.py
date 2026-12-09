"""Stands in for llama.cpp's server in tests: fake_llama.py PORT [die].

Says it's loading for a moment, then answers chat completions with "Reply to: <the prompt's start>",
and keeps each request in requests.jsonl beside its log.

A test can say what the next replies are: each line of replies.jsonl, beside requests.jsonl, is
one reply, taken in order, ``{"content": <text, or a value sent as JSON>, "finish": "stop"}``
("length": the reply ran out of tokens). With no line left it answers as above.

It says how fast it "writes", as llama.cpp's server does with every reply: a hundred tokens a
second, or half a token started as ``fake_llama.py PORT slow`` (a model that isn't all on the GPU).
Started as ``fake_llama.py PORT loading`` it never finishes loading the model, and as
``fake_llama.py PORT stall`` it takes a minute over every reply.
"""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(sys.argv[1])
MODE = sys.argv[2] if len(sys.argv) > 2 else "ok"
if MODE == "die":
    print("error: out of memory loading the model", flush=True)
    sys.exit(1)
SPEED = 0.5 if MODE == "slow" else 100.0
STARTED = time.monotonic()
LOG = Path(sys.argv[3]) if len(sys.argv) > 3 else None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            loading = MODE == "loading" or time.monotonic() - STARTED < 0.3
            self.send(503 if loading else 200, {"status": "loading model" if loading else "ok"})
        else:
            self.send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/completion":
            # The few words the app asks for as the server starts, to see how fast it writes.
            return self.send(200, {"content": " four, five, six,", "timings": {"predicted_n": body.get("n_predict"), "predicted_per_second": SPEED}})
        if LOG:
            with open(LOG, "a") as f:
                f.write(json.dumps({**body, "authorization": self.headers.get("Authorization")}) + "\n")
        if MODE == "stall":
            time.sleep(60)
        prompt = body["messages"][0]["content"]
        content, finish = f"Reply to: {prompt[:30]}", "stop"
        script = LOG.with_name("replies.jsonl") if LOG else None
        if script is not None and script.exists():
            lines = script.read_text().splitlines()
            if lines:
                script.write_text("".join(line + "\n" for line in lines[1:]))
                said = json.loads(lines[0])
                content, finish = said["content"], said.get("finish", "stop")
                if not isinstance(content, str):
                    content = json.dumps(content)
        self.send(200, {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}],
                        "timings": {"predicted_n": max(len(content.split()), 4), "predicted_per_second": SPEED}})


print("listening", flush=True)
ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
