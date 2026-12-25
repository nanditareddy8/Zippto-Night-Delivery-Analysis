"""Shared look, data loading and chart helpers for every dashboard page."""
import base64
import html
import json
import math
import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
P, OUT = ROOT / "data" / "processed", ROOT / "outputs"

# One palette on every page. NIGHT is also the free-delivery group and losses. DAY is also the control group.
GROUND, PANEL, RULE, INK, SOFT = "#0c0e1b", "#171a2d", "#35384b", "#ffffff", "#b7bccf"
NIGHT, DAY = "#ffb02e", "#7f8cc4"

# Never write "<" inside these rules: Streamlit's sanitiser would silently drop the whole block.
CSS = """<style>
.stApp h1 {font-weight: 500; font-size: clamp(1.8rem, 3.8vw, 2.9rem); line-height: 1.2; letter-spacing: 0; max-width: 20em; padding: 0; text-wrap: balance;}
.stApp h2 {font-weight: 500; font-size: clamp(1.3rem, 2.2vw, 1.7rem); line-height: 1.3; letter-spacing: 0; padding: 2.2rem 0 .2rem; text-wrap: balance;}
.stApp h3 {font-weight: 500; font-size: 1.1rem; padding: .8rem 0 .2rem;}
.block-container {max-width: 1240px; padding: 5.5rem clamp(16px, 4vw, 40px) 5rem;}
.stApp p {max-width: 68ch;}
.lede {color: #b7bccf; font-size: 1.06rem; line-height: 1.55; max-width: 62ch; margin: .4rem 0 .6rem;}
.note {color: #b7bccf; font-weight: 400; font-size: .875rem; line-height: 1.5; max-width: 75ch; margin: .2rem 0;}
[data-testid="stMetricValue"] {font-family: Roboto, sans-serif; font-weight: 300; font-size: clamp(1.7rem, 2.6vw, 2.3rem);}
[data-testid="stMetricLabel"] p {color: #b7bccf; font-size: .875rem;}

[data-testid="stButtonGroup"] [role="toolbar"], [data-testid="stButtonGroup"] [role="radiogroup"] {flex-wrap: wrap; mask-image: none; -webkit-mask-image: none;}
@media (max-width: 700px) {[data-testid="stColumn"]:has(> div [data-testid="stMetric"]) {min-width: calc(50% - 1rem); flex: 1 1 calc(50% - 1rem);}}

/* finger-sized controls */
@media (max-width: 700px), (pointer: coarse) {
  [data-testid="stButtonGroup"] button, [data-testid="stSelectbox"] [role="group"], .stButton button, .stDownloadButton button, #copy-answers {min-height: 44px;}
  :is(.st-key-city, .st-key-group, .st-key-band, .st-key-example) [role="radiogroup"] {gap: 8px;}
  button[aria-label^="Help"] {position: relative;} button[aria-label^="Help"]::after {content: ""; position: absolute; inset: -14px;}
}

/* chart descriptions for screen readers */
.sr {position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap;}
[data-testid="stElementContainer"]:has(.sr) {position: absolute; width: 1px !important; min-width: 0; overflow: hidden;}

/* 24-hour hero chart */
.day {position: relative; height: clamp(380px, 58vh, 560px); margin: 1.4rem 0 2.6rem;}
.day i {position: absolute; width: 3.3%; border-radius: 2px;}
.day i:hover, .day i:focus-visible {filter: brightness(1.18); outline: none; z-index: 3;}
.day i::after {content: attr(data-tip); position: absolute; bottom: calc(100% + 8px); left: 50%; transform: translateX(-50%); padding: .45rem .7rem; background: #171a2d; border: 1px solid #35384b; border-radius: 4px; color: #fff; font: 500 .875rem/1.3 Roboto, sans-serif; white-space: nowrap; pointer-events: none; display: none;}
.day i:hover::after, .day i:focus-visible::after {display: block;}
.day i.l::after {left: 0; transform: none;} .day i.r::after {left: auto; right: 0; transform: none;}
@media (max-width: 700px) {.day i::after {padding: .4rem .5rem; font-size: .8125rem;}}
.day .z0, .day .shut {position: absolute; transform: translateY(-100%); font-size: .8125rem; line-height: 1; color: #b7bccf; padding-bottom: 7px;}
.day .shut {left: 15.8%; width: 9.2%; text-align: center; opacity: .75;}
@media (max-width: 900px) {.day .shut {writing-mode: vertical-rl; display: flex; align-items: center; padding: 0 0 7px;}}
.day .zero {position: absolute; left: 0; right: 0; height: 1px; background: #b7bccf;}
.day .hr {position: absolute; top: 100%; font-size: .8125rem; color: #b7bccf; white-space: nowrap; padding-top: 8px;}
.fig b {display: block; font-family: Roboto, sans-serif; font-weight: 300; letter-spacing: -.04em; line-height: 1; font-variant-numeric: tabular-nums;}
.fig span {display: block; color: #fff; font-size: .95rem; line-height: 1.4; margin-top: .5rem;}
.fig.n {position: absolute; left: 0; top: 0; width: 24%;} .fig.n b {font-size: clamp(2.6rem, 6.4vw, 5.4rem); color: #ffb02e;}
.fig.d {position: absolute; right: 0; bottom: 0; text-align: right;} .fig.d b {font-size: clamp(1.7rem, 3.2vw, 2.7rem); display: inline;} .fig.d span {display: inline; margin-left: .6rem;}
@media (max-width: 700px) {
  .day {height: auto; padding-top: 1px;} .day .plot {position: relative; height: 230px; margin-bottom: 44px;}
  .fig.n, .fig.d {position: static; width: auto; text-align: left; margin-bottom: 1rem;} .fig.n b {font-size: 3.6rem;}
}
@media (min-width: 701px) {.day .plot {position: absolute; inset: 0;}}

/* bars drawn as rows */
.rows {display: grid; gap: 1.1rem; margin: 1rem 0;}
.row .t {display: flex; justify-content: space-between; gap: 1rem; font-size: .95rem; margin-bottom: .4rem;}
.row .t b {font-weight: 500; font-variant-numeric: tabular-nums; text-align: right;}
.row .track {position: relative; height: 16px; background: #20243a; border-radius: 2px;}
.row .fill {position: absolute; inset: 0 auto 0 0; background: #ffb02e; border-radius: 2px;}
.row .mark {position: absolute; top: -5px; bottom: -5px; width: 2px; background: #fff;}

/* the decision */
.call {background: #ffb02e; color: #0c0e1b; padding: clamp(24px, 4vw, 48px); margin: 2.6rem 0 1rem; display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 6fr); gap: clamp(20px, 4vw, 56px);}
.call strong {font-family: 'Playpen Sans', sans-serif; font-weight: 600; font-size: clamp(1.45rem, 2.7vw, 2.1rem); line-height: 1.25;}
.call ul {margin: 0; padding: 0; list-style: none;} .call li {font-weight: 400; padding: .7rem 0; border-top: 1px solid #0c0e1b55; font-size: 1rem; line-height: 1.45; margin: 0;} .call li:first-child {border: 0; padding-top: 0;}
@media (max-width: 700px) {.call {grid-template-columns: minmax(0, 1fr);}}

/* tables */
@property --fade {syntax: '\\3c length>';inherits: false; initial-value: 0px;}
@keyframes edge {from, 90% {--fade: 56px;} to {--fade: 0px;}}
.scroll {overflow-x: auto; margin: .8rem 0 1.2rem; mask-image: linear-gradient(to right, #000 calc(100% - var(--fade)), transparent); animation: edge linear both; animation-timeline: scroll(self inline);}
.scroll :is(th, td):first-child {position: sticky; left: 0; z-index: 1; background: #0c0e1b;}
@media (max-width: 700px) {.scroll :is(th, td):first-child {max-width: 38vw;}}
.scroll table {width: 100%; border-collapse: separate; border-spacing: 0; font-size: .92rem; border: 0; margin: 0;}
.scroll th, .scroll td {border: 0 !important; border-bottom: 1px solid #35384b !important; padding: .6rem .9rem !important; text-align: center; vertical-align: middle;}
.scroll th {color: #b7bccf; font-weight: 500; vertical-align: bottom;}
.scroll .num {text-align: center; font-variant-numeric: tabular-nums; white-space: nowrap;} .scroll .neg {color: #ffb02e;}

.tall {max-height: 460px; overflow-y: auto;} .tall th {position: sticky; top: -1px; z-index: 1; background: #0c0e1b; box-shadow: 0 -4px #0c0e1b;} .tall th:first-child {z-index: 2;}

/* Answers Table */
#copy-answers {min-height: 2.5rem; padding: .25rem .75rem; background: #121527; color: #fff; border: 1px solid #35384b; border-radius: 4px; font: 400 .875rem Roboto, sans-serif; cursor: pointer;}
#copy-answers:hover, #copy-answers:focus-visible {border-color: #ffb02e; color: #ffb02e;} #copy-answers:focus-visible {outline: 2px solid #ffb02e; outline-offset: 3px;}
.answers table {min-width: 1080px;} .answers td:nth-child(2) {width: 18%;} .answers td:nth-child(4) {width: 20%; color: #b7bccf;} .answers td:nth-child(3) {width: 18%; font-variant-numeric: tabular-nums;} .answers td > div {text-align: left; font: .8125rem/1.5 ui-monospace, Consolas, monospace; color: #b7bccf;}
/* one question fills one screen */
[data-testid="stMain"]:has(.deck) {scroll-snap-type: y mandatory; scroll-padding-top: 60px;}
[data-testid="stMain"]:has(.deck) .brand {scroll-snap-align: start; scroll-margin-top: 200px;}
.block-container:has(.deck) {max-width: none; padding-left: 0; padding-right: 0; padding-bottom: 0;}
.block-container:has(.deck) > div > :not(:has(.deck)) {box-sizing: border-box; padding-left: max(clamp(16px, 4vw, 40px), calc(50% - 580px)); padding-right: max(clamp(16px, 4vw, 40px), calc(50% - 580px));}
.slide {--h: calc(100svh - 60px); position: relative; overflow: clip; box-sizing: border-box; min-height: var(--h); display: grid; place-items: center; padding: 28px clamp(20px, 6vw, 90px); scroll-snap-align: start; scroll-snap-stop: always; view-timeline-name: --card; background: radial-gradient(120% 90% at 50% 0%, #232a50, #0f1226 70%);}
.slide.night {background: linear-gradient(180deg, #070916, #141937 70%, #232a55);}
.slide.both {background: linear-gradient(90deg, #080a18 0%, #10142c 34%, #222a55 56%, #3c4884 80%, #4c5a9c 100%);}
.slide .stars, .slide .moon, .slide .sun {display: none;}
.slide.night .stars, .slide.both .stars {display: block; position: absolute; inset: 0; background-image: radial-gradient(2.2px 2.2px at 22px 34px, #fff, transparent), radial-gradient(1.6px 1.6px at 88px 78px, #fff, transparent), radial-gradient(2.2px 2.2px at 146px 22px, #ffdf9e, transparent), radial-gradient(1.6px 1.6px at 190px 120px, #fff, transparent), radial-gradient(1.6px 1.6px at 52px 150px, #fff, transparent); background-size: 220px 180px; mask-image: linear-gradient(180deg, #000, transparent 75%); animation: twinkle 5s ease-in-out infinite alternate;}
.slide.both .stars {right: 50%; mask-image: linear-gradient(90deg, #000 40%, transparent);}
.slide.night .moon, .slide.both .moon, .slide.both .sun {display: block; position: absolute; top: clamp(20px, 6vh, 56px); width: clamp(44px, 9vh, 84px); aspect-ratio: 1; border-radius: 50%;}
.slide .moon {left: clamp(20px, 6vw, 90px); box-shadow: inset -20px -6px 0 0 #ffb02e; transform: rotate(165deg); filter: drop-shadow(0 0 16px #ffb02e88);}
.slide .sun {right: clamp(24px, 6vw, 90px); background: #fff; box-shadow: 0 0 0 12px #ffffff22, 0 0 0 26px #ffffff14, 0 0 70px 14px #ffffff40;}
.slide .in {position: relative; width: 100%; max-width: 860px; text-align: center;}
.slide .no {color: #ffb02e; font-weight: 500; font-size: 1rem;} .slide.both .no {color: #fff;}
.stApp .slide h2 {font-family: 'Playpen Sans', sans-serif; font-size: clamp(1.4rem, min(3.4vw, 5.2vh), 2.5rem); line-height: 1.25; margin: 0 auto; padding: .5rem 0 0; max-width: 22em;}
.slide .shown {margin: clamp(18px, 5vh, 48px) 0 clamp(14px, 4vh, 36px);}
.slide .def {margin: 0 auto; max-width: 62ch; font-weight: 400; font-size: 1rem; line-height: 1.5; color: #dfe3f3;}
.slide summary {display: inline-block; list-style: none; cursor: pointer; margin-top: clamp(12px, 3vh, 26px); padding: .7rem 1.5rem; border-radius: 999px; border: 1px solid #ffb02e; background: #0c0e1b; color: #ffb02e; font-weight: 500; font-size: 1rem; transition: background .15s, color .15s;} .slide summary::-webkit-details-marker {display: none;}
.slide summary:hover {background: #ffb02e; color: #0c0e1b;} .slide :is(summary, .x):focus-visible, .rail button:focus-visible {outline: 2px solid #fff; outline-offset: 3px;}
.slide details[open]::before {content: ""; position: absolute; inset: -100vh -100vw; z-index: 3; background: #05060dcc;}
.slide .sql {position: absolute; z-index: 4; left: 50%; top: 50%; transform: translate(-50%, -50%); box-sizing: border-box; display: flex; flex-direction: column; width: max-content; min-width: min(480px, calc(100vw - 36px)); max-width: min(880px, calc(100vw - 120px)); max-height: calc(var(--h) - 24px); padding: 16px 24px 24px; text-align: left; background: #0c0e1b; border: 1px solid #4a5074; border-radius: 16px; animation: pop .2s ease-out;}
.slide .bar {display: flex; justify-content: space-between; align-items: center; gap: 1rem; padding-bottom: 10px; color: #fff; font-weight: 500; font-size: 1.15rem;}
.slide .x {min-height: 44px; padding: 0 1.1rem; border: 0; border-radius: 999px; background: #20243a; color: #fff; font: 500 1rem Roboto, sans-serif; cursor: pointer;} .slide .x:hover {background: #35384b;}
.slide pre {min-height: 0; margin: 0; padding: 0; background: none; overflow: auto; overscroll-behavior: contain; white-space: pre-wrap; overflow-wrap: break-word; color: #fff; font: 400 1.1rem/1.6 ui-monospace, Consolas, monospace;} .slide pre span {display: block; padding-left: var(--in); text-indent: calc(-1 * var(--in));} .slide pre b {font-weight: 400; color: #ffb02e;}
.slide small {display: block; font-weight: 400; font-size: 1rem; line-height: 1.45; color: #dfe3f3;}

.slide .vs {display: grid; grid-template-columns: 1fr 1fr; row-gap: clamp(12px, 3vh, 28px);}
.slide .big.d {order: 1;} .slide .fly {order: 2; grid-column: 1 / -1;}
.slide .big small {font-size: 1.1rem; color: #ffb02e;} .slide .big.d small {color: #fff;}
.slide .big b, .slide .part b {display: block; font-weight: 300; font-size: clamp(2.3rem, min(8vw, 13vh), 6rem); line-height: 1.05; letter-spacing: -.03em; font-variant-numeric: tabular-nums; white-space: nowrap;}
.slide .fly {display: grid; grid-template-columns: 1fr 1fr; position: relative;} .slide .fly::after {content: ""; position: absolute; left: calc(50% - 1px); top: -7px; bottom: -7px; width: 2px; background: #fff;}
.slide .fly span {display: flex; height: clamp(18px, 4vh, 30px); background: #ffffff1a;} .slide .fly span:first-child {justify-content: flex-end; border-radius: 15px 0 0 15px;} .slide .fly span:last-child {border-radius: 0 15px 15px 0;}
.slide .fly i {display: block;} .slide .fly .n {background: linear-gradient(270deg, #ff8a1f, #ffc766); border-radius: 15px 0 0 15px; transform-origin: right;} .slide .fly .d {background: linear-gradient(90deg, #93a2e6, #e3e8ff); border-radius: 0 15px 15px 0; transform-origin: left;}
.slide .fly .loss {background: repeating-linear-gradient(135deg, #ffb02e 0 7px, #7a4a08 7px 14px);}

.slide .bars {display: grid; grid-template-columns: max-content minmax(0, 1fr) max-content; gap: clamp(8px, 2vh, 18px) 1.1rem; align-items: center; max-width: 760px; margin: 0 auto;}
.slide .lab {text-align: left; font-weight: 400; font-size: 1.05rem;} .slide .bars b {font-weight: 500; font-size: 1.25rem; text-align: right; font-variant-numeric: tabular-nums;}
.slide .track {position: relative; display: block; height: clamp(16px, 3.2vh, 26px); background: #ffffff1a; border-radius: 13px;}
.slide .track i {position: absolute; top: 0; bottom: 0; min-width: 3px; border-radius: 13px; background: linear-gradient(90deg, #8e9ad0, #fff); transform-origin: left;}
.slide .track i.n {background: linear-gradient(90deg, #ff8a1f, #ffc766);} .slide .track i.d {background: linear-gradient(90deg, #5f6cab, #9aa7e0);} .slide .track i.dim {opacity: .5;}
.slide .track:has(u) i {transform-origin: right; border-radius: 13px 0 0 13px;} .slide .track u {position: absolute; top: -5px; bottom: -5px; width: 2px; background: #fff;}
.slide .say {margin: 0 auto clamp(12px, 3vh, 28px); font-weight: 300; font-size: clamp(1.8rem, min(5.4vw, 8vh), 3.6rem); line-height: 1.1;}
.slide .part {max-width: 760px; margin: 0 auto;} .slide .part b {margin-bottom: clamp(12px, 3vh, 28px);} .slide .part small {margin-top: .9rem;}
.slide .dots {display: grid; grid-template-columns: repeat(25, minmax(0, 1fr)); gap: clamp(5px, 1.1vh, 10px); max-width: 620px; margin: 0 auto;} .slide .dots i {aspect-ratio: 1; border-radius: 50%; background: #353c66;} .slide .dots .on {background: #ffb02e; box-shadow: 0 0 10px #ffb02e99;}
@property --p {syntax: '\\3c percentage>'; inherits: false; initial-value: 0%;}
.slide .ringed {display: flex; align-items: center; justify-content: center; gap: clamp(18px, 4vw, 48px);}
.slide .ring {--p: var(--to); flex: none; position: relative; display: grid; place-items: center; width: clamp(130px, min(30vw, 36vh), 290px); aspect-ratio: 1; border-radius: 50%; background: conic-gradient(#ffc766, #ff8a1f var(--p), #353c66 var(--p)); box-shadow: 0 0 60px #ffb02e2e;}
.slide .ring::before {content: ""; position: absolute; inset: 10%; border-radius: 50%; background: #11152e;} .slide .ring b {position: relative; font-weight: 300; font-size: clamp(1.5rem, min(6vw, 7vh), 3.4rem); font-variant-numeric: tabular-nums;}
.slide .words {text-align: left; max-width: 13em; font-weight: 300; font-size: clamp(1.15rem, 2.4vw, 1.8rem); line-height: 1.3;} .slide .words small {margin-top: .7rem;}

/* question numbers down the right side */
.rail {position: fixed; right: 18px; top: calc(50% + 30px); transform: translateY(-50%); z-index: 5; display: grid; gap: 2px; transition: opacity .25s, visibility .25s;} .rail:not(:has([aria-current])) {opacity: 0; visibility: hidden;}
.rail button {width: 30px; height: 30px; padding: 0; border: 0; border-radius: 50%; background: none; color: #fff; font: 400 .875rem Roboto, sans-serif; cursor: pointer;} .rail button:hover {background: #ffffff26;}
.rail [aria-current] {background: #ffb02e !important; color: #0c0e1b; font-weight: 500;}

@keyframes pop {from {opacity: 0;}} @keyframes grow {from {transform: scaleX(0);}} @keyframes fill {from {--p: 0%;}} @keyframes light {from {opacity: .15;}} @keyframes twinkle {to {opacity: .45;}} @keyframes rise {from {opacity: 0; transform: translateY(70px);}}
@media (prefers-reduced-motion: no-preference) {
  @supports (animation-timeline: view()) {
    .slide .in {animation: rise linear backwards; animation-timeline: --card; animation-range: entry 25% entry 85%;}
    .slide :is(.fly, .track) i {animation: grow linear backwards; animation-timeline: --card; animation-range: entry 45% entry 97%;}
    .slide .ring {animation: fill linear backwards; animation-timeline: --card; animation-range: entry 45% entry 97%;}
    .slide .dots .on {animation: light linear backwards; animation-timeline: --card; animation-range: entry 45% entry 97%;}
  }
}
@media (prefers-reduced-motion: reduce) {.slide .sql {animation: none;} .slide .stars {animation: none !important;}}
@media (max-width: 800px) {
  .slide {padding: 24px 30px 24px 18px;} .slide .lab {font-size: .95rem;} .slide .bars {column-gap: .7rem;} .slide .bars b {font-size: 1rem;} .slide .dots {grid-template-columns: repeat(20, minmax(0, 1fr));}
  .slide .moon {box-shadow: inset -12px -4px 0 0 #ffb02e !important;} .slide.night .in, .slide.both .in {padding-top: 80px;} .slide .sql {width: calc(100vw - 36px); max-width: none; padding: 12px 16px 18px;} .slide pre {font-size: .94rem; line-height: 1.5;}
  .slide :is(.moon, .sun) {top: 22px !important; width: 46px !important;} .slide .sun {box-shadow: 0 0 0 7px #ffffff22, 0 0 0 14px #ffffff14 !important;}
  .rail {right: 7px; gap: 9px; pointer-events: none;} .rail button {width: 7px; height: 7px; font-size: 0; background: #ffffff59;} .rail [aria-current] {transform: scale(1.5);}
}
</style>"""


