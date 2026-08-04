# MVP Phase 4 — the surfaces

Implements **§8** of [phased_architectureMVP.md](../phased_architectureMVP.md),
with every correction from [edgecaseMVP.md](../edgecaseMVP.md) §4 applied.

**Status: complete, 53/53 checks passing.**

```powershell
cd MVP\phase4
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe app.py           # http://localhost:8700
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe verify_phase4.py # no server needed
```

`verify_phase4.py` runs against Flask's test client, so it does not require a
running server.

---

## The shell — why the home screen is not decoration

§8.2 is blunt about this: *"The home screen is not set dressing. It is the
argument. You cannot show interception-before-app-choice without showing the
moment of app choice."*

One phone frame, two states, one continuous transition:

| State | What it proves |
|---|---|
| **A — home screen** | The widget sits **among** competing app icons. This is the only frame in which "the widget fires before app selection" is visible at all |
| **B — app open** | The mechanism itself |

Tapping the list moves A → B **with the list already present**, which is what
demonstrates that both surfaces share one list rather than being two mockups.

### Capture never leaves the home screen

Originally the whole widget was one `role="button"` that opened the app. That
quietly defeated the argument: if writing an item costs a full-screen
transition, the widget is a *shortcut into* the app, not interception *before*
it — and §8.2's claim is the second one.

So the widget now carries **three separate affordances**:

| Element | Does | Screen |
|---|---|---|
| `.widget-open` — the **tag** | opens the app | A → B |
| `.widget-line` — each item | edits it in place | **stays on A** |
| `.widget-add` | writes a new item | **stays on A** |

`.widget-open` originally wrapped the head, the lines *and* the foot, so any
tap anywhere on the card left the home screen — the list was readable but
untouchable. It is now the tag alone: a small brand mark, "Your list", and a
chevron. Everything below it stays put.

**Lines are editable where they live.** Tap one and it becomes a field. Enter
or tapping away commits, Escape abandons, and clearing the text deletes the
line — emptying a field is the obvious way to mean *not this after all*, and a
separate delete control for the same intent is clutter.

The edited text goes back through the resolver, so changing `Bread` to
`paneer` changes what the line **means**, not just its label. Leaving the old
`leaf_id` attached would have the cart quietly building bread for a line that
now says paneer. Verified: `milk` → `atta` re-resolves to a different leaf.

Two details that would otherwise bite:

- `renderWidget` bails while an edit is open. Rebuilding the lines replaces
  their DOM, which would delete the editor mid-word if a background refresh
  landed.
- The mock keyboard types into whichever field has the caret — the add box or
  the open line editor — via `activeField()`, and its return key commits that
  same field.

Tapping the input raises a **mock on-screen keyboard** and lifts the widget
clear of it. Type, press add, and the item lands in the list with the app never
opening. `verify_phase4.py` asserts `addFromWidget()` never touches
`.is-active` or `showApp`, so the property cannot regress by accident.

### One control, two jobs

The widget has room for one action, so the button changes job rather than
competing for space with a second:

| State | Button | Does |
|---|---|---|
| input focused | `+` (38px) | adds the next item, keyboard stays up |
| unsent text present | `+` | never hide the way to commit what was just typed |
| deselected, list has items | **Build cart** (116px) | opens the **app** and builds it |
| list empty | `+` | nothing to build, so no cart affordance is offered |

The width is animated, so it reads as one control changing job rather than two
buttons flickering.

**The cart renders in the app, never over the widget.** A widget is a capture
surface; a cart with prices, ratings and provenance badges is something you
review. `buildCartInApp()` transitions to state B and sends *"build my cart"*
through the chat path, so the cart arrives with a reply explaining what was
swapped and what would not fit.

One subtlety worth keeping: clicking `+` while typing would otherwise blur the
input, morph the button to *Build cart*, and **then** fire the click — so the
add you asked for would open the app instead. `pointerdown` pins focus in add
mode, making the race impossible rather than unlikely. Asserted.

The row is **38px**, not the 44px tap guideline — a deliberate trade, because
at 44 the input dominated a card whose job is to show the list. It matches the
mock keyboard's key height, so the two read as one system.

Every key on the mock keyboard works — letters, shift, backspace, space and
return. There is no decorative `123` key, because a dead key is exactly the
kind of fake affordance the rest of this prototype refuses. Hardware typing
works alongside it; the rendered keyboard exists because this is a phone
prototype running in a desktop browser, where "the keyboard pops up" is
otherwise invisible.

The widget also **says what the resolver did** — `Added Toned milk · synonym`,
or `Added "snacks" — kept as written, not recognised`. After Phase 5's generic
guard this matters: staying silent would make an unrecognised line look
identical to a recognised one.

