/* Phase 4 — surface behaviour.
   Renders EVERY outcome and EVERY block reason distinctly (Phase 3 carried
   this forward): collapsing them into "no suggestion" throws away the design.
*/
"use strict";

const S = {
  user: "u_weekly",
  seed: 42,
  examples: [],
  lastResult: null,
  echoTimer: null,
  listCount: 0,
  lines: [],
  cart: null,
  reminder: null,
  dockOpen: null,        // null | "list" | "cart" — collapsed by default
  browseLeaf: null,
  browseLine: null,      // set only when browsing from an UNRESOLVED line
  editing: null,         // line_id being edited in the widget, or null
  view: "store",         // store | chat | cats | cart
  storefront: null,      // cached: the shop window loads once
  tiles: [],             // products currently on the browse grid
  sort: null,            // rating | price | discount
  railL1: null,          // which L1 the browse rail is showing
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, body) {
  const opt = body
    ? { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) }
    : {};
  const r = await fetch(path, opt);
  return r.json();
}

/* ---------------- deterministic seed (4.2) ----------------
   Same seed, same output, every time — otherwise the "nothing is
   cherry-picked" claim cannot be verified by anyone. */
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function seeded() { return mulberry32(S.seed); }

/* ---------------- boot ---------------- */
async function boot() {
  const b = await api("/api/bootstrap");
  S.examples = b.examples || [];

  $("personas").innerHTML = b.personas.map((p) => `
    <button class="persona${p.user_id === S.user ? " is-active" : ""}"
            data-user="${esc(p.user_id)}" title="${esc(p.description || "")}">
      <span class="persona-name">${esc(p.name)}${
        p.adversarial ? '<span class="adv">ADVERSARIAL</span>' : ""}</span>
      <span class="persona-meta">${p.history} leaves in history</span>
    </button>`).join("");

  $("personas").onclick = (e) => {
    const btn = e.target.closest(".persona");
    if (!btn) return;
    S.user = btn.dataset.user;
    document.querySelectorAll(".persona").forEach((n) =>
      n.classList.toggle("is-active", n === btn));
    clearResult();
    refresh();
    loadChat();
  };

  $("stats").innerHTML = `
    <div class="stat"><b>${b.stats.leaves}</b>leaves</div>
    <div class="stat"><b>${b.stats.products}</b>products</div>
    <div class="stat"><b>${b.stats.real_products}</b>real</div>`;

  /* Starters are now conversation openers, because the composer is a chat
     box. Each one exercises a different intent — add, occasion, cart — so
     the surface teaches what it can do without a tutorial. */
  $("chips").innerHTML =
    `<button class="chip" data-q="add milk, atta and rice">add milk, atta and rice</button>` +
    (b.starters || []).slice(0, 2).map((s) =>
      `<button class="chip" data-q="what do I need for ${esc(s)}?">what do I need for ${esc(s)}?</button>`).join("") +
    `<button class="chip" data-q="build my cart under ₹500">build my cart under ₹500</button>` +
    `<button class="chip" data-q="what's on my list">what's on my list</button>`;

  $("chips").onclick = (e) => {
    const c = e.target.closest(".chip");
    if (!c) return;
    $("input").value = c.dataset.q;
    send();
  };

  rotateGhost();
  switchView("store");     // the app opens as a shop, like every other one
  refresh();
  refreshUnserved();
  loadChat();
}

/* The transcript is stored server-side, so switching persona and coming back
   shows that conversation rather than a blank slate. */
async function loadChat() {
  const d = await api(`/api/chat/history?user_id=${encodeURIComponent(S.user)}`);
  $("chat").innerHTML = "";
  const turns = d.turns || [];
  if (!turns.length) {
    bubble("bot",
      "Tell me what you need and I'll build the list — then say " +
      "\"build my cart\" and I'll pick the products and fit your budget.");
  } else {
    turns.forEach((t) => bubble(t.role === "user" ? "user" : "bot", t.text,
      t.role === "assistant" && t.intent ? t.intent : ""));
  }
  const c = await api(`/api/cart?user_id=${encodeURIComponent(S.user)}`);
  renderCart(c.cart);

  /* A pending tick list survives a page refresh — it re-attaches to the
     last bubble in the reloaded transcript, which is the reply that
     produced it. Both kinds are checked because both hold items nobody has
     agreed to yet; losing either on refresh would silently discard a
     decision the shopper was midway through making. Only one can be
     pending at a time in practice, and the draft wins if somehow both are:
     it carries budget/quantity context the proposal doesn't. */
  const last = $("chat").lastElementChild;
  const dr = await api(`/api/occasion/draft?user_id=${encodeURIComponent(S.user)}`);
  if (dr.draft && dr.draft.stage === "awaiting_selection" && last) {
    renderPicker(last, dr.draft.items || [],
      { endpoint: "/api/occasion/draft/commit" });
    return;
  }
  const pr = await api(`/api/proposal?user_id=${encodeURIComponent(S.user)}`);
  if (pr.proposal && last) {
    renderPicker(last, pr.proposal.items || [],
      { endpoint: "/api/proposal/commit", title: pr.proposal.title });
  }
}

/* 4.4 — nobody types a sentence into a search box on faith. The ghost text
   rotates through occasions that ACTUALLY resolve, so the first attempt works. */
function rotateGhost() {
  if (!S.examples.length) return;
  const rnd = seeded();
  let i = Math.floor(rnd() * S.examples.length);
  const set = () => {
    $("input").placeholder = `try: what do I need for ${S.examples[i].toLowerCase()}?`;
    i = (i + 1) % S.examples.length;
  };
  set();
  setInterval(set, 4200);
}

/* ---------------- list + widget ---------------- */
async function refresh() {
  const d = await api(`/api/list?user_id=${encodeURIComponent(S.user)}`);
  renderList(d.lines || []);
  renderWidget(d.lines || []);
  const r = await api(
    `/api/list/reminder?user_id=${encodeURIComponent(S.user)}`);
  renderReminder(r.reminder);
}

/* The list answers ONE question: what do I still need?
   Price and per-item reminders stay off it — those are decisions about a
   PRODUCT, and belong on the browse screen where you can actually see what
   you're choosing between. Quantity is different: it's a property of the
   NEED itself ("2 milk"), not of any one product, so it lives here and
   flows into whichever product the cart later picks.

   The check mark is not decoration, and it now means one of TWO things
   that both come down to "this line is settled": you said "I already
   have this" (`ticked`, the real exclusion flag `cart.list_leaf_ids()`
   reads), OR the auto-builder actually bought it (`in_cart`, computed
   fresh from cart_line on every read — never stored, never excludes
   anything). An UNCHECKED, resolved line after a cart has been built
   means the builder tried and couldn't — `omit_reason` says why, so the
   shopper knows to go pick one themselves instead of wondering. */
function listRowHtml(l) {
  const checked = l.ticked || l.in_cart;
  return `
    <div class="row${l.resolved ? "" : " is-unresolved"}${checked ? " is-covered" : ""}">
      <button class="tick${checked ? " is-on" : ""}" data-tick="${l.line_id}"
              aria-label="${l.ticked
                ? "Already have this — tap to buy it after all"
                : l.in_cart
                ? "In your cart — tap to say you already have this instead"
                : "Mark as already have this, so it's skipped when building the cart"}">${checked ? "✓" : ""}</button>
      <div class="row-main">
        <div class="row-name">${esc(l.leaf_name || l.raw_text)}</div>
        <div class="row-sub">${
          l.ticked
            ? "already have this — won't be bought"
            : l.in_cart
            ? "in your cart"
            : l.omit_reason === "over_budget"
            ? "over budget — pick one yourself"
            : l.omit_reason === "no_products"
            ? "nothing stocked — search for it"
            : l.resolved
            ? esc(l.l1) + (l.source === "suggestion" ? " · from a suggestion" : "")
            : "not recognised — kept as written"}</div>
      </div>
      <span class="row-qty">
        <button class="row-qty-btn" data-qty="${l.line_id}" data-d="-1"
                aria-label="Decrease quantity" ${l.quantity <= 1 ? "disabled" : ""}>−</button>
        <span class="row-qty-n">${l.quantity}</span>
        <button class="row-qty-btn" data-qty="${l.line_id}" data-d="1"
                aria-label="Increase quantity">+</button>
      </span>
      ${l.resolved
        ? `<button class="row-browse" data-browse="${l.leaf_id}"
                   data-name="${esc(l.leaf_name)}">Choose ›</button>`
        /* An unrecognised line is still something the shopper wants. It has no
           category to open, so it searches instead — and says "Search" rather
           than "Choose", because the app is guessing here and should look like
           it. */
        : `<button class="row-browse" data-search="${esc(l.raw_text)}"
                   data-line="${l.line_id}">Search ›</button>`}
      <button class="row-x" data-del="${l.line_id}" aria-label="Remove">×</button>
    </div>`;
}

