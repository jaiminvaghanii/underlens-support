"""Receives the support form and passes each message on to the developer.

Every message is recorded as an issue in a private GitHub repository, and posted to
Slack. If one of them fails, the other still gets the whole message, so nothing is
lost; only if both fail does the visitor see an error and keep their text to retry.

Settings, in the Vercel project's environment variables:
  SLACK_WEBHOOK_URL  Slack incoming webhook. Keep it secret: anyone with it can post.
  GITHUB_TOKEN       Fine-grained token with "Issues: read and write" on GITHUB_REPO only.
  GITHUB_REPO        The private repository that records messages, as owner/name.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler

KINDS = {"question": "Question", "problem": "Problem", "idea": "Idea"}
SYSTEMS = {"", "Windows", "macOS", "Linux", "ChromeOS", "Other"}
MAX_MESSAGE = 5000
MAX_BODY = 20_000
MIN_SECONDS = 3  # people take longer than this to write; simple bots don't
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
TIMEOUT = 8


class Rejected(Exception):
    """The form was filled in wrongly; the message is shown to the visitor."""


def read_form(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        raise Rejected("Something went wrong sending the form. Please try again.")
    if not isinstance(data, dict):
        raise Rejected("Something went wrong sending the form. Please try again.")
    text = lambda key, limit: str(data.get(key) or "").strip()[:limit]

    kind = text("kind", 20)
    message = str(data.get("message") or "").strip()
    email = text("email", 254)
    system = text("system", 20)
    if kind not in KINDS:
        raise Rejected("Choose what this is about.")
    if len(message) < 10:
        raise Rejected("Please write a little more, so we can help.")
    if len(message) > MAX_MESSAGE:
        raise Rejected(f"Please keep it under {MAX_MESSAGE} characters.")
    if email and not EMAIL.match(email):
        raise Rejected("That email address doesn't look right. Check it, or leave it empty.")
    if system not in SYSTEMS:
        system = ""
    return {
        "kind": kind,
        "message": message,
        "email": email,
        "system": system,
        # The hidden field and the time taken catch most automated spam.
        "spam": bool(data.get("website")) or not is_slow_enough(data.get("started")),
    }


def is_slow_enough(started):
    try:
        return time.time() - float(started) / 1000 >= MIN_SECONDS
    except (TypeError, ValueError):
        return False


def post_json(url, payload, headers=None):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "underlens-support", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        body = response.read()
    return json.loads(body) if body.strip().startswith(b"{") else {}


def fenced(text):
    """Puts text in a code block, so mentions and formatting in it do nothing."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def title_for(form):
    first_line = form["message"].splitlines()[0]
    short = first_line[:70] + ("…" if len(first_line) > 70 else "")
    return f"[{KINDS[form['kind']]}] {short}"


def record_issue(form):
    """Creates the issue and returns its web address."""
    repo, token = os.environ.get("GITHUB_REPO"), os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        raise RuntimeError("GITHUB_REPO or GITHUB_TOKEN is not set")
    details = [f"**Type:** {KINDS[form['kind']]}",
               f"**Computer:** {form['system'] or 'not given'}",
               f"**Reply to:** {form['email'] or 'no email given'}"]
    body = "\n".join(details) + "\n\n" + fenced(form["message"]) + "\n\n_Sent from the Underlens support form._"
    issue = post_json(
        f"{os.environ.get('GITHUB_API', 'https://api.github.com')}/repos/{repo}/issues",
        {"title": title_for(form), "body": body},
        {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28"},
    )
    return issue.get("html_url", "")


def slack_escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def notify_slack(form, issue_url, issue_error):
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url:
        raise RuntimeError("SLACK_WEBHOOK_URL is not set")
    message = form["message"]
    if len(message) > 2800:  # Slack's limit per block is 3000
        message = message[:2800] + "…"
    facts = [f"*Computer:* {slack_escape(form['system'] or 'not given')}",
             f"*Reply to:* {slack_escape(form['email']) if form['email'] else 'no email given'}"]
    if issue_url:
        facts.append(f"*Recorded:* <{issue_url}|GitHub issue>")
    else:
        facts.append(f"*Not recorded on GitHub* ({slack_escape(issue_error)}). This is the only copy.")
    heading = f"New {KINDS[form['kind']].lower()} from the Underlens site"
    post_json(url, {
        "text": heading,
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*{heading}*"}},
            {"type": "section", "text": {"type": "mrkdwn", "text": "```" + slack_escape(message).replace("```", "`​``") + "```"}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text": "  ·  ".join(facts)}]},
        ],
    })


def deliver(form):
    """Returns True when at least one copy of the message reached the developer."""
    issue_url, issue_error = "", ""
    try:
        issue_url = record_issue(form)
    except (urllib.error.URLError, OSError, RuntimeError, ValueError) as error:
        issue_error = describe(error)
        print(f"GitHub: {issue_error}")
    try:
        notify_slack(form, issue_url, issue_error)
    except (urllib.error.URLError, OSError, RuntimeError, ValueError) as error:
        print(f"Slack: {describe(error)}")
        return bool(issue_url)
    return True


def describe(error):
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return type(error).__name__ if not str(error) else str(error)[:120]


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.reply(413, "That message is too long. Please shorten it.")
        try:
            form = read_form(self.rfile.read(length))
        except Rejected as problem:
            return self.reply(400, str(problem))
        if form["spam"]:
            return self.reply(200, "Thanks, your message was sent.")  # don't tell bots
        if not deliver(form):
            return self.reply(502, "Your message couldn't be sent just now. Please try again in a few minutes.")
        return self.reply(200, "Thanks, your message was sent.")

    def do_GET(self):
        self.reply(405, "Send the form to this address.")

    def reply(self, status, message):
        body = json.dumps({"ok": status == 200, "message": message}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