@st.cache_data
def load():
    f = pd.read_parquet(P / "fact_orders.parquet")
    f["order_date"] = pd.to_datetime(f["order_date"])
    return f


@st.cache_data
def table_file(name):
    return pd.read_csv(OUT / f"{name}.csv")


@st.cache_data
def results():
    return json.loads((OUT / "analysis_results.json").read_text())


def rupee(x, d=0):
    """-21.5 -> '-₹21.5'. Every rupee value on the dashboard goes through here. Negative zero is shown as zero."""
    s = f"{abs(x):,.{d}f}"
    return ("-₹" if x < 0 and float(s.replace(",", "")) else "₹") + s


def lakh(x):
    return rupee(x / 1e5, 1) + " lakh"


def unit_of(col):
    """Unit of a result column, judged by its name: '₹', '%', ' min' or '' (a plain count)."""
    c = col.lower()
    if re.search(r"pct|percent|%", c):
        return "%"
    if re.search(r"minutes|_min$", c):
        return " min"
    if re.search(r"^count|rate|share|ratio", c):
        return ""
    return "₹" if re.search(r"gmv|margin|revenue|cost|discount|refund|fee|aov|(^|_)cm(_|$)", c) else ""


def amount(v, unit, d=0):
    """Number with its unit, e.g. -₹1.77, 2.72%, 14.10 min."""
    if v is None or v != v:
        return ""
    return rupee(v, d) if unit == "₹" else f"{v:,.{d}f}{unit}"


