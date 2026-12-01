// Sends the support form without leaving the page. If sending fails, the message stays
// in the form so it can be sent again.
const form = document.getElementById("feedback");
const status = document.getElementById("feedbackStatus");
const send = form.querySelector('button[type="submit"]');
const started = Date.now();

function show(message, kind = "") {
  status.textContent = message;
  status.className = `status ${kind}`;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  if (data.message.trim().length < 10) {
    show("Please write a little more, so we can help.", "error");
    form.message.focus();
    return;
  }
  if (data.email && !form.email.checkValidity()) {
    show("That email address doesn't look right. Check it, or leave it empty.", "error");
    form.email.focus();
    return;
  }

  send.disabled = true;
  show("Sending…");
  try {
    const response = await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...data, started }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || !result.ok) throw new Error(result.message || "");
    form.reset();
    show(data.email
      ? "Thanks, your message was sent. We'll reply by email."
      : "Thanks, your message was sent.", "done");
  } catch (error) {
    show(error.message || "Your message couldn't be sent. Check your connection and try again.", "error");
  } finally {
    send.disabled = false;
  }
});
