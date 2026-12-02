"""Evaluation: one sheet per evaluator (blind: evaluators see only their own), conflicts of interest,
consolidation into technical, price and combined scores, the comparison matrix and the end of the evaluation."""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from procure_hub.utils import emails
from procure_hub.utils.bidding import _exchange_rate, schedule_opening
from procure_hub.utils.notify import notify, publish
from procure_hub.utils.permissions import is_office
from procure_hub.utils.scoring import (
	LOWEST,
	abnormally_low,
	choose_winners,
	combined_scores,
	outliers,
	price_scores,
	rank,
	technical_scores,
)
from procure_hub.utils.settings import setting, setting_float

TENDER = "Procure Tender"
BID = "Procure Bid"
EVAL = "Procure Evaluation"
AUTO = "[Evaluation] "
OPENED = ("Opened", "Qualified", "Disqualified", "Awarded", "Partially Awarded", "Not Awarded")


def evaluators(tender) -> list[str]:
	return list(
		dict.fromkeys(
			r.user
			for r in tender.committee
			if r.committee_role in ("Evaluation", "Opening and Evaluation", "Chair")
		)
	)


def opened_bids(tender_name: str) -> list:
	return frappe.get_all(
		BID,
		filters={"tender": tender_name, "status": ("in", OPENED)},
		fields=[
			"name",
			"supplier",
			"vendor_name",
			"status",
			"disqualified_reason",
			"submitted_on",
			"currency",
			"exchange_rate",
			"total_amount",
			"evaluated_total",
			"technical_score",
			"price_score",
			"combined_score",
			"rank",
			"abnormally_low",
			"arithmetic_corrected",
			"seal_verified",
			"lead_time_days",
			"validity_until",
			"commercial_opened_on",
		],
		order_by="submitted_on asc",
	)


