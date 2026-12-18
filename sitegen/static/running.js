// /running/: filter the race table by distance and entry status, and sort it by date or fee.
(() => {
  const form = document.querySelector(".run-filter");
  const body = document.querySelector(".run-table tbody");
  if (!form || !body) return;
  const rows = [...body.rows];
  const count = form.querySelector(".run-count");
  const empty = document.querySelector(".run-empty");
  let dist = "";

  const apply = () => {
    const openOnly = form.open.checked;
    const byFee = form.sort.value === "fee";
    const fee = (r) => (r.dataset.fee === "" ? Infinity : Number(r.dataset.fee));
    const sorted = byFee
      ? [...rows].sort((a, b) => fee(a) - fee(b) || a.dataset.start.localeCompare(b.dataset.start))
      : [...rows].sort((a, b) => a.dataset.i - b.dataset.i);
    let shown = 0;
    for (const r of sorted) {
      const ok = (!dist || r.dataset.dist.split("|").includes(dist)) &&
        (!openOnly || r.classList.contains("run-open") || r.classList.contains("run-soon"));
      r.hidden = !ok;
      if (ok) shown++;
      body.append(r);
    }
    count.textContent = `${shown}大会`;
    empty.hidden = shown > 0;
  };

  form.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-dist]");
    if (!b) return;
    dist = b.dataset.dist;
    for (const x of form.querySelectorAll("button[data-dist]")) x.setAttribute("aria-pressed", String(x === b));
    apply();
  });
  form.addEventListener("change", apply);
  form.hidden = false;
  apply();
})();
