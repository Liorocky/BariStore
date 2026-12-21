"""Produce names only. Never log provider responses, account IDs or amounts."""
import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.request
from decimal import Decimal
from collections import defaultdict


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Redirect refused")


def api(url, key, body=None):
    headers = {"Authorization": "Bearer " + os.environ[key], "User-Agent": "BariStore-lists",
               "Content-Type": "application/json", "Accept": "application/json"}
    for wait in (0, 2, 5):
        time.sleep(wait)
        try:
            req = urllib.request.Request(url, json.dumps(body).encode() if body else None, headers)
            with urllib.request.build_opener(Direct()).open(req, timeout=20) as response:
                return json.load(response, parse_float=Decimal)
        except OSError:
            if wait == 5:
                raise


def github():
    cursor = None
    query = """query($after:String){
      user(login:"barismd"){sponsorshipsAsMaintainer(activeOnly:false,first:100,after:$after){
        nodes{id createdAt privacyLevel isOneTimePayment tier{monthlyPriceInCents}
          sponsorEntity{... on User{login} ... on Organization{login}}}
        pageInfo{hasNextPage endCursor}}}}"""
    for _ in range(200):
        page = api("https://api.github.com/graphql", "SPONSORS_TOKEN", {"query":query,"variables":{"after":cursor}})
        if page.get("errors"):
            raise ValueError
        block = page["data"]["user"]["sponsorshipsAsMaintainer"]
        yield from block["nodes"]
        if not block["pageInfo"]["hasNextPage"]:
            return
        cursor = block["pageInfo"]["endCursor"]
        if not cursor:
            raise ValueError
    raise ValueError


def coffees():
    for n in range(1, 501):
        page = api("https://developers.buymeacoffee.com/api/v1/supporters?page=%d" % n, "COFFEE_TOKEN")
        if int(page["current_page"]) != n:
            raise ValueError
        yield from page["data"]
        if n >= int(page["last_page"]):
            return
    raise ValueError


def rows(gh, bmc, ledger, visibility):
    public, recurring = set(), set()
    for r in gh:
        if r["privacyLevel"] != "PUBLIC" or not r["sponsorEntity"]:
            continue
        login = r["sponsorEntity"]["login"]
        public.add(login)
        if r["isOneTimePayment"]:
            if not ledger.get("replaceOneTime"):
                yield "gh:"+r["id"], "gh:"+login, login, r["createdAt"], Decimal(r["tier"]["monthlyPriceInCents"])/100, "USD"
        else:
            recurring.add(login)
    # A subscription is not a receipt. Only count individual confirmed payments.
    if recurring and "payments" not in ledger:
        raise ValueError
    for p in ledger.get("payments", []):
        login = p["login"]
        if login in public and p["paid"] is True and (ledger.get("replaceOneTime") or login in recurring):
            yield "payment:"+p["id"], "gh:"+login, login, p["date"], Decimal(str(p["usd"])), "USD"
    for r in bmc:
        if str(r["support_visibility"]) != visibility or str(r["is_refunded"]).lower() not in ("0","false"):
            continue
        name = (r.get("supporter_name") or "").strip()
        # Never link an anonymous receipt to a named account, even by alias.
        flags = [str(r[k]).lower() for k in ("is_anonymous", "support_is_anonymous", "anonymous") if k in r]
        anonymous = (not name or name.casefold() in ("anonymous","someone","guest") or
                     any(f not in ("0","false") for f in flags) or "@" in name)
        if anonymous:
            name = "Anonymous"
            identity = "anonymous:" + str(r["support_id"])
        else:
            identity = "coffee:" + str(r.get("supporter_id") or name)
        amount = Decimal(str(r["support_coffee_price"])) * int(r["support_coffees"])
        yield "coffee:"+str(r["support_id"]), identity, name, r["support_created_on"], amount, r["support_currency"].upper()


def rank(events, now, aliases, rates):
    totals, month, names, seen = defaultdict(Decimal), defaultdict(Decimal), {}, set()
    for event, user, name, stamp, amount, currency in events:
        if event in seen:
            continue
        seen.add(event)
        date = dt.datetime.fromisoformat(stamp.replace("Z","+00:00"))
        date = date.astimezone(dt.timezone.utc) if date.tzinfo else date.replace(tzinfo=dt.timezone.utc)
        if date > now:
            continue
        if currency != "USD":
            amount *= Decimal(str(rates[currency]))
        if not amount.is_finite() or amount <= 0:
            raise ValueError
        if not user.startswith("anonymous:") and user in aliases:
            user,name = aliases[user]
        if not name.strip() or len(name)>80 or not name.isprintable() or "@" in name:
            continue
        names[user] = name
        totals[user] += amount
        if (date.year,date.month) == (now.year,now.month):
            month[user] += amount
    def top(d):
        return [names[u] for u in sorted(d,key=lambda u:(-d[u],names[u].casefold(),u))[:10]]
    return {"schema":1,"period":now.strftime("%Y-%m"),"month":top(month),"all":top(totals)}


def verified_payments(payments):
    """Use an owner-reviewed export when provider access is unavailable."""
    if not isinstance(payments, list):
        raise ValueError
    for payment in payments:
        if payment.get("public") is not True or payment.get("paid") is not True:
            continue
        receipt = payment["id"]
        if not isinstance(receipt, str) or not receipt.strip():
            raise ValueError
        name = (payment.get("name") or "").strip()
        if not name or name.casefold() in ("anonymous","someone","guest") or payment.get("anonymous"):
            user, name = "anonymous:" + receipt, "Anonymous"
        else:
            user = "public:" + name
        yield receipt, user, name, payment["date"], Decimal(str(payment["usd"])), "USD"


def build():
    if sys.argv[1:] == ["--offline"]:
        ledger = {}
        events = verified_payments(json.load(sys.stdin, parse_float=Decimal))
    elif not sys.argv[1:]:
        ledger = json.loads(os.environ.get("PAYMENTS_JSON") or "{}")
        visibility = os.environ["COFFEE_PUBLIC_FLAG"]
        if visibility not in ("0","1"):
            raise ValueError
        events = rows(github(), coffees(), ledger, visibility)
    else:
        raise ValueError
    data = rank(events, dt.datetime.now(dt.timezone.utc), ledger.get("aliases",{}), ledger.get("usdRates",{}))
    pathlib.Path("supporters.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    try:
        build()
    except Exception:
        raise SystemExit("No publication. Check provider access, public visibility, currency rates and confirmed payments.") from None