function renderList(lines) {
  S.lines = lines;
  $("dock-list-count").textContent = lines.length;
  $("list-empty").hidden = lines.length > 0;
  $("list").innerHTML = lines.map(listRowHtml).join("");

  // the fullscreen copy
  $("sheet-list-count").textContent =
    lines.length ? `${lines.length} item${lines.length === 1 ? "" : "s"}` : "";
  $("sheet-list-empty").hidden = lines.length > 0;
  $("sheet-list-items").innerHTML = lines.map(listRowHtml).join("");
}

/* Three widget states (§8.2): populated, empty, reminder-fired. */
function renderWidget(lines) {
  const reminder = lines.find((l) => l.remind_at);
  $("widget-reminder").hidden = !reminder;
  /* Drives the action button: an empty list has no cart to build. */
  S.listCount = lines.length;
  syncActionMode();

  /* Rebuilding the lines replaces their DOM, which would delete an open
     editor mid-word. Any refresh that lands during an edit is deferred until
     the edit commits — which itself re-renders. */
  if (S.editing) return;

  if (!lines.length) {
    $("widget-title").textContent = "Your list";
    $("widget-lines").innerHTML =
      `<div class="widget-empty">Write below without opening anything —<br>it becomes a cart when you're ready.</div>`;
    $("widget-foot").textContent = "";
    return;
  }

  $("widget-title").textContent = "Your list";
  const head = reminder
    ? `<div class="reminder-banner">⏰ Reminder · ${esc(
        reminder.leaf_name || reminder.raw_text)}</div>` : "";
  const shown = lines.slice(0, 4);
  /* Each line is its own control now. Tapping one edits it here on the home
     screen — the whole card used to be a single "open the app" button, which
     made the list readable but untouchable. */
  $("widget-lines").innerHTML = head + shown.map((l) => {
    const name = l.leaf_name || l.raw_text || "";
    return `<button class="widget-line${
      l.source === "suggestion" ? " is-suggestion" : ""}${
      l.ticked ? " is-ticked" : ""}"
      data-line="${l.line_id}" data-text="${esc(name)}"
      aria-label="Edit ${esc(name)}">
        <span class="wl-dot" aria-hidden="true">${l.ticked ? "✓" : "•"}</span>
        <span class="wl-name">${esc(name)}</span>
      </button>`;
  }).join("");
  $("widget-foot").textContent =
    lines.length > shown.length ? `+${lines.length - shown.length} more` : "";
}

/* One handler for both copies of the list — the dock preview and the
   fullscreen sheet render identical rows, so they must behave identically. */
async function onListClick(e) {
  const del = e.target.closest("[data-del]");
  const tick = e.target.closest("[data-tick]");
  const browse = e.target.closest("[data-browse]");
  const search = e.target.closest("[data-search]");
  const qty = e.target.closest("[data-qty]");

  if (browse) {
    openBrowse(+browse.dataset.browse, browse.dataset.name);
    return;
  }
  if (search) {
    openSearch(search.dataset.search, +search.dataset.line);
    return;
  }
  if (qty) {
    const line = S.lines.find((l) => l.line_id === +qty.dataset.qty);
    const next = (line ? line.quantity : 1) + (+qty.dataset.d);
    const d = await api("/api/list/qty",
      { user_id: S.user, line_id: +qty.dataset.qty, qty: next });
    renderList(d.lines); renderWidget(d.lines); renderCart(d.cart);
    return;
  }
  if (del) {
    const d = await api("/api/list/remove",
      { user_id: S.user, line_id: +del.dataset.del });
    renderList(d.lines); renderWidget(d.lines); renderCart(d.cart);
  } else if (tick) {
    const d = await api("/api/list/tick",
      { user_id: S.user, line_id: +tick.dataset.tick });
    renderList(d.lines); renderWidget(d.lines); renderCart(d.cart);
  }
}
$("list").onclick = onListClick;
$("sheet-list-items").onclick = onListClick;

/* ---------------- send ---------------- */
function clearResult() {
  $("result-card").hidden = true;
  $("outcome-card").hidden = true;
  S.lastResult = null;
}

/* ---------------- chat: the app's primary surface ----------------
   Everything typed here is a message, not a command. The assistant labels it,
   the deterministic layer acts, and the reply describes what actually
   happened — see phase6/chat.py for why the model never writes a fact. */

function bubble(role, text, meta) {
  const el = document.createElement("div");
  el.className = `msg msg-${role}`;
  el.innerHTML = `<div class="msg-body">${esc(text)}</div>` +
    (meta ? `<div class="msg-meta">${esc(meta)}</div>` : "");
  $("chat").appendChild(el);
  $("app-body").scrollTop = $("app-body").scrollHeight;
  return el;
}

/* Skip / Add, one pair per phrase the resolver could not place.
   Deliberately NOT a text instruction ("say add anyway to keep it") — that
   asks the shopper to re-type something the app already has. */
function askAboutUnknown(afterEl, phrases) {
  const box = document.createElement("div");
  box.className = "ask";
  box.innerHTML = phrases.map((p) => `
    <div class="ask-row" data-phrase="${esc(p)}">
      <span class="ask-term">“${esc(p)}”</span>
      <button class="ask-btn ask-skip" data-act="skip">Skip</button>
      <button class="ask-btn ask-add" data-act="add">Add to list</button>
    </div>`).join("");
  afterEl.appendChild(box);
  $("app-body").scrollTop = $("app-body").scrollHeight;

  box.onclick = async (e) => {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const row = btn.closest(".ask-row");
    const phrase = row.dataset.phrase;

    if (btn.dataset.act === "add") {
      const d = await api("/api/list/add",
        { user_id: S.user, text: phrase, source: "chat" });
      renderList(d.lines || []);
      renderWidget(d.lines || []);
      renderCart(d.cart);
      row.innerHTML = `<span class="ask-done">“${esc(phrase)}” added,
        kept as written</span>`;
    } else {
      row.innerHTML = `<span class="ask-done">“${esc(phrase)}” skipped</span>`;
    }
  };
}

/* Phase 11 — the tick list. Generated items used to be comma-joined into
   the reply AND written to the list in the same turn; the shopper's only
   correction was deleting rows afterwards. Now every generated set lands
   here instead, and nothing reaches list_line until "Add selected" fires.

   Rows use the same `.tick` button the real list rows use — deliberately
   not <input type="checkbox">. This app hand-builds its controls (it has a
   mock keyboard); the one place that slipped to native chrome was caught
   in design review and replaced (D15).

   Everything starts ticked. These are items the engine says the occasion
   needs, so unticking the two you already have beats ticking thirteen you
   don't.

   `endpoint` is the only thing that differs between a Phase 8 draft and a
   Phase 11 proposal — both take {leaf_ids} and answer with
   {committed, lines, cart}. */
function renderPicker(afterEl, items, { endpoint, title }) {
  if (!items || !items.length) return;
  const chosen = new Set(items.map((i) => i.leaf_id));

  const box = document.createElement("div");
  box.className = "pick";
  /* Phase 12 items carry the need group they came from. Emitting a heading
     when it changes is what turns eleven rows into "drinks / snacks / clean
     up" — the difference between a list and a plan. Items are already
     grouped and ordered server-side, so this only has to notice the change;
     every earlier proposal kind has no `need` and renders exactly as before. */
  let lastNeed = null;
  const rows = items
    .map((i) => {
      let head = "";
      if (i.need && i.need !== lastNeed) {
        lastNeed = i.need;
        head = `<div class="pick-group">${esc(i.need)}</div>`;
      }
      return `${head}
      <button class="pick-row is-on" data-leaf="${i.leaf_id}">
        <span class="tick is-on">✓</span>
        <span class="pick-name">${esc(i.leaf_name)}${
          i.unit_qty > 1 ? ` <span class="pick-qty">x${i.unit_qty}</span>` : ""
        }</span>
      </button>`;
    })
    .join("");
  box.innerHTML = `
    ${title ? `<div class="pick-title">${esc(title)}</div>` : ""}
    <div class="pick-rows">${rows}</div>
    <div class="pick-foot">
      <button class="pick-all" data-act="all">Clear all</button>
      <button class="ask-btn ask-add" data-act="commit">Add selected (${
        items.length
      })</button>
    </div>`;
  afterEl.appendChild(box);
  $("app-body").scrollTop = $("app-body").scrollHeight;

  const commitBtn = box.querySelector("[data-act='commit']");
  const allBtn = box.querySelector("[data-act='all']");

  const sync = () => {
    commitBtn.textContent = `Add selected (${chosen.size})`;
    commitBtn.disabled = chosen.size === 0;
    allBtn.textContent = chosen.size === items.length ? "Clear all" : "Select all";
  };

  box.onclick = async (e) => {
    const row = e.target.closest("[data-leaf]");
    if (row) {
      const id = +row.dataset.leaf;
      const on = !chosen.has(id);
      on ? chosen.add(id) : chosen.delete(id);
      row.classList.toggle("is-on", on);
      const t = row.querySelector(".tick");
      t.classList.toggle("is-on", on);
      t.textContent = on ? "✓" : "";
      sync();
      return;
    }

    if (e.target.closest("[data-act='all']")) {
      const selectAll = chosen.size !== items.length;
      chosen.clear();
      if (selectAll) items.forEach((i) => chosen.add(i.leaf_id));
      [...box.querySelectorAll("[data-leaf]")].forEach((r) => {
        r.classList.toggle("is-on", selectAll);
        const t = r.querySelector(".tick");
        t.classList.toggle("is-on", selectAll);
        t.textContent = selectAll ? "✓" : "";
      });
      sync();
      return;
    }

    if (!e.target.closest("[data-act='commit']")) return;
    commitBtn.disabled = true;
    const d = await api(endpoint, {
      user_id: S.user,
      leaf_ids: [...chosen],
    });
    if (d.error) {
      box.innerHTML = `<span class="ask-done">That list isn't there anymore.</span>`;
      return;
    }
    const dropped = items.length - d.committed;
    box.innerHTML = `<span class="ask-done">Added ${d.committed} item${
      d.committed === 1 ? "" : "s"
    } to your list${dropped ? `, skipped ${dropped}` : ""}.</span>`;
    renderList(d.lines || []);
    renderWidget(d.lines || []);
    renderCart(d.cart);
  };
}

