"""Runs the SmartSuite bridge and the real worker (dry run) against a fake SmartSuite on localhost.

  python -m unittest test_smartsuite
"""

import io
import json
import tempfile
import threading
import unittest
import zipfile
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import intake
import smartsuite
import worker
from jobs import JobStore

HERE = Path(__file__).resolve().parent
FIELDS = json.loads((HERE / "config.example.json").read_text(encoding="utf-8"))["smartsuite"]["fields"]
PDF = b"%PDF-1.4 fake pole heads"


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body=b"{}", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        srv = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        srv.calls.append((self.command, self.path))
        if self.path.startswith("/storage/"):
            srv.storage_auth = self.headers.get("Authorization")
            return self.reply(200, PDF)
        if self.path.startswith("/topic/json"):
            srv.listens.append((self.path, self.headers.get("Authorization")))
            return self.reply(200, srv.stream.pop(0) if srv.stream else b"")
        if self.headers.get("Authorization") != "Token k" or self.headers.get("Account-Id") != "ws":
            return self.reply(401)
        if srv.fail.get(self.command):
            return self.reply(srv.fail[self.command], b'{"detail":"no"}')
        parts = self.path.strip("/").split("/")
        if "/records/list/" in self.path:
            return self.reply(200, json.dumps({"items": list(srv.records.values())}).encode())
        if self.command == "PATCH":
            srv.records[parts[3]].update(json.loads(body))
            srv.patches.append((parts[3], json.loads(body)))
            return self.reply(200)
        if parts[0] == "shared-files":
            # Another host name for this same server, as a storage redirect would be.
            return self.reply(302, headers={"Location": f"http://localhost:{srv.server_port}/storage/x"})
        if parts[0] == "recordfiles":
            msg = BytesParser(policy=HTTP).parsebytes(
                b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
            srv.uploads.append((parts[2], parts[3], {
                p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in msg.iter_parts()}))
            return self.reply(200)
        self.reply(404)

    do_GET = do_POST = do_PATCH = handle_any


def record(rid, td="TD0000001", filename="POLE HEADS.pdf", size=len(PDF), status="backlog"):
    return {"id": rid, "title": f"BOT - {td}", "status": {"value": status}, FIELDS["project"]: td,
            FIELDS["planner"]: "Pat", FIELDS["email"]: ["pat@example.com"], FIELDS["notes"]: "check {pole} 3",
            FIELDS["files"]: [{"handle": "h1", "metadata": {"filename": filename, "size": size}}]}


class BridgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.uds = Path(tmp.name)
        (self.uds / "t.dwg").write_bytes(b"template")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.srv.records, self.srv.patches, self.srv.uploads, self.srv.calls = {}, [], [], []
        self.srv.fail, self.srv.storage_auth = {}, None
        self.srv.listens, self.srv.stream = [], []
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.cfg = json.loads((HERE / "config.example.json").read_text(encoding="utf-8"))
        self.cfg.update(uds_root=str(self.uds), template_dwg=str(self.uds / "t.dwg"), dry_run=True)
        self.cfg["smartsuite"].update(base_url=f"http://127.0.0.1:{self.srv.server_port}", api_key="k",
                                      workspace_id="ws", table_id="tbl")
        self.store = JobStore(self.uds / "_service")
        self.worker = worker.Worker(self.cfg, self.store)
        self.bridge = smartsuite.Bridge(self.cfg, self.store)
        for target in ("worker.time.sleep", "builtins.print"):
            p = mock.patch(target)
            p.start()
            self.addCleanup(p.stop)

    def add(self, *records):
        self.srv.records.update({r["id"]: r for r in records})

    def status(self, rid):
        return self.srv.records[rid]["status"]["value"]

    def cycle(self):
        self.bridge.push_updates()
        self.bridge.pull_requests()
        self.bridge.push_updates()

    def test_request_to_result(self):
        self.add(record("r1"), record("old", td="TD0000003", status="complete"))
        self.cycle()
        self.assertEqual(self.status("r1"), "queued")
        self.assertIsNone(self.srv.storage_auth, "API key leaked to the storage host")
        jobs = self.store.all()
        self.assertEqual([j["project"] for j in jobs], ["TD0000001"])
        self.assertEqual((Path(jobs[0]["job_folder"]) / "POLE HEADS.pdf").read_bytes(), PDF)

        with mock.patch("worker.notify.send") as email:
            self.worker.process(jobs[0])
        email.assert_not_called()
        self.bridge.push_updates()
        self.assertEqual(self.status("r1"), "ready_for_review")
        (rid, field, form), = self.srv.uploads
        self.assertEqual((rid, field, form["filename"]), ("r1", FIELDS["result"], b"TD0000001.zip"))
        self.assertEqual(form["files"], (self.uds / "Output" / "TD0000001.zip").read_bytes())
        rec = self.srv.records["r1"]
        self.assertIn("DRY RUN", json.dumps(rec[FIELDS["report"]]))
        self.assertTrue(rec[FIELDS["started"]]["date"].endswith("Z"))

        before = len(self.srv.calls)
        self.bridge.push_updates()
        self.assertEqual(len(self.srv.calls), before, "nothing changed, so nothing should be sent")

    def test_bad_requests_are_explained(self):
        self.add(record("r1", td="hello"), record("r2", filename="x.exe"))
        self.cycle()
        self.assertEqual([self.status("r1"), self.status("r2")], ["failed", "failed"])
        self.assertIn("TD number", json.dumps(self.srv.records["r1"][FIELDS["report"]]))
        self.assertIn("not accepted", json.dumps(self.srv.records["r2"][FIELDS["report"]]))
        self.assertEqual(self.store.all(), [])

    def test_second_request_for_same_td_waits(self):
        self.add(record("r1"), record("r2"))
        self.cycle()
        self.assertEqual([self.status("r1"), self.status("r2")], ["queued", "backlog"])
        self.worker.process(self.store.all()[0])
        self.cycle()
        self.assertEqual(self.status("r2"), "queued")

    def test_cut_off_download_is_not_drafted(self):
        self.add(record("r1", size=999), record("r2", td="TD0000002"))
        self.cycle()
        self.assertEqual([self.status("r1"), self.status("r2")], ["backlog", "queued"])

    def test_outage_neither_repeats_nor_loses_a_job(self):
        self.add(record("r1"))
        self.srv.fail = {"PATCH": 500}
        with self.assertRaises(smartsuite.SmartSuiteError):
            self.cycle()
        self.bridge.pull_requests()  # record still says Submitted
        self.assertEqual(len(self.store.all()), 1)
        self.worker.process(self.store.all()[0])
        with self.assertRaises(smartsuite.SmartSuiteError):
            self.bridge.push_updates()
        self.bridge = smartsuite.Bridge(self.cfg, self.store)  # service restarted
        self.bridge.pull_requests()
        self.assertEqual(len(self.store.all()), 1)
        self.srv.fail = {}
        self.bridge.push_updates()
        self.assertEqual(self.status("r1"), "ready_for_review")
        self.assertEqual(len(self.srv.uploads), 1, "the zip must be attached once")

    def test_zip_that_never_uploads_still_finishes(self):
        self.add(record("r1"))
        self.cycle()
        self.worker.process(self.store.all()[0])
        self.srv.fail = {"POST": 413}
        for _ in range(smartsuite.MAX_UPLOAD_TRIES):
            with self.assertRaises(smartsuite.SmartSuiteError):
                self.bridge.push_updates()
        self.bridge.push_updates()
        self.assertEqual(self.status("r1"), "ready_for_review")
        self.assertIn("could not be attached", json.dumps(self.srv.records["r1"][FIELDS["report"]]))

    def test_resetting_a_finished_request_runs_it_again(self):
        self.add(record("r1"))
        self.cycle()
        self.worker.process(self.store.all()[0])
        self.cycle()
        self.srv.records["r1"]["status"] = {"value": "backlog"}
        self.cycle()
        self.assertEqual([j["folder_name"] for j in self.store.all()], ["TD0000001", "TD0000001_r2"])

    def test_zip_is_unpacked(self):
        def zipped(entries):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for name, data in entries.items():
                    z.writestr(name, data)
            return [("job.zip", buf.getvalue())]
        files, skipped = intake.unpack_zips(self.cfg, zipped(
            {"TD/a.pdf": b"A", "../../b.xlsx": b"B", "TD/a.bak": b"x", "__MACOSX/TD/._a.pdf": b"x", "TD/in.zip": b"x"}))
        self.assertEqual((files, skipped), ([("a.pdf", b"A"), ("b.xlsx", b"B")], ["a.bak", "in.zip"]))
        for bad in ([("job.zip", b"not a zip")], zipped({"a.txt": b"x"})):
            with self.assertRaises(ValueError):
                intake.unpack_zips(self.cfg, bad)
        self.cfg["max_unzipped_mb"] = 1
        with self.assertRaises(ValueError):
            intake.unpack_zips(self.cfg, zipped({"a.pdf": b"0" * 2_000_000}))

    def lists(self):
        return sum("/records/list/" in path for _, path in self.srv.calls)

    def test_smartsuite_is_asked_only_on_a_ping_or_when_due(self):
        self.bridge.poll = 3600
        clock = mock.patch("smartsuite.time.monotonic", side_effect=lambda: self.t)
        self.t = 100.0
        clock.start()
        self.addCleanup(clock.stop)
        self.bridge.step()
        self.assertEqual(self.lists(), 1, "startup check")
        self.t += 1800
        self.bridge.step()
        self.assertEqual(self.lists(), 1, "idle: no calls")
        self.add(record("r1"))
        self.bridge.wake.set()
        self.bridge.step()
        self.assertEqual((self.lists(), self.status("r1")), (2, "queued"))
        self.bridge.wake.set()
        self.assertLessEqual(self.bridge.step(), smartsuite.MIN_PULL_GAP_SECONDS)
        self.assertEqual(self.lists(), 2, "a burst of pings is held to one check per gap")
        self.t += 15
        self.bridge.step()
        self.assertEqual(self.lists(), 3, "the held ping is not lost")
        self.t += 3600
        self.bridge.step()
        self.assertEqual(self.lists(), 4, "backup check")
        self.srv.fail = {"POST": 500}
        self.t += 3600
        self.bridge.step()
        self.srv.fail = {}
        self.t += smartsuite.RETRY_SECONDS
        self.bridge.step()
        self.assertEqual(self.lists(), 6, "an outage is retried in minutes, not an hour")

    def test_waiting_request_starts_when_the_first_ends(self):
        self.add(record("r1"), record("r2"))
        self.bridge.step()
        self.assertEqual(self.status("r2"), "backlog")
        self.worker.process(self.store.all()[0])
        self.bridge.step()
        self.assertEqual([self.status("r1"), self.status("r2")], ["ready_for_review", "queued"])

    def test_listener_pings_on_messages_only_and_replays_after_a_dropout(self):
        self.srv.stream = [b'{"time":50,"event":"open"}\n{"time":60,"event":"keepalive"}\n'
                           b'{"time":70,"event":"message","message":"new job"}\n', b""]
        pings = []
        listener = smartsuite.Listener(f"http://127.0.0.1:{self.srv.server_port}/topic", lambda: pings.append(1), print)
        listener.listen_once()
        listener.listen_once()
        self.assertEqual(pings, [1])
        self.assertEqual(self.srv.listens, [("/topic/json", None), ("/topic/json?since=71", None)])


if __name__ == "__main__":
    unittest.main()
