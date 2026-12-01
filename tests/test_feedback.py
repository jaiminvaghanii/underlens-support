# Tests the support form handler against a fake GitHub and Slack: python3 tests/test_feedback.py
import json, os, sys, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "api"))
calls, fail = [], set()

class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        target = "github" if self.path.startswith("/repos/") else "slack"
        calls.append((target, self.path, dict(self.headers), body))
        if target in fail:
            self.send_response(500); self.end_headers(); return
        out = json.dumps({"html_url": "https://github.com/me/feedback/issues/7"} if target == "github" else {}).encode() if target == "github" else b"ok"
        self.send_response(201 if target == "github" else 200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{fake.server_address[1]}"
os.environ.update(GITHUB_API=base, GITHUB_REPO="me/feedback", GITHUB_TOKEN="test-token", SLACK_WEBHOOK_URL=base + "/slack")
import feedback
app = ThreadingHTTPServer(("127.0.0.1", 0), feedback.handler); app.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=app.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{app.server_address[1]}/api/feedback"

def send(payload, raw=None):
    data = raw if raw is not None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

old = (time.time() - 30) * 1000
good = {"kind": "problem", "message": "The prompter @octocat goes <behind> windows.\n```js\nx```", "email": "a@b.co", "system": "Linux", "started": old}
results = []
def check(name, cond): results.append((name, cond)); print(("PASS " if cond else "FAIL ") + name)

calls.clear(); s, r = send(good)
gh = [c for c in calls if c[0] == "github"]; sl = [c for c in calls if c[0] == "slack"]
check("valid -> 200", s == 200 and r["ok"])
check("issue created with token", gh and gh[0][2].get("Authorization") == "Bearer test-token" and gh[0][1] == "/repos/me/feedback/issues")
body = gh[0][3]["body"]
check("issue title", gh[0][3]["title"] == "[Problem] The prompter @octocat goes <behind> windows.")
check("message fenced past its backticks", "````text\n" in body and body.count("````") == 2)
check("slack links issue", "issues/7|GitHub issue" in json.dumps(sl[0][3]))
check("slack escapes <>", "&lt;behind&gt;" in json.dumps(sl[0][3]))

calls.clear(); fail.clear(); fail.add("github"); s, r = send(good)
check("github down -> still 200", s == 200)
check("slack says only copy", "only copy" in json.dumps([c for c in calls if c[0] == "slack"][0][3]))
calls.clear(); fail.clear(); fail.add("slack"); s, r = send(good); check("slack down -> 200", s == 200)
calls.clear(); fail.clear(); fail.update({"slack", "github"}); s, r = send(good); check("both down -> 502", s == 502 and not r["ok"])
fail.clear()

calls.clear()
check("short -> 400", send({**good, "message": "hi"})[0] == 400)
check("bad email -> 400", send({**good, "email": "nope"})[0] == 400)
check("bad kind -> 400", send({**good, "kind": "x"})[0] == 400)
check("bad json -> 400", send(None, raw=b"{oops")[0] == 400)
check("too long -> 400", send({**good, "message": "x" * 5001})[0] == 400)
check("huge body -> 413", send(None, raw=b"x" * 30000)[0] == 413)
check("honeypot -> 200", send({**good, "website": "spam.com"}) == (200, {"ok": True, "message": "Thanks, your message was sent."}))
check("too fast -> 200", send({**good, "started": time.time() * 1000})[0] == 200)
check("no upstream calls for rejects or spam", calls == [])
calls.clear(); s, r = send({**good, "email": "", "system": "Hacker"})
check("no email, odd system -> 200", s == 200 and "not given" in calls[0][3]["body"] and "no email given" in calls[0][3]["body"])
del os.environ["SLACK_WEBHOOK_URL"]; calls.clear(); s, r = send(good)
check("missing slack setting, github ok -> 200", s == 200)
print(sum(c for _, c in results), "of", len(results), "passed")
