# Independent analytics heartbeat clock
Cron-only Cloudflare Worker. Every five minutes, inspect the public aggregate feed; if it is at least 30 minutes old, inspect the fixed GitHub heartbeat workflow's recent main-branch runs and dispatch only if no active or very recent run exists. The workflow retains its own concurrency, 28-minute collection cadence, existing X daily limits and provider credentials. Dispatch acceptance is not proof of collection. There are no public routes, new social credentials or changes to publishing schedules.

## Deploy
Use an authenticated Wrangler CLI and a fresh fine-grained GitHub PAT restricted to Draztik99/coinoswap, repository Actions: read/write (Metadata read is automatic). This permission is repository-wide, not workflow-scoped; the Worker code fixes the endpoint. Choose an expiry and keep the token out of source/chat/logs. From the repository root:

    cd infra/cloudflare-analytics-heartbeat
    node --test test.mjs
    npx wrangler login
    npx wrangler secret put GITHUB_ACTIONS_TOKEN
    npx wrangler deploy

If the secret command offers to create the Worker, accept. If the CLI requires a first deployment instead, deploy then immediately set the secret. Verify workers.dev and preview URLs are off, cron is */5 * * * *, and logs show fresh or dispatch_accepted_not_verified. GitHub Actions must show a workflow_dispatch run and dashboard-heartbeat/heartbeat.json generated_at must advance. Verify at least two independent cycles before disabling any backup. Keep GitHub schedule and existing audit as secondary safeguards. No paid API allowance is increased. Remove cron via crons=[] and redeploy to stop the clock.
