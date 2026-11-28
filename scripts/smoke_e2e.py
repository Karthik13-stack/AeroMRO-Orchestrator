"""Live-server smoke test: real uvicorn process, real HTTP + WebSocket.

fault -> DRAFT -> approval refused before evidence is viewed -> signed approval -> ticket -> audit verified -> KPIs.
With --webcrypto the signature is produced by NODE WebCrypto (the API browsers use) and verified by the Python server.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PANELS = ["anomaly", "twin", "citations", "logistics", "reasoning"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(cond: bool, msg: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        raise SystemExit(f"smoke test failed: {msg}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--webcrypto", action="store_true", help="sign with Node WebCrypto instead of python-cryptography")
    args = ap.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    from app.core.signing import generate_keypair, sign_decision

    tmp = Path(tempfile.mkdtemp(prefix="aeromro-smoke-"))
    port = free_port()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "PORT": str(port), "HOST": "127.0.0.1", "SIM_FLIGHT_INTERVAL_S": "0.05",
           "DATABASE_URL": f"sqlite:///{(tmp / 'app.db').as_posix()}", "ERP_DATABASE_URL": f"sqlite:///{(tmp / 'erp.db').as_posix()}",
           "CHECKPOINT_PATH": str(tmp / "ck.sqlite"), "WEIGHTS_DIR": os.environ.get("WEIGHTS_DIR", str(ROOT / "data" / "weights")),
           "FRONTEND_DIST": str(ROOT / "frontend" / "dist"), "ERP_WRITE_TOKEN": "", "REFINE_STEPS": "40", "LOG_LEVEL": "WARNING"}
    py = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    py = py if py.exists() else Path(sys.executable)
    server = subprocess.Popen([str(py), "-m", "app"], cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    seen: set[str] = set()
    stop = threading.Event()

    def ws_listener() -> None:
        try:
            from websockets.sync.client import connect
            with connect(f"ws://127.0.0.1:{port}/ws?topics=telemetry.windowed,anomaly.events,proposal.updates", open_timeout=10) as ws:
                while not stop.is_set():
                    try:
                        seen.add(json.loads(ws.recv(timeout=1))["topic"])
                    except TimeoutError:
                        continue
        except Exception as exc:  # noqa: BLE001
            seen.add(f"ERROR:{exc}")

    try:
        c = httpx.Client(base_url=base, timeout=30)
        for _ in range(240):
            try:
                if c.get("/api/health").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if server.poll() is not None:
                print(server.stdout.read())
                raise SystemExit("server exited during start-up")
            time.sleep(0.5)
        else:
            raise SystemExit("server did not become healthy")
        print(f"server up on {base}")
        t = threading.Thread(target=ws_listener, daemon=True)
        t.start()
        h = c.get("/api/health").json()
        check(h["status"] == "ok" and h["llm"] == "mock", "health ok, offline mock LLM")
        check("index" in c.get("/").text.lower() or "<div id=\"root\"" in c.get("/").text, "built frontend served from the same process")

        # --- enroll a key (python-cryptography, or Node WebCrypto)
        keyfile = tmp / "node-key.json"
        if args.webcrypto:
            pub = subprocess.run(["node", str(ROOT / "scripts" / "webcrypto_sign.mjs"), "keygen", str(keyfile)], capture_output=True, text=True, check=True).stdout.strip()
            sign = lambda d, hh: subprocess.run(["node", str(ROOT / "scripts" / "webcrypto_sign.mjs"), "sign", str(keyfile), d, hh],  # noqa: E731
                                                capture_output=True, text=True, check=True).stdout.strip()
        else:
            priv, pub = generate_keypair()
            sign = lambda d, hh: sign_decision(priv, d, hh)  # noqa: E731
        assert len(base64.b64decode(pub)) > 60
        check(c.put("/api/engineers/ENG-001/key", json={"public_key": pub}).status_code == 200,
              f"public key enrolled ({'Node WebCrypto' if args.webcrypto else 'python-cryptography'})")

        # --- inject fault, wait for the DRAFT proposal
        check(c.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"}).status_code == 200, "fault injected on AC-002")
        pid = None
        for _ in range(240):
            rows = c.get("/api/proposals", params={"status": "PENDING_REVIEW"}).json()
            # wait until queued events are processed: a higher-severity one may still supersede the first draft
            if rows and c.get("/api/sim").json()["pending_warm_events"] == 0:
                rows = c.get("/api/proposals", params={"status": "PENDING_REVIEW"}).json()
                pid = rows[0]["proposal_id"]
                break
            time.sleep(0.5)
        check(pid is not None, "a proposal appeared from the injected fault")
        d = c.get(f"/api/proposals/{pid}", params={"engineer_id": "ENG-001"}).json()
        check(d["proposal"]["status"] == "DRAFT" and d["status"] == "PENDING_REVIEW", f"proposal {pid} is a DRAFT awaiting review")
        sim = c.get("/api/sim").json()
        check(sim["paused"] and "awaiting review" in (sim["paused_reason"] or ""), "simulator paused itself while the proposal is open")
        check(c.get("/api/tickets").json() == [], "no ticket exists before a signature")

        # --- approval before viewing the evidence is refused
        h0 = d["payload_hash"]
        body = lambda dec, hh, sig: {"proposal_id": pid, "engineer_id": "ENG-001", "decision": dec, "payload_hash": hh, "signature": sig, "notes": ""}  # noqa: E731
        r = c.post(f"/api/proposals/{pid}/review", json=body("APPROVE", h0, sign("APPROVE", h0)))
        check(r.status_code == 422 and r.json()["code"] == "EVIDENCE_NOT_VIEWED", "approval before viewing evidence refused (422 EVIDENCE_NOT_VIEWED)")
        for p in PANELS:
            check(c.post(f"/api/proposals/{pid}/evidence-views", json={"engineer_id": "ENG-001", "panel": p}).status_code == 200, f"evidence panel '{p}' recorded as viewed")

        # --- tampered hash refused, then the real signed approval
        bad = "0" * 64
        r = c.post(f"/api/proposals/{pid}/review", json=body("APPROVE", bad, sign("APPROVE", bad)))
        check(r.status_code == 422 and r.json()["code"] == "HASH_MISMATCH", "a signature over a different hash is refused (HASH_MISMATCH)")
        r = c.post(f"/api/proposals/{pid}/review", json=body("APPROVE", h0, sign("APPROVE", h0)))
        check(r.status_code == 200 and r.json()["status"] == "TICKETED", "signed approval accepted: TICKETED")
        tickets = c.get("/api/tickets").json()
        check(len(tickets) == 1 and tickets[0]["payload_hash"] == h0, "ERP work ticket created, bound to the signed hash")
        check(c.get("/api/audit/verify").json()["ok"], "audit chain verifies")
        k = c.get("/api/kpis").json()
        check(k["tickets"] == 1 and k["cost_saved"] > 0, f"KPIs computed from the ticket (cost saved ${k['cost_saved']:,.0f}, illustrative)")
        time.sleep(1.5)
        stop.set()
        t.join(timeout=5)
        need = {"hello", "telemetry.windowed", "anomaly.events", "proposal.updates"}
        check(need <= seen, f"WebSocket delivered topics {sorted(need)} (saw {sorted(seen)})")
        print("\nSMOKE TEST PASSED")
        return 0
    finally:
        stop.set()
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
