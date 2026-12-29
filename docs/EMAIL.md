# Email delivery and verification

Zenith sends verification, password-reset, email-change and revision-reminder emails from the backend. It
records every send in the `email_deliveries` table with:

- the provider;
- the status;
- the provider's message ID;
- the number of attempts;
- any error.

It never stores message bodies, links or tokens. The verify-email page shows the real status, and never says
"sent" unless the provider accepted the message.

| Status | Meaning |
|---|---|
| `accepted` | The provider accepted the message (Resend returned a message ID, or the SMTP server took it). |
| `delivered` / `delayed` / `bounced` / `complained` | Reported later by the provider's webhook (Resend only). |
| `failed` | The provider rejected the message or couldn't be reached. Temporary errors are retried twice first. |
| `not_configured` | No provider is set up, so nothing was sent. |
| `logged` | Development only: no provider is set, so the message was printed in the API log (`[dev-mail]`). |

## 1. Choose a provider

**Resend (recommended).** It's an HTTP API, returns a message ID, and reports delivered and bounced events.

1. Create an account at resend.com.
2. Under **Domains**, add a sending domain. A subdomain such as `mail.yourdomain.com` keeps your main domain's reputation separate.
3. Add the DNS records Resend shows (next section) and wait until the domain shows **Verified**.
4. Under **API Keys**, create a key with *Sending access* only.
5. Set these in `.env`:
   ```
   RESEND_API_KEY=re_...
   EMAIL_FROM=Zenith <no-reply@mail.yourdomain.com>
   ```
6. Optional, for delivered and bounced status: under **Webhooks**, add `https://YOUR_DOMAIN/api/v1/webhooks/resend` with the events `email.delivered`, `email.bounced`, `email.complained`, `email.delivery_delayed` and `email.failed`. Copy its signing secret into `RESEND_WEBHOOK_SECRET`. Zenith checks the signature and rejects anything older than 5 minutes.

Without a verified domain, Resend only lets you send to the email address of your own Resend account, from `onboarding@resend.dev`. Zenith will report other recipients as `failed`, with Resend's explanation.

**Any SMTP service** (Brevo, Amazon SES SMTP, SendGrid, Mailgun, or Gmail with an app password for small personal use):

```
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587            # 465 for implicit TLS
SMTP_USER=...
SMTP_PASSWORD=...
EMAIL_FROM=Zenith <no-reply@mail.yourdomain.com>
```

SMTP reports `accepted` when the server takes the message. Bounces then arrive in the sender's mailbox rather than in Zenith.

## 2. DNS records for your sending domain

The provider gives you the exact values. Copy them; don't type them by hand.

| Record | Purpose | Typical form |
|---|---|---|
| SPF (TXT) | Authorises the provider's servers to send for the domain | `v=spf1 include:<provider value> ~all` on the sending subdomain, or on its bounce subdomain for Resend (`send.mail…`) |
| DKIM (TXT or CNAME) | Signs messages so receivers can verify them | `resend._domainkey.mail.yourdomain.com`, or the provider's selector names |
| MX (Resend / SES) | Receives bounces for the return path | On the bounce subdomain the provider names |
| DMARC (TXT) | Tells receivers what to do with mail that fails the checks | `_dmarc.yourdomain.com  v=DMARC1; p=none; rua=mailto:dmarc@yourdomain.com`. Start with `p=none`, then move to `quarantine` once reports look clean. |

Only one SPF record is allowed per name. If one exists, merge the `include:` into it.

Domain authentication is complete only when the provider's dashboard shows the domain as **Verified**. Zenith can't check DNS for you.

## 3. Check the configuration

```powershell
cd backend
.venv\Scripts\python -m app.services.mailer --check
.venv\Scripts\python -m app.services.mailer --send-test you@yourmailbox.com
```

`--check` prints the active provider, the sender and any configuration problems; no secrets are shown. `--send-test` sends a real email and prints the provider's status and message ID. Then confirm it actually arrived in the inbox.

The same information is available in the app at `GET /api/v1/admin/email`, along with counts for the last 24 hours and the most recent failures (recipients masked). `POST /api/v1/admin/email/test {"to": "..."}` sends a test email. In development any signed-in user can open these. In production only accounts listed in `ADMIN_EMAILS` can; everyone else gets 404.

## 4. End-to-end check

1. Restart the API after editing `.env`.
2. Sign up with a real mailbox you can open.
3. The verify-email page should say **Sent: accepted by the email provider**. With the webhook configured, it changes to **Delivered** within about a minute.
4. Open the email, then select **Verify email**. Onboarding starts, then the Dashboard.
5. Open the same link again. It should say *This link was already used*.

## How verification works

- **Tokens:** 256-bit random values. Only their SHA-256 hash is stored.
  - Each token is tied to the user and to the address it was sent to.
  - Tokens can be used once and expire after `EMAIL_VERIFY_TTL_MINUTES` (default 60).
- **Errors:** a link that is invalid, expired, already used, replaced by a newer one, or sent to an old address is refused with a specific message.
- **Resend:**
  - A new link replaces the old one only after the provider accepts the new email. If sending fails, the earlier link still works.
  - The cooldown is `VERIFICATION_RESEND_COOLDOWN_SECONDS` (60 by default), or 10 seconds after a failed attempt.
  - There's a cap of `VERIFICATION_RESEND_HOURLY_LIMIT` emails per hour, on top of the per-IP auth rate limit.
- **Registration:**
  - The account is saved before the email is sent, so a provider failure never loses it.
  - Registering again with the same unverified address and password re-sends the link. A different password gets "account exists".
- **Wrong address:** an unverified user can correct a mistyped address from the verify page (password required). Links sent to the old address stop working.
- **Logs:** each send is logged as `email.accepted`, `email.retry`, `email.failed` or `email.not_sent`, with the provider, a masked recipient, the message ID and the error. Raw tokens and credentials are never logged. The exception is development console mode, which prints the message so you can open the link.