/* The dock shows the LIST only. The cart used to have a tab here too, which
   duplicated the Cart view for no gain — and it made the dock a place with two
   answers to "what is this strip for". One question, one strip. */
function renderCart(cart) {
  S.cart = cart;
  /* Every surface that shows the cart refreshes from here, so they cannot
     disagree: the pill, the tab badge, the checkout screen, the free-delivery
     bar, and the ADD buttons on the browse grid. */
  syncCartPill();
  if (S.view === "cart") renderCartView(cart);
  if (S.storefront) renderFreeBar(S.storefront);
  if (S.tiles && S.tiles.length) paintTiles();
}

async function send() {
  const text = $("input").value.trim();
  if (!text) return;

  bubble("user", text);
  $("input").value = "";
  $("send").disabled = true;
  const thinking = bubble("bot", "…");

  let r;
  try {
    r = await api("/api/chat", { user_id: S.user, text });
  } catch (e) {
    thinking.remove();
    bubble("bot", "I couldn't reach the server just then. Try again?");
    $("send").disabled = false;
    return;
  }
  thinking.remove();
  $("send").disabled = false;

  /* The source is shown, not hidden: `deterministic` means Groq was
     unavailable and the keyword classifier handled it. A demo that silently
     degrades teaches the wrong thing about its own reliability. Phase 7
     badges the two live-model paths the same way — D6: a fabrication (or a
     model-picked line) never renders with the same confidence as a curated
     answer. */
  const badge =
    r.payload && r.payload.badge === "ai_suggested_unverified"
      ? " · AI-suggested, unverified"
      : r.payload && r.payload.pivot_leaf_id
      ? " · playful pivot"
      : "";
  const bot = bubble("bot", r.reply,
    `${r.intent}${r.intent_src === "deterministic" ? " · offline classifier" : ""}${badge}`);

  /* An unrecognised phrase is a QUESTION, asked in buttons rather than prose.
     Nothing was written to the list for it — the shopper decides, one tap
     either way, and the choice sits right under the words the app could not
     place. */
  const unknown = (r.payload && r.payload.unknown) || [];
  if (unknown.length) askAboutUnknown(bot, unknown);

  /* Phase 8 — a fully generated draft gets its tick list right under the
     reply that rendered it. Every earlier stage (awaiting_budget,
     awaiting_quantity) is just the bot asking a question in plain text —
     nothing to tick until there's something to commit. */
  if (r.payload && r.payload.draft_stage === "awaiting_selection") {
    renderPicker(bot, r.payload.items || [], {
      endpoint: "/api/occasion/draft/commit",
    });
  }

  /* Phase 11 — every other generated set (occasion, category browse, live
     AI fallback) proposes rather than writes, and gets the same widget. */
  if (r.payload && r.payload.proposal) {
    renderPicker(bot, r.payload.proposal.items || [], {
      endpoint: "/api/proposal/commit",
      title: r.payload.proposal.title,
    });
  }

  renderList(r.lines || []);
  renderWidget(r.lines || []);
  renderCart(r.cart);
  refreshUnserved();
  return;
}

$("send").onclick = send;
$("input").addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });

/* Every non-ok outcome gets its own sentence. */
function renderOutcome(a, text) {
  const copy = {
    unresolved: ["I don't have a good list for that yet",
      "Try naming what you actually need — or add items one at a time."],
    unserved: ["I don't have a good list for that yet",
      "I know this occasion, but my list for it isn't complete enough to be useful."],
    ask_budget: ["What's your budget for this?",
      "I spotted a budget but couldn't read the amount, so I'd rather ask than guess."],
  }[a.outcome] || ["Something went wrong", ""];

  $("outcome-card").hidden = false;
  $("outcome-body").innerHTML = `
    <div class="outcome-title">${esc(copy[0])}</div>
    <div class="outcome-body">${esc(copy[1])}</div>
    <div class="outcome-why">outcome=${esc(a.outcome)}${
      a.occasion ? ` · matched "${esc(a.occasion.name)}" but not servable` : ""}</div>
    <button class="btn btn-ghost btn-block" id="add-anyway">
      Add "${esc(text.slice(0, 24))}" to my list instead</button>`;

  $("add-anyway").onclick = async () => {
    await api("/api/list/add", { user_id: S.user, text, source: "typed" });
    $("outcome-card").hidden = true;
    refresh();
  };
}

function renderResult(a) {
  $("result-card").hidden = false;
  $("result-title").textContent = a.message || "Result";
  $("result-budget").textContent = a.budget
    ? `₹${a.total} of ₹${a.budget.rupees}` : "";

  $("result-notes").innerHTML = (a.notes || [])
    .map((n) => `<div class="note">${esc(n)}</div>`).join("");

  $("result-items").innerHTML = a.items.map((i) => `
    <div class="row">
      <span class="tick${i.have ? " is-on" : ""}">${i.have ? "✓" : ""}</span>
      <div class="row-main"><div class="row-name">${esc(i.leaf_name)}</div>
        <div class="row-sub">${esc(i.l1)}</div></div>
      ${i.price ? `<span class="row-price">₹${i.price}</span>` : ""}
    </div>`).join("");

  /* The suggestion: ONE line, marked, UNTICKED, with a reason. Opt-in — it
     only joins the list when the user ticks it. */
  if (a.suggestion) {
    const s = a.suggestion;
    $("result-suggestion").innerHTML = `
      <div class="suggestion">
        <button class="tick" id="accept" aria-label="Add to list"></button>
        <div class="row-main">
          <div class="suggestion-name">${esc(s.leaf_name)}${
            !s.same_l1 ? '<span class="suggestion-new">NEW AISLE</span>' : ""}</div>
          <div class="suggestion-why">${esc(s.copy)}</div>
        </div>
        <span class="row-price">₹${s.price}</span>
      </div>
      <div class="tiles">${(s.products || []).map(tile).join("")}</div>`;
    $("accept").onclick = async () => {
      await api("/api/suggestion/accept", { user_id: S.user, leaf_id: s.leaf_id });
      $("result-suggestion").innerHTML =
        `<div class="note">Added ${esc(s.leaf_name)} to your list.</div>`;
      refresh();
    };
  } else {
    /* Absence is a designed output, and each cause reads differently. */
    const why = {
      no_gaps: "Looks like you've got everything for this.",
      nothing_affordable: "Nothing else fits the budget — so nothing is suggested.",
      breadth_quota: "Holding off — you've had a few suggestions from this aisle already.",
      sensitive_leaf_in_cart: "",
      sensitive_occasion: "",
      no_priced_candidates: "",
    }[a.suggestion_blocked] ?? "";
    /* §7.2 — on a sensitive basket the engine says NOTHING. Silence needs no
       press release, so the absence itself is the design. */
    $("result-suggestion").innerHTML = why
      ? `<div class="note">${esc(why)}</div>` : "";
  }

  if (a.budget) {
    $("budget-bar").hidden = false;
    const pct = Math.min(100, Math.round((a.total / a.budget.rupees) * 100));
    $("budget-fill").style.width = pct + "%";
  } else {
    $("budget-bar").hidden = true;
  }
}

/* 4.1 — provenance and price provenance are badged SEPARATELY. A real product
   with an illustrative price must never render one badge implying both. */
function tile(p) {
  return `
    <div class="tile">
      <div class="tile-img">product photo</div>
      <div class="tile-name">${esc(p.name)}</div>
      <div class="tile-meta">${esc(p.brand || "generic")}${
        p.quantity ? " · " + esc(p.quantity) : ""}</div>
      <div class="tile-foot">
        <span class="row-price">₹${p.price}</span>
        <span class="badges">
          <span class="badge ${p.provenance === "REAL_OFF" ? "badge-real" : "badge-illus"}">${
            p.provenance === "REAL_OFF" ? "REAL PRODUCT" : "ILLUSTRATIVE"}</span>
          <span class="badge badge-illus">ILLUSTRATIVE PRICE</span>
        </span>
      </div>
    </div>`;
}

