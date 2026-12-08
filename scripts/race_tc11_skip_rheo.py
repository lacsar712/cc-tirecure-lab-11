# -*- coding: utf-8 -*-
"""tc11 争用复验：同草稿胎（MOLD-01）双会话并发抢记 Tc90。

起一个独立数据目录的 app，两个会话同时 POST /api/rheos：
- 正式硫变读点条数必须为 0
- 两路都被 400 拒（草稿胎禁跨步读硫变）
- 拒因账册同胎同工序收敛成一路

用法：python scripts/race_tc11_skip_rheo.py
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PORT = 14455
BASE = f"http://127.0.0.1:{PORT}"


def _post(path: str, body: dict, token: str = "") -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json", "X-Tirecure-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _login(user: str) -> str:
    status, body = _post("/api/login", {"username": user, "password": "tirecure"})
    assert status == 200, body
    return body["token"]


def main() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="tc11-race-"))
    env = dict(os.environ)
    env.update(
        TIRECURE_DATA=str(tmp),
        TIRECURE_PORT=str(PORT),
        PYTHONPATH=str(ROOT / "backend"),
        LAB_FRONTEND=str(ROOT / "frontend"),
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "main"],
        cwd=str(ROOT / "backend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "/login", timeout=2).read()
                break
            except Exception:
                time.sleep(0.2)
        else:
            print("服务未就绪")
            return 2

        tokens = [_login("dispatcher"), _login("observer")]
        # observer 只读，写会 403；这里用两个 dispatcher 会话抢记点更贴近争用
        tokens = [_login("dispatcher"), _login("dispatcher")]

        barrier = threading.Barrier(2)
        results: list[tuple[int, dict]] = []

        def worker(i: int) -> None:
            barrier.wait()
            results.append(
                _post(
                    "/api/rheos",
                    {
                        "rheo_no": f"RHEO-RACE-{i}",
                        "batch_no": "MOLD-01",
                        "tc90_s": 90.0 + i,
                        "status": "正式",
                        "note": "并发跨步抢记点",
                    },
                    tokens[i],
                )
            )

        threads = [threading.Thread(target=worker, args=(i,)) for i in (0, 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        req = urllib.request.Request(
            BASE + "/api/gate/snapshot?ref=MOLD-01",
            headers={"X-Tirecure-Token": tokens[0]},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            snap = json.loads(resp.read())

        import sqlite3

        db = sqlite3.connect(str(tmp / "tirecure.sqlite3"))
        official = db.execute(
            "SELECT COUNT(*) FROM rheometer_point WHERE batch_no='MOLD-01'"
        ).fetchone()[0]
        rejects = db.execute(
            "SELECT COUNT(*) FROM cross_step_reject WHERE ref='MOLD-01' AND stage='rheos'"
        ).fetchone()[0]
        checks = {c["title"]: c for c in snap["readiness"]["checks"]}

        ok = (
            official == 0
            and rejects == 1
            and all(r[0] == 400 for r in results)
            and checks["rheos"]["ok"] is False
            and checks["cools"]["ok"] is False
        )
        print(json.dumps({
            "http_codes": [r[0] for r in results],
            "errors": [r[1].get("error") for r in results],
            "official_rheo": official,
            "reject_rows": rejects,
            "snapshot": {k: v["ok"] for k, v in checks.items()},
            "passed": ok,
        }, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
