"""The 12 business questions, each with the query that produced it."""
import html
import json
import re

import pandas as pd
import streamlit as st

from ui import ROOT, page, rupee, table_file

page("Answer Table", "Scroll to go through the 12 answers one at a time. Every answer was also counted a second time from the raw file, and all 12 matched. Night is midnight to 4 am IST.")
parts = re.split(r"^-- @q (\S+)\s*$", (ROOT / "sql" / "03_questions.sql").read_text(encoding="utf-8"), flags=re.M)
SQL = {parts[i]: "\n".join(x for x in parts[i + 1].strip().splitlines() if not x.startswith("--")).strip() for i in range(1, len(parts), 2)}
DEF = {parts[i]: re.search(r"^-- Definition: (.+)$", parts[i + 1], flags=re.M)[1] for i in range(1, len(parts), 2)}
A = {i: table_file(f"answer_Q{i}") for i in range(1, 13)}


def nd(i, col, fmt):
    d = A[i].set_index("day_night")[col]
    return [("Night", fmt(d["Night"]), "n"), ("Day", fmt(d["Day"]), "d")]


pct = lambda v: f"{v:.2f}%"
r2 = lambda v: rupee(v, 2)
q7, q8, q12 = A[7].iloc[0], A[8].iloc[0], A[12].set_index("experiment_group")
# each answer is a list of (label, value, colour): n = night or free delivery, d = day or control
ITEMS = [
    ("How many delivered orders are there after cleaning, over all 16 weeks?", [("", f"{A[1].delivered_orders[0]:,}", "")]),
    ("What is net GMV by city, ranked?", [(f"{r.rank}. {r.city}", rupee(r.net_gmv), "") for r in A[2].itertuples(index=False)]),
    ("What share of orders are night orders?", [("", pct(A[3].night_share_pct[0]), "")]),
    ("What is the average order value?", nd(4, "aov_gmv", r2)),
    ("What share arrived on time?", nd(5, "on_time_pct", pct)),
    ("What is the contribution margin per order?", nd(6, "cm_per_order", r2)),
    ("Which city has the most negative margin per night order?", [(q7.city, r2(q7.cm_per_night_order), "")]),
    ("What share of night customers ordered at night 2 or more times?", [("", pct(q8.night_repeat_rate_pct), "")]),
    ("What is the refund rate, as a share of GMV?", nd(9, "refund_rate_pct", pct)),
    ("How many duplicate rows were removed?", [("", f"{A[10].duplicate_rows_removed[0]:,}", "")]),
    ("How many raw rows had UTC timestamps?", [("", f"{A[11].utc_raw_rows[0]:,}", "")]),
    ("How many night orders did each assigned user place?",
     [("Free delivery", f"{q12.night_orders_per_user['free_delivery']:.4f}", "n"), ("Control", f"{q12.night_orders_per_user['control']:.4f}", "d"), ("Lift", f"{q12.lift_pct['free_delivery']:.2f}%", "")]),
]
ROWS = pd.DataFrame([[f"Q{i}", q, "\n".join(f"{label} {value}".strip() for label, value, _ in a), DEF[f"Q{i}"], SQL[f"Q{i}"]] for i, (q, a) in enumerate(ITEMS, 1)],
                    columns=["Q#", "Question", "Answer", "How it is counted", "Query"])


def bars(lines, full=None):
    """One bar per (label, number, text, colour), all on one scale from zero. Losses run left of the zero line."""
    lo = min(0, *(v for _, v, _, _ in lines))
    hi = full or max(0, *(v for _, v, _, _ in lines))
    at = lambda v: 100 * (v - lo) / (hi - lo)
    zero = f'<u style="left:{at(0):.2f}%"></u>' if lo < 0 else ""
    return '<div class="bars">' + "".join(
        f'<span class="lab">{label}</span><span class="track"><i class="{tone}" style="left:{at(min(v, 0)):.2f}%;width:{at(max(v, 0)) - at(min(v, 0)):.2f}%"></i>{zero}</span><b>{text}</b>'
        for label, v, text, tone in lines) + "</div>"