/* Schedule delivery — real selection (Phase 9), day -> hour -> exact
   15-minute mark (follow-up: a 3-hour window doesn't fit a service whose
   whole pitch is 10-minute delivery). Same interaction pattern as the
   reminder picker (#reminder-days/#reminder-hours), one tier deeper. The
   slot TIMES are still illustrative (no real logistics behind them, same
   as every price in this app) and availability is still seeded/scarce on
   purpose, now per HOUR instead of per window — only the PRESENTATION and
   precision changed, not the scarcity mechanism itself; see
   /api/slots/select in phase4/app.py for the server-side check. */
let slotsCache = [];
let slotsSelected = null;
let slotDay = "today";
let slotHour = null;

function renderSlotHours() {
  const seen = new Set();
  const hours = slotsCache.filter((s) =>
    s.day === slotDay && !seen.has(s.hour) && seen.add(s.hour));
  $("slot-hours").innerHTML = hours.length
    ? hours.map((s) => `<button class="chip${s.label === slotsSelected ? " is-on" : ""}" data-slot="${esc(s.label)}">${esc(s.time_label)}${s.label === slotsSelected ? " ✓" : ""}</button>`).join("")
    : `<div class="empty-note">Nothing left for that day — try another.</div>`;
}

async function loadSlots() {
  const d = await api(`/api/slots?seed=${S.seed}&user_id=${encodeURIComponent(S.user)}`);
  slotsCache = d.slots;
  slotsSelected = d.selected;

  const uniqueDays = [];
  const daySeen = new Set();
  slotsCache.forEach(s => {
    if (!daySeen.has(s.day)) {
      daySeen.add(s.day);
      uniqueDays.push({ day: s.day, label: s.day_label });
    }
  });

  const selectedSlot = slotsCache.find((s) => s.label === slotsSelected);
  slotDay = selectedSlot ? selectedSlot.day : (uniqueDays[0] ? uniqueDays[0].day : null);

  const selectedObj = uniqueDays.find(d => d.day === slotDay);
  $("slot-days-selected").textContent = selectedObj ? selectedObj.label : "";
  $("slot-days-items").innerHTML = uniqueDays.map(d => `
    <div data-value="${d.day}" class="${d.day === slotDay ? "same-as-selected" : ""}">${esc(d.label)}</div>
  `).join("");
  $("slot-remedy").textContent = d.remedy;
  $("slots").hidden = false;
  renderSlotHours();
}

$("deliv-toggle").onclick = async (e) => {
  const btn = e.target.closest("[data-mode]");
  if (!btn) return;
  [...$("deliv-toggle").children].forEach((b) =>
    b.classList.toggle("is-on", b === btn));
  if (btn.dataset.mode === "schedule") {
    await loadSlots();
  } else {
    $("slots").hidden = true;
    await api("/api/slots/select", { user_id: S.user, label: null });
    const c = await api(`/api/cart?user_id=${encodeURIComponent(S.user)}`);
    renderCart(c.cart);
  }
};

/* One function owns open/closed so the menu, the wrapper class the chevron
   rotates off, and aria-expanded can never disagree. */
function setDayMenu(open) {
  $("slot-days-items").classList.toggle("select-hide", !open);
  $("slot-days-container").classList.toggle("is-open", open);
  $("slot-days-selected").setAttribute("aria-expanded", String(open));
}

$("slot-days-selected").onclick = (e) => {
  e.stopPropagation();
  setDayMenu($("slot-days-items").classList.contains("select-hide"));
};
$("slot-days-selected").onkeydown = (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    setDayMenu($("slot-days-items").classList.contains("select-hide"));
  } else if (e.key === "Escape") {
    setDayMenu(false);
  }
};

$("slot-days-items").onclick = (e) => {
  const item = e.target.closest("div[data-value]");
  if (!item) return;
  slotDay = item.dataset.value;
  $("slot-days-selected").textContent = item.textContent.trim();
  setDayMenu(false);
  renderSlotHours();
  [...$("slot-days-items").children].forEach(c => c.classList.remove("same-as-selected"));
  item.classList.add("same-as-selected");
};

document.addEventListener("click", (e) => {
  const items = $("slot-days-items");
  const selected = $("slot-days-selected");
  if (items && !items.contains(e.target) && e.target !== selected) {
    setDayMenu(false);
  }
});

$("slot-hours").onclick = async (e) => {
  const slot = e.target.closest("[data-slot]");
  if (!slot) return;
  await api("/api/slots/select",
    { user_id: S.user, label: slot.dataset.slot, seed: S.seed });
  await loadSlots();
  const c = await api(`/api/cart?user_id=${encodeURIComponent(S.user)}`);
  renderCart(c.cart);
};

/* Early payment — a method CHOICE, never a payment form. Tapping "Pay now"
   reveals three labels; picking one just enables Confirm, nothing is typed
   anywhere. The server (not this code) computes the amount and rejects an
   unknown method — see /api/payment/confirm. */
$("pay-now-btn").onclick = () => {
  $("pay-methods").hidden = false;
  [...$("pay-methods").querySelectorAll(".chip")]
    .forEach((c) => c.classList.remove("is-on"));
  $("pay-confirm-btn").disabled = true;
  delete $("pay-confirm-btn").dataset.selected;
};

$("pay-methods").onclick = async (e) => {
  // A chip is matched by [data-method]; the confirm button's OWN selected-
  // method storage below deliberately uses a different attribute name
  // (data-selected) so it can never itself match this same selector once
  // set — that collision was a real bug here: clicking Confirm re-matched
  // its own stored data-method and re-ran the chip branch instead of ever
  // reaching the fetch below.
  const chip = e.target.closest("[data-method]");
  if (chip) {
    [...$("pay-methods").querySelectorAll(".chip")]
      .forEach((c) => c.classList.toggle("is-on", c === chip));
    $("pay-confirm-btn").disabled = false;
    $("pay-confirm-btn").dataset.selected = chip.dataset.method;
    return;
  }
  if (e.target.id === "pay-confirm-btn" && !e.target.disabled) {
    const d = await api("/api/payment/confirm",
      { user_id: S.user, method: e.target.dataset.selected });
    renderCart(d.cart);
  }
};

/* ---------------- widget → app: the transition IS the demo ---------------- */
function showApp(view) {
  closeKeyboard();
  $("screen-home").classList.remove("is-active");
  $("screen-app").classList.add("is-active");
  /* The widget hands you your LIST, so tapping it lands on the list, not on
     the shop window. Everything else opens the storefront. */
  switchView(view || "chat");
  if ((view || "chat") === "chat") setTimeout(() => $("input").focus(), 260);
}
function showHome() {
  $("screen-app").classList.remove("is-active");
  $("screen-home").classList.add("is-active");
  syncCartPill();     // the pill belongs to the app, not the OS home screen
}
/* The tag is the only way in. Everything else on the card stays home. */
$("widget-open").onclick = () => { showApp("chat"); openSheet("sheet-list"); };
$("widget-open").onkeydown = (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); showApp("chat"); openSheet("sheet-list"); }
};
$("widget-blinkit").onclick = () => showApp("store");

/* ---------------- editing a line, in place ----------------
   Tap a line and it becomes a field. Enter or tapping away commits; Escape
   abandons; clearing it deletes the line. The edited text goes back through
   the resolver, so changing "doodh" to "atta" changes what the line MEANS —
   leaving the old leaf_id attached would have the cart quietly building milk
   for a line that now says flour. */
function startEditLine(btn) {
  if (S.editing) return;
  const lineId = +btn.dataset.line;
  const original = btn.dataset.text || "";

  const input = document.createElement("input");
  input.className = "widget-line-edit";
  input.value = original;
  input.setAttribute("aria-label", "Edit item");
  btn.replaceWith(input);
  S.editing = lineId;
  input.focus();
  input.select();
  openKeyboard();

  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    S.editing = null;
    const text = input.value.trim();

    if (!commit || text === original) { refresh(); return; }

    const d = await api("/api/list/edit",
      { user_id: S.user, line_id: lineId, text });
    renderList(d.lines || []);
    renderWidget(d.lines || []);
    renderCart(d.cart);

    const echo = $("widget-echo");
    echo.textContent = d.deleted
      ? `Removed “${original}”`
      : (d.resolved ? `Now ${d.leaf_name} · ${d.match_kind}`
                    : `“${text}” — kept as written, not recognised`);
    echo.className = "widget-echo is-on" +
      (!d.deleted && !d.resolved ? " is-unresolved" : "");
    clearTimeout(S.echoTimer);
    S.echoTimer = setTimeout(() => (echo.className = "widget-echo"), 2600);
  };

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); finish(true); }
    if (e.key === "Escape") { e.preventDefault(); finish(false); }
  });
  input.addEventListener("blur", () => finish(true));
}

$("widget-lines").addEventListener("click", (e) => {
  const btn = e.target.closest(".widget-line");
  if (btn) startEditLine(btn);
});
$("back").onclick = showHome;

