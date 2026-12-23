# Invite-only access preparation

Owner • Project maintainer · 2026-12-22 · [Index](index.md) · [Context retrieval](contextual.md)

**Public access is disabled.** There is no selected domain, configured team, live Google or MFA policy, DNS record, application audience, tunnel or production user in this work. The Mac's existing local notebook remains separate. The gateway tests use in-memory transports, signed synthetic identities and temporary databases.

## Provisioning plan

1. After an approved hostname is available, create a Cloudflare Access self-hosted application for the exact HTTPS hostname covering every path. Restrict the application to approved Google identities and require MFA. Disable alternate login methods, service tokens and bypass policies. Require HTTPS at the edge, disable application caching and avoid transformations of the client scripts and security headers. Confirm an anonymous browser, an uninvited Google account and a login lacking MFA cannot reach any application route. Do this before connecting an origin.
2. Record the team label, application audience and exact lowercase hostname privately. Place the policy outside the repository in a user-owned directory with mode 0700. Use a regular file with mode 0600, no symlinks and lowercase individual email addresses. The example below is deliberately disabled. Replace the placeholders only in private storage. There can be zero or one owner and up to 100 readers in total.
3. Once provisioning is separately authorized, set the private policy's enabled field to true and use the explicit local command below. The launcher reserves only IPv4 loopback ports 8788 and 8790. It creates a per-launch in-memory secret and passes it to a separate study process with local-only model access. No secret goes in the command line or policy. The gateway can fetch the team's signing keys. Starting this helper does not create a tunnel.
4. Only after independent access-policy verification, the intended tunnel origin is `http://127.0.0.1:8790`. Preserve the public Host, Access assertion, HTTPS forwarded protocol and HTTPS Cloudflare visitor scheme. Never expose port 8788, the Mac notebook on 8787, oMLX or a wildcard listener. Verify the deployed header shape, cookie and logout flow on a test account before inviting anyone. Incompatible headers must cause denial.
5. An invited owner signs in through Access and opens `/api/identity`. This read-only route returns that identity's own lowercase principal digest and readiness, without opening the workspace. Verify the identity personally, copy the returned digest into the owner's private `principal` field and restart the launcher. The digest is SHA-256 of issuer, a single LF and the signed subject. Until the owner is pinned the application refuses owner sessions. A pinned owner can use their Mac study workspace remotely. The admin, review, replay, raw trace and decision routes remain local.
6. Invite each tester in both Access and the local policy. Testers may start with just an exact email invite. A local principal pin also binds the invitation to a particular signed subject and is recommended before testing with sensitive information. There is no signup or automatic domain-wide enrollment. Use a separate browser profile for each account.

```json
{
  "enabled": false,
  "team": "example-team",
  "audience": "replace-with-application-audience",
  "host": "study.example.test",
  "readers": [
    {"email": "owner@example.test", "role": "owner"},
    {"email": "reader@example.test", "role": "tester"}
  ]
}
```

```sh
python -B -m knowgraph.access_launch --enable-loopback --config "$HOME/.config/knowgraph/access.json"
```

## Verification boundary

Every forwarded request, including static assets, requires a signed application assertion. The gateway checks RS256 with PyJWT, the exact team issuer, one matching application audience, issue time, validity start, expiration, subject, application type and invited email. A signed Access identity can omit the separate email verification flag, consistent with the [Cloudflare application token example](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/application-token/). If present the flag must be true. Service markers, ambiguous headers and caller-supplied study identities are rejected. The signed email does not on its own prove the Google or MFA policy. Those controls must be enforced and verified at Access.

Keys come only from the fixed team HTTPS certificate endpoint. Redirects and environment proxies are disabled. The cache accepts at most 16 keys and 256 KiB, refreshes after five minutes and fails closed on refresh failure. An unfamiliar key can temporarily deny access during rotation. The gateway reconstructs the upstream request on loopback using only the derived role, principal, secret and protocol headers. Responses use private no-store, frame denial and a same-origin content policy. Neither user credentials nor upstream cookies are forwarded. The launcher disables access logs. The service worker stores no responses.

The session cookie is host-only, Secure, HttpOnly and SameSite Strict. Sessions expire after at most 15 minutes or the initial assertion's expiration. Four sessions per identity and 120 authenticated requests per minute per principal are allowed. The browser obtains the session token from `GET /api/state`. Every POST requires the matching cookie, exact HTTPS Origin, JSON body and `X-Study-Token`. An absent, stale or different-account session cannot perform a write. Requests are limited to 16 KiB and upstream replies to 16 MiB. Very large histories may require pagination in a future version.

## Consent, logout and revocation

Tester workspaces are private to the principal under the Mac's study home. Participation requires explicit acceptance of disclosure `full-review-v2`. The Mac owner can review consenting testers' profiles, conversations, evidence, bookmarks, feedback, reflections and traces locally. A Mac administrator can access files. Detailed traces older than 30 days are purged on ledger access. Testers can withdraw consent to stop participation and dashboard access, or separately delete their test data. Withdrawal alone retains existing records. Both actions end the reader's app sessions. Removing an invitation does not erase data or withdraw existing consent.

Logout sends `POST /api/logout` with an empty JSON object, then navigates to `/cdn-cgi/access/logout`. This ends the current application session. It does not guarantee sign-out from Google. To revoke access, atomically remove the invitation locally, revoke Access sessions and remove the reader from the Access policy. An observed policy change clears all app sessions. A missing, unsafe or disabled file blocks access. Restart for owner pin, hostname, team or audience changes. The gateway rechecks authorization when an upstream call returns and suppresses stale responses. A write already committed upstream cannot be rolled back by logout or revocation.

## Evidence and remaining checks

Run `python -B -m pytest -q tests/test_access_gateway.py` in the project environment. The suite exercises two separate users, owner onboarding and pinning, signed claim validation, same-origin checks, revocation during a request, session expiry, stale account switching, consent, deletion, local review visibility and denied privileged routes. The exact production Access cookie, edge policy, TLS termination and forwarding headers remain unverified. No deployment is authorized by these tests.
