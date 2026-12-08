"""How bids are evaluated. Pure functions (no database), so the rules are easy to test and to explain.

- Arithmetic check: the unit rate prevails, line amounts and the total are recomputed from it.
- Price score: lowest evaluated price / the bid's evaluated price * 100.
- Technical score: each scored criterion is averaged over the evaluators (recused evaluators don't count),
  scaled to its weight, and added up to a score out of 100; pass/fail criteria can disqualify on their own.
- Combined score (weighted method): technical * technical weight + price * the rest.
- Ranking: best combined score (or lowest price), then lowest price, then earliest submission.
- Winners: one for the whole tender, one per lot or one per item; a bid competes for a group only if it quotes
  every item of it.
"""

EPS = 1e-9
WEIGHTED, LOWEST = "Weighted Score", "Lowest Price"


def _f(value) -> float:
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


# ---------------------------------------------------------------- arithmetic and prices
def check_arithmetic(lines: list[dict]) -> tuple[list[dict], float, bool]:
	"""lines: [{"key", "qty", "rate", "amount" (as quoted, may be None)}].

	Returns (lines with the corrected "amount" and the "quoted_amount", total, whether anything was corrected).
	"""
	out, total, corrected = [], 0.0, False
	for line in lines:
		amount = round(_f(line.get("qty")) * _f(line.get("rate")), 2)
		quoted = line.get("amount")
		changed = quoted not in (None, "") and abs(_f(quoted) - amount) > 0.005
		corrected = corrected or changed
		out.append(
			{**line, "amount": amount, "quoted_amount": _f(quoted) if quoted not in (None, "") else amount}
		)
		total += amount
	return out, round(total, 2), corrected


def apply_discount(total: float, discount_percent: float = 0.0) -> float:
	return round(_f(total) * (1 - _f(discount_percent) / 100.0), 2)


def price_scores(prices: dict) -> dict:
	"""{bid: evaluated price} -> {bid: 0-100}. A bid without a price scores 0."""
	valid = {k: _f(v) for k, v in prices.items() if _f(v) > EPS}
	if not valid:
		return dict.fromkeys(prices, 0.0)
	low = min(valid.values())
	return {k: round(low / valid[k] * 100, 2) if k in valid else 0.0 for k in prices}


def abnormally_low(prices: dict, percent: float) -> set:
	"""Bids priced more than `percent` below the average of the other bids (needs at least two bids)."""
	out = set()
	if not percent:
		return out
	for key, value in prices.items():
		others = [_f(v) for k, v in prices.items() if k != key and _f(v) > EPS]
		if not others or _f(value) <= EPS:
			continue
		average = sum(others) / len(others)
		if _f(value) < average * (1 - _f(percent) / 100.0) - EPS:
			out.add(key)
	return out


# ---------------------------------------------------------------- technical evaluation
def criterion_weights(criteria: list[dict]) -> dict:
	"""The share (adding up to 100) of each scored criterion. Weights that are all empty count equally."""
	scored = [c for c in criteria if c.get("type") != "Pass/Fail"]
	if not scored:
		return {}
	total = sum(_f(c.get("weight")) for c in scored)
	if total <= EPS:
		return {c["key"]: 100.0 / len(scored) for c in scored}
	return {c["key"]: _f(c.get("weight")) / total * 100.0 for c in scored}


def technical_scores(
	criteria: list[dict], marks: list[dict], bids: list, pass_mark: float = 0.0, fail_rule: str = "majority"
) -> dict:
	"""
	criteria: [{"key", "type": "Scored" | "Pass/Fail", "weight", "max_score"}]
	marks: [{"evaluator", "bid", "criterion", "score", "passed": "Pass" | "Fail" | None}], one per evaluator,
		bid and criterion (recused evaluators simply have no marks for that bid)
	Returns {bid: {"score", "qualified", "failed": [criteria failed], "averages": {criterion: average},
		"evaluators": number who marked it}}.
	"""
	weights = criterion_weights(criteria)
	max_score = {c["key"]: _f(c.get("max_score")) or 10.0 for c in criteria}
	pass_fail = [c["key"] for c in criteria if c.get("type") == "Pass/Fail"]
	out = {}
	for bid in bids:
		mine = [m for m in marks if m["bid"] == bid]
		averages, score = {}, 0.0
		for key, weight in weights.items():
			values = [
				_f(m["score"]) for m in mine if m["criterion"] == key and m.get("score") not in (None, "")
			]
			average = sum(values) / len(values) if values else 0.0
			averages[key] = round(average, 2)
			score += min(average / max_score[key], 1.0) * weight
		failed = []
		for key in pass_fail:
			votes = [m.get("passed") for m in mine if m["criterion"] == key and m.get("passed")]
			fails = votes.count("Fail")
			if (fail_rule == "any" and fails) or (fail_rule != "any" and fails * 2 > len(votes)):
				failed.append(key)
		score = round(score, 2)
		out[bid] = {
			"score": score,
			"qualified": not failed and score + EPS >= _f(pass_mark),
			"failed": failed,
			"averages": averages,
			"evaluators": len({m["evaluator"] for m in mine}),
		}
	return out


