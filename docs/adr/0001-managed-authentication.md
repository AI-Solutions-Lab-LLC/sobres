# ADR 0001: Managed Google sign-in and passwordless email sign-in

**Status: Superseded (2026-09-28): the Firebase managed sign-in it chose was
removed in 2.0.0 when sobres went local-first (#113, #114). The local web UI
keeps the deployment-token model.** The text below is the record of the earlier
decision and is not current guidance.

Previous status: Accepted, 26 September 2026, by JJ (owner). The recommended
variant stands: Firebase Authentication with Identity Platform, Google sign-in
plus passwordless email links, Google-sent mail, in the configured GCP project.
Integrated into OpenSpec 0018 wave D3 (scenarios OH6, OH18–OH20): the backend
verifies the Firebase ID token and issues its own signed session cookie, an
allowlist of verified email addresses with owner/viewer roles decides admission,
and the Terraform module enables the Identity Toolkit API, opens transport-level
access so the sign-in page loads, and binds the session signing key to the web
identity alone. Enabling the two providers and authorizing the service host stay
console steps for the owner (H0). The Auth Emulator tests and the staging check
below remain open; the fake verifier proves the server-side boundary offline.
Proposed 19 September 2026. Audited project: `aisl-509200`; the deployment project is
whatever `SOBRES_GCP_PROJECT` names (no default).
This ADR recommends a service; it does not enable it, change the accepted
authentication contract, provision resources or authorize a paid upgrade.

## Context

The owner wants Google-account sign-in and sign-in using any ordinary email
address, close integration with Google Cloud, very low cost and no email-service
operations. The owner explicitly chose **an emailed sign-in link, without a
password**, over email/password. The application already has a React frontend
and Python/FastAPI backend and plans Cloud Run hosting. Current OpenSpec 0018
describes two allowlisted Google identities; broadening sign-in methods does not
automatically authorize public access to research or licensed market data.

“No email management” means the provider sends authentication mail; the owner
does not run SMTP, maintain a mail queue or manually send login links. The
identity provider must still retain users' addresses, and privileged account
administrators can view identity records. Sobres can use stable user IDs and avoid
email addresses in routine logs/UI. No mailbox contents or Gmail API scopes are
needed. This does not provide marketing or product-notification emails.

## Recommendation

Use **Firebase Authentication with Identity Platform**, the Firebase web SDK and
Google-managed authentication emails in the existing GCP project. Enable native
Google sign-in and email-link sign-in. Use a billing-enabled Firebase/Blaze setup
for useful email-link quotas. This is the best fit for the existing Google stack
and the owner's preference for minimal operational work; that ranking is our
assessment, not a vendor guarantee.

Firebase supports both requested methods. Its client SDK requests Google-sent
template emails, so no SendGrid, SES, Resend or SMTP credentials are needed.
Use the managed sending method rather than generating links in an Admin SDK and
then building an email-delivery system ourselves.
[Google sign-in](https://firebase.google.com/docs/auth/web/google-signin),
[email-link sign-in](https://firebase.google.com/docs/auth/web/email-link-auth),
[Google-managed email delivery](https://firebase.google.com/docs/auth/admin/email-action-links).

Base Firebase Authentication also supports these methods: Identity Platform is
not technically required for Google or email links. The proposed upgraded variant
keeps the GCP identity configuration and future access controls in the same
product family, with published MAU pricing. If the owner prefers base Firebase
Auth's simpler feature set, it is a valid cheaper-at-scale variant to record
before implementation; do not upgrade a project silently.
[Product comparison](https://cloud.google.com/identity-platform/docs/product-comparison).

## Cost and email limits

Prices checked against primary documentation on the ADR date, in USD:

| Usage | Published charge or limit |
|---|---|
| Google and email authentication on Identity Platform | First 50,000 monthly active users: $0; next band through 100,000: $0.0055 per additional MAU |
| Example: 2, 100 or 1,000 active users/month | $0 authentication MAU charge within the allowance |
| Example: 60,000 active users/month | About $55/month in authentication MAU charges, assuming the full free allowance is available |
| Email sign-in links without billing (Spark) | 5 emails/day — too restrictive for practical use |
| Email sign-in links with billing (Blaze) | Published sending limit: 25,000/day; a quota, not a promise of unlimited delivery |

Use the built-in **Google** provider, not a custom OIDC connection, for this cost
model: generic OIDC/SAML has a different allowance and price. Existing account
usage, hosting and other GCP services must be counted separately. Billing-enabled
does not mean a fixed monthly subscription, and billing alerts do not cap spend.
No SMS authentication is proposed.
[Identity Platform pricing](https://cloud.google.com/identity-platform/pricing),
[Firebase sending limits](https://firebase.google.com/docs/auth/limits).

## Alternatives considered

| Service | Fit for Google + email links | Cost/operations assessment |
|---|---|---|
| **Firebase Auth / Identity Platform** | Both; Google sends authentication mail | Recommended for existing GCP deployment; expected $0 auth charge at initial scale; SDK integration/UI work still required |
| **Clerk** | Both; can send emails through Clerk's service; polished ready-made components | Strong runner-up if fastest UI integration dominates. Hobby includes 50,000 monthly retained users (MRU, a different measure from MAU); Pro listed $25/month monthly or $20/month billed annually. Adds another identity vendor and production domain/DNS setup. |
| **Supabase Auth** | Supports passwordless email flows; default sending is unsuitable for a public production app | Default SMTP is team-address-only and limited to 2 messages/hour. Custom SMTP is required for a practical production launch, contrary to the desired email operations model. |
| **Auth0** | Supports social and passwordless authentication | Production email requires a separate provider; its built-in sender is for testing. More email setup than this project needs. |

Sources: [Clerk pricing](https://clerk.com/pricing),
[Clerk-managed delivery](https://clerk.com/docs/guides/customizing-clerk/email-sms-templates),
[Clerk email links](https://clerk.com/docs/react/guides/development/custom-flows/authentication/email-links),
[Clerk production email domains](https://clerk.com/docs/guides/development/troubleshooting/email-deliverability),
[Supabase SMTP restrictions](https://supabase.com/docs/guides/auth/auth-smtp),
[Auth0 production readiness](https://auth0.com/docs/get-started/architecture-scenarios/business-to-business/launch/operations-readiness).

## Proposed integration, only after acceptance

1. Enable Firebase on **the configured GCP project** (`SOBRES_GCP_PROJECT`), verify billing and
   select the base/upgraded variant explicitly. Configure native Google and email
   links, provider-managed templates, support contact, production authorized
   domains and exact callback destinations. No new Google Cloud project needed.
2. Provide “Continue with Google” and “Email me a sign-in link.” The web email-link
   SDK handles completion; ask the user to re-enter their address on a different
   device, and never carry that address in the callback URL. Firebase's console
   requires enabling the Email/Password provider alongside email links; expose
   only the chosen passwordless UI and verify server-side admission rules for all
   enabled methods. Do not assume hiding password UI disables an API method.
3. Exchange a recently authenticated Firebase ID token at a CSRF-protected backend
   endpoint for a Secure, HttpOnly, SameSite session cookie using the Python Admin
   SDK. Validate the project, issuer, audience, expiry, revocation/disabled status
   and required verified identity; recheck application authorization on requests.
   Use attached Cloud Run service-account credentials. Do not download a JSON key.
4. Key application roles/ownership by stable provider user ID. Require explicit
   verified account-linking and test switching between Google and email links;
   never merge records just because untrusted input has the same email string.
   Preserve server-side admission controls for the research workspace. Public
   signup/access and additional data display rights are separate decisions.
5. Keep links/tokens out of logs and analytics; provide resend cooldowns, generic
   responses and recovery for expired/used links. Monitor abuse and quota errors.
   Managed sending still needs a real delivery check; it cannot guarantee inbox
   placement. Accept provider template limitations initially.

These steps are proposed architecture, not an implementation claim. Firebase's
session-cookie support avoids operating our own identity-token signing service;
CSRF controls and any separate application secrets still need an explicit design.
[Server session cookies](https://firebase.google.com/docs/auth/admin/manage-cookies).

## Effect on the Firebase API-key question

The existing Cloud Run/server-side Firestore design needs no Firebase browser
key. **If this ADR is accepted, the frontend will use Firebase web configuration,
including an `apiKey`.** That key identifies the Firebase project and is intended
to be present in browser code; it is not a confidential server secret. Restrict
it to the required Firebase APIs and keep unrelated paid API keys separate.
Authorization depends on verified identity and server policy. The backend keeps
its service-account/ADC identity. No SMTP secret is added.
[Firebase API-key guidance](https://firebase.google.com/docs/projects/api-keys).

## Validation required after acceptance

- Local/PR tests use the Auth Emulator and synthetic identities for both methods,
  session admission/denial, expiration, replay, revocation, account linking and
  CSRF. The emulator produces test links without sending real email. Production
  must reject emulator configuration and unsigned emulator tokens.
- Record emulator limitations: it cannot establish real Google consent, cloud
  IAM, email deliverability, quotas or production token verification. A separately
  authorized staging check must exercise Google login and a provider-sent email
  link end to end with designated accounts, including a second-device flow.
- Check that a successfully authenticated but unapproved identity cannot read
  workspace data or invoke research commands. A valid login is not authorization
  to consume licensed data, deploy resources or trade.

Use the [Authentication Emulator documentation](https://firebase.google.com/docs/emulator-suite/connect_auth)
to design those tests. Nothing in this ADR sends real email or creates accounts.

## Decision gate and later OpenSpec changes

The owner has selected **passwordless email links**. The service recommendation
is still **proposed**. After the owner accepts a service/variant, update OpenSpec
0018 H0/D3, OH6, the hosting design and credential inventory together. Reconcile
the old direct-Google-only/session-signing assumptions and add email-link,
account-linking, session and emulator acceptance scenarios. Until then, this ADR
is a review artifact, not an instruction to integrate Firebase or expand access.
