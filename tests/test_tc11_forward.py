# -*- coding: utf-8 -*-
"""前向通道：过批后才准记正式硫变、出模才可冷。

防止“只挡不疏”：草稿胎升到正式批-曲线轨后，硫变/冷却必须一路走通。
"""
from __future__ import annotations


def _forward_formal_track():
    from services import batches_svc, curves_svc, greens_svc, rheos_svc

    # 草稿胎先出草稿档（试排）才准挂试硫批：草稿胎禁跨步的直接体现
    greens_svc.update_status(1, "试排", "dispatcher")
    # 试排生胎挂试硫批 → 批上正式曲线 → 批升正式 → 生胎升正式 → 记正式 Tc90
    batches_svc.create_item(
        {"batch_no": "BATC-FWD", "mold_lot": "MOLD-01", "charge_pcs": 12.0, "status": "试硫"},
        "dispatcher",
    )
    curves_svc.create_item(
        {"curve_no": "CURV-FWD", "batch_no": "BATC-FWD", "peak_c": 150.0, "status": "正式"},
        "dispatcher",
    )
    batches_svc.update_status(2, "正式", "dispatcher")
    greens_svc.update_status(1, "正式", "dispatcher")
    rheos_svc.create_item(
        {"rheo_no": "RHEO-FWD", "batch_no": "BATC-FWD", "tc90_s": 91.0, "status": "正式"},
        "dispatcher",
    )


def test_forward_formal_track_opens_and_allows_cool(fresh_lab):
    from db import connect
    from services import cools_svc, cure_gate

    _forward_formal_track()

    with connect() as conn:
        official = conn.execute(
            "SELECT COUNT(*) AS c FROM rheometer_point WHERE batch_no='BATC-FWD'"
        ).fetchone()["c"]
        edges = conn.execute(
            "SELECT COUNT(*) AS c FROM rheo_link WHERE batch_no='BATC-FWD'"
        ).fetchone()["c"]

    dep = cure_gate.dependency("BATC-FWD")
    assert official == 1
    assert edges == 1, "入模边未随正式硫变写入"
    assert dep["cross_step"]["opened"] is True
    assert dep["rheos"]["official_count"] == 1
    assert dep["curves"]["passed_count"] == 1
    assert dep["cool"]["ok"] is True

    cools_svc.create_item(
        {"cool_no": "COOL-FWD", "batch_no": "BATC-FWD", "exit_c": 15.0, "status": "降温中"},
        "dispatcher",
    )
    assert cools_svc.list_items()[0]["batch_no"] == "BATC-FWD"


def test_forward_batch_cannot_go_formal_before_curve(fresh_lab):
    """过批顺序：批升正式前必须先有正式温压曲线。"""
    import pytest

    from services import batches_svc, greens_svc

    greens_svc.update_status(1, "试排", "dispatcher")
    batches_svc.create_item(
        {"batch_no": "BATC-ORDER", "mold_lot": "MOLD-01", "charge_pcs": 12.0, "status": "试硫"},
        "dispatcher",
    )
    new_id = batches_svc.list_items()[0]["id"]
    with pytest.raises(ValueError):
        batches_svc.update_status(new_id, "正式", "dispatcher")


def test_forward_cool_rejects_when_no_formal_rheo(fresh_lab):
    """批/曲线/生胎都正式、但硫变集合空：出模禁冷。"""
    import pytest

    from services import batches_svc, cools_svc, curves_svc, greens_svc

    greens_svc.update_status(1, "试排", "dispatcher")
    batches_svc.create_item(
        {"batch_no": "BATC-EMPTY", "mold_lot": "MOLD-01", "charge_pcs": 12.0, "status": "试硫"},
        "dispatcher",
    )
    curves_svc.create_item(
        {"curve_no": "CURV-EMPTY", "batch_no": "BATC-EMPTY", "peak_c": 150.0, "status": "正式"},
        "dispatcher",
    )
    batches_svc.update_status(batches_svc.list_items()[0]["id"], "正式", "dispatcher")
    greens_svc.update_status(1, "正式", "dispatcher")

    with pytest.raises(ValueError):
        cools_svc.create_item(
            {"cool_no": "COOL-EMPTY", "batch_no": "BATC-EMPTY", "exit_c": 15.0, "status": "降温中"},
            "dispatcher",
        )


def test_forward_cool_rejects_unlinked_formal_rheo(fresh_lab):
    """漏写入模边的正式硫变：冷却对账不平即禁冷。"""
    import pytest

    from db import connect
    from services import cools_svc

    _forward_formal_track()
    with connect() as conn:
        conn.execute("DELETE FROM rheo_link WHERE batch_no='BATC-FWD'")
        conn.commit()

    with pytest.raises(ValueError):
        cools_svc.create_item(
            {"cool_no": "COOL-UNLINKED", "batch_no": "BATC-FWD", "exit_c": 15.0, "status": "降温中"},
            "dispatcher",
        )