Lines captured this way record `source='widget'`, kept apart from `'typed'`, so
"added without ever opening the app" is a countable number rather than a claim.

Settled per §8.2: mobile frame only (no desktop widget), rendered in a desktop
browser and openly described as a web prototype of a mobile experience,
**generic** competitor labels (Marketplace / Store) rather than real marks, and
a flat gradient wallpaper.

Three widget states ship, because a widget that only shows the happy path is
not a widget: **populated**, **empty/first-run**, and **reminder-fired**.

---

## The storefront

The in-app experience is four peer views behind one tab bar — **Home ·
List · Categories · Cart** — matching quick-commerce convention because that is
what shoppers already know how to use.

| View | What it is |
|---|---|
| **Home** | Yellow header (delivery promise, address, search), category rail, "Frequently bought" tiles, free-delivery progress |
| **List** | The chat, its dock, and the composer — unchanged |
| **Categories** | All 14 L1 groups |
| **Cart** | Delivery header, line items with steppers and struck MRP, bill breakdown |

Plus the **category browse sheet**: left rail of sibling categories, filter
chips, two-column grid of tiles with an outlined `ADD` that becomes a green
stepper in place. And a **floating cart pill** that follows across every screen
including the browse sheet — a child of the phone, not of any one view, which
is why it survives the sheet's `z-index: 45`.

### What is matched, and what deliberately is not

The **shapes** are conventional: a warm header carrying a delivery promise,
dense white tiles on cool grey, `ADD` → stepper, a left category rail, a bill
that itemises delivery and handling before the grand total. Zepto, Instamart
and BigBasket share nearly all of them, which is why they read as "a grocery
app" at a glance.

The **marks** are not. No real wordmark, logo or third-party packshot appears
anywhere in the frame. The wordmark is still `LIST·proto`, the competitor icons
on the OS home screen are still generic, and both non-affiliation markers
remain — asserted. §8.3 settled this and the storefront does not reopen it.

### Two more fabricated fields, badged like the rest

`product.mrp_paise` gives the struck-through price and the "% OFF on MRP" line;
the checkout's delivery, handling and small-cart charges are named constants.
Both are invented, both deterministic, and the cart screen labels the entire
block illustrative rather than badging four rows individually. A discount that
moved on reload would be the most obviously fake thing on the screen, so it is
derived from `product_id`; roughly a third of products carry no discount at
all, because a catalogue where everything is reduced reads as a fiction.

**The prototype has photographs for 13 of 496 products.** Tiles fall back to a
lettered plate rather than a broken-image icon — a deliberate placeholder reads
as a decision, 483 broken icons read as a bug.

## The list strip — on every screen

The dock is now a single full-width strip carrying **Your list · N** and a
chevron, present on **all four views** and collapsed by default. The list is
what a shopper is trying to remember at each step, so it stays one tap away
while browsing, at checkout, everywhere — not only inside the chat.

Two things were removed from it:

- **The cart tab.** A strip with two answers to "what is this for" is worse
  than two separate controls, and the Cart view already exists.
- **The running total.** Neither the pill nor the tab badge shows a price —
  both show an item count. A price on a control that is always on screen is a
  reason to stop before opening it. The total lives on the cart itself, beside
  the lines and the note explaining what got swapped.

The **chevron** is the affordance: without it the strip reads as a label and
nobody discovers it opens. It swaps `▾` / `▴` in JS rather than rotating with
CSS — a `transform` on that element computed to identity in the preview
renderer even when set inline, and a chevron that never turns is worse than no
chevron. (Originally `⌄`/`⌃` — those are APL "functional" glyphs, not UI
arrows, and render faint enough in most fonts to read as pointing either
way; live feedback called the toggle "backwards" even though it worked,
which was this. Swapped for the same bold `▾`/`▴` pair the Sort/Price/
Discount chips already use elsewhere in this app.)

The **cart pill** is now a small centred pill (~147px) rather than a
full-width bar: it floats *over* content, so the wider it is the more it hides.
It stands down in three places — on the Cart view (it would link to the screen
you are on), on the List view (**it sat directly over the composer and blocked
typing**), and while the list panel is expanded (it was covering a row).

## The dock — keeping the chat readable

The list and cart originally sat in the chat's own scroll flow, so every time
either of them grew they pushed the conversation off screen. In a chat-first
app that is backwards: the transcript is the primary surface.

They now live in a **dock** above the composer — two tabs, collapsed by
default:

| Surface | Where | Shows |
|---|---|---|
| Chat | owns the app body | the conversation, uninterrupted |
| List / Cart | dock tab, tap to expand | a short preview, ~210px max |
| Full list | fullscreen sheet | the whole list, list-level actions |
| Browse | fullscreen sheet | every product in one category |

