# Private error report: account prerequisite required

**No form or endpoint was built.** Pages Functions and durable storage fit on
Cloudflare's free tier, but storage is a separate resource/binding. The repository's
current deployment config does not supply one. Adding it requires an account
setting or new resource, so TASK.md explicitly says to stop at the exact step.

Read-only repository evidence:

- `ops/deploy.yml` supplies only `CLOUDFLARE_API_TOKEN` and
  `CLOUDFLARE_ACCOUNT_ID` to `ops/pages_deploy.sh`.
- That script runs `wrangler pages deploy public` for `uutistenlukija-fi`.
  There is no `functions/`, `_worker.js`, Pages Wrangler configuration,
  `kv_namespaces`, D1 database, storage namespace ID or report-reader binding in
  this checkout. The release builder/validator currently ships static files.
- The deployment's existing project API response is used only to bind successful
  deployments to the reviewed release. It does not demonstrate a storage binding
  or token scope for storage. GitHub secret values/scopes are not readable from
  the repository, and no locally supplied Cloudflare API credentials were found
  in the process environment. No claim is made that the account has no existing
  resources; their availability is unverified.

Cloudflare's current documentation confirms that Pages Functions use the Workers
Free allowance (100,000 requests/day), while static requests remain free. KV is
included with 1 GB storage, 1,000 key writes/day and 100,000 reads/day; excess free
operations fail. A namespace must already exist and be bound to the project.
Sources: [Functions pricing](https://developers.cloudflare.com/pages/functions/pricing/),
[KV pricing](https://developers.cloudflare.com/kv/platform/pricing/),
[Pages bindings](https://developers.cloudflare.com/pages/functions/bindings/).
A function's writable filesystem or memory is not durable report storage.

Exact operator prerequisite, without enabling a paid service:

1. In Cloudflare Workers & Pages, inspect `uutistenlukija-fi` → Settings →
   Bindings. Identify an existing private KV namespace suitable for reports,
   or create a free KV namespace named `uutistenlukija-error-reports`.
2. Add a **production KV namespace binding** named `ERROR_REPORTS` to that
   namespace. Keep preview separate; never let preview write production reports.
   Cloudflare requires a subsequent deployment for a binding to take effect.
3. Confirm the deployment token's account permission includes **Cloudflare Pages:
   Edit**. For an operator-only report reader, provision account-scoped **Workers
   KV Storage: Read** for that namespace/account. Namespace creation through API
   or Wrangler would additionally need **Workers KV Storage: Edit**; using the
   dashboard for creation avoids giving the deployment token that permission.
4. Return the namespace ID and confirmation of the free account/binding. A
   read-only check can then use `wrangler kv key list --remote --namespace-id
   <ID>`; each selected report can be read with `wrangler kv key get <KEY>
   --remote --namespace-id <ID>`. These commands were not run against the account.

After that prerequisite, implementation should route only `/api/virheilmoitus`
through the first-party function (`_routes.json` include); all other requests stay
static. Required message (1–4,000 characters), page address (≤2,048, same origin),
optional contact (≤200), honeypot, a bounded request body, same-origin POST and
rate/quota limits belong on the server. No third-party scripts or public GET
reader; never log report bodies or store IP addresses. KV report keys should
expire after 7,776,000 seconds (90 days), including contact and page address.
Any rate-limit identifiers must contain no raw IP, expire quickly and avoid a
claim of strict global counters from eventually consistent KV; a small global
quota can limit abuse, with a separate atomic service requiring a fresh scope
review if strict per-client enforcement is required. Operator reads must exclude
expired entries. Update the privacy notice and corrections link only when that
working private path has been implemented and verified.

No account settings, token scopes, services, production state, outgoing messages
or deployment were changed. The existing public correction route remains.