def _median(values: list[float]) -> float:
	ordered = sorted(values)
	n = len(ordered)
	return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2


def outliers(marks: list[dict], criteria: list[dict], percent: float) -> list[dict]:
	"""Marks further from the median mark of the bid and criterion than `percent` of the criterion's maximum
	score (the median, so one wild mark doesn't make the others look wrong)."""
	if not percent:
		return []
	max_score = {c["key"]: _f(c.get("max_score")) or 10.0 for c in criteria if c.get("type") != "Pass/Fail"}
	groups: dict = {}
	for m in marks:
		if m["criterion"] in max_score and m.get("score") not in (None, ""):
			groups.setdefault((m["bid"], m["criterion"]), []).append(m)
	out = []
	for (_bid, criterion), group in groups.items():
		if len(group) < 2:
			continue
		median = _median([_f(m["score"]) for m in group])
		out.extend(
			{**m, "median": round(median, 2)}
			for m in group
			if abs(_f(m["score"]) - median) > max_score[criterion] * _f(percent) / 100.0 + EPS
		)
	return out


# ---------------------------------------------------------------- combining and ranking
def combined_scores(technical: dict, prices: dict, technical_weight: float, method: str = WEIGHTED) -> dict:
	"""{bid: combined score}. With the lowest-price method the price score is the score."""
	price = price_scores(prices)
	if method == LOWEST:
		return dict(price)
	tw = min(max(_f(technical_weight), 0.0), 100.0) / 100.0
	return {k: round(_f(technical.get(k)) * tw + price.get(k, 0.0) * (1 - tw), 2) for k in prices}


def rank(prices: dict, combined: dict, submitted_on: dict | None = None, method: str = WEIGHTED) -> list:
	"""Bids best first: highest combined score (or lowest price), then lowest price, then earliest submission."""
	submitted_on = submitted_on or {}

	def key(bid):
		price = _f(prices.get(bid)) or float("inf")
		when = str(submitted_on.get(bid) or "9999")
		if method == LOWEST:
			return (price, when)
		return (-_f(combined.get(bid)), price, when)

	return sorted(prices, key=key)


def groups_for(items: list[dict], basis: str) -> list[tuple[str, list]]:
	"""[(group label, [item keys])] for a tender's award basis."""
	if basis == "By Item":
		return [(i["key"], [i["key"]]) for i in items]
	if basis == "By Lot":
		lots: dict = {}
		for i in items:
			lots.setdefault(i.get("lot") or "", []).append(i["key"])
		return list(lots.items())
	return [("", [i["key"] for i in items])]


def choose_winners(
	items: list[dict],
	bids: dict,
	basis: str = "Whole Tender",
	method: str = WEIGHTED,
	technical_weight: float = 70.0,
) -> list[dict]:
	"""
	items: [{"key", "lot", "qty"}]
	bids: {bid: {"qualified": bool, "technical": 0-100, "submitted_on", "lines": {item key: {"rate" (tender
		currency), "qty", "compliance"}}}}
	Returns, per group: {"group", "items", "winner" (or None), "ranking": [{"bid", "price", "combined"}]}.
	"""
	qty = {i["key"]: _f(i.get("qty")) for i in items}
	out = []
	for label, keys in groups_for(items, basis):
		prices = {}
		for bid, b in bids.items():
			if not b.get("qualified", True):
				continue
			lines = b.get("lines") or {}
			quoted = [lines.get(k) for k in keys]
			if any(not q or _f(q.get("rate")) <= EPS or q.get("compliance") == "No Bid" for q in quoted):
				continue
			prices[bid] = round(
				sum(_f(q["rate"]) * (_f(q.get("qty")) or qty[k]) for k, q in zip(keys, quoted, strict=True)),
				2,
			)
		technical = {bid: _f(bids[bid].get("technical")) for bid in prices}
		combined = combined_scores(technical, prices, technical_weight, method)
		order = rank(prices, combined, {bid: bids[bid].get("submitted_on") for bid in prices}, method)
		out.append(
			{
				"group": label,
				"items": keys,
				"winner": order[0] if order else None,
				"ranking": [
					{"bid": bid, "price": prices[bid], "combined": combined.get(bid, 0.0)} for bid in order
				],
			}
		)
	return out


def savings(budget: float, awarded: float) -> tuple[float, float]:
	"""(amount saved, percent saved) against a budget; nothing when there is no budget."""
	if _f(budget) <= EPS:
		return 0.0, 0.0
	amount = round(_f(budget) - _f(awarded), 2)
	return amount, round(amount / _f(budget) * 100, 2)
