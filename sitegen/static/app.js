// Client-side filtering over server-rendered cards (works without JS: all cards are visible).
(function () {
  const PAGE = 60;
  const cards = Array.from(document.querySelectorAll("#cards .card"));
  const countEl = document.getElementById("count");
  const emptyEl = document.getElementById("empty");
  const moreBtn = document.getElementById("loadMore");
  const state = { when: "all", cat: "all", area: "all", tags: new Set(), q: "", limit: PAGE };

  const iso = (d) => d.toISOString().slice(0, 10);
  const today = new Date(window.TODAY + "T00:00:00Z");
  const addDays = (d, n) => new Date(d.getTime() + n * 86400000);
  const dow = today.getUTCDay(); // 0 = Sun
  const sat = dow === 0 ? addDays(today, -1) : addDays(today, 6 - dow);
  const nextMon = addDays(today, dow === 0 ? 1 : 8 - dow);
  const ranges = {
    today: [iso(today), iso(today)],
    weekend: [iso(dow === 0 ? today : sat), iso(addDays(sat, 1))],
    nextweek: [iso(nextMon), iso(addDays(nextMon, 6))],
    month: [iso(today), iso(addDays(today, 30))],
  };

  function matches(el) {
    const d = el.dataset;
    if (state.when !== "all") {
      const [from, to] = ranges[state.when];
      // a series card matches when any of its dates falls in the range
      const hit = d.ranges.split(" ").some((r) => {
        const [s, e] = r.split("~");
        return s <= to && e >= from;
      });
      if (!hit) return false;
    }
    if (state.cat !== "all" && d.cat !== state.cat) return false;
    if (state.area !== "all" && d.area !== state.area) return false;
    if (state.tags.size) {
      const tags = d.tags.split(" ");
      for (const t of state.tags) if (!tags.includes(t)) return false;
    }
    if (state.q && !d.text.includes(state.q)) return false;
    return true;
  }

  function render() {
    let shown = 0, total = 0;
    for (const el of cards) {
      const ok = matches(el);
      if (ok) total++;
      const visible = ok && shown < state.limit;
      if (visible) shown++;
      el.hidden = !visible;
    }
    countEl.textContent = `${total}件のイベント`;
    emptyEl.hidden = total !== 0;
    moreBtn.hidden = shown >= total;
    moreBtn.textContent = `もっと見る（残り${total - shown}件）`;
  }

  function single(selector, key) {
    document.querySelectorAll(selector).forEach((btn) =>
      btn.addEventListener("click", () => {
        document.querySelectorAll(selector).forEach((b) => b.classList.toggle("is-on", b === btn));
        state[key] = btn.dataset[key];
        state.limit = PAGE;
        render();
      })
    );
  }
  single("[data-when]", "when");
  single("[data-cat]", "cat");

  document.getElementById("area").addEventListener("change", (e) => {
    state.area = e.target.value; state.limit = PAGE; render();
  });
  document.querySelectorAll("input[data-tag]").forEach((cb) =>
    cb.addEventListener("change", () => {
      cb.checked ? state.tags.add(cb.dataset.tag) : state.tags.delete(cb.dataset.tag);
      state.limit = PAGE; render();
    })
  );
  let timer;
  document.getElementById("q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.q = e.target.value.trim().toLowerCase(); state.limit = PAGE; render(); }, 150);
  });
  moreBtn.addEventListener("click", () => { state.limit += PAGE; render(); });

  render();
})();
