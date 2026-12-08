# -*- coding: utf-8 -*-
"""跨步禁闸 · 轮胎硫化台。

主链：生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 →……

草稿胎不得越过硫化批/温压曲线直接落 Tc90；也不得出模读无批硫变。
判断与拒因落账都在写口的同一事务内完成（BEGIN IMMEDIATE），
未开跨步即抛 ValueError 且不落正式行。
"""
from __future__ import annotations

from typing import Any

from db import connect, now_iso

FORMAL_GREEN = "正式"
FORMAL_BATCH = {"正式", "已完成", "已封", "已签发"}
FORMAL_CURVE = {"正式", "已完成", "已封", "已签发"}
DRAFT_STATES = {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}


def _int(text: Any) -> int | None:
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def green_status(green: dict[str, Any] | None) -> str:
    return str((green or {}).get("status") or "")


def green_is_draft(green: dict[str, Any] | None) -> bool:
    if not green:
        return True
    return green_status(green) != FORMAL_GREEN


def classify_ref(conn, ref: str) -> dict[str, Any]:
    """把引用键解析成生胎/批/曲线三面（详情屏用，允许按模号回溯）。"""
    ref = (ref or "").strip()
    green = conn.execute(
        "SELECT * FROM green_tire WHERE mold_lot=? ORDER BY id DESC LIMIT 1", (ref,)
    ).fetchone()
    if green is None and _int(ref):
        green = conn.execute("SELECT * FROM green_tire WHERE id=?", (_int(ref),)).fetchone()
    batch = conn.execute(
        "SELECT * FROM cure_batch WHERE batch_no=? ORDER BY id DESC LIMIT 1", (ref,)
    ).fetchone()
    if batch is None and green is not None:
        batch = conn.execute(
            "SELECT * FROM cure_batch WHERE mold_lot=? ORDER BY id DESC LIMIT 1",
            (green["mold_lot"],),
        ).fetchone()
    if green is None and batch is not None:
        green = conn.execute(
            "SELECT * FROM green_tire WHERE mold_lot=? ORDER BY id DESC LIMIT 1",
            (batch["mold_lot"],),
        ).fetchone()
    curve = conn.execute(
        "SELECT * FROM press_curve WHERE curve_no=? OR batch_no=? ORDER BY id DESC LIMIT 1",
        (ref, ref),
    ).fetchone()
    if curve is None and batch is not None:
        curve = conn.execute(
            "SELECT * FROM press_curve WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (batch["batch_no"],),
        ).fetchone()
    return {
        "ref": ref,
        "green": dict(green) if green else None,
        "batch": dict(batch) if batch else None,
        "curve": dict(curve) if curve else None,
    }


def rheo_gate(conn, batch_no: str) -> dict[str, Any]:
    """硫变写口专用：批号必须真的是硫化批，并已挂正式生胎与已过批曲线。"""
    batch_no = (batch_no or "").strip()
    batch = conn.execute(
        "SELECT * FROM cure_batch WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)
    ).fetchone()
    green = None
    curve = None
    if batch is not None:
        green = conn.execute(
            "SELECT * FROM green_tire WHERE mold_lot=? ORDER BY id DESC LIMIT 1",
            (batch["mold_lot"],),
        ).fetchone()
        curve = conn.execute(
            "SELECT * FROM press_curve WHERE batch_no=? ORDER BY id DESC LIMIT 1",
            (batch_no,),
        ).fetchone()
    else:
        # 引用键直接对草稿胎模号：三面同缺也要把生胎档钉进拒因
        green = conn.execute(
            "SELECT * FROM green_tire WHERE mold_lot=? ORDER BY id DESC LIMIT 1",
            (batch_no,),
        ).fetchone()
    batch = dict(batch) if batch else None
    green = dict(green) if green else None
    curve = dict(curve) if curve else None

    reasons: list[str] = []
    if not batch:
        reasons.append("无硫化批挂靠，禁跨步读硫变")
    elif not green:
        reasons.append("硫化批无生胎挂靠，禁跨步读硫变")
    if green and green_is_draft(green):
        reasons.append(f"生胎仍为{green_status(green)}档，禁跨步读硫变")
    if batch and str(batch.get("status")) not in FORMAL_BATCH:
        reasons.append(f"硫化批仍为{batch.get('status')}档，未过批")
    if batch and not curve:
        reasons.append("无温压曲线挂靠，禁跨步读硫变")
    if curve and str(curve.get("status")) not in FORMAL_CURVE:
        reasons.append(f"温压曲线仍为{curve.get('status')}档，未过批")
    opened = not reasons
    return {
        "batch": batch,
        "green": green,
        "curve": curve,
        "opened": opened,
        "reason": "；".join(reasons),
        "ref": batch_no,
    }


