from build import *
from unittest.mock import patch
import unittest

class Lists(unittest.TestCase):
    def test_lists(self):
        gh=[dict(id="A",sponsorEntity={"login":"Lee"},privacyLevel="PUBLIC",isOneTimePayment=True,createdAt="2026-01-02",tier={"monthlyPriceInCents":500})]
        gh+=[dict(gh[0],id="B",privacyLevel="PRIVATE",sponsorEntity={"login":"Private"})]
        b=dict(support_visibility=1,is_refunded=0,supporter_name="Jan",support_coffee_price="2.50",support_coffees=3,support_id=1,support_created_on="2026-02-04",support_currency="EUR")
        bmc=[b,b,dict(b,support_id=2,is_refunded=1),dict(b,support_id=3,support_visibility=0)]
        now=dt.datetime(2026,2,7,tzinfo=dt.timezone.utc)
        result=rank(rows(gh,bmc,{},"1"),now,{},{"EUR":"1.2"})
        self.assertEqual(result,{"schema":1,"period":"2026-02","month":["Jan"],"all":["Jan","Lee"]})
        self.assertEqual(rank(rows(gh,bmc,{},"1"),now,{"coffee:Jan":["gh:Lee","Lee"]},{"EUR":1})["all"],["Lee"])
        with self.assertRaises(KeyError):rank(rows(gh,bmc,{},"1"),now,{},{})
        gh.append(dict(gh[0],id="C",isOneTimePayment=False))
        with self.assertRaises(ValueError):list(rows(gh,bmc,{},"1"))
        data={"payments":[dict(id="t",paid=True,login="Lee",date="2026-02-01",usd=10)]}
        self.assertEqual(rank(rows(gh,bmc,data,"1"),now,{},{"EUR":1})["month"],["Lee","Jan"])
        self.assertEqual(len(rank([(str(i),str(i),str(i),"2026-02-04",Decimal(i),"USD") for i in range(1,25)],now,{}, {})["month"]),10)
    def test_public_named_and_anonymous(self):
        b = dict(support_visibility=1, is_refunded=0, supporter_id=12, support_coffee_price="2.50",
                 support_coffees=1, support_created_on="2026-02-04", support_currency="USD")
        data = [dict(b, support_id=1, supporter_name="Demo", support_coffees=2),
                dict(b, support_id=2, supporter_name="Someone"),
                dict(b, support_id=3, supporter_name="Hidden", support_visibility=0)]
        now = dt.datetime(2026,2,7,tzinfo=dt.timezone.utc)
        for name in ("Someone", None, "", "anonymous", "Guest", "Private"):
            data[1].update(supporter_name=name, is_anonymous=name=="Private")
            result = rank(rows([], data, {}, "1"), now, {"anonymous:2":["unsafe","Leak"]}, {})
            self.assertEqual(result["month"], ["Demo","Anonymous"])
            self.assertEqual(result["all"], result["month"])

    def test_offline(self):
        receipt = dict(public=True, paid=True, date="2026-02-04", usd=3)
        data = [dict(receipt, id="a", name="Demo"), dict(receipt, id="b", name="Someone", date="2026-01-03", usd=5),
                dict(receipt, id="c", name="Hidden", public=False), dict(receipt, id="d", name="Refund", paid=False)]
        result = rank(verified_payments(data), dt.datetime(2026,2,7,tzinfo=dt.timezone.utc), {}, {})
        self.assertEqual(result["month"], ["Demo"])
        self.assertEqual(result["all"], ["Anonymous","Demo"])

    def test_page(self):
        with patch("build.api",side_effect=[dict(current_page=i,last_page=2,data=[i]) for i in (1,2)]):
            self.assertEqual(list(coffees()),[1,2])
        with patch("build.api",return_value={"errors":["no access"]}):
            with self.assertRaises(ValueError):list(github())
if __name__=="__main__":unittest.main()
