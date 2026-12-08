# -*- coding: utf-8 -*-
"""争用：同草稿胎双跨步读点，只准一路拒因。"""
from __future__ import annotations

import threading


def test_race_same_draft_tire_two_cross_step_reads(fresh_lab):
    from db import connect
    from services import rheos_svc

    barrier = threading.Barrier(2)
    errors: list[str] = []

    def worker(i: int):
        barrier.wait()
        try:
            rheos_svc.create_item(
                {
                    "rheo_no": f"RHEO-RACE-{i}",
                    "batch_no": "MOLD-01",
                    "tc90_s": 90.0 + i,
                    "status": "正式",
                    "note": "并发跨步抢记点",
                },
                f"dispatcher-{i}",
            )
        except ValueError as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with connect() as conn:
        official = conn.execute(
            "SELECT COUNT(*) AS c FROM rheometer_point WHERE batch_no='MOLD-01'"
        ).fetchone()["c"]
        rejects = conn.execute(
            "SELECT COUNT(*) AS c FROM cross_step_reject WHERE ref='MOLD-01' AND stage='rheos'"
        ).fetchone()["c"]

    assert official == 0, "并发跨步偷增正式硫变行"
    assert len(errors) == 2, "两路跨步未被同时拒"
    assert rejects == 1, "同胎双跨步未收敛为一路拒因"