/* ---------------- capture WITHOUT leaving the home screen ----------------
   §8.2's claim is interception before app choice. If writing an item costs a
   full-screen transition, the widget is only a shortcut into the app and the
   claim is not demonstrated. So the add path below never touches
   .is-active — the home screen stays exactly where it is. */

function openKeyboard() {
  $("screen-home").classList.add("is-typing");
  $("keyboard").setAttribute("aria-hidden", "false");
}
function closeKeyboard() {
  $("screen-home").classList.remove("is-typing");
  $("keyboard").setAttribute("aria-hidden", "true");
  $("keyboard").querySelectorAll(".is-on").forEach((k) =>
    k.classList.remove("is-on"));
  /* Keyboard closed and input focused is not a state a phone can be in, so it
     is not one this can be in either. Blurring here (rather than trusting each
     caller) keeps "keyboard down" and "button shows Build cart" in lockstep —
     the morph must not depend on a blur event that some paths never fire. */
  if (document.activeElement === $("widget-input")) $("widget-input").blur();
  syncActionMode();
}

async function addFromWidget() {
  const text = $("widget-input").value.trim();
  if (!text) return;
  const r = await api("/api/list/add",
    { user_id: S.user, text, source: "widget" });
  $("widget-input").value = "";
  renderList(r.lines || []);
  renderWidget(r.lines || []);

  /* Say what actually happened. After Phase 5's guard, "snacks" and "food"
     resolve to nothing on purpose — if the widget stayed silent, an
     unrecognised line would look identical to a recognised one. */
  const echo = $("widget-echo");
  echo.textContent = r.resolved
    ? `Added ${r.leaf_name} · ${r.match_kind}`
    : `Added "${text}" — kept as written, not recognised`;
  echo.className = "widget-echo is-on" + (r.resolved ? "" : " is-unresolved");
  clearTimeout(S.echoTimer);
  S.echoTimer = setTimeout(() => (echo.className = "widget-echo"), 2600);
}

/* ---- the morphing action button ----
   Typing  -> "+"           add the next item, keyboard stays up
   Idle    -> "Build cart"  expands, and opens the APP to show the cart
   Empty   -> "+"           nothing to build, so no cart affordance is offered */
function actionMode() {
  return $("widget-action").classList.contains("is-cart") ? "cart" : "add";
}

function setActionMode(mode) {
  const b = $("widget-action");
  b.classList.toggle("is-cart", mode === "cart");
  b.classList.toggle("is-add", mode !== "cart");
  b.setAttribute("aria-label",
    mode === "cart" ? "Build cart and open the app" : "Add to list");
}

function syncActionMode() {
  const typing = document.activeElement === $("widget-input")
    || $("widget-input").value.trim() !== "";
  setActionMode(typing || !S.listCount ? "add" : "cart");
}

$("widget-input").addEventListener("focus", () => {
  openKeyboard();
  setActionMode("add");
});
$("widget-input").addEventListener("input", syncActionMode);
$("widget-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); addFromWidget(); }
  if (e.key === "Escape") { $("widget-input").blur(); closeKeyboard(); }
});

/* Without this, clicking "+" while typing would blur the input first, morph
   the button to "Build cart", and THEN fire the click — so the add you asked
   for would open the app instead. Pinning focus on pointerdown makes the
   race impossible rather than unlikely. */
$("widget-action").addEventListener("pointerdown", (e) => {
  if (actionMode() === "add") e.preventDefault();
});

$("widget-action").onclick = () => {
  if (actionMode() === "cart") { buildCartInApp(); return; }
  addFromWidget();
  $("widget-input").focus();
};

/* The cart opens in the APP, never over the widget. A widget is a capture
   surface; a cart with prices, ratings and provenance badges is something you
   review. Reuses the chat path so the cart arrives with a reply explaining
   what was swapped and what would not fit. */
async function buildCartInApp() {
  closeKeyboard();
  showApp("chat");
  $("input").value = "build my cart";
  await send();
  switchView("cart");
}

/* If focus leaves the input for any reason, the keyboard must go with it.
   Found by testing: focus was lost to <body>, the keyboard stayed up, and
   every keystroke silently went nowhere — a keyboard that is visible but
   inert is worse than no keyboard at all.
   Key presses are exempt: they preventDefault on pointerdown so focus
   normally survives, and relatedTarget covers the case where it does not. */
$("widget-input").addEventListener("blur", (e) => {
  const to = e.relatedTarget;
  if (to && (to.closest("#keyboard") || to.closest("#widget-add"))) return;
  /* closeKeyboard() also re-syncs the action button, so deselecting turns it
     into "Build cart" — unless there is unsent text (never hide the way to
     commit what someone just typed) or the list is empty. */
  closeKeyboard();
});

/* Tapping anywhere outside the widget dismisses the keyboard, as a phone would.
   Bound on the home screen only so it cannot interfere with the app state. */
$("screen-home").addEventListener("pointerdown", (e) => {
  /* #widget-lines is exempt too: tapping a line opens an editor, and closing
     the keyboard on the way in would dismiss it before the caret arrived. */
  if (!e.target.closest("#widget-add") && !e.target.closest("#keyboard")
      && !e.target.closest("#widget-lines")) {
    closeKeyboard();
  }
});

/* ---------------- the mock keyboard ----------------
   Rendered because this is a phone prototype running in a desktop browser:
   without it, "the keyboard pops up" is invisible. Every key is functional —
   a dead key would be exactly the kind of fake affordance the rest of this
   prototype refuses. Hardware typing keeps working alongside it. */
let kbShift = false;

$("keyboard").querySelectorAll("[data-keys]").forEach((row) => {
  row.innerHTML = [...row.dataset.keys]
    .map((c) => `<button class="kb-key" data-ch="${c}" tabindex="-1">${c}</button>`)
    .join("");
});

$("keyboard").addEventListener("pointerdown", (e) => {
  /* Keep focus in the input so the caret never disappears mid-word. */
  if (e.target.closest(".kb-key")) e.preventDefault();
});

/* Whichever field the caret is in: the add box, or a line being edited. */
function activeField() {
  return document.querySelector(".widget-line-edit") || $("widget-input");
}

$("keyboard").addEventListener("click", (e) => {
  const key = e.target.closest(".kb-key");
  if (!key) return;
  const inp = activeField();

  if (key.dataset.ch) {
    inp.value += kbShift ? key.dataset.ch.toUpperCase() : key.dataset.ch;
    if (kbShift) {
      kbShift = false;
      $("keyboard").querySelector('[data-act="shift"]').classList.remove("is-on");
    }
  } else {
    switch (key.dataset.act) {
      case "back":   inp.value = inp.value.slice(0, -1); break;
      case "space":  inp.value += " "; break;
      case "shift":  kbShift = !kbShift; key.classList.toggle("is-on", kbShift); break;
      case "return":
        /* Commits whichever field is open — a line edit, or a new item. */
        if (S.editing) {
          inp.dispatchEvent(new KeyboardEvent("keydown",
            { key: "Enter", bubbles: true, cancelable: true }));
        } else {
          addFromWidget();
        }
        break;
    }
  }
  inp.focus();
});

/* ---------------- the dock ----------------
   Collapsed by default. Opening a tab shows a short preview; the same tab
   closes it again, so the chat is never more than one tap away. */
function openDock(force) {
  const open = force === undefined ? !S.dockOpen : !!force;
  S.dockOpen = open;
  $("dock-panel").hidden = !open;
  $("dock-tab-list").classList.toggle("is-open", open);
  $("dock-tab-list").setAttribute("aria-expanded", String(open));
  /* The chevron is NOT set here. It is drawn in CSS from `.dock-tab.is-open`
     (toggled two lines up), so the arrow and the panel cannot disagree.
     Setting it here as well is what let the HTML default (a down arrow) sit
     on a collapsed dock until the first tap — the JS was right and simply
     never ran on load. One state, one place. */
  syncCartPill();
}
$("dock-tab-list").onclick = () => openDock();

/* ---------------- fullscreen sheets ---------------- */
function openSheet(id) {
  $(id).hidden = false;
  requestAnimationFrame(() => $(id).classList.add("is-open"));
  syncCartPill();
}
function closeSheet(id) {
  $(id).classList.remove("is-open");
  setTimeout(() => { $(id).hidden = true; syncCartPill(); }, 240);
}
$("open-list-full").onclick = () => openSheet("sheet-list");
$("sheet-list-back").onclick = () => closeSheet("sheet-list");
$("sheet-browse-back").onclick = () => closeSheet("sheet-browse");

$("sheet-build-cart").onclick = async () => {
  closeSheet("sheet-list");
  switchView("chat");
  $("input").value = "build my cart";
  await send();
  switchView("cart");
  openDock(false);
};

/* ---------------- a reminder for the WHOLE list ----------------
   Not per item: being reminded about one of fourteen things is noise, and the
   unit a shopper actually thinks in is the shop. */