def part(text, share, caption):
    """One big figure over a bar showing how much of the whole it is."""
    return f'<div class="part"><b>{text}</b><span class="track"><i style="left:0;width:{100 * share:.2f}%"></i></span><small>{caption}</small></div>'


def ring(text, share, unit, caption):
    """A percentage as a ring, with the plain-words version beside it."""
    return (f'<div class="ringed"><span class="ring" style="--to:{100 * share:.2f}%"><b>{text}</b></span>'
            f'<span class="words">About {100 * share:.0f} in every 100 {unit}<small>{caption}</small></span></div>')


def dots(text, share, caption):
    """100 dots, one for each 1% of the raw rows."""
    lit = round(100 * share)
    return (f'<div class="part"><b>{text}</b><span class="dots">' + '<i class="on"></i>' * lit + "<i></i>" * (100 - lit)
            + f"</span><small>About {lit} in every 100 raw rows. {caption}</small></div>")


def versus(i, full=None):
    """Night grows left from the middle and day grows right, on one scale. A loss is striped."""
    d = A[i].set_index("day_night")[NIGHT_DAY[i]]
    top = full or d.abs().max()
    side = lambda k, tone: f'<i class="{tone}{" loss" if d[k] < 0 else ""}" style="width:{100 * abs(d[k]) / top:.2f}%"></i>'
    (_, night, _), (_, day, _) = ITEMS[i - 1][1]
    return (f'<div class="vs"><span class="big n"><small>Night</small><b>{night}</b></span><span class="fly"><span>{side("Night", "n")}</span><span>{side("Day", "d")}</span></span>'
            f'<span class="big d"><small>Day</small><b>{day}</b></span></div>')


raw, q3 = int(table_file("dq_raw_row_count").raw_rows[0]), A[3].iloc[0]
NIGHT_DAY = {6: "cm_per_order", 4: "aov_gmv", 5: "on_time_pct", 9: "refund_rate_pct"}
SHOWN = {
    **{i: versus(i, 100 if i == 5 else None) for i in NIGHT_DAY},
    1: part(f"{A[1].delivered_orders[0]:,}", A[1].delivered_orders[0] / raw, f"from {raw:,} raw rows"),
    2: bars([(r.city, r.net_gmv, rupee(r.net_gmv), "") for r in A[2].itertuples()]),
    3: ring(pct(q3.night_share_pct), q3.night_share_pct / 100, "orders", f"{q3.night_orders:,.0f} of {q3.orders_since_launch:,.0f}"),
    7: f'<p class="say">{q7.city}, at {r2(q7.cm_per_night_order)}</p>' + bars([(r.city, r.cm_per_night_order, r2(r.cm_per_night_order), "n" if r.city == q7.city else "n dim") for r in A[7].itertuples()]),
    8: ring(pct(q8.night_repeat_rate_pct), q8.night_repeat_rate_pct / 100, "night customers", f"{q8.repeat_customers:,.0f} of {q8.night_customers:,.0f}"),
    10: dots(f"{A[10].duplicate_rows_removed[0]:,}", A[10].duplicate_rows_removed[0] / raw, f"{raw:,} in total."),
    11: dots(f"{A[11].utc_raw_rows[0]:,}", A[11].utc_raw_rows[0] / raw, f"{raw:,} in total."),
    12: f'<p class="say">Lift {q12.lift_pct["free_delivery"]:.2f}%</p>' + bars([(label, q12.night_orders_per_user[g], f"{q12.night_orders_per_user[g]:.4f}", tone) for label, g, tone in (("Free delivery", "free_delivery", "n"), ("Control", "control", "d"))]),
}
SKY = {**{i: "both" for i in NIGHT_DAY}, 3: "night", 7: "night", 8: "night", 12: "night"}


