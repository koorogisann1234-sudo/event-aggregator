// Client-side filtering over server-rendered cards (works without JS: all cards are visible).
(function () {
  const PAGE = 20;  // cards shown before "もっと見る"（大手のイベントサイトは1画面10〜15件）
  const cards = Array.from(document.querySelectorAll("#cards .card"));
  const heads = Array.from(document.querySelectorAll("#cards .day-head"));
  const countEl = document.getElementById("count");
  const emptyEl = document.getElementById("empty");
  const moreBtn = document.getElementById("loadMore");
  const listCount = document.getElementById("listCount");
  const state = { when: "all", cats: new Set(), subs: new Set(), area: "all", tags: new Set(), q: "", limit: PAGE };
  // kinds inside a genre (subcategories): which genre each kind belongs to
  const subBtns = Array.from(document.querySelectorAll(".sub-btn"));
  const subRows = Array.from(document.querySelectorAll(".sub-row"));
  const subCat = new Map(subBtns.map((b) => [b.dataset.sub, b.dataset.cat]));
  // a genre with some of its kinds chosen only lets those kinds through
  const kindOk = (cat, sub, st) => {
    const chosen = [...st.subs].filter((s) => subCat.get(s) === cat);
    return !chosen.length || chosen.includes(sub);
  };
  // any-time experiences listed above the dated events
  const expBox = document.getElementById("expResults");
  const exps = expBox ? Array.from(expBox.querySelectorAll(".exp-item")) : [];
  function expMatches(el, st = state) {
    const d = el.dataset;
    if (st.cats.size ? !st.cats.has(d.cat) : !("always" in expBox.dataset)) return false;
    if (!kindOk(d.cat, d.sub, st)) return false;
    if (st.area !== "all" && d.area !== st.area) return false;
    if (st.q && !d.text.includes(st.q)) return false;
    return true;
  }

  // Dates are worked out from the viewer's own clock, so "today" and the month buttons follow the day the page is opened.
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const dow = today.getDay(); // 0 = Sun
  const endOfMonth = new Date(today.getFullYear(), today.getMonth() + 1, 0);
  const nextFirst = new Date(today.getFullYear(), today.getMonth() + 1, 1);
  const nextEnd = new Date(today.getFullYear(), today.getMonth() + 2, 0);
  const ranges = {
    today: [iso(today), iso(today)],
    tomorrow: [iso(addDays(today, 1)), iso(addDays(today, 1))],
    // this Saturday and Sunday (on a Sunday: just today)
    weekend: dow === 0 ? [iso(today), iso(today)] : [iso(addDays(today, 6 - dow)), iso(addDays(today, 7 - dow))],
    week: [iso(today), iso(addDays(today, (7 - dow) % 7))],  // today .. this Sunday
    thismonth: [iso(today), iso(endOfMonth)],
    nextmonth: [iso(nextFirst), iso(nextEnd)],
    custom: ["", ""],  // filled from the calendar
  };
  document.querySelector('[data-when="thismonth"] .num').textContent = today.getMonth() + 1;
  document.querySelector('[data-when="nextmonth"] .num').textContent = nextFirst.getMonth() + 1;
  for (const b of document.querySelectorAll(".bdg-end")) {
    const end = b.dataset.end, start = b.closest(".card").dataset.start;
    const left = (new Date(end + "T00:00:00") - today) / 86400000;
    b.hidden = !(start <= iso(today) && left >= 0 && left <= 7);
    b.textContent = left === 0 ? "今日まで" : `あと${left}日`;
  }
  const range = { from: "", to: "", done: true };  // done: the last tap set the end day

  // st: the filter state to test against (the live one, or a "what if" copy for the counts on the buttons)
  function matches(el, st = state) {
    const d = el.dataset;
    if (st.when !== "all") {
      let [from, to] = ranges[st.when];
      if (st.when === "custom") { from = range.from || iso(today); to = range.to || "9999-12-31"; }
      // a series card matches when any of its dates falls in the range
      const hit = d.ranges.split(" ").some((r) => {
        const [s, e] = r.split("~");
        return s <= to && e >= from;
      });
      if (!hit) return false;
    }
    if (st.cats.size && !st.cats.has(d.cat)) return false;
    if (!kindOk(d.cat, d.sub, st)) return false;
    if (st.area !== "all" && d.area !== st.area) return false;
    if (st.tags.size) {
      const tags = d.tags.split(" ");
      for (const t of st.tags) if (!tags.includes(t)) return false;
    }
    if (st.q && !d.text.includes(st.q)) return false;
    return true;
  }

  // Phones and tablets: one ad after every 5 shown events (only when config/ads.yaml has an "inline" code).
  const adTpl = document.getElementById("adInline");
  const list = document.getElementById("cards");
  function placeAds() {
    if (!adTpl) return;
    list.querySelectorAll(".ad-inline").forEach((a) => a.remove());
    let n = 0;
    for (const el of list.querySelectorAll(".card:not([hidden])")) if (++n % 5 === 0) el.after(adTpl.content.cloneNode(true));
  }

  /* ---------- ordering, day headings, and "same venue" folding ----------
     - No period chosen: the server order and headings (each event under its next date).
     - A period chosen: events are re-sorted by their first date inside that period, with headings made here,
       so a weekly event shows up under the date you asked for, not under today.
     - Several events at the same venue on the same day (one bar's nightly parties, races at the same park):
       the first is shown, the rest fold into "同じ会場のイベントをあと◯件見る". */
  const original = Array.from(list.children);
  const WD = "日月火水木金土";
  const holidaySet = new Set(window.HOLIDAYS || []);
  const expanded = new Set();
  function dayLabel(k) {
    const [y, m, d] = k.split("-").map(Number);
    const dt = new Date(y, m - 1, d), w = dt.getDay();
    const base = `${m}/${d}(${WD[w]})`;
    if (k === iso(today)) return `今日 ${base}`;
    if (k === iso(addDays(today, 1))) return `明日 ${base}`;
    return base + (w === 0 || w === 6 ? "（週末）" : holidaySet.has(k) ? "（祝日）" : "");
  }
  function firstDayIn(el, from, to) {
    let best = "";
    for (const r of el.dataset.ranges.split(" ")) {
      const [s, e] = r.split("~");
      if (s <= to && e >= from) { const d = s > from ? s : from; if (!best || d < best) best = d; }
    }
    return best;
  }
  function setCardDate(el, day) {  // series cards show the date inside the chosen period
    const md = el.querySelector(".md"), dw = el.querySelector(".dow");
    if (!("md0" in el.dataset)) { el.dataset.md0 = md.innerHTML; el.dataset.dow0 = dw.textContent; }
    if (!day) { md.innerHTML = el.dataset.md0; dw.textContent = el.dataset.dow0; return; }
    const [, m, d] = day.split("-").map(Number);
    md.textContent = `${m}/${d}`;
    dw.textContent = `（${WD[new Date(day + "T00:00:00").getDay()]}）`;
  }

  // Ask your own AI: copies the first listed events with a request, then the link opens the service.
  const ASK_MAX = 20;
  const ASK_SKIP = new Set(["Peatix"]);  // its terms do not allow handing the listed information on to others
  const askBox = document.getElementById("askAi");
  const askNote = document.getElementById("askAiNote");
  const askNote0 = askNote.textContent;
  const askCards = () => Array.from(list.querySelectorAll(".card")).filter((el) => !el.hidden && !ASK_SKIP.has(el.dataset.source)).slice(0, ASK_MAX);
  function askReset() {
    askBox.hidden = !askCards().length;
    askNote.textContent = askNote0;
  }
  const ASK_OFFICIAL = new Set(["Doorkeeper"]);  // its API terms ask for a link to the event page wherever the event is shown
  // Links lead back to this site's top page, which shows the chosen events with their official pages (see showPicks).
  const askPickUrl = (keys) => `${new URL(document.querySelector('link[rel="canonical"]').href).origin}/?pick=${keys}`;
  let askTotal = 0;  // events matching the conditions, set by render()
  const askHasWhen = () => state.when !== "all" && (state.when !== "custom" || !!(range.from || range.to));
  // What the visitor has already decided: the page itself (e.g. 無料, 神奈川) and the filters.
  function askConds() {
    const conds = [];
    const h1 = document.querySelector("h1");
    if (!h1.classList.contains("top-h1")) conds.push(h1.textContent.trim());
    const custom = state.when === "custom";
    if (askHasWhen()) {
      const day = (k) => { const [y, m, d] = k.split("-").map(Number); return `${m}/${d}（${WD[new Date(y, m - 1, d).getDay()]}）`; };
      const [from, to] = custom ? [range.from, range.to] : ranges[state.when];
      const span = from === to ? day(from) : `${from ? day(from) : ""}〜${to ? day(to) : ""}`;
      conds.push(custom ? span : `${label(whenBtns.find((b) => b.dataset.when === state.when))} ${span}`);
    }
    if (state.area !== "all") conds.push(areaEl.options[areaEl.selectedIndex].text.replace(/（\d+）$/, ""));
    for (const b of genreBtns) {
      if (!state.cats.has(b.dataset.genre)) continue;
      const kinds = subBtns.filter((s) => s.dataset.cat === b.dataset.genre && state.subs.has(s.dataset.sub)).map(label);
      conds.push(label(b) + (kinds.length ? `（${kinds.join("・")}）` : ""));
    }
    for (const b of condBtns) if (state.tags.has(b.dataset.tag)) conds.push(label(b));
    if (state.q) conds.push(`キーワード「${state.q}」`);
    return conds;
  }
  function askText(picked) {
    const flat = (n) => (n ? n.textContent.replace(/\s+/g, " ").trim() : "");
    const rows = picked.map((el, i) => {
      const a = el.querySelector(".title a");
      const facts = Array.from(el.querySelectorAll(".facts span")).map(flat);
      const hm = flat(el.querySelector(".when-col .hm"));
      const when = [flat(el.querySelector(".md")) + flat(el.querySelector(".dow")), facts.some((f) => f.includes(hm)) ? "" : hm, flat(el.querySelector(".when-col .sub"))].filter(Boolean).join(" ");
      const info = [when, flat(el.querySelector(".area")), flat(el.querySelector(".genre")), ...facts, el.querySelector(".bdg-free") ? "無料" : ""].filter(Boolean);
      return `${i + 1}. ${flat(a)}\n${[...new Set(info)].join("／")}\n${askPickUrl(el.dataset.keys.split(" ")[0])}${ASK_OFFICIAL.has(el.dataset.source) ? `\n公式：${a.href}` : ""}`;
    });
    const conds = askConds();
    const path = new URL(document.querySelector('link[rel="canonical"]').href).pathname;  // a landing page settles one of these by itself
    const open = [!askHasWhen() && !/^\/(weekend|month)\//.test(path) && "行ける日", state.area === "all" && !path.startsWith("/area/") && "場所",
      !state.tags.has("free") && path !== "/free/" && "予算", "誰と行くか", "好み"].filter(Boolean).join("・");
    // With 3 or fewer events the AI cannot pick 3 (one refused to write the link), so hand it the finished link.
    const n = picked.length;
    const allUrl = askPickUrl(picked.map((el) => el.dataset.keys.split(" ")[0]).join(","));
    const ask = n === 1 ? "下のイベントが私に合うか、教えてください。" : n <= 3 ? `下の${n}件のイベントを比べて、私に合う順に教えてください。`
      : "下のイベント一覧から、私に合うものを3つ選んでください。合うものが少なければ、1つや2つでもかまいません。";
    const back = n === 1 ? "" : n <= 3 ? `最後に、${n}件をまとめて見るリンクとして、次のリンクをそのまま付けてください。 ${allUrl}\n`
      : `最後に、選んだものをまとめて見るリンクも付けてください。形は ${askPickUrl("番号,番号,番号")} （番号は各リンクの pick= の後の6文字。選んだ数だけ並べる）です。\n`;
    return `${ask}\n` +
      (conds.length ? `「私の条件」は決まっているので聞き直さず、まだ分からないこと（${open}など）だけを、まとめて1回質問してください。\n`
        : `先に、${open}を、まとめて1回だけ質問してください。\n`) +
      `一覧にないイベントは挙げず、${n <= 3 ? "そう思う理由" : "選んだ理由"}と、一覧のリンクをそのまま付けてください。\n` +
      `${back}\n` +
      (conds.length ? `【私の条件】${conds.join("／")}\n\n` : "") +
      (askTotal > picked.length ? `${conds.length ? "条件に合う" : "掲載中の"}${askTotal}件のうち、${picked.length}件を載せています。\n` : "") +
      `【イベント一覧】${iso(today)}時点\n${rows.join("\n\n")}\n\n` +
      `出典：首都圏イベントまとめ ${document.querySelector('link[rel="canonical"]').href}`;
  }
  // Synchronous on purpose: the new tab takes the focus right after the click, and the async clipboard API then refuses.
  function copyNow(text) {
    const t = document.createElement("textarea");
    t.value = text;
    t.readOnly = true;
    t.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px";
    document.body.appendChild(t);
    t.select();
    t.setSelectionRange(0, text.length);
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { /* reported below */ }
    t.remove();
    return ok;
  }
  // ChatGPT takes the text from ?q= and may send it at once (checked 2026-12-18; Gemini ignores it). Undocumented, so the text is copied as well.
  // Fewer events if needed: very long addresses are refused.
  const ASK_URL_MAX = 6000;
  function askUrl(base, picked) {
    for (let n = picked.length; n > 0; n--) {
      const url = `${base}?q=${encodeURIComponent(askText(picked.slice(0, n)))}`;
      if (url.length <= ASK_URL_MAX) return { url, n };
    }
    return { url: base, n: 0 };
  }
  askBox.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ai]");
    if (!b) return;
    const picked = askCards();
    const filled = b.dataset.ai === "chatgpt" ? askUrl("https://chatgpt.com/", picked) : null;
    if (filled) b.href = filled.url;
    const ok = copyNow(askText(picked));
    b.focus({ preventScroll: true });
    askNote.textContent = !ok ? "コピーできませんでした。ブラウザの設定を確認してください。"
      : `${picked.length}件の相談文をコピーしました。${b.dataset.ai === "copy" ? "使いたいAIに貼り付けてください。"
        : filled && filled.n ? `開いた画面には${filled.n < picked.length ? `先頭の${filled.n}件が` : "同じ文章が"}入り、そのまま送信されることがあります。入っていないときは貼り付けてください。` : "開いた画面に貼り付けてください。"}`;
    if (typeof window.gtag === "function") window.gtag("event", "ask_ai", { ai_service: b.dataset.ai, copied: ok });
  });

  function render() {
    list.querySelectorAll(".dyn-head, .same-more").forEach((n) => n.remove());
    const byPeriod = state.when !== "all";
    let items = [];
    if (byPeriod) {
      let [from, to] = ranges[state.when];
      if (state.when === "custom") { from = range.from || iso(today); to = range.to || "9999-12-31"; }
      if (from < iso(today)) from = iso(today);
      cards.forEach((el, i) => { if (matches(el)) items.push({ el, i, key: firstDayIn(el, from, to) || from }); });
      items.sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : a.i - b.i));
    } else {
      const t = iso(today);
      for (const el of cards) if (matches(el)) items.push({ el, key: el.dataset.group, day: el.dataset.start > t ? el.dataset.start : t });
    }
    const total = items.length;
    // fold same venue + same day
    const leader = new Map(), extra = new Map();
    for (const it of items) {
      const v = (it.el.dataset.venue || "").toLowerCase();
      if (!v) continue;
      const k = (it.day || it.key) + "|" + v;  // same venue on the same day
      if (!leader.has(k)) { leader.set(k, it); continue; }
      extra.set(k, (extra.get(k) || 0) + 1);
      if (!expanded.has(k)) it.folded = true;
    }
    const open = items.filter((it) => !it.folded);
    const shownItems = open.slice(0, state.limit);
    const shownSet = new Set(shownItems.map((it) => it.el));
    // put the nodes in order
    if (byPeriod) {
      heads.forEach((h) => { h.hidden = true; });
      let last = "";
      for (const it of shownItems) {
        if (it.key !== last) {
          list.insertAdjacentHTML("beforeend", `<li class="day-head dyn-head"><h2>${dayLabel(it.key)}</h2></li>`);
          last = it.key;
        }
        setCardDate(it.el, it.el.dataset.ranges.includes(" ") ? it.key : "");
        list.appendChild(it.el);
      }
      for (const el of cards) if (!shownSet.has(el)) list.appendChild(el);
    } else {
      for (const n of original) list.appendChild(n);
      for (const el of cards) setCardDate(el, "");
      const live = new Set(shownItems.map((it) => it.el.dataset.group));
      for (const h of heads) h.hidden = !live.has(h.dataset.group);
    }
    for (const el of cards) el.hidden = !shownSet.has(el);
    // "あと◯件" buttons right after the first event of each folded venue
    for (const [k, n] of extra) {
      const lead = leader.get(k).el;
      if (lead.hidden || expanded.has(k)) continue;
      lead.insertAdjacentHTML("afterend", `<li class="same-more"><button type="button" data-k="${k.replace(/"/g, "&quot;")}">同じ会場（${lead.dataset.venue.replace(/</g, "&lt;")}）のイベントをあと${n}件見る</button></li>`);
    }
    const shown = shownItems.length;
    // experiences: a block above the list (they have no dates, so the period filter does not apply to them)
    let nExp = 0;
    for (const el of exps) { const on = expMatches(el); el.hidden = !on; if (on) nExp++; }
    if (expBox) { expBox.hidden = !nExp; document.getElementById("expN").textContent = `${nExp}件`; }
    const all = total + nExp;
    listCount.textContent = total ? `全${total}件中 1〜${shown}件` : "";
    askTotal = total;
    askReset();
    countEl.textContent = !nExp ? `${total}件のイベント`
      : total ? `${total}件のイベント・いつでも行ける体験${nExp}件` : `いつでも行ける体験${nExp}件`;
    sheetApply.textContent = all ? `${all}件を見る` : "条件に合うイベントがありません";
    sheetApply.disabled = !all;
    emptyEl.hidden = all !== 0;
    moreBtn.hidden = shown >= open.length;
    moreBtn.textContent = `もっと見る（残り${open.length - shown}件）`;
    placeAds();
    // how many conditions are active: shown on the floating button, and the reset button appears
    const active = state.cats.size + state.subs.size + (state.when !== "all") + (state.area !== "all") + state.tags.size + (state.q ? 1 : 0);
    fabN.hidden = !active;
    fabN.textContent = active;
    resetBtn.hidden = !active;
    updateCounts();
    updateSummary();
  }

  // Each button shows how many events you would get by choosing it, given the other filters.
  const countIf = (patch) => {
    const st = { ...state, ...patch }; let n = 0;
    for (const el of cards) if (matches(el, st)) n++;
    for (const el of exps) if (expMatches(el, st)) n++;
    return n;
  };
  function setN(btn, n) { btn.querySelector(".n").textContent = n; btn.classList.toggle("is-empty", n === 0); }
  function updateCounts() {
    for (const b of genreBtns) setN(b, countIf({ cats: new Set([b.dataset.genre]), subs: new Set() }));
    for (const b of subBtns) setN(b, countIf({ cats: new Set([b.dataset.cat]), subs: new Set([b.dataset.sub]) }));
    for (const b of whenBtns) if (b.dataset.when !== "custom") setN(b, countIf({ when: b.dataset.when }));
    for (const b of quickWhen) setN(b, countIf({ when: b.dataset.when }));
    for (const b of presets) setN(b, countIf({ when: b.dataset.when, tags: new Set(b.dataset.tags.split(" ")) }));
    for (const b of condBtns) {
      const tags = new Set(state.tags); tags.add(b.dataset.tag);
      if (b.dataset.tag === "free") tags.delete("paid"); else if (b.dataset.tag === "paid") tags.delete("free");
      setN(b, countIf({ tags }));
    }
  }

  // Phones: the folded filter bar lists what is chosen.
  const qb = document.getElementById("quickbar");
  const qbToggle = document.getElementById("qbToggle");
  const qbSum = document.getElementById("qbSum");
  const label = (b) => b.querySelector(".name") ? b.querySelector(".name").textContent : b.textContent.replace(/\d+$/, "").trim();
  function updateSummary() {
    const parts = [];
    if (state.q) parts.push(`「${state.q}」`);
    if (state.area !== "all") parts.push(areaEl.options[areaEl.selectedIndex].text.replace(/（\d+）$/, ""));
    genreBtns.forEach((b) => {
      if (!state.cats.has(b.dataset.genre)) return;
      const kinds = subBtns.filter((s) => s.dataset.cat === b.dataset.genre && state.subs.has(s.dataset.sub)).map(label);
      parts.push(kinds.length ? kinds.join("・") : label(b));
    });
    if (state.when === "custom") parts.push(customLabel.textContent);
    else if (state.when !== "all") parts.push(label(whenBtns.find((b) => b.dataset.when === state.when)));
    condBtns.forEach((b) => { if (state.tags.has(b.dataset.tag)) parts.push(label(b)); });
    qbSum.textContent = parts.length ? parts.join("・") : "すべてのイベント";
  }
  // Phones and tablets: the filters open as a panel from the bottom of the screen ("sheet").
  // Choices apply at once (the list behind updates); "◯件を見る" closes the panel and shows the top of the list.
  const narrowMq = window.matchMedia("(max-width: 960px)");
  const qbBody = document.getElementById("qbBody");
  const backdrop = document.getElementById("sheetBackdrop");
  const sheetApply = document.getElementById("sheetApply");
  let sheetOpener = null;
  function openSheet(opener) {
    sheetOpener = opener || null;
    qb.classList.add("sheet-open"); backdrop.hidden = false;
    qbBody.setAttribute("role", "dialog"); qbBody.setAttribute("aria-modal", "true");
    document.documentElement.classList.add("sheet-lock");
    qbToggle.setAttribute("aria-expanded", "true");
    qbBody.scrollTop = 0;
    document.getElementById("sheetClose").focus();
  }
  function closeSheet(toList) {
    if (!qb.classList.contains("sheet-open")) return;
    qb.classList.remove("sheet-open"); backdrop.hidden = true;
    qbBody.removeAttribute("role"); qbBody.removeAttribute("aria-modal");
    document.documentElement.classList.remove("sheet-lock");
    qbToggle.setAttribute("aria-expanded", "false");
    if (toList) {
      const top = qb.getBoundingClientRect().top + window.scrollY - 8;
      window.scrollTo({ top, behavior: "auto" });
    }
    (sheetOpener || qbToggle).focus({ preventScroll: true });
  }
  qbToggle.addEventListener("click", () => openSheet(qbToggle));
  document.getElementById("sheetClose").addEventListener("click", () => closeSheet(false));
  backdrop.addEventListener("click", () => closeSheet(false));
  sheetApply.addEventListener("click", () => closeSheet(true));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(false); });
  narrowMq.addEventListener("change", (e) => { if (!e.matches) closeSheet(false); });

  const fabN = document.getElementById("fabN");
  const resetBtn = document.getElementById("reset");
  const allBtn = document.querySelector("[data-genre-all]");
  const genreBtns = Array.from(document.querySelectorAll("[data-genre]"));
  const whenBtns = Array.from(document.querySelectorAll(".pill[data-when]"));
  const quickWhen = Array.from(document.querySelectorAll(".quick-btn[data-when]"));
  const presets = Array.from(document.querySelectorAll(".preset-btn"));

  function syncGenres() {
    // a genre turned off drops its chosen kinds; its kinds row shows only while it is on
    for (const s of [...state.subs]) if (!state.cats.has(subCat.get(s))) state.subs.delete(s);
    for (const r of subRows) r.hidden = !state.cats.has(r.dataset.for);
    for (const b of subBtns) {
      const on = state.subs.has(b.dataset.sub);
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on);
    }
    for (const b of genreBtns) {
      const on = state.cats.has(b.dataset.genre);
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on);
    }
    allBtn.classList.toggle("is-on", !state.cats.size);
    allBtn.setAttribute("aria-pressed", !state.cats.size);
  }
  // genres: any number can be on; "すべて" turns them all off
  genreBtns.forEach((b) => b.addEventListener("click", () => {
    const id = b.dataset.genre;
    state.cats.has(id) ? state.cats.delete(id) : state.cats.add(id);
    syncGenres(); state.limit = PAGE; render();
  }));
  allBtn.addEventListener("click", () => { state.cats.clear(); syncGenres(); state.limit = PAGE; render(); });
  // kinds: any number; tapping again turns it off
  subBtns.forEach((b) => b.addEventListener("click", () => {
    const id = b.dataset.sub;
    state.subs.has(id) ? state.subs.delete(id) : state.subs.add(id);
    syncGenres(); state.limit = PAGE; render();
  }));

  function setWhen(v) {
    state.when = v;
    [...whenBtns, ...quickWhen].forEach((b) => { const on = b.dataset.when === v; b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on); });
    if (v !== "custom") closeCal();
    syncPresets();
  }
  // above the list: today / tomorrow / this weekend (the same as the period buttons in the filter panel)
  quickWhen.forEach((b) => b.addEventListener("click", () => {
    setWhen(state.when === b.dataset.when ? "all" : b.dataset.when);
    state.limit = PAGE; render();
  }));
  // common searches: one tap sets the period and conditions together; tapping it again clears them
  const presetOn = (b) => state.when === b.dataset.when && state.tags.size === b.dataset.tags.split(" ").length
    && b.dataset.tags.split(" ").every((t) => state.tags.has(t));
  function syncPresets() {
    for (const b of presets) { const on = presetOn(b); b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on); }
  }
  presets.forEach((b) => b.addEventListener("click", () => {
    const on = presetOn(b);
    state.tags = on ? new Set() : new Set(b.dataset.tags.split(" "));
    syncConds();
    setWhen(on ? "all" : b.dataset.when);
    state.limit = PAGE; render();
  }));
  // one period at a time; tapping the chosen one again turns it off. 時期指定 opens the calendar instead.
  whenBtns.forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.when === "custom") { setWhen("custom"); openCal(); }
    else setWhen(state.when === b.dataset.when ? "all" : b.dataset.when);
    state.limit = PAGE; render();
  }));

  /* ---------- range calendar ---------- */
  const holidays = new Set(window.HOLIDAYS || []);
  const cal = document.getElementById("calPanel");
  const calGrid = document.getElementById("calGrid");
  const calTitle = document.getElementById("calTitle");
  const calHint = document.getElementById("calHint");
  const customBtn = document.querySelector('.pill[data-when="custom"]');
  const customLabel = document.getElementById("customLabel");
  const rangeClear = document.getElementById("rangeClear");
  let view = new Date(today.getFullYear(), today.getMonth(), 1);
  const md = (s) => { const [, m, d] = s.split("-"); return `${+m}/${+d}`; };

  function drawCal() {
    calTitle.textContent = `${view.getFullYear()}年 ${view.getMonth() + 1}月`;
    const head = ["日", "月", "火", "水", "木", "金", "土"].map((w, i) =>
      `<span class="cal-dow${i === 0 ? " is-sun" : i === 6 ? " is-sat" : ""}">${w}</span>`).join("");
    const first = view.getDay();
    const days = new Date(view.getFullYear(), view.getMonth() + 1, 0).getDate();
    let cells = "<span></span>".repeat(first);
    for (let d = 1; d <= days; d++) {
      const date = new Date(view.getFullYear(), view.getMonth(), d);
      const k = iso(date), w = date.getDay();
      const cls = ["cal-day"];
      if (w === 0 || holidays.has(k)) cls.push("is-sun"); else if (w === 6) cls.push("is-sat");
      if (k === iso(today)) cls.push("is-today");
      if (range.from && range.to && k >= range.from && k <= range.to) cls.push("in-range");
      if (k === range.from) cls.push("is-start");
      if (k === range.to) cls.push("is-end");
      const past = k < iso(today);
      cells += `<button type="button" class="${cls.join(" ")}" data-day="${k}"${past ? " disabled" : ""} aria-pressed="${k >= range.from && k <= range.to && !!range.from}">${d}</button>`;
    }
    calGrid.innerHTML = head + cells;
    // no going back before this month
    cal.querySelector('[data-step="-1"]').disabled = view <= new Date(today.getFullYear(), today.getMonth(), 1);
    calHint.textContent = !range.from ? "はじまりの日を押してください"
      : !range.done ? "おわりの日を押してください（1日だけなら同じ日をもう一度）"
      : `${md(range.from)}${range.to !== range.from ? "〜" + md(range.to) : ""} で絞り込んでいます`;
  }
  function syncCustom() {
    const set = !!range.from;
    customLabel.textContent = set ? md(range.from) + (range.to && range.to !== range.from ? "〜" + md(range.to) : "") : "時期指定";
    rangeClear.hidden = !set;
  }
  function openCal() {
    if (range.from) { const [y, m] = range.from.split("-"); view = new Date(+y, +m - 1, 1); }
    cal.hidden = false; customBtn.setAttribute("aria-expanded", "true"); drawCal();
  }
  function closeCal() {
    cal.hidden = true; customBtn.setAttribute("aria-expanded", "false");
  }
  calGrid.addEventListener("click", (e) => {
    const b = e.target.closest("[data-day]");
    if (!b || b.disabled) return;
    const k = b.dataset.day;
    if (range.done || k < range.from) { range.from = range.to = k; range.done = false; }  // new start
    else { range.to = k; range.done = true; }                                           // end day
    syncCustom(); drawCal(); state.limit = PAGE; render();
  });
  cal.querySelectorAll(".cal-nav").forEach((b) => b.addEventListener("click", () => {
    view = new Date(view.getFullYear(), view.getMonth() + Number(b.dataset.step), 1); drawCal();
  }));
  document.getElementById("calDone").addEventListener("click", () => {
    if (!range.from) setWhen("all");
    range.done = true; closeCal(); syncCustom(); state.limit = PAGE; render();
  });
  function clearRange() { range.from = range.to = ""; range.done = true; syncCustom(); }
  rangeClear.addEventListener("click", () => { clearRange(); setWhen("all"); state.limit = PAGE; render(); });

  const areaEl = document.getElementById("area");
  areaEl.addEventListener("change", (e) => {
    state.area = e.target.value; state.limit = PAGE; render();
  });
  // conditions: multi-select chips, all must match
  const condBtns = Array.from(document.querySelectorAll(".cond-btn[data-tag]"));
  function syncConds() {
    for (const b of condBtns) {
      const on = state.tags.has(b.dataset.tag);
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on);
    }
  }
  condBtns.forEach((b) => b.addEventListener("click", () => {
    const t = b.dataset.tag;
    state.tags.has(t) ? state.tags.delete(t) : state.tags.add(t);
    // 無料 and 有料 exclude each other
    if (state.tags.has(t) && (t === "free" || t === "paid")) state.tags.delete(t === "free" ? "paid" : "free");
    syncConds(); syncPresets(); state.limit = PAGE; render();
  }));
  let timer;
  document.getElementById("q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.q = e.target.value.trim().toLowerCase(); state.limit = PAGE; render(); }, 150);
  });
  moreBtn.addEventListener("click", () => { state.limit += PAGE; render(); });
  list.addEventListener("click", (e) => {
    const b = e.target.closest(".same-more button");
    if (b) { expanded.add(b.dataset.k); render(); return; }
    // 公式未確認: tap to show what it means (no hover on phones)
    const u = e.target.closest(".unverified");
    if (u) {
      const note = u.closest(".body").querySelector(".unv-note");
      note.hidden = !note.hidden;
      u.setAttribute("aria-expanded", String(!note.hidden));
    }
  });

  resetBtn.addEventListener("click", () => {
    state.cats.clear(); syncGenres(); setWhen("all"); clearRange();
    state.area = "all"; document.getElementById("area").value = "all";
    state.tags.clear(); syncConds(); syncPresets();
    state.q = ""; document.getElementById("q").value = "";
    state.limit = PAGE; render();
  });
  document.getElementById("sheetReset").addEventListener("click", () => resetBtn.click());

  // floating button: phones open the filter panel; wide screens scroll back to the filters
  document.getElementById("toFilters").addEventListener("click", (ev) => {
    if (narrowMq.matches) { openSheet(ev.currentTarget); return; }
    const target = document.getElementById("quickbar");
    const top = target.getBoundingClientRect().top + window.scrollY - 24;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top, behavior: reduce ? "auto" : "smooth" });
  });

  // iPhone / iPad Safari, from the second visit: how to put the site on the home screen (it then opens full screen).
  // Not shown when already opened from the home screen, in other browsers or in-app browsers, or once closed.
  (function homeScreenNote() {
    const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                    set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
    const ua = navigator.userAgent;
    const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    const safari = /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|Line\/|Instagram|FBAN|FBAV/.test(ua);
    const standalone = navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;
    const seen = store.get("ea_visited");
    store.set("ea_visited", "1");
    if (!ios || !safari || standalone || !seen || store.get("ea_a2hs") === "closed") return;
    const note = document.getElementById("a2hs");
    if (!note) return;
    note.hidden = false;
    document.getElementById("a2hsClose").addEventListener("click", () => { note.hidden = true; store.set("ea_a2hs", "closed"); });
  })();

  // Opened from an AI answer: /?pick=a1b2c3,d4e5f6 shows those events at the top, then a few similar ones.
  // The answer was written by an AI, so wrong or missing keys are expected; only the ones found are shown.
  (async function showPicks() {
    const box = document.getElementById("aiPick");
    const raw = new URLSearchParams(location.search).get("pick");
    if (!box || !raw) return;
    const keys = [...new Set(raw.toLowerCase().split(/[^0-9a-z]+/).filter((k) => /^[0-9a-f]{6}$/.test(k)))].slice(0, 10);
    const byKey = new Map(cards.flatMap((el) => el.dataset.keys.split(" ").map((k) => [k, el])));
    let ended = {};
    if (keys.some((k) => !byKey.has(k))) {
      try { ended = await (await fetch("static/ended.json")).json(); } catch (e) { /* shown as not found */ }
    }
    const make = (tag, cls, text) => { const n = document.createElement(tag); n.className = cls; if (text) n.textContent = text; return n; };
    const flat = (n) => (n ? n.textContent.replace(/\s+/g, " ").trim() : "");
    const line = (el) => [(el.dataset.md0 ? el.dataset.md0.replace(/<[^>]*>/g, "") + el.dataset.dow0 : flat(el.querySelector(".md")) + flat(el.querySelector(".dow"))) + (flat(el.querySelector(".when-col .sub")) ? ` ${flat(el.querySelector(".when-col .sub"))}` : ""),
      flat(el.querySelector(".area")), ...new Set([...Array.from(el.querySelectorAll(".facts span")).map(flat), el.querySelector(".bdg-free") ? "無料" : ""])].filter(Boolean).join("・");
    const link = (el, cls, text) => {
      const a = make("a", cls, text);
      a.href = el.querySelector(".title a").href; a.target = "_blank"; a.rel = "noopener";
      return a;
    };
    const listEl = document.getElementById("aiPickList");
    const shown = new Set(), kinds = [];
    let gone = 0;
    const add = (el, note) => {
      if (shown.has(el)) return;
      shown.add(el);
      kinds.push([el.dataset.cat, el.dataset.sub]);
      const li = make("li", "aip-item"), body = make("div", "aip-body");
      li.dataset.cat = el.dataset.cat; li.dataset.area = el.dataset.area;
      const thumb = el.querySelector(".thumb");
      if (thumb) li.append(thumb.cloneNode(true));
      const title = flat(el.querySelector(".title a"));
      if (note) body.append(make("p", "aip-over", note));
      body.append(make("p", "aip-when", line(el)), make("h3", "aip-title", title));
      const go = link(el, "aip-go", "公式ページを見る");
      go.title = title;
      go.setAttribute("aria-label", `公式ページを見る：${title}`);
      body.append(go);
      li.append(body);
      listEl.append(li);
    };
    for (const k of keys) {
      if (byKey.has(k)) { add(byKey.get(k)); continue; }
      const old = ended[k];
      if (!old) continue;
      const next = byKey.get(old[3]);
      if (next) { add(next, "前の回は終了しました。次の開催はこちらです"); continue; }
      gone++;
      kinds.push([old[1], old[2]]);
      const li = make("li", "aip-item is-over"), body = make("div", "aip-body");
      body.append(make("p", "aip-over", "終了しました"), make("h3", "aip-title", old[0]));
      li.append(body);
      listEl.append(li);
    }
    const n = shown.size + gone;
    document.getElementById("aiPickH").textContent = n ? `AIと選んだイベント（${n}件）` : "AIと選んだイベント";
    const note = document.getElementById("aiPickNote");
    const lost = keys.length - keys.filter((k) => byKey.has(k) || ended[k]).length;
    note.textContent = !n ? "選んだイベントが見つかりませんでした。下の一覧から探してください。"
      : lost ? `ほかの${lost}件は見つかりませんでした。日時や料金は、お出かけ前に公式ページで確認してください。`
      : "日時や料金は、お出かけ前に公式ページで確認してください。";
    // similar: the same kind first, then the same genre
    const similar = [];
    for (const same of [(el, [, s]) => s && el.dataset.sub === s, (el, [c]) => el.dataset.cat === c])
      for (const el of cards) if (similar.length < 3 && !shown.has(el) && !similar.includes(el) && el.dataset.end >= iso(today) && kinds.some((k) => same(el, k))) similar.push(el);
    const simList = document.getElementById("aiPickSimilarList");
    for (const el of similar) {
      const li = make("li", "aip-sim");
      li.dataset.cat = el.dataset.cat; li.dataset.area = el.dataset.area;
      const a = link(el, "aip-sim-a");
      a.title = flat(el.querySelector(".title a"));
      a.append(make("span", "aip-when", line(el)), make("span", "aip-sim-t", a.title));
      li.append(a);
      simList.append(li);
    }
    document.getElementById("aiPickSimilar").hidden = !similar.length;
    box.hidden = false;
    document.getElementById("aiPickClose").addEventListener("click", () => {
      box.hidden = true;
      history.replaceState(null, "", location.pathname);
    });
    if (typeof window.gtag === "function") window.gtag("event", "ai_return", { picked: keys.length, found: shown.size, ended: gone });
  })();

  // Google Analytics 4 (only when config/site.yaml has a measurement id): which events people open.
  // Used later for "popular" picks and to see which genres and areas get interest.
  document.addEventListener("click", (e) => {
    if (typeof window.gtag !== "function") return;
    const a = e.target.closest(".card .title a, .strip-card a, .pick a, .aip-go, .aip-sim-a");
    if (!a) return;
    const box = a.closest(".card, .strip-card, .pick, .aip-item, .aip-sim");
    window.gtag("event", "select_event", {
      event_title: (a.getAttribute("title") || a.textContent).trim().slice(0, 100),
      event_genre: box.dataset.cat || (box.className.match(/cat-(\w+)/) || [])[1] || "",
      event_area: box.dataset.area || "",
      link_place: box.classList.contains("card") ? "list" : box.classList.contains("aip-item") ? "ai_pick" : box.classList.contains("aip-sim") ? "ai_similar" : "picks",
      outbound: true,
    });
  });

  render();
})();