def short(v, unit, d=0, trim=False):
    """As amount(), but big rupee values become lakh or crore so they fit on a chart."""
    if unit == "₹" and abs(v) >= 1e5:
        size, word = (1e7, "Cr") if abs(v) >= 1e7 else (1e5, "lakh")
        s = f"{abs(v) / size:.2f}"
        s = s.rstrip("0").rstrip(".") if trim else s
        return f"{'-' if v < 0 else ''}₹{s} {word}"
    return amount(v, unit, d)


def unit_axis(fig, values, unit):
    """Y axis whose labels carry the unit. Plotly's own prefix would print ₹−20 instead of -₹20."""
    values = [v for v in values if v == v]
    lo, hi = min([0, *values]), max([0, *values])
    raw = (hi - lo) / 5 or 1
    size = 10 ** math.floor(math.log10(raw))
    m = next(m for m in (1, 2, 2.5, 5, 10) if m * size >= raw * .999)
    step = m * size
    d = max(0, -math.floor(math.log10(step))) + (1 if m == 2.5 and size <= 1 else 0)
    ticks = [i * step for i in range(math.floor(lo / step) - 1, math.ceil(hi / step) + 2)]
    fig.update_yaxes(tickvals=ticks, ticktext=[short(t, unit, d, trim=True) for t in ticks])
    return fig