def batch_gate(conn, mold_lot: str, status: str, batch_no: str = "") -> dict[str, Any]:
    """硫化批写口：草稿胎不准被影子挂靠；试排/试压等可试挂。

    批升正式/已过批档前，必须有已过批的温压曲线，顺序不得倒挂。
    """
    mold_lot = (mold_lot or "").strip()
    green = conn.execute(
        "SELECT * FROM green_tire WHERE mold_lot=? ORDER BY id DESC LIMIT 1", (mold_lot,)
    ).fetchone()
    green = dict(green) if green else None
    reasons: list[str] = []
    gstat = green_status(green)
    if not green:
        reasons.append("生胎目录无该胎，禁影子挂靠硫化批")
    elif gstat in {"草稿", "失败"} or gstat == "":
        reasons.append(f"生胎仍为{stat_display(gstat)}档，草稿胎禁挂硫化批")
    if status in FORMAL_BATCH and batch_no:
        curve = conn.execute(
            "SELECT * FROM press_curve WHERE batch_no=? AND status IN "
            "('正式','已完成','已封','已签发') ORDER BY id DESC LIMIT 1",
            (batch_no,),
        ).fetchone()
        if curve is None:
            reasons.append("无已过批温压曲线，批禁升正式")
    opened = not reasons
    return {"green": green, "opened": opened, "reason": "；".join(reasons), "ref": mold_lot}


def stat_display(status: str) -> str:
    return status or "未知"


def curve_gate(conn, batch_no: str) -> dict[str, Any]:
    """温压曲线写口：曲线必须挂在真实硫化批上，禁跳批。"""
    batch_no = (batch_no or "").strip()
    batch = conn.execute(
        "SELECT * FROM cure_batch WHERE batch_no=? ORDER BY id DESC LIMIT 1", (batch_no,)
    ).fetchone()
    batch = dict(batch) if batch else None
    reasons: list[str] = []
    if not batch:
        reasons.append("无硫化批挂靠，禁跳批写温压曲线")
    opened = not reasons
    return {"batch": batch, "opened": opened, "reason": "；".join(reasons), "ref": batch_no}


def cool_gate(conn, batch_no: str) -> dict[str, Any]:
    """出模冷却写口：只认已过批曲线 + 正式硫变集合；影子轨不入可冷。

    双写对账：正式硫变必须挂在入模边上，且条数与批号一致；
    跨步读点若沉过旁路（此处无旁路轨）绝不能把冷却刷成可冷。
    """
    state = rheo_gate(conn, batch_no)
    if not state["opened"]:
        return {"opened": False, "reason": state["reason"], "ref": batch_no}
    official = _int(conn.execute(
        "SELECT COUNT(*) AS c FROM rheometer_point WHERE batch_no=? AND status IN "
        "('正式','已完成','已封','已签发')", (batch_no,)
    ).fetchone()["c"]) or 0
    if official == 0:
        return {"opened": False, "reason": "硫变正式集合空，出模禁冷", "ref": batch_no}
    green = state.get("green") or {}
    edges = _int(conn.execute(
        "SELECT COUNT(*) AS c FROM rheo_link WHERE green_id=? AND batch_no=?",
        (int(green.get("id") or 0), batch_no),
    ).fetchone()["c"]) or 0
    if edges != official:
        return {
            "opened": False,
            "reason": f"硫变双写对账不平：正式={official} 入模边={edges}，出模禁冷",
            "ref": batch_no,
        }
    return {"opened": True, "reason": "", "ref": batch_no}


def _upsert_reject(conn, ref: str, stage: str, reason: str, actor: str) -> None:
    conn.execute(
        "INSERT INTO cross_step_reject(ref, stage, reason, actor, created_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(ref, stage) DO UPDATE SET reason=excluded.reason, actor=excluded.actor, "
        "created_at=excluded.created_at",
        ((ref or "").strip() or "-", stage, reason, actor, now_iso()),
    )


def deny(conn, ref: str, stage: str, state: dict[str, Any], actor: str) -> None:
    """同事务拒写：只落一路拒因并提交，正式行与入模边一律不落，随即异常。"""
    reason = state.get("reason") or "跨步门禁未通过"
    _upsert_reject(conn, ref, stage, reason, actor)
    conn.commit()
    raise ValueError(reason)


def detail(ref: str) -> dict[str, Any]:
    """入模详情：三面同缺、拒因一路、入模边。"""
    with connect() as conn:
        faces = classify_ref(conn, ref)
        rejects = [dict(r) for r in conn.execute(
            "SELECT * FROM cross_step_reject WHERE ref=? ORDER BY id DESC", (ref,)
        ).fetchall()]
        edges = []
        green = faces["green"]
        if green:
            edges = [dict(r) for r in conn.execute(
                "SELECT * FROM rheo_link WHERE green_id=? ORDER BY id DESC", (green["id"],)
            ).fetchall()]
        state = rheo_gate(conn, (faces["batch"] or {}).get("batch_no") or ref)
        missing = []
        if not green:
            missing.append("生胎目录无该胎")
        if green and green_is_draft(green):
            missing.append(f"生胎仍为{green_status(green)}档")
        if green and not faces["batch"]:
            missing.append("无硫化批挂靠")
        if green and not faces["curve"]:
            missing.append("无温压曲线挂靠")
    return {
        "ref": ref,
        "green": faces["green"],
        "batch": faces["batch"],
        "curve": faces["curve"],
        "missing": missing,
        "rejects": rejects,
        "rheo_edges": edges,
        "cross_step": {"opened": state["opened"], "reason": state["reason"]},
    }


