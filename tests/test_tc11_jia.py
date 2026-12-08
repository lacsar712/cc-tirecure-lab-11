# -*- coding: utf-8 -*-
"""甲案：跨步同事务拒写硫变读点与入模边。

红灯：MOLD-01 草稿胎越过硫化批/温压曲线，直接把 Tc90 落到硫变台。
"""
from __future__ import annotations

import pytest


def _cross_step_rheo(i: int = 1):
    from services import rheos_svc

    return rheos_svc.create_item(
        {
            "rheo_no": f"RHEO-SKIP-{i}",
            "batch_no": "MOLD-01",  # 拿草稿胎的模号冒充批号
            "tc90_s": 90.0,
            "status": "正式",
            "note": "跨步偷读硫变",
        },
        "dispatcher",
    )


def test_jia_draft_rheo_cross_step_rejected_same_tx(fresh_lab):
    """草稿胎跨步记 Tc90：同事务拒写，正式硫变条数不涨，拒因钉在入模详情。"""
    from db import connect
    from services import cure_gate

    with pytest.raises(ValueError):
        _cross_step_rheo(1)

    with connect() as conn:
        official = conn.execute(
            "SELECT COUNT(*) AS c FROM rheometer_point WHERE batch_no='MOLD-01'"
        ).fetchone()["c"]
        rejects = conn.execute(
            "SELECT * FROM cross_step_reject WHERE ref='MOLD-01' AND stage='rheos'"
        ).fetchall()

    assert official == 0, "硫变正式条数偷增"
    assert len(rejects) == 1, "拒因未钉成一路"
    assert "草稿" in str(rejects[0]["reason"])

    detail = cure_gate.detail("MOLD-01")
    assert detail["rejects"], "入模详情未钉拒因"
    assert "草稿" in str(detail["rejects"][0]["reason"])

    dep = cure_gate.dependency("MOLD-01")
    assert dep["cross_step"]["opened"] is False
    assert dep["rheos"]["official_count"] == 0
    assert dep["cool"]["ok"] is False


def test_jia_draft_shadow_batch_attach_rejected(fresh_lab):
    """草稿胎不准被硫化批影子挂靠。"""
    from db import connect
    from services import batches_svc

    with pytest.raises(ValueError):
        batches_svc.create_item(
            {
                "batch_no": "BATC-SHADOW",
                "mold_lot": "MOLD-01",
                "charge_pcs": 12.0,
                "status": "试硫",
                "note": "影子挂批",
            },
            "dispatcher",
        )

    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM cure_batch WHERE batch_no='BATC-SHADOW'"
        ).fetchone()["c"]
    assert n == 0


def test_jia_curve_without_batch_rejected(fresh_lab):
    """温压曲线不得越批挂到草稿模号。"""
    from db import connect
    from services import curves_svc

    with pytest.raises(ValueError):
        curves_svc.create_item(
            {
                "curve_no": "CURV-SKIP",
                "batch_no": "MOLD-01",
                "peak_c": 150.0,
                "status": "正式",
                "note": "越批曲线",
            },
            "dispatcher",
        )

    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM press_curve WHERE curve_no='CURV-SKIP'"
        ).fetchone()["c"]
    assert n == 0


def test_jia_draft_promotion_rejected_without_formal_track(fresh_lab):
    """生胎目录假绿：无正式批-曲线-硫变轨，草稿胎不得直接升正。"""
    from services import greens_svc

    with pytest.raises(ValueError):
        greens_svc.update_status(1, "正式", "dispatcher")
    assert greens_svc.get_item(1)["status"] == "草稿"


def test_jia_main_detail_and_rheo_edges_reconcile(fresh_lab):
    """入模主档与硫变边跨表联查：正式轨上主档条数 == 入模边条数 == 正式硫变条数。"""
    from db import connect
    from services import cure_gate

    detail = cure_gate.detail("MOLD-01")
    with connect() as conn:
        green_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM green_tire WHERE mold_lot='MOLD-01'"
        ).fetchone()["c"]
        edge_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM rheo_link WHERE batch_no='MOLD-01'"
        ).fetchone()["c"]
    assert green_rows == 1
    assert edge_rows == 0
    assert detail["rheo_edges"] == []
    assert detail["cross_step"]["opened"] is False
