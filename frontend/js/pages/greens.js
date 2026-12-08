/* 轮胎硫化台 · 生胎入模 */
(function () {
  const api = "/api/greens";
  const title = "生胎入模";
  async function refresh() {
    const rows = await TC.get(api);
    TC.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await TC.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    const draft = (rows.items || []).find(r => r.status === "草稿" && r.mold_lot === "MOLD-01")
      || (rows.items || []).find(r => r.status === "草稿")
      || (rows.items || [])[0];
    if (draft) {
      const gate = await TC.loadGate(draft.mold_lot);
      TC.renderGate(document.getElementById("gate-box"), gate);
    }
  }
  function bind() {
    TC.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TC.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await TC.post(api, body);
        TC.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { TC.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await TC.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        TC.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        const detail = await TC.get("/api/gate/detail?ref=" + encodeURIComponent(ref));
        const gate = await TC.loadGate(detail.batch ? detail.batch.batch_no : ref);
        TC.renderGate(document.getElementById("gate-box"), gate);
        const rej = (detail.rejects || []).map(r => `<li>${r.stage} · ${r.reason}</li>`).join("");
        document.getElementById("reject-box").innerHTML = rej
          ? `<ul>${rej}</ul>` : '<span class="muted">无跨步拒因</span>';
        document.getElementById("detail-out").textContent = JSON.stringify(detail, null, 2);
      } catch (ex) { TC.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await TC.boot(title); await refresh(); }
      catch (e) { TC.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