### The list answers exactly one question

*What do I still need?* So a list row carries **no price, no quantity and no
per-item reminder**. Those are decisions about a *product*, and they belong on
the browse screen where you can see what you are choosing between. The row has
one control: **Choose ›**.

The reminder moved to the **whole list**. Being reminded about one of fourteen
items is noise; the unit a shopper thinks in is the shop. (`list_line.remind_at`
still exists for the widget's free rung — it is the list *surface* that stopped
offering it.)

### An unrecognised term is a question, asked in buttons

When the resolver declines a phrase, **nothing is written to the list**. The
reply says what it doesn't recognise and two buttons appear directly beneath
it — **Skip** and **Add to list**.

Filing an unmatched phrase automatically is a small decision made on the
shopper's behalf, and it is the wrong default: half the time `snacks` is a word
they would rather drop than see sitting there unmatched. Asking in prose
("say *add it anyway* to keep it") would be worse still — it makes them re-type
something the app already has.

Verified: `add milk and snacks` → *Toned milk* on the list, `snacks` returned
as a pending question, and **the list contains no `snacks` row until a button
is pressed**.

### An unrecognised item is still browsable

The resolver declines to guess — `snacks` is an L1 word, `zzzqqq` is nothing at
all. But an unrecognised line still names something the shopper wants, so
refusing to let them browse it would turn an honest failure into a dead end.

Those rows get **Search ›** instead of **Choose ›**, and it does exactly that:
a free-text search over product names, brands and category names, ranked by
trigram similarity. It deliberately does **not** resolve to a leaf first —
quietly guessing there would undo the honesty the resolver just showed.

Search results say which category each product is *in*, so the shopper can see
what the search decided their words meant. And when nothing matches it says so
— *"Nothing in the catalogue matches 'zzzqqq'. It stays on your list as
written."* — rather than padding with near-misses.

Picking from a search removes the line by `line_id`, because an unresolved line
has no `leaf_id` to match on and would otherwise sit on the list forever.

### The cart tab shows a count, not a total

A running price on a permanently visible tab is a reason to stop before opening
it: the shopper sees a number bigger than the budget they had in mind and never
reaches the part where the builder explains what it swapped to fit. The tab
shows the item count; the total lives **inside** the cart, next to the lines
and the note that gives it context.

### Choosing a product TICKS the item — it does not delete it

Browse shows every product in the category, best-rated first, with price,
rating and a quantity stepper. Adding one puts a concrete product in the cart
as `user_picked` and **ticks the list row**. The row already has a check mark,
and deciding what to buy for something is exactly what that mark means. Deleting
would make the list shrink as the shop progresses, destroying the record of what
was set out for.

`user_picked` is load-bearing, and keeping the row makes it more so — **two**
guards are needed, not one:

1. `persist()` deletes `WHERE reason <> 'user_picked'`, so a rebuild does not
   wipe hand-picked rows.
2. `list_leaf_ids()` excludes categories that already have a `user_picked`
   line. Without this the ticked row is still on the list, so the builder would
   pick its own product for that category and overwrite the choice through
   `UNIQUE (user_id, leaf_id)` — undoing guard 1 from the other direction.

`chat.py` deliberately delegates to `cart.list_leaf_ids` rather than keeping its
own copy of that query, because a second definition is how the two drift apart.

The auto-built remainder's budget is also reduced by what was already committed
by hand, so the constraint stays honest rather than quietly doubling.

Asserted end to end: pick at qty 3 → the item stays on the list **ticked**,
enters the cart as `user_picked`, and **survives a subsequent rebuild**.

## Design tokens, and honest provenance

§8.3 requires tokens be *observed and recorded*, not guessed — *"getting it
approximately right looks worse than not trying."*

`static/design_tokens.css` states exactly what was available:

- **Colour** is carried over from this project's own Claude Design work
  (project `3cfac3a3`), which recorded its own source as *"pulled from
  Blinkit's public brand marks — treat as approximate."* So it is second-hand
  and **self-described as approximate**. The file says so rather than implying
  a colour-picked sample from the live app.
- **Everything else** — spacing, radii, type, elevation, motion — is a coherent
  system authored here, not observed. The file says that too.

The check that makes this actionable: **`styles.css` contains zero stray brand
hex values.** Swap three tokens and the whole prototype re-themes. Asserted by
`verify_phase4.py`.

**Non-affiliation:** two in-frame markers, in the layout template — not a page
banner that survives a crop. Plus a distinct `LIST·proto` wordmark rather than
any reproduction of the real logo.

---

## Every state renders differently

Phase 3 carried forward a requirement: *collapsing the outcomes into "no
suggestion" throws away the design.* All of them are distinct here.