BRAND = """<style>
:root {--brand: 104px;}
[data-testid="stTopNav"] {max-width: 1240px; margin: 0 auto; padding: 0 clamp(16px, 4vw, 40px) 0 calc(clamp(16px, 4vw, 40px) - 5px); justify-content: space-between;}
[data-testid="stToolbar"] {padding: 0;}
[data-testid="stTopNavLink"], [data-testid="stTopNavLink"]:hover {background: transparent; padding-inline: 0;}
[data-testid="stTopNavLink"] p {font-size: 1.05rem; font-weight: 400; color: #979db5; transition: color .15s;}
[data-testid="stTopNavLink"]:hover p, [data-testid="stTopNavLink"]:focus-visible p, [data-testid="stTopNavLink"][aria-current="page"] p {color: #fff;}
[data-testid="stTopNavLink"]:focus-visible {outline: 2px solid #ffb02e !important; outline-offset: 3px; border-radius: 4px;}
@media (max-width: 700px), (pointer: coarse) {
  .st-key-phone_nav a {min-height: 44px;}
}
/* below 768px Streamlit hides the top navigation in a side menu, so a bar with a Menu button is drawn here instead */
.st-key-phone_nav {display: none;}
@media (max-width: 767.98px) {
  [data-testid="stSidebar"], [data-testid="stExpandSidebarButton"] {display: none !important;}
  .st-key-phone_nav {display: flex; flex-flow: column nowrap; gap: 0; position: fixed; z-index: 999991; top: 0; left: 0; right: 0; width: 100%; max-height: 100dvh; padding: 0; overflow-y: auto; overscroll-behavior: contain; background: #0c0e1b; border-bottom: 1px solid #35384b;}
  .st-key-phone_nav > * {flex: none; width: 100% !important; margin: 0 !important;}
  .st-key-phone_nav > :not(:first-child) {display: none;}
  .st-key-phone_nav[data-open] {box-shadow: 0 0 0 100vmax #05060dcc;} .st-key-phone_nav[data-open] > * {display: block;} .st-key-phone_nav[data-open] > :not(:first-child) {height: 48px;}
  #menu {display: flex; align-items: center; gap: 12px; height: 55px; padding: 0 16px; border: 0; background: none; color: #ffb02e; font: 500 1.05rem Roboto, sans-serif; cursor: pointer;}
  #menu::before {content: ""; width: 20px; height: 14px; background: linear-gradient(#ffb02e, #ffb02e) top / 100% 2px no-repeat, linear-gradient(#ffb02e, #ffb02e) center / 100% 2px no-repeat, linear-gradient(#ffb02e, #ffb02e) bottom / 100% 2px no-repeat;}
  #menu[aria-expanded="true"]::before {content: "\\2715"; height: auto; background: none; font-size: 1.15rem; line-height: 1; text-align: center;}
  #menu .shut, #menu[aria-expanded="true"] .open {display: none;} #menu[aria-expanded="true"] .shut {display: inline;}
  .st-key-phone_nav a, .st-key-phone_nav a:hover {position: relative; width: 100%; height: 48px; padding: 0 16px; margin: 0; border-radius: 0; background: transparent; border-top: 1px solid #20243a; display: flex; align-items: center; justify-content: flex-start;}
  .st-key-phone_nav a p {font-size: 1.05rem; font-weight: 400; color: #b7bccf;}
  .st-key-phone_nav a:focus-visible, #menu:focus-visible {outline: 2px solid #ffb02e; outline-offset: -4px; border-radius: 4px;}
}
[data-testid="stTopNav"] {background: linear-gradient(#35384b, #35384b) no-repeat bottom / 100% 1px content-box;}
[data-testid="stTopNavLink"] {position: relative;}
[data-testid="stTopNavLink"][aria-current="page"]::after {content: ""; position: absolute; left: 0; right: 0; bottom: -2px; height: 3px; border-radius: 2px; background: #ffb02e;}
.brand {display: flex; align-items: center; gap: 2.4rem; height: var(--brand); margin-bottom: 1.75rem;}
.brand img {height: 100%; width: auto; display: block;}
.brand div {align-self: stretch; display: flex; align-items: center; border-left: 1px solid #35384b; padding-left: 2.4rem; color: #979db5; font-size: clamp(1.15rem, 2.3vw, 1.75rem); line-height: 1.35;}
@media (max-width: 767.98px) {
  :root {--brand: 104px;}
  .brand {display: block;} .brand img {height: 76px;}
  .brand div {display: block; border: 0; padding: 10px 0 0; font-size: .875rem; line-height: 1.3;} .brand br {display: none;}
}
</style><div class="brand"><img alt="Zippto Night Owl" src="data:image/svg+xml;base64,LOGO"><div><span>Internal Analytics &amp;<br> Delivery Experiment Dashboard</span></div></div>"""


