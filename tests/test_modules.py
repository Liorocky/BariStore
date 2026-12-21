"""Offline BSM lifecycle, consent, IPC, locale, archive and signing regressions."""
import os
import sys
import base64
import tempfile
import zipfile
import io
import json
import plistlib
import struct
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers
from baristore import install, modules as b, state, links, store
from baristore.sign import bundle, zipwriter
from baristore.device import services
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

MID = "org.example.notes"
OTHER = "org.example.second"
URL = "https://example.org/a.bsm"


def package(key=None, **args):
    m = dict(id=MID, name="Notes", version="1.0.0", author="Demo", apiVersion=1, processor=dict(rename="First"),
             settings=dict(processor=True), updateURL=URL)
    m.update(args)
    out = io.BytesIO()
    data = json.dumps(m).encode()
    with zipfile.ZipFile(out,"w") as z:
        z.writestr("module.json",data)
        if key:
            enc = lambda x: base64.b64encode(x).decode()
            sig = dict(key=enc(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)),signature=enc(key.sign(data)))
            z.writestr("signature.json", json.dumps(sig))
    return out.getvalue()


class Modules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, BARISTORE_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.m = b.Manager()
        self.a = Mock(modules=self.m)
        self.a.cancelled.is_set.return_value = False
        self.req = lambda op, **kw: self.m.request(self.a,dict(op=op,**kw))

    def add(self, **args):
        r = self.m.preview(package(**args))
        self.m.commit(r["token"])
        return r

    def test_reserved_and_damaged_records(self):
        with self.assertRaises(ValueError):
            self.add(id="manager.json")
        self.add()
        b.write(b.path(OTHER, "module.json"), {"manifest": "damaged"})
        self.assertEqual([r["manifest"]["id"] for r in b.listed()], [MID])
        b.safe_mode()
        self.assertFalse(b.config()["enabled"])
        self.assertTrue(b.record(MID)["enabled"])

    def test_bad_manifests(self):
        for changes in [dict(id="../account"),dict(id="A"),dict(apiVersion=True),dict(apiVersion=2),dict(code="hello"),
                        dict(version="1.0"),dict(destination=dict(mode="to",scheme="ashell")),
                        dict(sources=["file:///private"]),dict(language=dict(name="A",strings={"Allow":"Go"})),
                        dict(processor={"password":"a"}),dict(icon="not base64"),dict(requests=["apple"]),
                        dict(wasm=base64.b64encode(b"\0asm\1\0\0\0\2\1\0").decode())]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.add(**changes)
        self.assertFalse(b.listed())

    def test_unknown_member(self):
        data = io.BytesIO(package())
        with zipfile.ZipFile(data,"a") as z:
            z.writestr("../apple.py","deny")
        with self.assertRaises(ValueError):
            self.m.preview(data.getvalue())

    def test_stale_review_and_rollback(self):
        a = self.add()
        with self.assertRaises(ValueError):
            self.m.commit(a["token"])
        pending = self.m.preview(package(version="1.0.1"))
        self.req("setting",id=MID,key="processor",value=False)
        with self.assertRaises(ValueError):
            self.m.commit(pending["token"])
        self.assertFalse(b.record(MID)["settings"]["processor"])

    def test_safe_mode(self):
        self.add()
        self.add(id=OTHER)
        self.req("toggle",id=OTHER,value=False)
        b.safe_mode()
        self.assertTrue(b.config()["safe"])
        with self.assertRaises(ValueError):
            self.m.plan([dict(id=MID, values=dict(rename=1))], MID)
        self.req("master",value=True)
        self.assertTrue(b.active(MID))
        with self.assertRaises(ValueError):
            b.active(OTHER)

    def test_module_settings_are_local(self):
        self.add(renameChoices=["First","Book"])
        picked = [dict(id=MID, values=dict(rename=2))]
        self.assertEqual(self.m.plan(picked, MID)["changes"], dict(rename="Book"))
        self.assertNotIn("choice", b.record(MID))
        self.assertFalse(os.path.exists(state.path("settings.json")))
        with self.assertRaises(ValueError):
            self.req("setting",id=MID,key="theme",value=False)
        self.req("remove",id=MID)
        self.assertFalse(os.path.exists(b.path(MID)))

    def test_conflicts_and_approval(self):
        self.add()
        self.add(id=OTHER)
        selected = [dict(id=MID, values=dict(rename=1)), dict(id=OTHER, values=dict(rename=1))]
        with self.assertRaises(ValueError):
            self.m.plan(selected, MID)
        selected.pop()
        plan = self.m.plan(selected, MID)
        request = dict(processors=selected, approval=plan)
        opts = b.approved_options(self.m, request, install.Options(rename="User"), MID)
        self.assertEqual(opts.rename, "First")
        for enabled in [False, True]:
            self.req("master", value=enabled)
            with self.assertRaises(ValueError):
                b.approved_options(self.m, request, install.Options(), MID)

    def test_review_http_round_trip(self):
        from baristore import web
        self.add(targets=[MID])
        self.a.busy.return_value = False
        selected = [dict(id=MID, values=dict(rename=1))]
        response = web.action(self.a, dict(action="modules", op="plan", id=MID, selected=selected, original=MID), None)
        self.assertTrue(response["ok"])
        req = json.loads(json.dumps(dict(processors=selected, approval=response["plan"])))
        opts = b.approved_options(self.m, req, install.Options(), MID)
        self.assertEqual(opts.rename, "First")
        req["approval"]["changes"]["rename"] = "Tampered"
        with self.assertRaises(ValueError):
            b.approved_options(self.m, req, install.Options(), MID)

    def test_explicit_conflict(self):
        self.add(conflicts=[OTHER])
        self.add(id=OTHER, processor={"increased_memory":True}, settings={})
        with self.assertRaises(ValueError):
            self.m.plan([dict(id=OTHER, values=dict(increased_memory=1)),dict(id=MID, values=dict(rename=1))], MID)

    def test_scoped_options_and_changed_identifier(self):
        feature = dict(id="edition", title="Edition", default=2, targets=[MID],
                       choices=[dict(label=v, changes=dict(rename=v)) for v in ["Personal", "Work"]])
        memory = dict(id="heavy", title="Large files", default=False, changes={"entitlements":{b.MEMORY:True}})
        self.add(processor={}, settings={}, targets=[MID,OTHER], installOptions=[feature,memory])
        self.assertEqual([c["default"] for c in b.model()["items"][0]["controls"]], [2,0])
        choice = [dict(id=MID, values=dict(edition=1,heavy=1))]
        plan = self.m.plan(choice, MID)
        self.assertEqual(plan["changes"], {"rename":"Personal","increased_memory":True})
        request = dict(processors=choice, approval=plan, custom_id="org.custom.copy")
        self.assertTrue(b.approved_options(self.m, request, install.Options(), MID).increased_memory)
        for bad in [OTHER, "org.custom.copy", MID+".TEAM"]:
            with self.assertRaises(ValueError):
                b.approved_options(self.m, request, install.Options(), bad)
        for index in [0,3,-1,True]:
            with self.assertRaises(ValueError):
                self.m.plan([dict(id=MID,values=dict(edition=index))],MID)
        copy = install.Installed(original_id=MID,bundle_id="org.custom.copy.TEAM",ipa_id=MID)
        self.assertTrue(b.folder_matches(copy,[MID]))
        self.assertFalse(b.folder_matches(copy,[copy.bundle_id]))

    def test_unknown_entitlement_and_duplicate_controls(self):
        opt = dict(id="special",title="Read",changes=dict(entitlements={"unknown":True}))
        with self.assertRaises(ValueError):
            self.add(installOptions=[opt])
        opt["changes"] = dict(rename="Special")
        with self.assertRaises(ValueError):
            self.add(installOptions=[opt,opt])
        with self.assertRaises(ValueError):
            self.add(installOptions=[dict(opt, targets=[])])

    def test_module_without_apps_or_processor(self):
        minimal = dict(id=MID, apiVersion=1, name="News", author="Editor", version="1.0.0",
                       news=[dict(title="Release",body="Now available")])
        self.assertEqual(b.controls(b.validate(minimal)),[])
        self.assertEqual(b.offers(minimal),[])

    def test_module_catalog_rechecks_origin(self):
        from baristore.app import App
        item = dict(name="Puzzle", ipa=URL, bundleID=OTHER, category="games", version="1.2")
        self.add(featured=[item])
        row = b.model()["items"][0]["offers"][0]
        self.assertEqual(row["category"], "games")
        self.assertEqual(row["versions"][0]["source"], "Notes")
        app = App(reading=True)
        self.assertEqual(app.selected(row["key"],0,row["versions"][0]["offer"])[0],row)
        self.req("toggle", id=MID, value=False)
        with self.assertRaises(ValueError):
            app.selected(row["key"],0,row["versions"][0]["offer"])

    def test_unsigned_never_automatic(self):
        self.add()
        with patch.object(b,"download",return_value=package(version="1.0.1")):
            self.m.check()
            self.assertFalse(self.m.updates[MID]["auto"])
            self.m.update_all()
            self.assertEqual(b.record(MID)["manifest"]["version"],"1.0.0")
        self.add(version="1.0.1")
        self.assertEqual(b.record(MID)["manifest"]["version"],"1.0.1")

    def test_key_continuity(self):
        k = Ed25519PrivateKey.generate()
        self.add(key=k)
        for wrong in [None,Ed25519PrivateKey.generate()]:
            with self.assertRaises(ValueError):
                self.add(key=wrong,version="1.0.1")
        with patch.object(b,"download",return_value=package(k,version="1.0.1")):
            self.m.check()
            self.assertTrue(self.m.updates[MID]["auto"])
            self.m.update_all()
            self.assertEqual(b.record(MID)["manifest"]["version"],"1.0.1")
        with patch.object(b,"download",return_value=package(k,version="1.0.2",requests=["certificate"])):
            self.m.check()
            self.assertFalse(self.m.updates[MID]["auto"])

    def test_decline_does_not_send(self):
        self.add(requests=["pairing","apps","certificate"],folder=[OTHER])
        target=install.Installed(name="Second",bundle_id=OTHER,cert_serial="X",installed_at=23)
        self.a.ask.return_value="Cancel"
        with patch.object(install,"installed",return_value=[target]),patch.object(services,"app_container") as afc, \
             patch.object(services,"installed_apps",return_value=[dict(CFBundleIdentifier=OTHER,Path="/A",SignerIdentity="X")]):
            for kind in ("certificate","pairing","apps"):
                with self.assertRaises(ValueError):
                    b.transfer(self.a,dict(id=MID,recipient=OTHER,kind=kind,rev=self.m.rev,scope=[OTHER]))
            afc.assert_not_called()
            self.a.signing_cert.assert_not_called()

    def test_share_every_time_and_revoke(self):
        self.add(requests=["apps"],folder=[OTHER])
        target=install.Installed(name="Second",bundle_id=OTHER,cert_serial="X",installed_at=23)
        self.a.ask.return_value="Share"
        request=dict(id=MID,recipient=OTHER,kind="apps",rev=self.m.rev,scope=[OTHER])
        installed=dict(CFBundleIdentifier=OTHER,Path="/A",SignerIdentity="X")
        with patch.object(install,"installed",return_value=[target]),patch.object(services,"app_container") as afc, \
             patch.object(services,"installed_apps",return_value=[installed]):
            b.transfer(self.a,request)
            b.transfer(self.a,request)
            self.assertEqual(self.a.ask.call_count,2)
            self.assertEqual(self.a.ask.call_args.args[-1],["Share","Cancel"])
            self.assertEqual(json.loads(afc.return_value.write_file.call_args.args[1].getvalue()),[dict(id=OTHER,name="Second")])
            self.req("revoke", id=MID, value=True)
            request["rev"] = self.m.rev
            with self.assertRaises(ValueError):
                b.transfer(self.a,request)
            self.assertEqual(afc.return_value.write_file.call_count,2)

    def test_wrong_certificate(self):
        self.add(requests=["certificate"])
        target=install.Installed(name="Second",bundle_id=OTHER,cert_serial="X",installed_at=23)
        self.a.ask.return_value="Share"
        self.a.signing_cert.return_value.serial="Y"
        with patch.object(install,"installed",return_value=[target]),patch.object(services,"app_container") as afc, \
             patch.object(services,"installed_apps",return_value=[dict(CFBundleIdentifier=OTHER,Path="/A",SignerIdentity="X")]):
            with self.assertRaises(ValueError):
                b.transfer(self.a,dict(id=MID,recipient=OTHER,kind="certificate",rev=self.m.rev))
            afc.assert_not_called()

    def test_target_conditions(self):
        self.add(destination={"scheme":"example","mode":"with","all":[OTHER]})
        self.a.i={"device_apps":[]}
        req=dict(id=MID,key="app",version=0,offer="offer",rev=self.m.rev)
        with self.assertRaises(ValueError):
            b.destination(self.a,req)
        self.a.i["device_apps"]=[dict(bundle_id=OTHER)]
        self.a.selected.return_value=(None,dict(url="https://example.org/demo.ipa"))
        b.destination(self.a,req)
        self.a.open_app.assert_called_once_with("example://install?url=https%3A%2F%2Fexample.org%2Fdemo.ipa")

    def test_links(self):
        self.assertEqual(links.from_url("ashell://baristore%20module%20add%20"+URL),["module","add",URL])
        steps=[dict(module=URL),dict(source=URL),dict(app=MID)]
        payload=base64.urlsafe_b64encode(json.dumps(steps).encode()).decode().rstrip("=")
        link=links.parse(["action."+payload])
        self.assertEqual(links.steps("action",link["parts"]),steps)
        self.assertEqual(links.again(link),link)
        for bad in [steps[::-1],[dict(shell="ls")],[dict(module="file://example")],[],[dict(source=URL)]*13]:
            self.assertIn("error",links.read(["action",json.dumps(bad)]))

    def test_built_in_share_each_time(self):
        from baristore.app import App, Cancelled
        approve = App._authorize_handoff(self.a, install.Installed(name="Atlas"))
        self.a.ask.side_effect = ["Share", "Share", "Cancel"]
        approve("certificate", MID, "X")
        approve("certificate", MID, "X")
        with self.assertRaises(Cancelled):
            approve("pairing", MID, "X")
        self.assertEqual(self.a.ask.call_count, 3)
        for call in self.a.ask.call_args_list:
            self.assertEqual(call.args[-1], ["Share","Cancel"])

    def test_cache_fallback(self):
        with patch.object(b,"download",return_value=b'{"schema":1,"period":"2000-01","all":["A"],"month":["B"]}'):
            self.assertEqual(b.supporters()["month"],[])
        with patch.object(b,"download",side_effect=OSError):
            self.assertEqual(b.supporters()["all"],["A"])

    def test_name_roundtrip(self):
        path=state.path("src.ipa")
        root="Payload/A.app/"
        info=dict(CFBundleExecutable="A",CFBundleIdentifier=MID)
        helpers.make_ipa(path,[(root+"Info.plist",plistlib.dumps(info),0o644),(root+"A",helpers.macho(0x5000),0o755),
                               (root+"en.lproj/InfoPlist.strings",b'"CFBundleDisplayName" = "Original";',0o644),
                               (root+"tr.lproj/InfoPlist.strings",plistlib.dumps(dict(other="x")),0o644)])
        opts=install.Options(rename="Yeni ✨")
        ipa,main=install.read_ipa(path,opts,"T",lambda *a:None,lambda *a:None)
        self.assertEqual(main.name,opts.rename)
        self.assertEqual(install.Options.of(opts.json()).rename,main.name)
        out=state.path("out.ipa")
        plan=bundle.Plan(helpers.identity()[0],{main.dir:bundle.Signing(MID,b"profile",{})})
        ipa.write(bundle.sign(ipa,plan,out))
        self.assertEqual(bundle.peek(out).name,opts.rename)
        with zipfile.ZipFile(out) as z:
            self.assertIn(opts.rename,z.read(root+"en.lproj/InfoPlist.strings").decode())
            self.assertEqual(plistlib.loads(z.read(root+"tr.lproj/InfoPlist.strings"))["CFBundleDisplayName"],opts.rename)
        self.assertEqual(bundle.peek(path).name,"A")

    def test_zip64_lengths(self):
        path=state.path("test.zip")
        w=zipwriter.ZipWriter(path)
        e=w.start("x",0o644)
        e.write(b"abc")
        e.usize=2**32+1
        e.close()
        w.finish()
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.getinfo("x").file_size,2**32+1)
        with open(path,"rb") as f:
            data=f.read(51)
        self.assertEqual(struct.unpack_from("<II",data,18),(0xffffffff,0xffffffff))
        self.assertEqual(struct.unpack_from("<HHQ",data,31),(1,16,2**32+1))

if __name__ == "__main__":
    unittest.main()