function renderReminder(rem) {
  S.reminder = rem;
  $("dock-reminder").hidden = !rem;
  $("reminder-set").hidden = !rem;
  $("list-remind").hidden = !!rem;
  if (rem) {
    const when = new Date(rem.remind_at);
    $("reminder-set").innerHTML =
      `<span>⏰ Reminder set for ${esc(when.toLocaleString([], {
        weekday: "short", hour: "2-digit", minute: "2-digit" }))}</span>
       <button id="reminder-clear">Clear</button>`;
    $("reminder-clear").onclick = async () => {
      const d = await api("/api/list/reminder", { user_id: S.user, when: null });
      renderReminder(d.reminder);
    };
  }
}

/* Picking a time, not assuming one. "In 1 hour" is relative and covers the
   most common case in one tap; day tabs + an hour-chip row cover everything
   else with real precision (any hour, not 3 fixed points) — no native date
   input anywhere, same chip vocabulary the rest of this picker already uses.
   REMINDER_HOURS is a plain shopping-hours range (6 AM-11 PM); nobody is
   setting a grocery-list reminder at 3 AM, and a shorter list scrolls better
   than a full 24. */
const REMINDER_HOURS = Array.from({ length: 18 }, (_, i) => i + 6); // 6..23
let reminderDay = "today";

function hourLabel(h) {
  const period = h < 12 ? "AM" : "PM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12} ${period}`;
}

function renderReminderHours() {
  const now = new Date();
  const hours = REMINDER_HOURS.filter((h) =>
    reminderDay === "tomorrow" || h > now.getHours());
  $("reminder-hours").innerHTML = hours.length
    ? hours.map((h) => `<button class="chip" data-hour="${h}">${hourLabel(h)}</button>`).join("")
    : `<div class="empty-note">No more times today — try Tomorrow.</div>`;
}

async function setReminder(when) {
  const d = await api("/api/list/reminder",
    { user_id: S.user, when: when.toISOString(), label: "whole list" });
  $("reminder-picker").hidden = true;
  renderReminder(d.reminder);
}

$("list-remind").onclick = () => {
  const box = $("reminder-picker");
  box.hidden = !box.hidden;
  if (!box.hidden) {
    reminderDay = "today";
    [...$("reminder-days").children].forEach((b) =>
      b.classList.toggle("is-on", b.dataset.day === "today"));
    renderReminderHours();
  }
};

$("reminder-chips").onclick = (e) => {
  const chip = e.target.closest("[data-in]");
  if (!chip) return;
  const when = new Date();
  when.setHours(when.getHours() + 1);
  setReminder(when);
};

$("reminder-days").onclick = (e) => {
  const tab = e.target.closest("[data-day]");
  if (!tab) return;
  reminderDay = tab.dataset.day;
  [...$("reminder-days").children].forEach((b) => b.classList.toggle("is-on", b === tab));
  renderReminderHours();
};

$("reminder-hours").onclick = (e) => {
  const chip = e.target.closest("[data-hour]");
  if (!chip) return;
  const when = new Date();
  if (reminderDay === "tomorrow") when.setDate(when.getDate() + 1);
  when.setHours(+chip.dataset.hour, 0, 0, 0);
  setReminder(when);
};

/* ---------------- browse one category ----------------
   The only place price and quantity appear, because it is the only place they
   are a decision rather than clutter. Choosing cuts the item from the list and
   puts a concrete product in the cart. */
async function openBrowse(leafId, leafName, l1) {
  S.browseLine = null;
  S.browseLeaf = leafId;
  await showProducts(leafName || "Browse", `/api/leaf/${leafId}/browse`,
    "Nothing stocked in this category yet.");
  if (l1 === undefined) {
    $("cat-rail").hidden = true;
  } else {
    $("cat-rail").hidden = false;
    renderRail(l1 || S.railL1, leafId);
  }
}

/* The left rail of sibling categories. It is what makes a category screen
   feel like a shelf you can walk along rather than a search result. */
async function renderRail(l1, activeLeaf) {
  if (!l1) { $("cat-rail").innerHTML = ""; return; }
  S.railL1 = l1;
  const d = await api(`/api/category/${encodeURIComponent(l1)}/leaves`);
  $("cat-rail").innerHTML = (d.leaves || []).map((x) => `
    <button class="rail-item${x.leaf_id === activeLeaf ? " is-on" : ""}"
            data-rail="${x.leaf_id}" data-name="${esc(x.leaf_name)}">
      <span class="rail-thumb">${x.image_ref && (x.image_ref.startsWith("http") || x.image_ref.startsWith("data:"))
        ? `<img src="${esc(x.image_ref)}" alt="" loading="lazy">`
        : esc(x.leaf_name.slice(0, 1))}</span>
      <span class="rail-name">${esc(x.leaf_name)}</span>
    </button>`).join("");
}

$("cat-rail").onclick = (e) => {
  const b = e.target.closest("[data-rail]");
  if (b) openBrowse(+b.dataset.rail, b.dataset.name, S.railL1);
};

/* Sort is client-side: the shelf is at most a few dozen products, and a round
   trip to reorder them would be slower than the reorder is worth. */
$("filter-row").onclick = (e) => {
  const b = e.target.closest("[data-sort]");
  if (!b) return;
  S.sort = S.sort === b.dataset.sort ? null : b.dataset.sort;
  [...$("filter-row").children].forEach((c) =>
    c.classList.toggle("is-on", c.dataset.sort === S.sort));
  paintTiles();
};

/* An unrecognised line has no category to open, so it searches the whole
   catalogue and shows whatever the search returns. Deliberately NOT resolved
   to a leaf first: the resolver already declined to guess, and quietly
   guessing here would undo that honesty. */
async function openSearch(query, lineId) {
  S.browseLine = lineId;
  await showProducts(`“${query}”`,
    `/api/search?q=${encodeURIComponent(query)}`,
    `Nothing in the catalogue matches “${query}”. ` +
    `It stays on your list as written.`);
}

async function showProducts(title, url, emptyMsg) {
  $("browse-title").textContent = title;
  $("browse-count").textContent = "";
  $("browse-body").innerHTML = `<div class="empty-note">Loading…</div>`;
  openSheet("sheet-browse");

  const d = await api(url);
  const products = d.products || [];
  $("browse-count").textContent =
    products.length ? `${products.length} option${products.length === 1 ? "" : "s"}` : "";

  if (!products.length) {
    $("browse-body").innerHTML = `<div class="empty-note">${esc(emptyMsg)}</div>`;
    return;
  }
  S.tiles = products;
  paintTiles();
}

/* Indian-style count: 5.6 lac reads as normal here, 560,000 does not. */
function ratingCount(n) {
  if (!n) return "";
  if (n >= 100000) return (n / 100000).toFixed(1).replace(/\.0$/, "") + " lac";
  if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  return String(n);
}

function stars(r) {
  if (!r) return "";
  const full = Math.floor(r);
  return "★".repeat(full) + (r - full >= 0.5 ? "☆" : "");
}

/* Most of the catalogue has no photograph — 13 of 496 products carry one. A
   lettered plate reads as a deliberate placeholder; a broken image icon reads
   as a bug, and there are 483 of them. */
/* Cart lines carry the product's name in product_name, browse tiles in name,
   so callers normalise before passing an object in. */
function tileImage(p, cls) {
  return p.image_ref && (p.image_ref.startsWith("http") || p.image_ref.startsWith("data:"))
    ? `<img class="${cls}" src="${esc(p.image_ref)}" alt="" loading="lazy"
            onerror="this.replaceWith(Object.assign(document.createElement('span'),
                     {className:'tile-ph',textContent:'${esc((p.name||'?')[0])}'}))">`
    : `<span class="tile-ph">${esc((p.name || "?")[0])}</span>`;
}

function paintTiles() {
  let list = [...(S.tiles || [])];
  if (S.sort === "price") list.sort((a, b) => a.price - b.price);
  if (S.sort === "rating") list.sort((a, b) => (b.rating || 0) - (a.rating || 0));
  if (S.sort === "discount") list.sort((a, b) => (b.off_pct || 0) - (a.off_pct || 0));

  const inCart = new Map(
    ((S.cart && S.cart.lines) || []).map((l) => [l.product_id, l.qty]));

  $("browse-body").innerHTML = list.map((p) => {
    const qty = inCart.get(p.product_id) || 0;
    return `
    <div class="tile">
      <div class="tile-imgwrap">
        ${tileImage(p, "tile-img")}
        <span class="tile-veg" title="Illustrative"></span>
        ${p.quantity ? `<span class="tile-qtybadge">${esc(p.quantity)}</span>` : ""}
        ${qty
          ? `<span class="tile-step">
               <button data-qty="${p.leaf_id ?? ""}" data-d="-1"
                       data-pid="${p.product_id}">−</button>
               <span>${qty}</span>
               <button data-qty="${p.leaf_id ?? ""}" data-d="1"
                       data-pid="${p.product_id}">+</button>
             </span>`
          : `<button class="tile-add" data-add="${p.product_id}">ADD${
              p.options > 1 ? `<small>${p.options} options</small>` : ""}</button>`}
      </div>
      <div class="tile-body">
        <div class="tile-price">
          <span class="tile-now">₹${p.price}</span>
          ${p.mrp ? `<span class="tile-mrp">₹${p.mrp}</span>` : ""}
        </div>
        ${p.off_pct ? `<div class="tile-off">${p.off_pct}% OFF on MRP</div>` : ""}
        <div class="tile-name">${esc(p.name)}</div>
        <div class="tile-meta">
          <span class="tile-stars">${stars(p.rating)}</span>
          <span>${ratingCount(p.rating_count)}</span>
        </div>
        <div class="tile-meta">🕐 10 mins</div>
      </div>
    </div>`;
  }).join("");
}

