# Design brief — prompt for a fresh Claude session

Everything below the line is self-contained. Paste it into a new Claude conversation that has no context on this project.

**Before pasting, replace the two bracketed placeholders in §3** with observed values from the live Blinkit app, or leave them and let the designer use the stated fallback.

---

## THE PROMPT — copy from here

You are a senior product designer. I need mockups and design directions for a mobile feature concept. Read the whole brief before producing anything.

### 1. What the product is

An Indian quick-commerce app — groceries and household goods delivered in about ten minutes. Mobile-first. Users open it, order milk and snacks, and close it. Average session is under two minutes.

The app also sells personal care, beauty, medicines, baby care, pet supplies, electronics accessories and kitchen goods. Almost nobody buys those.

### 2. The problem I am solving, and the insight behind it

Research on real customers found:

- **81% of surveyed users buy from two or fewer of eight product categories.** For most, the entire relationship with the app is one aisle wide — snacks, and nothing else.
- When asked what they typically order, users almost never name a category. They either say *"groceries"* (the whole trip) or they name specific products: *"milk, coffee, chips, chocolate"*, *"batteries, women care"*, *"popcorn, diet coke, kitkat, maggi"*. **Category names are the company's vocabulary, not the customer's.**
- The barrier is **not** that customers distrust the app or find it expensive. It is that they never *encounter* the thing they'd want. There are around a thousand product types and the home feed shows about twenty, all of them things you already buy.

**So the design problem is attention, not persuasion.** The user does not need convincing. They need to see the right thing at the moment it is relevant.

### 3. The design language

Match the visual language of Blinkit, the real Indian quick-commerce app.

- If you can inspect the live app or website, derive the palette, type scale, corner radii, spacing rhythm, button shapes and tile proportions from observation.
- If you cannot, work in the same family: a **bright, high-contrast, high-saturation** consumer palette with a single dominant brand colour doing most of the work; dense product grids; a prominent, always-visible delivery-time promise; chunky rounded components; compact type. Then flag every value you invented so it can be replaced with an observed one.
- `[BRAND_PRIMARY: ________]` `[BRAND_SECONDARY: ________]`

**Do not reproduce the Blinkit logo or wordmark.** Use a neutral placeholder mark. This is a concept prototype and must never read as an official product.

### 4. What to design

Two surfaces that share one underlying list.

#### Surface A — a home-screen widget

Rendered inside a phone frame, sitting on a mock Android home screen among other app icons.

The widget is a **running list you write into** — like a notes widget, but every line resolves to something buyable in one tap. This is the whole point: it captures a need at the moment the user thinks of it, *before* they decide which app to open.

Three states:

1. **Populated** — three or four handwritten lines ("milk", "dish soap", "kothmir"), plus one **suggested** line that is visually distinct and **unticked**
2. **Empty / first run** — must teach what the widget is for without a tutorial
3. **Reminder fired** — a line the user asked to be reminded about, surfacing at the time they chose

The home screen needs **generic** competing shopping app icons ("Marketplace", "Store") — never real competitor logos. The competing choice must be visible on screen, because the widget's entire argument is that it fires before that choice gets made.

#### Surface B — the in-app interface

1. **Input box, empty state.** One box that accepts either a product name *or* a description of a situation. Rotating ghost text teaches this: *"try: what do I need for rajma?"* — because nobody types a sentence into a search box on faith.
2. **Item typed.** "kothmir" resolves to a real product line. Show the resolution.
3. **The list.** Persistent, editable, a mix of typed lines and resolved products.
4. **Occasion result.** User types *"birthday party, ₹1500"*. Returns an assembled list showing **what they already buy (ticked)** and **what's missing (unticked)**, with a running total against the budget.
5. **The gap suggestion — design this one most carefully.** See §5.
6. **Product tile.** Name, brand, pack size, price, image — plus a small **REAL / ILLUSTRATIVE** provenance badge (some catalogue data is real, some is placeholder, and the UI must never blur them).
7. **Unserved state.** *"I don't have a good list for that yet."* An honest dead end, designed to feel deliberate rather than broken.
8. **Two ordering options** on a list line — **"Remind me"** (free) and **"Schedule delivery"** (prepaid, guaranteed in stock). Same visual weight; the user picks their own level of commitment.

### 5. The single most important interaction

When the system spots something the user's stated goal needs but they have never bought, it surfaces **exactly one item**.

Non-negotiable rules:

- **One line. Not a carousel, not a strip, not a "you may also like" rail.** Rails are invisible; users have trained themselves past them.
- **Marked as a suggestion and left unticked.** The user opts in. Nothing is ever silently added.
- **It carries a reason** — *"most birthday lists include this"*, *"you've not tried this"*. A suggestion without a reason is an ad.
- **It appears rarely** — roughly one order in five. Frequency is what kills these; rarity is what makes them readable.

The emotional target is *"oh — good catch"*, not *"they're selling to me."* Closer to a helpful colleague noticing you forgot something than to a recommendation engine.

### 6. Hard constraints

- **Mobile only.** No desktop layout. Render inside a phone frame on a page.
- **A small, non-dismissible marker inside the frame:** *"Concept prototype — not affiliated with Blinkit."* Part of the layout, not a page banner that can be cropped out of a screenshot.
- **Provenance badges must stay legible.** If a badge looks wrong against the palette, restyle it. Never remove it.
- **No dark patterns.** No fake urgency, no pre-ticked boxes, no countdown timers, no obscured totals.
- **Sensitive categories are handled by silence.** If a cart contains medicines or personal-health items, the system shows *no* suggestion at all — and says nothing about why. Design the absence, not an explanation.

### 7. What to produce

1. **Two or three distinct design directions** for the widget and the gap-suggestion moment — the two components everything else hangs off. Show real alternatives, not palette swaps.
2. Then, for the direction you recommend, **the full screen set** from §4.
3. **A short rationale** for your recommendation — what it trades away, and why that trade is right.

**Format:** self-contained HTML with inline CSS, one file, no external dependencies or CDN links. It should render standalone in a browser. Put design tokens in CSS custom properties at the top so they can be swapped in one place.

### 8. What "good" looks like

- Someone glancing at the widget understands it is a list they can write in — no label needed
- The gap suggestion reads as helpful before it reads as commercial
- The occasion result makes the budget constraint feel like a service rather than a limit
- Every screen would still look right if you replaced the placeholder brand colour with a different one — the structure carries the design, not the colour
- Nothing on any screen could be mistaken for a shipped feature of a real company

Ask me anything that would change your approach before you start.

## THE PROMPT — copy to here
