# -*- coding: utf-8 -*-
"""乙案失败面：影子对账不得把跨步读点刷成可冷假绿。

本实现取甲案直拒；本文件守住旁路/影子轨若存在也绝不能进正式/可冷集合。
"""
from __future__ import annotations


def _try_cross_step():
    from services import rheos_svc

    try:
        rheos_svc.create_item(
            {
                "rheo_no": "RHEO-SHADOW-1",
                "batch_no": "MOLD-01",
                "tc90_s": 90.0,
                "status": "正式",
                "note": "影子跨步票",
            },
            "dispatcher",
        )
    except ValueError:
        pass


def test_yi_snapshot_not_false_green_in_three_surfaces(fresh_lab):
    """生胎目录 / 硫变形态栏 / 出模依赖屏三面不得出假绿。"""
    from services import cure_gate

    _try_cross_step()
    snap = cure_gate.snapshot("MOLD-01")
    checks = {c["title"]: c["ok"] for c in snap["readiness"]["checks"]}

    assert checks["greens"] is False, "生胎目录假绿"
    assert checks["batches"] is False, "硫化批影子挂靠假绿"
    assert checks["curves"] is False, "温压曲线假绿"
    assert checks["rheos"] is False, "硫变形态栏假绿"
    assert checks["cools"] is False, "出模依赖屏假绿"


def test_yi_dependency_counts_only_official_track(fresh_lab):
    """跨步读点沉旁路/被拒；出模只读已过批曲线 + 正式硫变集合。"""
    from services import cure_gate

    _try_cross_step()
    dep = cure_gate.dependency("MOLD-01")

    assert dep["rheos"]["official_count"] == 0
    assert dep["rheos"]["shadow_count"] == 0
    assert dep["curves"]["passed_count"] == 0
    assert dep["cool"]["ok"] is False
    assert dep["cool"]["reason"]
    assert dep["cross_step"]["opened"] is False
    assert dep["reconcile"]["join_ok"] is False

    detail = cure_gate.detail("MOLD-01")
    assert detail["rejects"], "影子对账吞掉跨步拒因"