| Outcome | What the user sees |
|---|---|
| `ok` | The assembled list |
| `unserved` | *"I don't have a good list for that yet"* + "I know this occasion, but my list isn't complete enough to be useful" |
| `unresolved` | Same headline, different body — plus **"add it to my list instead"** so a dead end still has an exit |
| `ask_budget` | *"What's your budget for this?"* — asks rather than guessing (3.4) |

And each `suggestion_blocked` reason too:

| Blocked | Rendered as |
|---|---|
| `no_gaps` | *"Looks like you've got everything for this."* — a success |
| `nothing_affordable` | *"Nothing else fits the budget — so nothing is suggested."* |
| `breadth_quota` | *"Holding off — you've had a few suggestions from this aisle already."* |
| `sensitive_leaf_in_cart` / `sensitive_occasion` | **Nothing at all.** §7.2: silence needs no press release, so the absence *is* the design |

That last row is the one most likely to be "helpfully" fixed by a future
change. The list still renders in full; only the suggestion is missing, and
nothing explains why.

---

## Corrections implemented, and proof each fires

| # | Correction | Evidence |
|---|---|---|
| **4.1** | Product provenance and **price** provenance badged **separately** | 3 real products (Amul, Gokul) render `REAL PRODUCT` + `ILLUSTRATIVE PRICE`. A real product never implies a real price |
| **4.2** | Deterministic seed, shown on screen | Same seed → identical slots; 6 distinct sets across 6 seeds |
| **4.3** | Unserved phrases **logged** | 4 phrases captured in `unserved_log` — the only place the product learns what its vocabulary is missing |
| **4.4** | Ghost text + chips, using occasions that **actually resolve** | 8 rotating examples, all verified servable. A ghost example that failed would teach users the box does not work |
| **4.5** | Suggestion is never trivial | `ubiquitous` + a strength floor, both enforced in Phase 3's engine |
| **4.6** | Long names and wide content guarded | Row names ellipsis; the tile strip scrolls **in its own container** — the phone body never scrolls sideways |
| **6.3** | Clear preflight error | `preflight()` names the missing phase, not a 200-line stack trace |
| **§7.2** | Abstains without announcing | 14 items still render; suggestion absent, nothing said |
| **§8.1** | Suggestion is **opt-in** | Verified absent from the list until ticked (0 before → 1 after), and the row records `source='suggestion'` |

---

## Runtime contract

**No Groq call ever happens in a request.** Suggestion copy is read from the
Phase 3 `nudge_copy` cache; a miss falls back to a template. Page loads are free
and instant, exactly as §3 requires.

The embedding model loads once, lazily, on the first `/api/assemble` — so that
one request is slow (~30 s) and every subsequent one is fast. Worth knowing
before demoing it cold.

---

## Two tables §8 did not mention

| Table | Why |
|---|---|
| `unserved_log` | 4.3 — *"the unserved log is a real finding about vocabulary coverage and belongs in the report"* |
| `list_line` | §8.1's list is *"the artifact everything else attaches to."* `source` records how each line arrived, which is what keeps the suggestion visibly opt-in |

---

## A test artifact worth recording

My first determinism check compared seeds 42 and 99 and they produced
**identical** slots — which looked like a stuck seed. Probing six seeds showed
the output genuinely varies; 42 and 99 simply collide.

Same shape as the Phase 3 bug where I tested a Rs 20 budget against a Rs 16
candidate: **the code was right and the test was wrong.** The check now asserts
both properties separately — same seed reproduces, *and* different seeds differ
across a sample — because only asserting the first would pass on a hardcoded
response.

---

## Files

| File | Purpose |
|---|---|
| `app.py` | Flask. Routes, list state, the five outcomes, slots wireframe |
| `schema_phase4.sql` | `unserved_log`, `list_line` |
| `templates/index.html` | The shell — phone frame, both states, in-frame markers |
| `static/design_tokens.css` | §8.3 tokens **with provenance and its limits stated** |
| `static/styles.css` | Components. Zero stray brand hex — asserted |
| `static/app.js` | State, the A→B transition, every outcome and block reason |
| `verify_phase4.py` | 19 checks against Flask's test client |

---

## Next

**Phase 5 — instrumentation.** Everything it needs is already being written:

- `suggestion_log` → adjacency distribution (currently cross-L1 = 4, same-L1 = 2)
- `unserved_log` → vocabulary coverage
- `abstention_log` → deny-list activity

Still outstanding from [TODO.md](../TODO.md): the 251-pair review queue, real
OFF coverage at 2.6%, and the independent resolution test set — that last one is
the honest version of the "100%" figure and remains the most load-bearing gap.