def sql_html(sql):
    """The query with its SQL words in amber. A long line wraps to just inside its own indent."""
    line = lambda s: f'<span style="--in:{len(s) - len(s.lstrip()) + 2}ch">' + re.sub(r"\b[A-Z]{2,}\b", r"<b>\g<0></b>", html.escape(s)) + "</span>"
    return "".join(map(line, sql.splitlines()))


def slide(i):
    """One question, its answer, how it was counted and its query, filling one screen."""
    return (f'<section class="slide {SKY.get(i, "plain")}"><span class="stars"></span><span class="moon"></span><span class="sun"></span><div class="in">'
            f'<div class="no">Question {i} of 12, {"all 16 weeks" if i in (1, 10, 11) else "since launch on 28 September"}</div><h2>{ITEMS[i - 1][0]}</h2><div class="shown">{SHOWN[i]}</div>'
            f'<p class="def">{html.escape(DEF[f"Q{i}"])}</p><details><summary>Show query</summary><div class="sql" role="dialog" aria-label="Query for question {i}"><div class="bar">Query for question {i}<button type="button" class="x">Close</button></div>'
            f'<pre>{sql_html(SQL[f"Q{i}"])}</pre></div></details></div></section>')


# One small scroll moves one question. Touch screens use the browser's own snapping, set in ui.py.
DECK_JS = """<script>{
window.__deck?.abort();
const stop = window.__deck = new AbortController(), on = {signal: stop.signal};
const main = document.querySelector('[data-testid="stMain"]'), slides = [...document.querySelectorAll(".slide")], dots = [...document.querySelectorAll(".rail button")];
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let at = -1, busy = 0, last = 0, size = 0, sum = 0;
const popped = () => document.querySelector(".slide details[open]");
const shut = back => {const d = popped(); if (d) {d.open = false; if (back) d.querySelector("summary").focus({preventScroll: true});}};
document.querySelectorAll(".slide details").forEach(d => d.addEventListener("toggle", () => {if (d.open) d.querySelector(".x").focus({preventScroll: true});}, on));
document.addEventListener("click", e => {if (popped() && (e.target.closest?.(".x") || !e.target.closest?.(".sql, summary"))) shut(true);}, on);
const mark = i => {if (i !== at) shut(false); at = i; dots.forEach((d, k) => k === i ? d.setAttribute("aria-current", "true") : d.removeAttribute("aria-current"));};
const go = i => {
  if (i >= slides.length) return;
  busy = performance.now() + 700; mark(Math.max(i, -1));
  const top = i >= 0 ? main.scrollTop + slides[i].getBoundingClientRect().top - main.getBoundingClientRect().top - 60 : 0;
  main.scrollTo({top, behavior: calm ? "auto" : "smooth"});
};
const see = new IntersectionObserver(seen => {
  if (busy > performance.now()) return;
  const hit = seen.find(e => e.isIntersecting);
  if (hit) mark(slides.indexOf(hit.target)); else if (main.scrollTop + main.clientHeight / 2 === Math.min(main.scrollTop + main.clientHeight / 2, slides[0].offsetTop + slides[0].closest('[data-testid="stElementContainer"]').offsetTop)) mark(-1);
}, {root: main, rootMargin: "-50% 0px -50% 0px"});
slides.forEach(s => see.observe(s)); stop.signal.addEventListener("abort", () => see.disconnect());
dots.forEach((d, i) => d.addEventListener("click", () => go(i), on));
/* on a small screen a slide can be taller than the screen: scroll inside it first */
const inside = down => {
  if (at === -1) return false;
  const r = slides[at].getBoundingClientRect(), v = main.getBoundingClientRect();
  return down ? r.bottom > v.bottom + 4 : v.top + 56 > r.top;
};
main.addEventListener("wheel", e => {
  if (!slides[0].isConnected) return stop.abort();
  const down = e.deltaY > 0, box = e.target.closest?.("pre");
  if (e.ctrlKey || !e.deltaY || (box && (down ? box.scrollHeight - box.clientHeight - 2 > box.scrollTop : box.scrollTop > 0))) return;
  if (popped()) return e.preventDefault();
  const now = performance.now(), step = Math.abs(e.deltaY), stream = 180 > now - last, fading = stream && (size > step || 8 > step);
  last = now; size = step;
  if (busy > now) return e.preventDefault();
  if (inside(down) || (down ? at === slides.length - 1 : at === -1)) return;
  e.preventDefault();
  if (fading) return;
  sum = stream ? sum + step : step;
  if (sum > 15) {sum = 0; go(at + (down ? 1 : -1));}
}, {passive: false, ...on});
document.addEventListener("keydown", e => {
  if (!slides[0].isConnected) return stop.abort();
  if (popped()) {if (e.key === "Escape") shut(true); return;}
  const way = {ArrowDown: 1, PageDown: 1, ArrowUp: -1, PageUp: -1}[e.key];
  if (!way || e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.("input, textarea, select, pre, [role=radiogroup]") || inside(way === 1)) return;
  e.preventDefault();
  if (performance.now() > busy) go(at + way);
}, on);
}</script>"""