$("browse-body").onclick = async (e) => {
  const add = e.target.closest("[data-add]");
  const step = e.target.closest("[data-qty]");

  if (step) {
    const pid = +step.dataset.pid;
    const line = ((S.cart && S.cart.lines) || [])
      .find((l) => l.product_id === pid);
    const next = (line ? line.qty : 0) + (+step.dataset.d);
    const d = await api("/api/cart/qty",
      { user_id: S.user, leaf_id: +step.dataset.qty, qty: next });
    renderCart(d.cart); renderList(d.lines || []); renderWidget(d.lines || []);
    paintTiles();
    return;
  }
  if (!add) return;
  add.disabled = true;
  /* line_id is sent only for a search pick: that list line has no leaf_id, so
     it cannot be ticked by category and would otherwise stay open forever. */
  const d = await api("/api/cart/pick",
    { user_id: S.user, product_id: +add.dataset.add, qty: 1,
      line_id: S.browseLine });
  renderList(d.lines || []);
  renderWidget(d.lines || []);
  renderCart(d.cart);
  paintTiles();
};

/* ===========================================================================
   THE STOREFRONT
   ---------------------------------------------------------------------------
   Four peer views behind one tab bar. The shop and the list are deliberately
   peers rather than one nested in the other: browsing is how people already
   shop, and the list is the thing this product is arguing for. Burying either
   would decide the argument by layout instead of by use.
   =========================================================================== */

const VIEWS = ["store", "chat", "cats", "cart"];

function switchView(name) {
  if (!VIEWS.includes(name)) return;
  S.view = name;
  VIEWS.forEach((v) => { $(`view-${v}`).hidden = v !== name; });

  // one header per view
  $("shop-head").hidden = name !== "store";
  $("chat-head").hidden = name !== "chat";
  $("cart-head").hidden = name !== "cart";

  // The composer belongs to the chat. The DOCK does not: the list is what the
  // shopper is trying to remember at every step, so it stays reachable while
  // browsing, at checkout, everywhere.
  document.querySelector(".composer").hidden = name !== "chat";
  $("dock").hidden = false;

  [...$("tabbar").children].forEach((t) =>
    t.classList.toggle("is-on", t.dataset.view === name));

  // the pill would sit on top of the thing it links to
  syncCartPill();
  $("app-body").scrollTop = 0;

  if (name === "store") loadStorefront();
  if (name === "cats") loadCategories();
  if (name === "cart") renderCartView(S.cart);
}

$("tabbar").onclick = (e) => {
  const t = e.target.closest("[data-view]");
  if (t) switchView(t.dataset.view);
};
$("cart-back").onclick = () => switchView("store");
$("cart-pill").onclick = () => switchView("cart");

/* ---- storefront home ---- */
async function loadStorefront() {
  if (S.storefront) return renderStorefront(S.storefront);
  const d = await api(`/api/storefront?user_id=${encodeURIComponent(S.user)}`);
  S.storefront = d;
  renderStorefront(d);
}

function renderStorefront(d) {
  $("shop-eta").textContent = `${d.eta_minutes} minutes`;

  $("store-chips").innerHTML = (d.categories || []).slice(0, 10).map((c) => `
    <button class="cat-chip" data-l1="${esc(c.l1)}">
      <span class="cat-chip-img">${c.image_ref && c.image_ref.startsWith("http")
        ? `<img src="${esc(c.image_ref)}" alt="" loading="lazy">`
        : esc(c.l1.slice(0, 1))}</span>
      <span class="cat-chip-name">${esc(c.l1.split(" & ")[0])}</span>
    </button>`).join("");

  $("store-frequent").innerHTML = (d.frequently_bought || []).map((g) => `
    <button class="fb-tile" data-l1="${esc(g.l1)}">
      <span class="fb-thumbs">
        ${g.leaves.slice(0, 2).map((l) =>
          `<span class="fb-thumb">${esc(l.leaf_name)}</span>`).join("")}
      </span>
      ${g.leaves.length > 2
        ? `<span class="fb-more">+${g.leaves.length - 2} more</span>` : ""}
      <span class="fb-name">${esc(g.l1)}</span>
    </button>`).join("");

  renderFreeBar(d);
}

function renderFreeBar(d) {
  const spent = (S.cart && S.cart.total) || 0;
  const target = d.free_delivery_over;
  const need = Math.max(0, target - spent);
  $("free-bar").hidden = spent === 0;
  if (spent === 0) return;
  $("free-sub").textContent = need
    ? `Add products worth ₹${need} more`
    : "Free delivery unlocked";
  $("free-fill").style.width =
    `${Math.min(100, Math.round(spent * 100 / target))}%`;
}

$("store-chips").onclick = (e) => {
  const b = e.target.closest("[data-l1]");
  if (b) openCategory(b.dataset.l1);
};
$("store-frequent").onclick = (e) => {
  const b = e.target.closest("[data-l1]");
  if (b) openCategory(b.dataset.l1);
};
$("store-see-all").onclick = () => switchView("cats");
$("shop-search").onclick = () => { openSheet("sheet-search"); $("search-input").focus(); };
$("cat-search").onclick = () => { openSheet("sheet-search"); $("search-input").focus(); };

$("sheet-search-back").onclick = () => closeSheet("sheet-search");

let searchDebounce = null;
let searchResults = [];

function paintSearchTiles() {
  const inCart = new Map(
    ((S.cart && S.cart.lines) || []).map((l) => [l.product_id, l.qty]));
  
  $("search-body").innerHTML = searchResults.map(p => {
    const qty = inCart.get(p.product_id) || 0;
    return `
    <div class="tile">
      <div class="tile-imgwrap">
        ${tileImage(p, "tile-img")}
        <span class="tile-veg" title="Illustrative"></span>
        ${p.quantity ? `<span class="tile-qtybadge">${esc(p.quantity)}</span>` : ""}
        ${qty
          ? `<span class="tile-step">
               <button data-qty="${p.leaf_id ?? ""}" data-d="-1"
                       data-pid="${p.product_id}">−</button>
               <span>${qty}</span>
               <button data-qty="${p.leaf_id ?? ""}" data-d="1"
                       data-pid="${p.product_id}">+</button>
             </span>`
          : `<button class="tile-add" data-add="${p.product_id}">ADD${
              p.options > 1 ? `<small>${p.options} options</small>` : ""}</button>`}
      </div>
      <div class="tile-body">
        <div class="tile-price">
          <span class="tile-now">₹${p.price}</span>
          ${p.mrp ? `<span class="tile-mrp">₹${p.mrp}</span>` : ""}
        </div>
        ${p.off_pct ? `<div class="tile-off">${p.off_pct}% OFF on MRP</div>` : ""}
        <div class="tile-name">${esc(p.name)}</div>
        <div class="tile-meta">
          <span class="tile-stars">${stars(p.rating)}</span>
          <span>${ratingCount(p.rating_count)}</span>
        </div>
        <div class="tile-meta">⏱ 10 mins</div>
      </div>
    </div>`;
  }).join("");
}

$("search-input").oninput = (e) => {
  clearTimeout(searchDebounce);
  const q = e.target.value;
  if (!q.trim()) {
    $("search-body").innerHTML = `<div class="empty-note">Type to search products</div>`;
    searchResults = [];
    return;
  }
  searchDebounce = setTimeout(async () => {
    const d = await api(`/api/search?q=${encodeURIComponent(q)}&limit=24`);
    if (!d.products || !d.products.length) {
      $("search-body").innerHTML = `<div class="empty-note">No products found for "${esc(q)}"</div>`;
      searchResults = [];
      return;
    }
    searchResults = d.products;
    paintSearchTiles();
  }, 250);
};

$("search-body").onclick = async (e) => {
  const add = e.target.closest("[data-add]");
  const step = e.target.closest("[data-qty]");

  if (step) {
    const pid = +step.dataset.pid;
    const line = ((S.cart && S.cart.lines) || [])
      .find((l) => l.product_id === pid);
    const next = (line ? line.qty : 0) + (+step.dataset.d);
    const d = await api("/api/cart/qty",
      { user_id: S.user, leaf_id: +step.dataset.qty, qty: next });
    renderCart(d.cart); renderList(d.lines || []); renderWidget(d.lines || []);
    paintSearchTiles();
    return;
  }
  if (!add) return;
  add.disabled = true;
  const d = await api("/api/cart/pick",
    { user_id: S.user, product_id: +add.dataset.add, qty: 1, line_id: null });
  renderList(d.lines || []);
  renderWidget(d.lines || []);
  renderCart(d.cart);
  paintSearchTiles();
};

