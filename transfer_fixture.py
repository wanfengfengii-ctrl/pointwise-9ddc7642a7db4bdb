"""Local HTTP and process fixtures for the two press stations."""
import json
import os
import select
import subprocess
import sys
from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread

from demo import Client, check_equal, success


def pending(response):
    status, value = response
    if status != 202:
        raise AssertionError(f"HTTP {status}: {value}")
    return value


@contextmanager
def service_process(module, database, settings=None):
    environment = os.environ.copy()
    environment.pop("WORKSHOP_STATION_ID", None)
    environment.pop("WORKSHOP_PEER_URL", None)
    environment.update(settings or {})
    command = [sys.executable, "-B", "-m", module, "--db", str(database), "--port", "0"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, env=environment) as child:
        try:
            if not select.select([child.stdout], [], [], 8)[0]:
                raise RuntimeError(f"{module} did not announce a listening port")
            announcement = child.stdout.readline()
            if not announcement:
                raise RuntimeError(f"{module} exited before announcing a listening port")
            address = json.loads(announcement)
            check_equal(address["host"], "127.0.0.1", "SERVICE_HOST")
            yield Client(address["port"])
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def reply(self, status, payload, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def forward(self):
        target, drop = self.server.route(self.command, self.path)
        if target is None:
            self.reply(503, b"{\"error\":\"upstream_offline\"}")
            return
        length = self.headers.get("Content-Length")
        data = self.rfile.read(int(length)) if length is not None else None
        omitted = {"host", "connection", "content-length", "transfer-encoding"}
        headers = {key: value for key, value in self.headers.items() if key.lower() not in omitted}
        try:
            with closing(HTTPConnection("127.0.0.1", target, timeout=5)) as connection:
                connection.request(self.command, self.path, body=data, headers=headers)
                with connection.getresponse() as response:
                    status = response.status
                    payload = response.read()
                    content_type = response.getheader("Content-Type", "application/json")
        except (OSError, HTTPException):
            self.reply(502, b"{\"error\":\"upstream_unavailable\"}")
            return
        self.server.record((self.command, self.path, data, headers, status, payload), drop)
        if drop:
            self.close_connection = True
            return
        self.reply(status, payload, content_type)

    do_GET = forward
    do_POST = forward


class ReplyRelay(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), RelayHandler)
        self.lock = Lock()
        self.upstream = None
        self.armed = None
        self.cut_after_drop = False
        self.last = None
        self.dropped = None

    def point_to(self, port):
        with self.lock:
            self.upstream = port

    def lose_next_reply(self, method, path=None, *, offline_after=False):
        with self.lock:
            self.armed = (method, path)
            self.cut_after_drop = offline_after
            self.dropped = None

    def route(self, method, path):
        with self.lock:
            matches = self.armed in ((method, path), (method, None))
            if matches:
                self.armed = None
            return self.upstream, matches

    def record(self, exchange, drop):
        with self.lock:
            self.last = exchange
            if drop:
                self.dropped = exchange
                if self.cut_after_drop:
                    self.upstream = None