def dependency(ref: str) -> dict[str, Any]:
    """出模依赖屏：只认已过批曲线 + 正式硫变集合，影子轨不入可冷。"""
    with connect() as conn:
        faces = classify_ref(conn, ref)
        green = faces["green"]
        batch_no = (faces["batch"] or {}).get("batch_no") or (
            conn.execute("SELECT batch_no FROM cure_batch WHERE batch_no=? LIMIT 1", (ref,)).fetchone()
            or {}
        ).get("batch_no") or ""
        state = rheo_gate(conn, batch_no or ref) if batch_no else {
            "opened": False, "reason": "无硫化批挂靠，禁跨步",
        }
        official = 0
        if batch_no and state["opened"]:
            official = conn.execute(
                "SELECT COUNT(*) AS c FROM rheometer_point WHERE batch_no=? AND status IN "
                "('正式','已完成','已封','已签发')", (batch_no,)
            ).fetchone()["c"]
        edges = 0
        if green is not None:
            edges = conn.execute(
                "SELECT COUNT(*) AS c FROM rheo_link WHERE green_id=?", (green["id"],)
            ).fetchone()["c"]
        passed_curves = 0
        if batch_no:
            passed_curves = conn.execute(
                "SELECT COUNT(*) AS c FROM press_curve WHERE batch_no=? AND status IN "
                "('正式','已完成','已封','已签发')", (batch_no,)
            ).fetchone()["c"]
    cool_ok = state["opened"] and official > 0 and edges > 0 and passed_curves > 0
    if cool_ok:
        cool_reason = ""
    elif not state["opened"]:
        cool_reason = state["reason"] or "跨步未开"
    else:
        cool_reason = "缺已过批曲线或正式硫变集合"
    return {
        "ref": ref,
        "cross_step": {"opened": state["opened"], "reason": state["reason"]},
        "rheos": {"official_count": official, "shadow_count": 0, "edges": edges},
        "curves": {"passed_count": passed_curves},
        "cool": {"ok": cool_ok, "reason": cool_reason},
        "reconcile": {"join_ok": cool_ok and official == edges},
    }


def snapshot(ref: str = "") -> dict[str, Any]:
    """联读快照：三面同缺即红，跨步未开不出绿。"""
    with connect() as conn:
        packs = {
            "greens": conn.execute("SELECT * FROM green_tire ORDER BY id DESC LIMIT 8").fetchall(),
            "batches": conn.execute("SELECT * FROM cure_batch ORDER BY id DESC LIMIT 8").fetchall(),
            "curves": conn.execute("SELECT * FROM press_curve ORDER BY id DESC LIMIT 8").fetchall(),
            "rheos": conn.execute("SELECT * FROM rheometer_point ORDER BY id DESC LIMIT 8").fetchall(),
            "cools": conn.execute("SELECT * FROM demold_cool ORDER BY id DESC LIMIT 8").fetchall(),
            "unifys": conn.execute("SELECT * FROM uniformity_check ORDER BY id DESC LIMIT 8").fetchall(),
            "balances": conn.execute("SELECT * FROM balance_recheck ORDER BY id DESC LIMIT 8").fetchall(),
            "certs": conn.execute("SELECT * FROM cure_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    if ref:
        state = detail(ref)
        dep = dependency(ref)
        green = state["green"]
        checks.append({
            "title": "greens",
            "ok": bool(green) and green_status(green) == FORMAL_GREEN,
            "detail": (f"{ref} 生胎状态={green_status(green)}" if green else "生胎目录无该胎"),
        })
        checks.append({
            "title": "batches",
            "ok": bool(state["batch"]) and green_status(green) == FORMAL_GREEN,
            "detail": "无硫化批挂靠" if not state["batch"] else "已有硫化批挂靠",
        })
        checks.append({
            "title": "curves",
            "ok": bool(state["curve"])
            and str((state["curve"] or {}).get("status")) in FORMAL_CURVE,
            "detail": "无温压曲线挂靠" if not state["curve"] else "已有温压曲线挂靠",
        })
        checks.append({
            "title": "rheos",
            "ok": dep["rheos"]["official_count"] > 0,
            "detail": f"正式硫变={dep['rheos']['official_count']} 影子={dep['rheos']['shadow_count']}",
        })
        checks.append({
            "title": "cools",
            "ok": dep["cool"]["ok"],
            "detail": dep["cool"]["reason"] or "可冷却",
        })
    else:
        for k, rows in out.items():
            ok = bool(rows)
            checks.append({"title": k, "ok": ok, "detail": "已有记录" if ok else "尚无记录"})
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "三面同缺即红；跨步未开不出绿",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {
        "title": '轮胎硫化台',
        "triage": t,
        "chain": '生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 → 均匀性测 → 动平衡复检 → 出厂硫化签',
        "rules": rules_bundle(),
    }
