# Underlens support

The website for the Underlens Teleprompter Chrome extension: its home page, privacy policy and support form. Hosted on Vercel.

- `index.html`: home page, with features, how it works, Linux help and the support form
- `privacy/index.html`: privacy policy. Update its "Last updated" date whenever you change it.
- `assets/`: stylesheet, icon, screenshot, and `feedback.js` for the form
- `api/feedback.py`: receives the form. Records each message as an issue in a private GitHub repository and posts it to Slack. If one fails, the other still gets the whole message.
- `tests/test_feedback.py`: tests the form handler against a fake GitHub and Slack: `python3 tests/test_feedback.py`

Plain HTML and one Python function with no dependencies, so there is no build step.

## Setting up Vercel

1. Create a **private** GitHub repository for the messages, for example `underlens-feedback`.
2. Create a fine-grained GitHub token at https://github.com/settings/personal-access-tokens: access to that one repository only, with **Issues: Read and write**.
3. Create a Slack incoming webhook for the channel that should get messages: https://api.slack.com/messaging/webhooks
4. In Vercel, import this repository (no framework, no build command), then add these environment variables:

   | Name | Value |
   |---|---|
   | `SLACK_WEBHOOK_URL` | The Slack webhook address |
   | `GITHUB_TOKEN` | The token from step 2 |
   | `GITHUB_REPO` | The private repository, as `owner/name` |

5. Deploy, then send a test message from the form.

Keep the webhook and the token only in Vercel. Anyone with the webhook can post to your channel, and anyone with the token can write to the repository.

## Previewing

`python3 -m http.server` here serves the pages at http://localhost:8000. The form needs Vercel to send.
