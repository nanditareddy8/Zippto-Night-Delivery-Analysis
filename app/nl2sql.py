"""'Ask the data': turn a plain-English question into DuckDB SQL over fact_orders.

A fixed set of rules, no API key. Each phrase that is understood is crossed off the question.
If any word is left over, the question is refused, because a wrong answer that looks right is worse than none.
"""
import re


class NotUnderstood(ValueError):
    """The question cannot be answered faithfully. The message says why, in plain words."""


CM = ("cm_per_order", "round(avg(contribution_margin), 2)", "margin per order")
TOTAL = ("total_cm", "round(sum(contribution_margin), 0)", "total margin")
ORDERS = ("orders", "count(*)", "orders")
REPEAT = ("repeat_rate_pct", "round(100.0 * avg((n >= 2)::INT), 2)", "repeat rate")
METRICS = [  # (pattern, [(column, SQL, words)]), longest phrases first
    (r"repeat (customer |order |purchase )?rate|repeat customers", [REPEAT]),
    (r"(share|percentage|percent|%) of (all )?(the )?orders (\| )?(that |which )?(are |is )?(placed )?(at )?night( orders)?|night (order )?share|share of night orders",
     [("night_share_pct", "round(100.0 * avg(is_night::INT), 2)", "share of orders placed at night")]),
    (r"net gmv|gmv (after|minus|less) refunds", [("net_gmv", "round(sum(gmv - refund_amount), 2)", "net GMV")]),
    (r"refund rate|refund (%|percent|percentage)", [("refund_rate_pct", "round(100.0 * sum(refund_amount) / sum(gmv), 2)", "refund rate")]),
    (r"refunded gmv|refund amount|refunds?|refunded", [("refunded_gmv", "round(sum(refund_amount), 2)", "refunded GMV")]),
    (r"aov|average order value|average order|(average|avg|mean) gmv|gmv per order|(average )?basket( size| value)?", [("aov", "round(avg(gmv), 2)", "average order value")]),
    (r"(total|overall) (contribution )?margin|total (profit|loss)|profit", [TOTAL]),
    (r"(average )?(contribution )?margin( per order)?|profit per order", [CM]),
    (r"(lose|loses|losing|lost|loss|losses|make|makes|making|earn|earns)( the)?( most| least)?( money)?", [CM, TOTAL]),
    (r"on[- ]time( %| percent| percentage| rate)?", [("on_time_pct", "round(100.0 * avg(on_time::INT), 2)", "on-time %")]),
    (r"late( orders| deliveries)?( %| percent| percentage| rate)|late", [("late_pct", "round(100.0 - 100.0 * avg(on_time::INT), 2)", "late %")]),
    (r"(average )?(delivery time|delivered minutes|delivery minutes)", [("avg_delivered_min", "round(avg(delivered_minutes), 2)", "average delivery time")]),
    (r"average discount|discount per order", [("avg_discount", "round(avg(discount), 2)", "discount per order")]),
    (r"(total )?discounts?", [("discount_total", "round(sum(discount), 0)", "total discount")]),
    (r"orders per (user|customer)", [("orders_per_ordering_customer", "round(count(*) / count(DISTINCT customer_id), 3)", "orders per customer who ordered")]),
    (r"(total )?net revenue|(total )?revenue", [("net_revenue", "round(sum(net_revenue), 0)", "net revenue")]),
    (r"(total )?gmv|sales", [("gmv", "round(sum(gmv), 0)", "GMV")]),
    (r"(how many|number of) riders", [("riders", "count(DISTINCT rider_id)", "riders with an order")]),
    (r"(how many|number of) stores", [("stores", "count(DISTINCT store_id)", "stores with an order")]),
    (r"(how many |number of |unique )?(customers|users)", [("customers", "count(DISTINCT customer_id)", "customers who ordered")]),
    (r"(how many |number of |total |delivered )*(orders|deliveries)", [ORDERS]),
]
HIGH_IS_BAD = {"refund_rate_pct", "refunded_gmv", "late_pct", "avg_delivered_min"}
DIM = {  # word -> (column, words)
    r"cit(y|ies)": ("city", "city"), r"stores?": ("store_id", "store"), r"(hour bands?|times? of day)": ("hour_band", "time of day"), r"hours?": ("hour", "hour"),
    r"weeks?": ("week", "week"), r"(days? of (the )?week|weekdays?)": ("dayname(order_date)", "day of the week"), r"(dates?|days?)": ("order_date", "date"),
    r"(experiment )?groups?|experiments?": ("experiment_group", "experiment group"), r"promo( codes?)?": ("promo_code", "promo code"), r"source( systems?)?": ("source_system", "source system"),
}
CITIES = {r"bengaluru|bangalore|blr": "Bengaluru", r"mumbai|bombay": "Mumbai", r"gurugram|gurgaon": "Gurugram", r"hyderabad|hyd": "Hyderabad"}
BANDS = {"morning": "2 Morning 06-11", "afternoon": "3 Afternoon 11-16", "evening": "4 Evening 16-22"}
FILLER = set("""a an the of for in at on to is are was were do does did we you i our us what what's whats which how many much show me give tell please can and with from
have has had there their it its be been per number total placed made ordered order each value all only just compare compared between during was got get""".split())
HELP = "Try orders, GMV, margin, average order, on-time %, refund rate or repeat rate, by city, store, hour, week or experiment group."