def brand():
    """Logo, name and tagline shown above every tab. Also styles the navigation bar."""
    st.html(BRAND.replace("LOGO", base64.b64encode((ROOT / "app" / "assets" / "logo.svg").read_bytes()).decode()))


def phone_nav(pages, current):
    """The navigation bar on phones: a Menu button on the left that lists every tab, with the current one marked."""
    here = f".st-key-phone_nav > :nth-child({pages.index(current) + 2}) a"
    with st.container(key="phone_nav"):
        st.html(f"""<style>{here} {{background: #171a2d !important; box-shadow: inset 3px 0 {NIGHT};}} {here} p {{color: #fff !important; font-weight: 500 !important;}}</style>
<button id="menu" type="button" aria-expanded="false"><span class="open">Menu</span><span class="shut">Close</span></button><script>{{
const nav = () => document.querySelector(".st-key-phone_nav"), button = () => document.getElementById("menu");
const set = (open) => {{
  nav()?.toggleAttribute("data-open", open);
  button()?.setAttribute("aria-expanded", open);
}};
set(false);
if (!window.phoneMenu) {{  // once per visit: the bar is redrawn on every tab, these listeners are not
  window.phoneMenu = true;
  document.addEventListener("click", (e) => {{
    if (e.target.closest("#menu")) set(button().getAttribute("aria-expanded") !== "true");
    else if (!nav()?.contains(e.target) || e.target.closest("a")) set(false);
  }});
  document.addEventListener("keydown", (e) => {{
    if (e.key === "Escape" && nav()?.hasAttribute("data-open")) {{ set(false); button().focus(); }}
  }});
}}
let tries = 0;
const mark = () => {{  // the tabs can arrive after this script
  const tab = document.querySelector("{here}");
  if (!tab || nav().querySelectorAll("a").length !== {len(pages)}) {{ if (++tries !== 100) setTimeout(mark, 50); return; }}
  nav().querySelectorAll("a").forEach((a) => a.removeAttribute("aria-current"));
  tab.setAttribute("aria-current", "page");
}};
mark();
}}</script>""", unsafe_allow_javascript=True)
        for p in pages:
            st.page_link(p, label=p.title)


