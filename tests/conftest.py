# -*- coding: utf-8 -*-
"""轮胎硫化台 · tc11 测试夹具。

每个用例一份独立 sqlite，种子保留 MOLD-01 的草稿胎（跨步夹具）。
"""
from __future__ import annotations

import pytest


@pytest.fixture()
def fresh_lab(tmp_path, monkeypatch):
    import db

    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tirecure.sqlite3")
    monkeypatch.setenv("TIRECURE_DATA", str(tmp_path))

    from auth import ensure_users
    from db import ensure_db
    from seed import seed_data

    ensure_db()
    ensure_users()
    seed_data()
    return tmp_path
