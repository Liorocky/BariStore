# BariStore supporter rankings

Every six hours GitHub Actions combines GitHub Sponsors with Buy Me a Coffee receipts. Only the top ten display names for this UTC month and all time go into supporters.json. Missing credentials or failed requests leave the last published file in place.

## Connect the Worker

1. In the Cloudflare dashboard, create a D1 database for this project. Bind it to the baristore-supporters Worker as **DB**. Tables are created on first use.
2. Replace the starter script with [worker.mjs](worker.mjs) and deploy. Keep request body logging disabled.
3. In Buy Me a Coffee → Integrations create a webhook for **donation.created** and **donation.refunded**. Set its URL to `https://baristore-supporters.barismertdemirci.workers.dev/webhook`. Keep delivery off during setup.
4. Save the webhook's signing secret only in the Worker as **BMC_SIGNING_SECRET**. Generate an independent random 32-byte value with a password manager or `openssl rand -hex 32`. Save it as **COFFEE_READ_TOKEN** in both Worker secrets and BariStore repository Actions secrets. Never put secrets in URLs, issues or commits.
5. Check [health](https://baristore-supporters.barismertdemirci.workers.dev/health) for ready=true. This checks configuration only. Enable delivery and send a dashboard test. Expect HTTP 200 and test=true. Test deliveries never enter the ranking.
6. Set **SPONSORS_TOKEN** in GitHub Actions secrets for the owner's GitHub Sponsors GraphQL query. Run [Public supporter rankings](https://github.com/barismd/BariStore/actions/workflows/supporters.yml) on main. Review its summary. Recheck the script digest in the workflow whenever build.py changes.

## Private history and consent

The Worker keeps the payment ID, timestamp, currency, amount and status flags in D1. It drops messages, email, supporter names and raw payloads. A refund overrides an earlier receipt or a historical import even when events arrive out of order. Only one-time payments count. Subscription state changes do not prove a payment.

The provider's webhook schema does not guarantee that a supplied name is public. New receipts appear as Anonymous until the owner confirms a public display name for that payment. Anonymous or hidden-name flags override the map. Exclude any receipts that must not be listed. Public Git history persists.

Use **PAYMENTS_JSON** as a private Actions secret for past payments and approved names. Merge with existing settings. The example below is fictional. Use the numeric Buy Me a Coffee payment ID, Unix seconds in UTC, the total paid and the currency. Do not multiply the total by the number of coffees. Do not import private or refunded payments.

```json
{
  "coffees": [
    {"id":101,"stamp":1769904000,"amount":"5.00","currency":"USD","public":true,"paid":true,"anonymous":false},
    {"id":102,"stamp":1769904000,"amount":"3.00","currency":"USD","public":true,"paid":true,"anonymous":true}
  ],
  "coffeeNames":{"101":"Demo"},
  "excludeCoffee":["103"],
  "usdRates":{"EUR":"1.10"},
  "aliases":{"coffee:Demo":["person-1","Demo"],"gh:sample":["person-1","Demo"]}
}
```

Only map consenting accounts you know belong together. Supply USD conversion rates for every non-USD currency. For recurring GitHub Sponsors, also supply a payments array of confirmed receipts with login, id, date, paid and usd. Set replaceOneTime to true only when the array also includes all one-time GitHub payments.

## Test locally

Run `python3 test_lists.py` and `node test_worker.mjs` (Node 24). No provider account or production data is needed. The offline snapshot command `python3 -I build.py --offline < /private/receipts.json` expects an array of confirmed payments with unique string id, date, paid, public, usd and optional name. It is separate from the automatic ledger above.

[Webhook guide](https://help.buymeacoffee.com/en/articles/15743173-how-to-setup-and-use-buy-me-a-coffee-webhooks) · [Event fields](https://cdn.buymeacoffee.com/assets/integrations/bmc-webhooks-openapi.json)