/* ---- all categories ---- */
async function loadCategories() {
  const d = S.storefront
    || await api(`/api/storefront?user_id=${encodeURIComponent(S.user)}`);
  S.storefront = d;
  $("cat-grid").innerHTML = (d.categories || []).map((c) => `
    <button class="cat-card" data-l1="${esc(c.l1)}">
      <span class="cat-card-img">${c.image_ref && c.image_ref.startsWith("http")
        ? `<img src="${esc(c.image_ref)}" alt="" loading="lazy">`
        : esc(c.l1.slice(0, 1))}</span>
      <span class="cat-card-name">${esc(c.l1)}</span>
      <span class="cat-card-n">${c.leaves} categories</span>
    </button>`).join("");
};
$("cat-grid").onclick = (e) => {
  const b = e.target.closest("[data-l1]");
  if (b) openCategory(b.dataset.l1);
};

/* Opening an L1 lands on its first leaf, with the rail alongside — the same
   shape as walking to an aisle and standing in front of one shelf. */
async function openCategory(l1) {
  const d = await api(`/api/category/${encodeURIComponent(l1)}/leaves`);
  const first = (d.leaves || [])[0];
  if (!first) return;
  await openBrowse(first.leaf_id, first.leaf_name, l1);
}

/* ---- the cart / checkout view ---- */
function renderCartView(cart) {
  const empty = !cart || !cart.lines || !cart.lines.length;
  $("cart-empty").hidden = !empty;
  $("bill-card").hidden = empty;
  document.querySelector("#view-cart .deliv-card").hidden = empty;
  $("deliv-toggle").hidden = empty;
  $("pay-block").hidden = empty;
  if (empty) $("slots").hidden = true;
  $("cart-items").hidden = empty;
  document.querySelector(".illustrative-note").hidden = empty;
  if (empty) { $("cart-items").innerHTML = ""; $("bill-card").innerHTML = ""; return; }

  const units = cart.lines.reduce((n, l) => n + (l.qty || 1), 0);
  $("deliv-sub").textContent =
    `Shipment of ${units} item${units === 1 ? "" : "s"}`;
  $("cart-head-count").textContent = `${units}`;

  /* Delivery: the title is the single source of truth for what's scheduled
     — no separate confirmation banner needed. Defaults the toggle into
     "schedule" mode (and shows the slot list, selected one marked) whenever
     a slot is already active, rather than showing "Instant" highlighted
     while a schedule is quietly in force underneath it. */
  const scheduled = cart.delivery && cart.delivery.label;
  $("deliv-title").textContent = scheduled
    ? `Scheduled: ${scheduled}` : "Delivery in 10 minutes";
  [...$("deliv-toggle").children].forEach((b) =>
    b.classList.toggle("is-on", (b.dataset.mode === "schedule") === !!scheduled));
  if (scheduled) loadSlots(); else $("slots").hidden = true;

  /* Early payment — illustrative, method-only. A payment claim is cleared
     server-side the moment the list changes (phase4/app.py), so this
     always reflects a receipt for the CURRENT cart, never a stale one. */
  const paid = cart.payment;
  $("pay-methods").hidden = true;
  if (paid) {
    $("pay-now-btn").hidden = true;
    $("pay-receipt").hidden = false;
    $("pay-receipt").textContent = paid.method === "cod"
      ? `✓ Order confirmed — pay ₹${paid.amount} on delivery (illustrative)`
      : `✓ Paid ₹${paid.amount} via ${
          { upi: "UPI", card: "Card" }[paid.method]} — illustrative, no real transaction`;
  } else {
    $("pay-now-btn").hidden = false;
    $("pay-receipt").hidden = true;
    $("pay-now-btn").textContent = scheduled
      ? `Pay now to lock in this slot` : `Pay ₹${cart.bill.grand_total} now`;
  }

  $("cart-items").innerHTML = cart.lines.map((l) => `
    <div class="cart-row">
      <span class="cart-thumb">${tileImage({ ...l, name: l.product_name }, "")}</span>
      <div class="cart-main">
        <div class="cart-name">${esc(l.product_name)}</div>
        <div class="cart-sub">${l.quantity ? esc(l.quantity) + " · " : ""}${esc(l.leaf_name)}</div>
        ${l.reason === "downgraded_for_budget"
          ? '<div class="cart-sub"><span class="badge badge-warn">CHEAPER PICK — BUDGET</span></div>' : ""}
      </div>
      <div class="cart-right">
        <span class="cart-step">
          <button data-cqty="${l.leaf_id}" data-d="-1">−</button>
          <span>${l.qty}</span>
          <button data-cqty="${l.leaf_id}" data-d="1">+</button>
        </span>
        <div class="cart-line-price">
          ${l.mrp ? `<span class="cart-line-mrp">₹${l.mrp * l.qty}</span>` : ""}
          <strong>₹${l.line_total}</strong>
        </div>
      </div>
    </div>`).join("");

  /* Omissions are shown, never swallowed. An item that disappears without a
     word is the one outcome a shopper cannot recover from. */
  const om = cart.omitted || [];
  $("cart-omitted").innerHTML = om.length
    ? `<div class="note note-warn">Left out: ` +
      om.map((o) => `${esc(o.leaf_name)} (${esc(
        o.reason === "over_budget" ? "over budget" : "nothing stocked")})`)
        .join(", ") + `</div>`
    : "";

  const b = cart.bill;
  $("bill-card").innerHTML = `
    <h4>Bill details</h4>
    <div class="bill-row">
      <span class="lbl">Items total
        ${b.saved ? `<span class="bill-saved">Saved ₹${b.saved}</span>` : ""}</span>
      <span>${b.saved ? `<span class="cart-line-mrp">₹${b.items_mrp}</span>` : ""}
        ₹${b.items_total}</span>
    </div>
    <div class="bill-row"><span class="lbl">Delivery charge</span>
      <span>${b.delivery ? `₹${b.delivery}` : "FREE"}</span></div>
    <div class="bill-row"><span class="lbl">Handling charge</span>
      <span>₹${b.handling}</span></div>
    ${b.small_cart ? `
      <div class="bill-row"><span class="lbl">Small cart charge</span>
        <span>₹${b.small_cart}</span></div>
      <div class="bill-note">No small cart charge on orders above ₹${b.small_cart_under}</div>`
    : ""}
    <div class="bill-total"><span>Grand total</span><span>₹${b.grand_total}</span></div>
    ${b.saved ? `<div class="bill-savings"><span>Your total savings</span>
      <span>₹${b.saved}</span></div>` : ""}`;
}

$("cart-items").onclick = async (e) => {
  const b = e.target.closest("[data-cqty]");
  if (!b) return;
  const line = (S.cart.lines || []).find((l) => l.leaf_id === +b.dataset.cqty);
  const d = await api("/api/cart/qty",
    { user_id: S.user, leaf_id: +b.dataset.cqty,
      qty: (line ? line.qty : 0) + (+b.dataset.d) });
  renderCart(d.cart);
  renderList(d.lines || []);
  renderCartView(d.cart);
};

/* ---- the floating pill ---- */
function syncCartPill() {
  const cart = S.cart;
  const n = cart && cart.lines ? cart.lines.reduce((a, l) => a + (l.qty || 1), 0) : 0;
  /* Hidden when there is nothing in it, when the app is not open at all, on
     the cart itself (a control linking to the screen you are already looking
     at is just in the way), and on the List — where it sat directly over the
     composer and blocked typing. The browse sheet DOES show it, which is the
     moment a shopper most wants it. */
  const appOpen = $("screen-app").classList.contains("is-active");
  const sheetUp = !$("sheet-browse").hidden;
  /* Also stands down while the list panel is expanded — it floats over that
     area and was covering a row. Opening the list is a deliberate "show me
     what I still need"; the cart can wait the two seconds. */
  const blocked = !sheetUp
    && (S.view === "cart" || S.view === "chat" || S.dockOpen);
  $("cart-pill").hidden = !n || !appOpen || blocked;
  $("tab-cart-badge").hidden = !n;
  $("tab-cart-badge").textContent = n;
  if (!n) return;
  $("pill-sub").textContent = `${n} item${n === 1 ? "" : "s"}`;
  $("pill-thumbs").innerHTML = cart.lines.slice(0, 2).map((l) =>
    `<span>${l.image_ref && l.image_ref.startsWith("http")
      ? `<img src="${esc(l.image_ref)}" alt="">`
      : esc((l.product_name || "?")[0])}</span>`).join("");
}

$("reseed").onclick = () => {
  S.seed = parseInt($("seed").value, 10) || 42;
  rotateGhost();
  if (S.lastResult) $("composer-hint").textContent = `seed ${S.seed}`;
};

async function refreshUnserved() {
  const d = await api("/api/debug/state");
  $("unserved").innerHTML = (d.unserved_log || []).length
    ? d.unserved_log.map((u) =>
        `<div class="unserved-row"><span>${esc(u.phrase)}</span>
         <em>${esc(u.outcome)} ×${u.n}</em></div>`).join("")
    : `<div class="rail-note">Nothing yet.</div>`;
}

boot();
