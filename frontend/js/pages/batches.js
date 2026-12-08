/* 轮胎硫化台 · 硫化批 */
(function () {
  const api = "/api/batches";
  const title = "硫化批";
  async function refresh() {
    const rows = await TC.get(api);
    TC.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await TC.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    const row = (rows.items || []).find(r => ["正式", "已完成", "已封", "已签发"].includes(r.status))
      || (rows.items || [])[0];
    if (row) {
      const ref = row.batch_no || row.mold_lot;
      const gate = await TC.loadGate(ref);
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
        const gate = await TC.loadGate(ref);
        TC.renderGate(document.getElementById("gate-box"), gate);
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
