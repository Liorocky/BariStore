# Public supporter names

## First ranking without API access

Keep a private JSON file outside the repository. Use one row for each confirmed payment from either platform. Use a unique ID for each payment, a UTC date and the USD equivalent. Omit the name for an anonymous payment. These examples are fictional.

```json
[
  {"id":"coffee-1","date":"2026-12-02","name":"Demo","paid":true,"public":true,"usd":"3"},
  {"id":"coffee-2","date":"2026-12-04","paid":true,"public":true,"usd":"5"}
]
```

Run `python3 -I build.py --offline < /private/payments.json` in a working copy of lists. Review supporters.json before publishing only that file. Include the entire history for All time. A later automatic refresh replaces this snapshot.

## Automatic refresh

1. Protect the lists branch. Commit these files there, then review the workflow and verify that its SHA-256 matches build.py. Recalculate that pin in the workflow after every reviewed script change.
2. Configure read-only provider credentials as GitHub Actions secrets SPONSORS_TOKEN (GraphQL access to barismd sponsorships) and COFFEE_TOKEN (Buy Me a Coffee supporters). Never put them in Git, tickets, client code or logs.
3. Verify a public and a private Buy Me a Coffee test record on the actual account. Set the Actions variable COFFEE_PUBLIC_FLAG to the verified public support_visibility value, 0 or 1. Without this setting the workflow is inactive. The legacy supporters endpoint must still be available for this account.
4. Add PAYMENTS_JSON as an Actions secret if recurring GitHub sponsorships exist, if other currencies are used or if a public identity is shared between platforms. Load confirmed monthly transactions from the private GitHub export. No automatic estimate is made from the age of a tier.
5. Run python3 test_lists.py offline. Review the first output privately before enabling scheduled publication. Never commit raw exports, token files, real names of anonymous supporters or amounts. Public branch history persists even if someone later opts out.

Example private input with fictitious data

```json
{
  "payments":[{"login":"demo","id":"receipt-001","date":"2026-12-03T00:00:00Z","paid":true,"usd":"8.00"}],
  "replaceOneTime":false,
  "usdRates":{"EUR":"1.10"},
  "aliases":{"gh:demo":["person-1","Demo"],"coffee:123":["person-1","Demo"]}
}
```

Use a unique receipt ID and a verified amount for each paid recurring transaction. With replaceOneTime true, include verified one-time GitHub payments too. Otherwise one-time amounts are based on the associated tier reported by GitHub. Never mix these approaches in one ledger. Supply current USD conversion rates for the currencies used. Only map accounts known to belong to the same consenting individual. Unlinked provider IDs remain separate. Public anonymous coffees appear as Anonymous, one entry per payment. They never use identity aliases. Private and refunded payments are excluded. Without a supporter ID, the coffee adapter uses the public display name. The endpoint covers individual coffees, not store sales or memberships.

The data file contains only schema, UTC month, month and all arrays of up to ten names each. Equal totals are sorted by public name. The workflow runs every six hours. It refuses to publish partial results when either provider fails. The app retains the last good response and hides stale monthly results after a UTC month change. If there has never been a response it shows an empty state. An all-time ranking requires complete historical inputs. The script cannot independently verify export completeness.

References: [GitHub billing exports](https://docs.github.com/en/sponsors/receiving-sponsorships-through-github-sponsors/viewing-your-sponsors-and-sponsorships), [Sponsors fields](https://docs.github.com/en/graphql/reference/sponsors), [Buy Me a Coffee API status](https://developers.buymeacoffee.com/).