def skeleton(name):
    """Placeholder that covers the page body until the new tab is ready."""
    return f"""<style>
.sk {{position: fixed; inset: calc(6rem + var(--brand, 104px)) 0 0; z-index: 1000; background: {GROUND}; overflow: hidden;}}
.sk > div {{max-width: 1240px; margin: 0 auto; padding: 1.25rem clamp(16px, 4vw, 40px);}}
.sk p {{display: flex; align-items: center; gap: .7rem; color: {SOFT}; font-size: .95rem; margin: 0 0 1.6rem;}}
.sk p::before {{content: ""; width: 16px; height: 16px; border: 2px solid {RULE}; border-top-color: {NIGHT}; border-radius: 50%; animation: sk-spin .8s linear infinite;}}
.sk b {{display: block; background: {PANEL}; border-radius: 4px; animation: sk-pulse 1.4s ease-in-out infinite;}}
.sk section {{display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 2rem; margin-top: 2rem;}}
@keyframes sk-spin {{to {{transform: rotate(360deg);}}}}
@keyframes sk-pulse {{50% {{opacity: .5;}}}}
@media (prefers-reduced-motion: reduce) {{.sk p::before, .sk b {{animation: none;}}}}
</style><div class="sk" role="status"><div><p>Loading {html.escape(name)}</p>
<b style="height:3rem;width:min(28rem,90%)"></b><b style="height:1.1rem;width:min(38rem,100%);margin-top:1rem"></b>
<section><b style="height:300px"></b><b style="height:300px"></b></section></div></div>"""


