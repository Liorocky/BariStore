from build import *
from unittest.mock import patch
import unittest

class Lists(unittest.TestCase):
    def test_lists(self):
        gh=[dict(id="A",sponsorEntity={"login":"Lee"},privacyLevel="PUBLIC",isOneTimePayment=True,createdAt="2026-01-02",tier={"monthlyPriceInCents":500})]
        gh+=[dict(gh[0],id="B",privacyLevel="PRIVATE",sponsorEntity={"login":"Private"})]
        bmc=[("coffee:1","coffee:Jan","Jan","2026-02-04",Decimal("7.50"),"EUR")]*2
        now=dt.datetime(2026,2,7,tzinfo=dt.timezone.utc)
        result=rank(itertools.chain(sponsor_rows(gh,{}), bmc),now,{},{"EUR":"1.2"})
        self.assertEqual(result,{"schema":1,"period":"2026-02","month":["Jan"],"all":["Jan","Lee"]})
        self.assertEqual(rank(itertools.chain(sponsor_rows(gh,{}), bmc),now,{"coffee:Jan":["gh:Lee","Lee"]},{"EUR":1})["all"],["Lee"])
        with self.assertRaises(KeyError):rank(itertools.chain(sponsor_rows(gh,{}), bmc),now,{},{})
        gh.append(dict(gh[0],id="C",isOneTimePayment=False))
        with self.assertRaises(ValueError):list(itertools.chain(sponsor_rows(gh,{}), bmc))
        data={"payments":[dict(id="t",paid=True,login="Lee",date="2026-02-01",usd=10)]}
        self.assertEqual(rank(itertools.chain(sponsor_rows(gh,data), bmc),now,{},{"EUR":1})["month"],["Lee","Jan"])
        self.assertEqual(len(rank([(str(i),str(i),str(i),"2026-02-04",Decimal(i),"USD") for i in range(1,25)],now,{}, {})["month"]),10)
    def test_public_named_and_anonymous(self):
        row = dict(id=1,stamp=1769904000,amount="5",currency="USD",refunded=0,anonymous=0)
        page = dict(schema=1,receipts=[row,dict(row,id=2,anonymous=1),dict(row,id=3,refunded=1)])
        ledger = dict(coffeeNames={"1":"Demo","2":"Never","3":"Refund"},
                      coffees=[dict(row,id=3,paid=True,public=True)])
        with patch("build.api",return_value=page):
            result=rank(webhook_rows(ledger),dt.datetime(2026,2,7,tzinfo=dt.timezone.utc),{}, {})
            self.assertEqual(result["month"],["Anonymous","Demo"])
            self.assertEqual(result["all"],result["month"])
            self.assertNotIn("Never",json.dumps(result))
            self.assertEqual([r[2] for r in webhook_rows({})],["Anonymous","Anonymous"])
        with patch("build.api",return_value=dict(schema=1,receipts=[row,row])):
            with self.assertRaises(ValueError):list(webhook_rows({}))

    def test_offline(self):
        receipt = dict(public=True, paid=True, date="2026-02-04", usd=3)
        data = [dict(receipt, id="a", name="Demo"), dict(receipt, id="b", name="Someone", date="2026-01-03", usd=5),
                dict(receipt, id="c", name="Hidden", public=False), dict(receipt, id="d", name="Refund", paid=False)]
        result = rank(verified_payments(data), dt.datetime(2026,2,7,tzinfo=dt.timezone.utc), {}, {})
        self.assertEqual(result["month"], ["Demo"])
        self.assertEqual(result["all"], ["Anonymous","Demo"])

    def test_sponsor_account(self):
        viewer = dict(login="barismd", sponsorshipsAsMaintainer={"totalCount":0})
        profile = {"data":{"viewer":viewer}}
        with patch("build.api", return_value=profile) as ask:
            self.assertEqual(list(github()), [])
            ask.assert_called_once()
            self.assertIn("activeOnly:false", ask.call_args.args[2]["query"])
            viewer["sponsorshipsAsMaintainer"]["totalCount"] = None
            with self.assertRaises(ValueError):
                list(github())
            viewer["sponsorshipsAsMaintainer"]["totalCount"] = 0
            viewer["login"] = "other"
            with self.assertRaises(ValueError):
                list(github())
        viewer.update(login="barismd", sponsorshipsAsMaintainer={"totalCount":1})
        page = dict(nodes=[{"id":"a"}], pageInfo=dict(hasNextPage=False))
        with patch("build.api", side_effect=[profile,{"data":{"viewer":{"sponsorshipsAsMaintainer":page}}}]):
            self.assertEqual(list(github()), [{"id":"a"}])

    def test_page(self):
        with patch("build.api",return_value={"errors":["no access"]}):
            with self.assertRaises(ValueError):list(github())
if __name__=="__main__":unittest.main()