def to_sql(question: str):
    """Returns (sql, plain description). Raises NotUnderstood when any part of the question has no match."""
    q = " " + re.sub(r"\s+", " ", re.sub(r"[?!,.;:\"()]", " ", question.lower())) + " "

    def take(pattern):
        """Finds a phrase and crosses it off."""
        nonlocal q
        m = re.search(rf"(?<![\w%])(?:{pattern})(?![\w%])", q)
        if m:
            q = re.sub(r"\s+", " ", q[:m.start()] + " | " + q[m.end():])
        return m

    if take(r"per store( per |[- ])nights?"):
        raise NotUnderstood("Orders per store each night is on the Summary and Forecast pages. " + HELP)
    where, said, dims = [], [], []

    # period
    if take(r"(since|after|post)[- ]?(the )?launch"): where.append("since_launch"); said.append("since launch")
    elif take(r"(before|pre)[- ]?(the )?launch"): where.append("NOT since_launch"); said.append("before launch")
    a, b = None, None
    if m := take(r"(?:from |between )?weeks? (\d+) ?(?:to|-|–|until|through|and) ?(?:week )?(\d+)"): a, b = int(m[1]), int(m[2])
    elif m := take(r"(?:in )?(?:the )?(?:last|latest|past) (\d+) weeks"): a, b = 17 - int(m[1]), 16
    elif take(r"(?:in )?(?:the )?(?:last|latest|most recent) week"): a = b = 16
    elif m := take(r"week (\d+)"): a = b = int(m[1])
    if a is not None:
        if not 1 <= a <= b <= 16:
            raise NotUnderstood("The data covers weeks 1 to 16. Please pick weeks inside that range.")
        where.append(f"week = {a}" if a == b else f"week BETWEEN {a} AND {b}")
        said.append(f"week {a}" if a == b else f"weeks {a} to {b}")
    elif not said:
        take(r"(all|over|across) (all )?(the )?(16 )?weeks")

    # comparisons that name both sides
    if take(r"(by |per )?(night|day)(time)?( orders)? (vs|versus|and|or|against|compared to|compared with) (night|day)(time)?"): dims.append(("day_night", "night and day"))
    if take(r"(free[- ]delivery|control)( group)? (vs|versus|and|or|against|compared to|compared with) (the )?(free[- ]delivery|control)( group)?"): dims.append(DIM[r"(experiment )?groups?|experiments?"])

    # one side only
    if take(r"(the )?free[- ]delivery( group| users| customers)?|treatment( group)?"): where.append("experiment_group = 'free_delivery'"); said.append("free-delivery group")
    elif take(r"(the )?control( group| users| customers)?"): where.append("experiment_group = 'control'"); said.append("control group")
    if take(r"without (a )?promo( codes?)?"): where.append("promo_code IS NULL"); said.append("without a promo code")
    elif take(r"with (a )?promo( codes?)?"): where.append("promo_code IS NOT NULL"); said.append("with a promo code")

    # ranking: "top 3 stores", "which city loses the most"
    limit, rank = None, None
    if m := take(r"(?:the )?(top|best|bottom|worst) (\d+)"): rank, limit = m[1], int(m[2])
    loses = bool(re.search(r"\b(lose|loses|losing|lost|loss|losses)\b", q))

    # what to group by: "by city", "each week", "which store"
    words = "|".join(DIM)
    joined = rf"(?:split by|grouped by|by|per|for each|in each|each|every|across|which|what|\||and)( the| all| experiment)? ({words})"
    if take(r"trend|over time|week by week|weekly"): dims.append(DIM[r"weeks?"])
    if take(r"day by day|daily"): dims.append(DIM[r"(dates?|days?)"])
    q = re.sub(r"\b(orders|margin|gmv|revenue|discount|profit) per (order|user|customer)", lambda m: m[0].replace(" ", "~"), q)  # a measure, not a grouping
    q = q.replace("~", " ")
    while m := next((m for m in re.finditer(rf"(?<!\w)(?:{joined})(?!\w)", q) if limit or not m[0].startswith("|")), None):
        word = m[2]
        dim = next(v for k, v in DIM.items() if re.fullmatch(k, word))
        if dim not in dims: dims.append(dim)
        q = re.sub(r"\s+", " ", q[:m.start()] + " | " + q[m.end():])

    # measures
    found = []
    for pattern, cols in METRICS:
        while m := take(pattern):
            found += [(m.start(), c) for c in cols]
            if re.search(r"\bmost\b", m[0]): rank = rank or ("bottom" if loses else "top")
            if re.search(r"\bleast\b", m[0]): rank = rank or ("top" if loses else "bottom")
            if "night" in m[0] and "share" not in m[0]: where.append("is_night")
    metrics = list(dict.fromkeys(c for _, c in sorted(found, key=lambda x: x[0])))
    if not metrics:
        raise NotUnderstood("I could not find anything to measure in that question. " + HELP)
    if REPEAT in metrics and len(metrics) > 1:
        metrics = [m for m in metrics if m != ORDERS]
        if len(metrics) > 1:
            raise NotUnderstood("Please ask about repeat rate on its own.")

    if m := take(r"(the )?(most negative|most|highest|biggest|largest|best|top|least|lowest|smallest|fewest|worst|bottom)"):
        word = m[2]
        rank = rank or {"most": "top", "highest": "top", "biggest": "top", "largest": "top", "most negative": "bottom", "least": "bottom", "lowest": "bottom",
                        "smallest": "bottom", "fewest": "bottom"}.get(word, word)
    elif loses:
        rank = rank or "bottom"
    if rank and not dims:
        raise NotUnderstood("Tell me what to rank, for example the top 3 stores or which city.")

    # filters left in the question
    cities = [c for k, c in CITIES.items() if take(k)]
    while any(take(k) for k in CITIES): pass
    if cities:
        where.append("city IN (" + ", ".join(f"'{c}'" for c in sorted(cities)) + ")"); said.append(" and ".join(sorted(cities)))
        if len(cities) > 1 and DIM[r"cit(y|ies)"] not in dims: dims.append(DIM[r"cit(y|ies)"])
    for word, band in BANDS.items():
        if take(rf"(?:in the |{word} )?{word}s?"):
            where.append(f"hour_band = '{band}'"); said.append(word)
    grouped = [d[0] for d in dims]
    if take(r"(at )?(mid)?nights?(time)?"):
        if "day_night" not in grouped: where.append("is_night"); said.append("night orders only")
    if take(r"(by |in the |during the )?day(time)?"):
        if "day_night" not in grouped: where.append("NOT is_night"); said.append("day orders only")

    left = [w for w in re.findall(r"[^\s|]+", q) if w not in FILLER and not (rank and w in ("by", "ranked"))]
    if left:
        raise NotUnderstood("I did not understand " + ", ".join(f"“{w}”" for w in dict.fromkeys(left)) + ", so I will not guess. " + HELP)

    where = list(dict.fromkeys(where))
    cond = ("\nWHERE " + " AND ".join(where)) if where else ""
    names = [d[0] if "(" not in d[0] else "dayname(order_date) AS weekday" for d in dims]
    out = [n.split(" AS ")[-1] for n in names]
    if REPEAT in metrics:
        inner = f"SELECT {', '.join(names + ['customer_id', 'count(*) AS n'])}\n      FROM fact_orders" + cond.replace("\n", "\n      ") + "\n      GROUP BY ALL"
        sql = f"SELECT {', '.join(out + [REPEAT[1] + ' AS ' + REPEAT[0]])}\nFROM ({inner})"
    else:
        sql = "SELECT " + ", ".join(names + [f"{m[1]} AS {m[0]}" for m in metrics]) + "\nFROM fact_orders" + cond
    if dims:
        sql += "\nGROUP BY ALL\nORDER BY "
        if rank:
            high = rank == "top" or (rank == "worst") == (metrics[0][0] in HIGH_IS_BAD) and rank in ("best", "worst")
            exact = re.sub(r"^round\((.*), \d\)$", r"\1", metrics[0][1])  # rank on the unrounded value, so 1.970 and 1.969 are not a tie
            sql += exact + (" DESC" if high else "") + ", 1"
        else:
            sql += ", ".join(str(i + 1) for i in range(len(dims)))
        if limit: sql += f"\nLIMIT {limit}"
    if a is None and not {"since launch", "before launch"} & set(said):
        said.append("all 16 weeks")
    text = " and ".join(m[2] for m in metrics)
    if dims: text += " by " + " and ".join(d[1] for d in dims)
    return sql, text[:1].upper() + text[1:] + ". " + (", ".join(said))[:1].upper() + ", ".join(said)[1:] + "."