@contextmanager
def running_relay():
    with ReplyRelay() as relay:
        thread = Thread(target=relay.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield relay
        finally:
            relay.shutdown()
            thread.join()


@contextmanager
def station_process(database, name, relay, peer):
    settings = {"WORKSHOP_STATION_ID": name,
                "WORKSHOP_PEER_URL": f"http://127.0.0.1:{peer.server_port}"}
    with service_process("press.station_http", database, settings) as station:
        relay.point_to(station.port)
        try:
            yield station
        finally:
            relay.point_to(None)


def seed(source, alpha, beta):
    drawing = {"art": "岸边窗花", "grid": {"width": 3, "height": 1},
               "layers": [[{"x": 2, "y": 0, "action": "paint", "color": "蓝"}]],
               "allowed_offsets": [[0, 0]]}
    revision = success(source.post("/revisions", drawing))["revision"]
    success(source.get(f"/proofs/{revision}"))
    bundle = success(source.post("/editions", {"revision": revision, "offsets": [[0, 0]]}))["bundle"]
    alpha_receipt = success(alpha.post("/receipts", {"bundle": bundle}))["receipt"]
    beta_receipt = success(beta.post("/receipts", {"bundle": bundle}))["receipt"]
    for sheet, number in (("F", "IF"), ("F2", "IF2")):
        success(alpha.post(f"/sheets/{sheet}/trials", {"size": [3, 1], "cells": [[0, 0, "红"]]}))
        success(alpha.post("/impressions", {"request": number, "receipt": alpha_receipt,
                                            "sheet": sheet, "offset": [0, 0]}))
    for sheet in ("T", "U", "V"):
        success(beta.post(f"/sheets/{sheet}/trials", {
            "size": [3, 1], "cells": [[0, 0, "红"], [1, 0, "黄"], [2, 0, "绿"]],
        }))
    return beta_receipt


def check_fixture(directory):
    alpha_db = directory / "alpha.sqlite3"
    beta_db = directory / "beta.sqlite3"
    with running_relay() as to_alpha, running_relay() as to_beta:
        with station_process(beta_db, "B", to_beta, to_alpha) as beta:
            with station_process(alpha_db, "A", to_alpha, to_beta) as alpha:
                with service_process("issue.source_http", directory / "issue.sqlite3") as source:
                    beta_receipt = seed(source, alpha, beta)
                film = success(alpha.get("/impressions/IF"))
            request = {"request": "IF", "receipt": beta_receipt, "sheet": "V", "offset": [0, 0]}
            to_beta.lose_next_reply("POST", "/impressions")
            try:
                Client(to_beta.server_port).post("/impressions", request)
            except RemoteDisconnected:
                pass
            else:
                raise AssertionError("The relay did not withhold the reply")
            printed = success(beta.get("/impressions/IF"))
            if to_beta.dropped is None:
                raise AssertionError("No upstream response was recorded")
            check_equal(to_beta.dropped[4], 200, "COMMITTED_BEFORE_REPLY_LOSS")
            check_equal(json.loads(to_beta.dropped[5]), printed, "LOST_ORIGINAL_RECEIPT")
            check_equal(printed["surface"], [["红", "黄", "蓝"]], "BETA_LEGACY_SURFACE")
        with station_process(beta_db, "B", to_beta, to_alpha) as beta:
            check_equal(success(beta.post("/impressions", request)), printed, "BETA_ORIGINAL_REPLAY")
            delivery_request = {"request": "HV", "sheet": "V"}
            delivery = success(beta.post("/handover", delivery_request))
            check_equal(delivery["surface"], printed["surface"], "BETA_LEGACY_HANDOVER")
        with station_process(alpha_db, "A", to_alpha, to_beta) as alpha:
            check_equal(success(alpha.get("/impressions/IF")), film, "ALPHA_ORIGINAL_REPLAY")
            check_equal(film["surface"], [["红", None, "蓝"]], "ALPHA_LEGACY_SURFACE")
        return {"alpha": film, "beta": printed, "beta_handover": delivery}


def check_transfer(directory):
    alpha_db = directory / "alpha.sqlite3"
    beta_db = directory / "beta.sqlite3"
    with running_relay() as to_alpha, running_relay() as to_beta:
        with station_process(beta_db, "B", to_beta, to_alpha) as beta:
            with station_process(alpha_db, "A", to_alpha, to_beta) as alpha:
                with service_process("issue.source_http", directory / "issue.sqlite3") as source:
                    seed(source, alpha, beta)
                authorization = {"request": "X", "impression": "IF", "row": 0,
                                 "start": 0, "end": 3, "receiver": "B"}
                check_equal(pending(alpha.post("/transfers", authorization)),
                            {"transfer": "X", "state": "pending"}, "ALPHA_ACCEPTED")
            # A is now down; B uses the authorization but its reply is withheld.
            use = {"request": "U1", "transfer": "X", "sheet": "T", "at": [0, 0]}
            to_alpha.point_to(None)
            to_beta.lose_next_reply("POST", "/transfer-uses")
            try:
                Client(to_beta.server_port).post("/transfer-uses", use)
            except RemoteDisconnected:
                pass
            else:
                raise AssertionError("The relay did not withhold the transfer reply")
            if to_beta.dropped is None:
                raise AssertionError("No transfer response was recorded")
            check_equal(to_beta.dropped[4], 200, "TRANSFER_COMMITTED_BEFORE_REPLY_LOSS")
            used = json.loads(to_beta.dropped[5])
            check_equal(success(beta.post("/transfer-uses", use)), used, "BETA_USE_REPLAY")
            check_equal(used["state"], "used", "BETA_USED")
            check_equal(used["surface"], [["红", "黄", "蓝"]], "BETA_TRANSFER_SURFACE")
            check_equal(used["cells"], [
                {"from": [0, 0], "to": [0, 0], "color": "红"},
                {"from": [2, 0], "to": [2, 0], "color": "蓝"},
            ], "BETA_TRANSFER_CELLS")
            check_equal(success(beta.get("/transfer-decisions/X")), used, "BETA_DECISION_READBACK")
            transfer_delivery = success(beta.post("/handover",
                                                  {"request": "HT", "sheet": "T"}))
            check_equal(transfer_delivery["surface"], used["surface"], "BETA_TRANSFER_HANDOVER")
            check_equal(transfer_delivery["transfer"], used, "BETA_HANDOVER_TRANSFER")
            with station_process(alpha_db, "A", to_alpha, to_beta) as alpha:
                # A reconnects and learns the film was used; it can never be delivered.
                check_equal(success(alpha.get("/transfers/X")), used, "ALPHA_RECONCILED")
                check_equal(alpha.post("/handover", {"request": "HF", "sheet": "F"})[1],
                            {"error": "film_consumed"}, "FILM_NOT_DELIVERABLE")
                check_equal(success(alpha.get("/impressions/IF"))["surface"],
                            [["红", None, "蓝"]], "ALPHA_FILM_READABLE")
        return {"authorization": authorization, "used": used,
                "beta_delivery": transfer_delivery}


if __name__ == "__main__":
    with TemporaryDirectory(prefix="print-transfer-fixture-") as directory:
        base = Path(directory)
        (base / "legacy").mkdir()
        (base / "transfer").mkdir()
        result = {"legacy": check_fixture(base / "legacy"),
                  "transfer": check_transfer(base / "transfer")}
        print("WORKSHOP_V1 " + json.dumps(result, ensure_ascii=False))