def table_html(cell, code):
    """The same table for the page and for the clipboard, with different styling."""
    head = "".join(f'<th style="{cell}">{c}</th>' for c in ROWS)
    body = "".join("<tr>" + "".join(
        f'<td style="{cell}">' + (f'<div style="{code}">{html.escape(v)}</div>' if c == "Query" else html.escape(v)).replace("\n", "<br>").replace("  ", "&nbsp; ") + "</td>"
        for c, v in r.items()) + "</tr>" for _, r in ROWS.iterrows())
    return f'<table style="border-collapse:collapse"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def copy_button():
    """Copies a bordered black-on-white table for a doc, and tab-separated text for a spreadsheet."""
    rich = table_html("border:1px solid #999;padding:6px;text-align:left;vertical-align:top;color:#000", "font-family:monospace;font-size:9pt")
    plain = ROWS.replace(r"\s*\n\s*", " ", regex=True).to_csv(sep="\t", index=False)
    data = json.dumps({"rich": rich, "plain": plain}).replace("<", "\\u003c")
    st.html(f"""<button id="copy-answers" type="button">Copy table</button>
<script>{{
const b = document.getElementById("copy-answers"), d = {data};
b.onclick = async () => {{
  let ok = true;
  try {{
    await navigator.clipboard.write([new ClipboardItem({{"text/html": new Blob([d.rich], {{type: "text/html"}}), "text/plain": new Blob([d.plain], {{type: "text/plain"}})}})]);
  }} catch (e) {{
    const put = ev => {{ev.preventDefault(); ev.clipboardData.setData("text/html", d.rich); ev.clipboardData.setData("text/plain", d.plain);}};
    document.addEventListener("copy", put);
    ok = document.execCommand("copy");
    document.removeEventListener("copy", put);
  }}
  b.textContent = ok ? "Copied" : "Copy failed. Use the CSV";
  setTimeout(() => {{b.textContent = "Copy table";}}, 2500);
}};
}}</script>""", unsafe_allow_javascript=True, width="content")


def flip():
    st.session_state.as_table = not st.session_state.get("as_table", False)


as_table = st.session_state.get("as_table", False)
with st.container(horizontal=True):
    st.button("Back to answers" if as_table else "Copy / view with queries", on_click=flip, key="flip")
    if as_table:
        copy_button()
    st.download_button("Download CSV", ROWS.to_csv(index=False).encode("utf-8-sig"), "zippto_answers.csv", "text/csv", on_click="ignore", key="csv")

if as_table:
    st.html(f'<div class="scroll answers">{table_html("", "")}</div>')
else:
    st.html('<div class="deck">' + "".join(map(slide, range(1, 13))) + '</div><nav class="rail" aria-label="Questions">'
            + "".join(f'<button type="button" aria-label="Go to question {i}">{i}</button>' for i in range(1, 13)) + "</nav>" + DECK_JS, unsafe_allow_javascript=True)