def create_sheets(tender_name: str) -> list[str]:
	"""An evaluation sheet for every evaluator of the committee, once the technical envelopes are open."""
	tender = frappe.get_doc(TENDER, tender_name)
	if not tender.criteria:
		return []
	bids = [b for b in opened_bids(tender.name) if b.status == "Opened"]
	made = []
	for user in evaluators(tender):
		if frappe.db.exists(EVAL, {"tender": tender.name, "evaluator": user, "docstatus": ("<", 2)}):
			continue
		doc = frappe.get_doc(
			{
				"doctype": EVAL,
				"tender": tender.name,
				"evaluator": user,
				"conflicts": [{"supplier": b.supplier} for b in bids],
				"scores": [
					{
						"bid": b.name,
						"supplier": b.supplier,
						"criterion": c.criterion,
						"criterion_type": c.criterion_type,
						"max_score": cint(c.max_score) or 10,
					}
					for b in bids
					for c in tender.criteria
				],
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
		made.append(doc.name)
	if made:
		users = evaluators(tender)
		notify(
			users,
			_("Please evaluate the bids for {0}").format(tender.title),
			doctype=TENDER,
			name=tender.name,
		)
		emails.committee_task(tender, users, "evaluation", emails.desk_link(TENDER, tender.name))
	return made


def progress(tender_name: str) -> list[dict]:
	return frappe.get_all(
		EVAL,
		filters={"tender": tender_name, "docstatus": ("<", 2)},
		fields=["name", "evaluator", "evaluator_name", "docstatus", "submitted_on"],
		order_by="evaluator_name asc",
	)


def marks(tender_name: str) -> list[dict]:
	"""Every submitted mark, leaving out bidders an evaluator declared a conflict with."""
	out = []
	for e in frappe.get_all(
		EVAL, filters={"tender": tender_name, "docstatus": 1}, fields=["name", "evaluator"]
	):
		conflicted = set(
			frappe.get_all(
				"Procure Conflict Declaration",
				filters={"parent": e.name, "parenttype": EVAL, "has_conflict": 1},
				pluck="supplier",
			)
		)
		for s in frappe.get_all(
			"Procure Evaluation Score",
			filters={"parent": e.name, "parenttype": EVAL},
			fields=["bid", "supplier", "criterion", "score", "passed"],
		):
			if s.supplier in conflicted:
				continue
			out.append(
				{
					"evaluator": e.evaluator,
					"bid": s.bid,
					"criterion": s.criterion,
					"score": s.score,
					"passed": s.passed,
				}
			)
	return out


def _criteria(tender) -> list[dict]:
	return [
		{"key": c.criterion, "type": c.criterion_type, "weight": c.weight, "max_score": c.max_score}
		for c in tender.criteria
	]


def _rates(tender, bids: list) -> dict:
	"""{bid: {"lines": {tender item: {"rate" (tender currency, after discount), "qty", "compliance"}}}}"""
	out = {}
	for b in bids:
		rate_fx = flt(b.exchange_rate)
		if not rate_fx and b.currency:
			rate_fx = _exchange_rate(b.currency, tender.currency)
			if rate_fx:
				frappe.db.set_value(
					BID,
					b.name,
					{"exchange_rate": rate_fx, "evaluated_total": flt(b.total_amount * rate_fx, 2)},
					update_modified=False,
				)
				b.exchange_rate, b.evaluated_total = rate_fx, flt(b.total_amount * rate_fx, 2)
		gross = sum(
			flt(i.amount)
			for i in frappe.get_all(
				"Procure Bid Item", filters={"parent": b.name, "parenttype": BID}, fields=["amount"]
			)
		)
		factor = (flt(b.total_amount) / gross) if gross else 1.0  # the discount, spread over the lines
		lines = {}
		for i in frappe.get_all(
			"Procure Bid Item",
			filters={"parent": b.name, "parenttype": BID},
			fields=["tender_item", "rate", "qty", "compliance", "amount"],
		):
			lines[i.tender_item] = {
				"rate": flt(i.rate) * factor * rate_fx,
				"qty": flt(i.qty),
				"compliance": i.compliance,
				"bid_rate": flt(i.rate) * factor,
			}
		out[b.name] = {"lines": lines}
	return out


def consolidate(tender_name: str) -> dict:
	"""Recompute every opened bid's scores, qualification and rank from the submitted sheets and the prices."""
	tender = frappe.get_doc(TENDER, tender_name)
	bids = opened_bids(tender.name)
	criteria = _criteria(tender)
	manual = {
		b.name
		for b in bids
		if b.status == "Disqualified" and not (b.disqualified_reason or "").startswith(AUTO)
	}
	active = [b for b in bids if b.status in ("Opened", "Qualified", "Disqualified") and b.name not in manual]
	submitted = marks(tender.name)
	technical = {}
	if criteria and submitted:
		rule = "any" if setting("pass_fail_rule") == "Any Evaluator Fails It" else "majority"
		technical = technical_scores(
			criteria, submitted, [b.name for b in active], flt(tender.pass_mark), rule
		)
	elif not criteria:
		technical = {b.name: {"score": 0.0, "qualified": True, "failed": []} for b in active}
	# with criteria but no submitted sheet yet, nothing is decided: the bids stay "Opened"
	for b in active:
		t = technical.get(b.name)
		if not t:
			continue
		if t["qualified"]:
			status, reason = "Qualified", None
		else:
			why = (
				_("failed {0}").format(", ".join(t["failed"]))
				if t["failed"]
				else _("technical score {0} below the pass mark {1}").format(
					t["score"], flt(tender.pass_mark)
				)
			)
			status, reason = "Disqualified", AUTO + why
		frappe.db.set_value(
			BID,
			b.name,
			{"technical_score": t["score"], "status": status, "disqualified_reason": reason},
			update_modified=False,
		)
		b.status, b.technical_score = status, t["score"]
	result = {"technical": technical, "winners": [], "recommended": None}
	if tender.opening_stage == "Opened":
		qualified = [b for b in bids if b.status == "Qualified"] or [b for b in bids if b.status == "Opened"]
		rates = _rates(tender, qualified)
		prices = {b.name: flt(b.evaluated_total) for b in qualified if flt(b.evaluated_total) > 0}
		combined = combined_scores(
			{b.name: flt(b.technical_score) for b in qualified},
			prices,
			flt(tender.technical_weight),
			tender.evaluation_method,
		)
		order = rank(prices, combined, {b.name: b.submitted_on for b in qualified}, tender.evaluation_method)
		scores = price_scores(prices)
		low = abnormally_low(prices, setting_float("abnormally_low_percent", 30))
		for b in bids:
			if b.name in prices:
				frappe.db.set_value(
					BID,
					b.name,
					{
						"price_score": scores.get(b.name, 0),
						"combined_score": combined.get(b.name, 0),
						"rank": order.index(b.name) + 1,
						"abnormally_low": 1 if b.name in low else 0,
					},
					update_modified=False,
				)
			else:
				frappe.db.set_value(
					BID, b.name, {"price_score": 0, "combined_score": 0, "rank": 0}, update_modified=False
				)
		items = [{"key": r.name, "lot": r.lot, "qty": r.qty} for r in tender.items]
		bid_map = {
			b.name: {
				"qualified": True,
				"technical": flt(b.technical_score),
				"submitted_on": b.submitted_on,
				"lines": rates[b.name]["lines"],
			}
			for b in qualified
		}
		result["winners"] = choose_winners(
			items, bid_map, tender.award_basis, tender.evaluation_method, flt(tender.technical_weight)
		)
		top = order[0] if order else None
		if tender.award_basis == "Whole Tender" and result["winners"]:
			top = result["winners"][0]["winner"]
		result["recommended"] = frappe.db.get_value(BID, top, "supplier") if top else None
	tender.db_set(
		{
			"qualified_bids": sum(1 for b in bids if b.status == "Qualified"),
			"recommended_supplier": result["recommended"],
		},
		update_modified=False,
	)
	publish("evaluation", tender=tender.name)
	return result


def _require_sheets(tender, force: bool) -> None:
	if not tender.criteria:
		return
	sheets = progress(tender.name)
	open_ = [s.evaluator_name or s.evaluator for s in sheets if s.docstatus == 0]
	if not sheets:
		frappe.throw(_("No evaluation sheets: add evaluators to the committee and create them."))
	if open_ and not force:
		frappe.throw(_("Still evaluating: {0}").format(", ".join(open_)), title=_("Evaluation Not Finished"))


def finish_technical(tender_name: str, force: int = 0) -> str | None:
	"""Two envelopes: the technical evaluation is done, the prices of the qualified bids can be opened."""
	tender = frappe.get_doc(TENDER, tender_name)
	if (
		not tender.two_envelope
		or tender.opening_stage != "Technical Opened"
		or tender.status != "Under Evaluation"
	):
		frappe.throw(_("This tender isn't waiting for its technical evaluation."))
	_require_sheets(tender, cint(force))
	consolidate(tender.name)
	if not frappe.db.count(BID, {"tender": tender.name, "status": "Qualified"}):
		tender.db_set({"status": "Evaluated", "evaluated_on": now_datetime()}, update_modified=False)
		notify(
			[tender.buyer] if tender.buyer else [],
			_("No bid passed the technical evaluation of {0}").format(tender.title),
			doctype=TENDER,
			name=tender.name,
		)
		return None
	return schedule_opening(tender, "Commercial")


def finish(tender_name: str, force: int = 0) -> dict:
	"""The evaluation is complete: scores are final and the tender can be awarded."""
	tender = frappe.get_doc(TENDER, tender_name)
	if tender.status != "Under Evaluation":
		frappe.throw(_("This tender isn't under evaluation."))
	if tender.opening_stage != "Opened":
		frappe.throw(_("Open the prices first."))
	_require_sheets(tender, cint(force))
	result = consolidate(tender.name)
	tender.db_set({"status": "Evaluated", "evaluated_on": now_datetime()}, update_modified=False)
	notify(
		[tender.buyer] if tender.buyer else [],
		_("The evaluation of {0} is complete").format(tender.title),
		doctype=TENDER,
		name=tender.name,
	)
	publish("evaluation", tender=tender.name)
	return result


def matrix(tender_name: str) -> dict:
	"""Everything the comparison page shows. Prices and budgets only for procurement managers and officers."""
	tender = frappe.get_doc(TENDER, tender_name)
	office = is_office()
	bids = opened_bids(tender.name)
	criteria = _criteria(tender)
	all_marks = marks(tender.name)
	tech = (
		technical_scores(criteria, all_marks, [b.name for b in bids], flt(tender.pass_mark))
		if criteria
		else {}
	)
	show_prices = office and tender.opening_stage == "Opened"
	rates = _rates(tender, bids) if show_prices else {}
	out_bids = []
	for b in bids:
		row = {
			"bid": b.name,
			"supplier": b.supplier,
			"vendor_name": b.vendor_name or b.supplier,
			"status": b.status,
			"reason": (b.disqualified_reason or "").replace(AUTO, ""),
			"technical_score": flt(b.technical_score),
			"averages": tech.get(b.name, {}).get("averages", {}),
			"seal_verified": b.seal_verified,
			"submitted_on": str(b.submitted_on) if b.submitted_on else None,
		}
		if show_prices:
			bid_items = {
				i.tender_item: i
				for i in frappe.get_all(
					"Procure Bid Item",
					filters={"parent": b.name, "parenttype": BID},
					fields=[
						"tender_item",
						"rate",
						"amount",
						"qty",
						"compliance",
						"lead_time_days",
						"brand",
						"remarks",
					],
				)
			}
			row.update(
				{
					"currency": b.currency,
					"exchange_rate": flt(b.exchange_rate),
					"total": flt(b.total_amount),
					"evaluated_total": flt(b.evaluated_total),
					"price_score": flt(b.price_score),
					"combined_score": flt(b.combined_score),
					"rank": b.rank,
					"abnormally_low": b.abnormally_low,
					"arithmetic_corrected": b.arithmetic_corrected,
					"lead_time_days": b.lead_time_days,
					"validity_until": str(b.validity_until) if b.validity_until else None,
					"lines": {
						k: {
							"rate": flt(v.rate),
							"amount": flt(v.amount),
							"qty": flt(v.qty),
							"compliance": v.compliance,
							"lead_time_days": v.lead_time_days,
							"brand": v.brand,
							"remarks": v.remarks,
							"rate_tc": flt(
								(rates.get(b.name, {}).get("lines", {}).get(k) or {}).get("rate"), 4
							),
						}
						for k, v in bid_items.items()
					},
				}
			)
		out_bids.append(row)
	winners = []
	if show_prices:
		qualified = [b for b in bids if b.status == "Qualified"]
		items = [{"key": r.name, "lot": r.lot, "qty": r.qty} for r in tender.items]
		bid_map = {
			b.name: {
				"qualified": True,
				"technical": flt(b.technical_score),
				"submitted_on": b.submitted_on,
				"lines": rates[b.name]["lines"],
			}
			for b in qualified
		}
		winners = choose_winners(
			items, bid_map, tender.award_basis, tender.evaluation_method, flt(tender.technical_weight)
		)
	active_award = frappe.db.get_value(
		"Procure Award", {"tender": tender.name, "docstatus": ("<", 2)}, ["name", "status"], as_dict=True
	)
	return {
		"tender": {
			"name": tender.name,
			"title": tender.title,
			"status": tender.status,
			"opening_stage": tender.opening_stage,
			"currency": tender.currency,
			"award_basis": tender.award_basis,
			"evaluation_method": tender.evaluation_method,
			"two_envelope": tender.two_envelope,
			"technical_weight": flt(tender.technical_weight),
			"pass_mark": flt(tender.pass_mark),
			"estimated_budget": flt(tender.estimated_budget) if office else None,
		},
		"items": [
			{
				"key": r.name,
				"item_code": r.item_code,
				"description": r.description,
				"lot": r.lot,
				"qty": r.qty,
				"uom": r.uom,
				"target_rate": flt(r.target_rate) if office else None,
			}
			for r in tender.items
		],
		"criteria": criteria,
		"bids": out_bids,
		"winners": winners,
		"outliers": outliers(all_marks, criteria, setting_float("outlier_percent", 30)) if office else [],
		"progress": progress(tender.name),
		"show_prices": show_prices,
		"lowest_price_method": tender.evaluation_method == LOWEST,
		"award": active_award,
		"can_award": office and tender.status == "Evaluated" and not active_award,
	}