def page(title, lede=None):
    st.html(CSS)
    st.title(title, anchor=False)
    if lede:
        st.html(f'<p class="lede">{lede}</p>')


def note(text):
    st.html(f'<p class="note">{text}</p>')


def table(df, fmt=None, tall=False):
    """Plain readable table. fmt maps a column to a function that turns a value into text. tall scrolls inside its own box."""
    fmt = fmt or {}
    num = {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    head = "".join(f'<th class="{"num" if c in num else ""}">{html.escape(str(c))}</th>' for c in df.columns)
    body = ""
    for _, r in df.iterrows():
        body += "<tr>"
        for c in df.columns:
            v = r[c]
            t = "" if v is None or v != v else fmt[c](v) if c in fmt else f"{v:,.0f}" if c in num else str(v)
            body += f'<td class="{"num" if c in num else ""}{" neg" if c in num and v < 0 else ""}">{html.escape(t)}</td>'
        body += "</tr>"
    st.html(f'<div class="scroll{" tall" if tall else ""}"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def rows(items):
    """Horizontal bars. items: (label, value text, fill %, marker % or None, colour)."""
    out = ""
    for label, val, fill, mark, colour in items:
        m = f'<div class="mark" style="left:{min(mark, 100):.1f}%"></div>' if mark is not None else ""
        out += (f'<div class="row"><div class="t"><span>{html.escape(label)}</span><b>{html.escape(val)}</b></div>'
                f'<div class="track"><div class="fill" style="width:{max(0, min(fill, 100)):.1f}%;background:{colour}"></div>{m}</div></div>')
    st.html(f'<div class="rows">{out}</div>')


def trend(name, xs, ys, text):
    """'Night: -₹19.8 in week 9, -₹22.9 in week 16.' for a chart description."""
    xs, ys = list(xs), list(ys)
    return f"{name}: {text(ys[0])} in week {xs[0]}" + (f", {text(ys[-1])} in week {xs[-1]}." if len(xs) > 1 else ".")


def line_labels(fig):
    """Writes each line's name beside it, at the end where the lines are furthest apart, so colour is not needed to tell them apart."""
    end = max((-1, 0), key=lambda i: max(t.y[i] for t in fig.data) - min(t.y[i] for t in fig.data))
    ends = sorted(((t.y[end], t.x[end], t.name) for t in fig.data), reverse=True)
    span = max(0, *(max(t.y) for t in fig.data)) - min(0, *(min(t.y) for t in fig.data))
    for i, (y, x, name) in enumerate(ends):
        close = i > 0 and ends[i - 1][0] - y < .2 * span
        fig.add_annotation(x=x, y=y, text=name, showarrow=False, xanchor="left" if end == 0 else "right", xshift=-8 if end == 0 else 8, yshift=-18 if close else 18,
                           font=dict(color=INK, size=14, family="Roboto, sans-serif"))
    return fig


def show(fig, height=340, ytitle="", xtitle="", legend=False, key=None, alt=""):
    """Draws a chart. alt is a short description that screen readers announce."""
    if alt:
        st.html(f'<p class="sr">{html.escape(alt)}</p>')
    fig.update_layout(
        height=height, margin=dict(l=0, r=8, t=30 if legend else 10, b=0), paper_bgcolor=GROUND, plot_bgcolor=GROUND,
        font=dict(family="Roboto, sans-serif", size=14, color=SOFT), showlegend=legend, bargap=0.28, dragmode=False,
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title_text="", font=dict(color=INK)),
        hoverlabel=dict(bgcolor=PANEL, bordercolor=RULE, font=dict(color=INK, family="Roboto, sans-serif")))
    fig.update_xaxes(title=xtitle, showgrid=False, zeroline=False, linecolor=RULE, automargin=True, fixedrange=True)
    fig.update_yaxes(title=ytitle, gridcolor="#20243a", zerolinecolor=SOFT, zerolinewidth=1, automargin=True, fixedrange=True)
    st.plotly_chart(fig, theme=None, config={"displayModeBar": False}, key=key)


def band(x, lo, hi, name="Likely range"):
    """Shaded interval behind a line."""
    x = list(x)
    return go.Scatter(x=x + x[::-1], y=list(hi) + list(lo)[::-1], fill="toself", mode="lines", fillcolor="rgba(255,176,46,.18)",
                      line=dict(width=0), hoverinfo="skip", name=name)


def kpis(x):
    if x.empty:
        return dict(orders=0, gmv=0.0, aov=0.0, cm=0.0, repeat=0.0, ontime=0.0)
    return dict(orders=len(x), gmv=x.gmv.sum(), aov=x.gmv.mean(), cm=x.contribution_margin.mean(),
                repeat=100 * (x.groupby("customer_id").size() >= 2).mean(), ontime=100 * x.on_time.mean())
