
import http.cookiejar
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from server import Handler, make_server
from transport import LocalHTTP


class HTTPTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        quiet = patch.object(Handler,"log_message",return_value=None)
        quiet.start()
        self.addCleanup(quiet.stop)
        server = make_server("127.0.0.1",0,Path(directory.name)/"lab.sqlite3",
                             passwords={"manager":"test-manager","staff":"test-staff"})
        self.addCleanup(server.server_close)
        self.local = LocalHTTP(server)
        if os.environ.get("FRESHTRACK_TEST_LIVE") == "1":
            self.local = None
            worker = threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
            worker.start()
            self.addCleanup(worker.join,2)
            self.addCleanup(server.shutdown)
        self.base=f"http://127.0.0.1:{server.server_port}"
        self.client=build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, route, body=None, headers=None):
        raw=None if body is None else json.dumps(body).encode()
        if self.local:
            code,fields,blob=self.local.send("GET" if raw is None else "POST",route,raw or b"",
                                            {"Content-Type":"application/json",**(headers or {})})
            value=json.loads(blob) if fields["Content-Type"].startswith("application/json") else blob.decode()
            return code,value
        req=Request(self.base+route,data=raw,headers={"Content-Type":"application/json",**(headers or {})})
        try:
            response=self.client.open(req,timeout=3)
        except HTTPError as exc:
            response=exc
        with response as r:
            blob=r.read()
            value=json.loads(blob) if r.headers.get_content_type()=="application/json" else blob.decode()
            return r.status,value

    def login(self,role):
        self.assertEqual(self.call("/api/session",{"role":role,"password":"test-"+role})[0],200)

    def test_startup_dashboard_and_static_routes(self):
        self.assertEqual(self.call("/health"),(200,{"status":"ok","source":"simulated"}))
        for path,marker in (("/","Kitchen inventory"),("/app.js","/api/dashboard"),("/styles.css",".mast")):
            status, content=self.call(path);self.assertEqual(status,200);self.assertIn(marker,content)
        code,dash=self.call("/api/dashboard")
        self.assertEqual((code,dash["role"],len(dash["stations"])),(200,None,5))
        self.assertEqual(self.call("/unknown")[0],404)

    def test_ten_denied_requests_and_logout(self):
        for route in ("readings","settings","entries","decisions"):
            self.assertEqual(self.call("/api/"+route,{})[0],401)
        for credentials in ({"role":"staff","password":"wrong"},{"role":"manager","password":""},
                            {"role":"admin","password":"wrong"}):
            self.assertEqual(self.call("/api/session",credentials)[0],401)
        self.login("staff")
        for route in ("settings","decisions"):
            self.assertEqual(self.call("/api/"+route,{})[0],403)
        self.assertEqual(self.call("/api/logout",{})[0],200)
        self.assertEqual(self.call("/api/entries",{})[0],401)

    def test_http_entry_to_export_preserves_stock(self):
        self.login("staff")
        body={"request_id":"http1","kind":"waste","device_id":"FT-01","reason":"Spill","quantity_kg":"0.125"}
        self.assertEqual(self.call("/api/entries",body),(200,{"duplicate":False}))
        self.assertEqual(self.call("/api/entries",body),(200,{"duplicate":True}))
        self.assertIn("FLOUR,Flour,Spill,2,0.305",self.call("/api/waste.csv")[1])
        dash=self.call("/api/dashboard")[1]
        self.assertEqual((dash["stations"][0]["net_kg"],dash["entries"][0]["author"]),(4.2,"staff"))

    def test_manager_settings_reading_and_decision_routes(self):
        self.login("manager")
        self.assertEqual(self.call("/api/settings",{"device_id":"FT-01","threshold_kg":2,"target_kg":7})[0],200)
        self.assertEqual(self.call("/api/readings",{"device_id":"FT-01","ingredient_id":"FLOUR","status":"valid","net_kg":1})[0],200)
        s=self.call("/api/dashboard")[1]["stations"][0]
        self.assertEqual((s["state"],s["recommended_kg"]),("pending",6))
        self.assertEqual(self.call("/api/decisions",{"device_id":"FT-01","basis_at":s["last_valid_at"],"target_kg":7,"choice":"acknowledged"})[0],200)
        self.assertEqual(self.call("/api/dashboard")[1]["stations"][0]["decision"]["choice"],"acknowledged")

    def test_invalid_json_shape_media_type_and_origin(self):
        self.assertEqual(self.call("/api/session",[])[0],400)
        self.assertEqual(self.call("/api/session",{},{"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.call("/api/session",{},{"Origin":"https://elsewhere.invalid"})[0],403)
