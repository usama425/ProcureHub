"""Awards: from the comparison to ERPNext orders.

1. A draft award takes the winners of the comparison (or the buyer's choice, with a justification).
2. Approval: the rules for the award's value give the levels; each level approves in turn.
3. Submitting the award starts the standstill period: winners get a notice of intent, the others a regret
   letter with their rank. A bidder may lodge a complaint, which puts the award on hold.
4. After the standstill the award is confirmed and the orders are created: Purchase Orders (linked to the
   Material Requests the tender came from) or, for framework agreements, Blanket Orders.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from procure_hub.utils import emails, evaluation
from procure_hub.utils.calculations import approval_steps, can_act, current_level
from procure_hub.utils.notify import notify, publish, users_with_roles
from procure_hub.utils.permissions import MANAGER
from procure_hub.utils.scoring import savings
from procure_hub.utils.settings import setting, setting_int

AWARD = "Procure Award"
TENDER = "Procure Tender"
BID = "Procure Bid"
ACTIVE = (
	"Draft",
	"Pending Approval",
	"Approved",
	"Rejected",
	"Standstill",
	"On Hold",
	"Confirmed",
	"Ordered",
)


def active_award(tender: str) -> str | None:
	return frappe.db.get_value(AWARD, {"tender": tender, "docstatus": ("<", 2)}, "name")


def draft(tender_name: str, selections: dict | None = None) -> str:
	"""A draft award. selections: {group (lot, item or "" for the whole tender): bid}; empty = the winners."""
	tender = frappe.get_doc(TENDER, tender_name)
	if tender.status != "Evaluated":
		frappe.throw(_("Finish the evaluation first."))
	if active_award(tender.name):
		frappe.throw(_("Tender {0} already has an award.").format(tender.name))
	m = evaluation.matrix(tender.name)
	if not m["show_prices"]:
		frappe.throw(_("Only procurement managers and officers can award."), frappe.PermissionError)
	bids = {b["bid"]: b for b in m["bids"]}
	items = {i["key"]: i for i in m["items"]}
	selections = selections or {}
	award = frappe.new_doc(AWARD)
	award.update(
		{
			"tender": tender.name,
			"award_basis": tender.award_basis,
			"currency": tender.currency,
			"estimated_budget": tender.estimated_budget,
		}
	)
	lowest_total = 0.0
	for group in m["winners"]:
		chosen = selections.get(group["group"]) or group["winner"]
		if not chosen:
			continue
		ranking = [r["bid"] for r in group["ranking"]]
		if chosen not in ranking:
			frappe.throw(
				_("{0} can't be awarded {1}: it didn't quote every item of it.").format(
					chosen, group["group"] or _("the tender")
				)
			)
		cheapest = min(group["ranking"], key=lambda r: r["price"])
		lowest_total += cheapest["price"]
		b = bids[chosen]
		gross = sum(flt(v["amount"]) for v in b["lines"].values())
		factor = flt(b["total"]) / gross if gross else 1.0  # a bid-wide discount, spread over its lines
		for key in group["items"]:
			line = b["lines"][key]
			item = items[key]
			qty = flt(line.get("qty")) or flt(item["qty"])
			bid_rate = flt(line["rate"]) * factor
			award.append(
				"items",
				{
					"tender_item": key,
					"item_code": item["item_code"],
					"description": item["description"],
					"lot": item["lot"],
					"supplier": b["supplier"],
					"bid": chosen,
					"qty": qty,
					"uom": item["uom"],
					"rate": flt(bid_rate, 4),
					"bid_currency": b["currency"],
					"amount": flt(bid_rate * qty, 2),
					"amount_tender_currency": flt(line["rate_tc"] * qty, 2),
					"rank": ranking.index(chosen) + 1,
					"is_lowest": 1 if chosen == cheapest["bid"] else 0,
				},
			)
	if not award.items:
		frappe.throw(_("No bid can be awarded: no qualified bid quotes the items."))
	award.lowest_total = flt(lowest_total, 2)
	award.insert()
	return award.name


def totals(award) -> None:
	award.total_amount = flt(sum(flt(i.amount_tender_currency) for i in award.items), 2)
	award.savings, award.savings_percent = savings(award.estimated_budget, award.total_amount)


# ---------------------------------------------------------------- approval
def request_approval(award_name: str) -> str:
	award = frappe.get_doc(AWARD, award_name)
	award.check_permission("write")
	if award.docstatus != 0 or award.status not in ("Draft", "Rejected"):
		frappe.throw(_("This award is {0}.").format(_(award.status).lower()))
	tender = frappe.db.get_value(TENDER, award.tender, ["company", "category"], as_dict=True)
	rules = frappe.get_all(
		"Procure Approval Rule",
		fields=[
			"name",
			"level",
			"min_amount",
			"max_amount",
			"approver_role",
			"approver_user",
			"company",
			"category",
			"enabled",
		],
	)
	steps = approval_steps(award.total_amount, rules, tender.company, tender.category)
	award.set(
		"approvals",
		[
			{
				"level": s["level"],
				"approver_role": s["approver_role"],
				"approver_user": s["approver_user"],
				"status": "Pending",
			}
			for s in steps
		],
	)
	award.status = "Pending Approval" if steps else "Approved"
	award.flags.procure_action = True
	award.save()
	if steps:
		_ask_level(award)
	publish("award", tender=award.tender)
	return award.status


def _approvers(step) -> list[str]:
	if step.approver_user:
		return [step.approver_user]
	if step.approver_role:
		return users_with_roles((step.approver_role,))
	return users_with_roles((MANAGER,))


def _ask_level(award) -> None:
	level = current_level([a.as_dict() for a in award.approvals])
	users = sorted(
		{
			u
			for a in award.approvals
			if a.status == "Pending" and cint(a.level) == level
			for u in _approvers(a)
		}
	)
	notify(
		users,
		_("Your approval is needed: award of {0}").format(award.tender_title or award.tender),
		doctype=AWARD,
		name=award.name,
	)
	emails.approval_request(award, users)


def act(award_name: str, decision: str, remarks: str | None = None) -> str:
	if decision not in ("Approved", "Rejected"):
		frappe.throw(_("Approve or reject."))
	award = frappe.get_doc(AWARD, award_name, for_update=True)
	if award.status != "Pending Approval":
		frappe.throw(_("This award isn't waiting for approval."))
	if decision == "Rejected" and not (remarks or "").strip():
		frappe.throw(_("Say why you reject it."))
	level = current_level([a.as_dict() for a in award.approvals])
	user, roles = frappe.session.user, frappe.get_roles()
	step = next(
		(
			a
			for a in award.approvals
			if a.status == "Pending"
			and cint(a.level) == level
			and (can_act(a.as_dict(), user, roles) or user == "Administrator")
		),
		None,
	)
	if not step:
		frappe.throw(_("This approval isn't yours to give."), frappe.PermissionError)
	step.update(
		{
			"status": decision,
			"acted_by": user,
			"acted_on": now_datetime(),
			"remarks": (remarks or "").strip() or None,
		}
	)
	if decision == "Rejected":
		award.status = "Rejected"
	elif not any(a.status == "Pending" for a in award.approvals):
		award.status = "Approved"
	award.flags.procure_action = True
	award.flags.ignore_permissions = True
	award.save()
	if award.status == "Pending Approval":
		_ask_level(award)
	else:
		notify(
			[award.owner],
			_("Award of {0}: {1}").format(award.tender_title or award.tender, _(award.status).lower()),
			remarks,
			AWARD,
			award.name,
		)
	publish("award", tender=award.tender)
	return award.status


# ---------------------------------------------------------------- after submission
def on_submit(award) -> None:
	tender = frappe.get_doc(TENDER, award.tender)
	won: dict = {}
	for line in award.items:
		won.setdefault(line.bid, set()).add(line.tender_item)
	opened = frappe.get_all(
		BID,
		filters={"tender": tender.name, "status": ("in", ("Qualified", "Disqualified", "Opened"))},
		fields=["name", "status"],
	)
	for b in opened:
		if b.name in won:
			quoted = set(
				frappe.get_all(
					"Procure Bid Item",
					filters={"parent": b.name, "parenttype": BID, "compliance": ("!=", "No Bid")},
					pluck="tender_item",
				)
			)
			status = "Awarded" if quoted <= won[b.name] else "Partially Awarded"
			amount = sum(flt(i.amount) for i in award.items if i.bid == b.name)
			frappe.db.set_value(
				BID,
				b.name,
				{"status": status, "award": award.name, "awarded_amount": amount},
				update_modified=False,
			)
		elif b.status == "Qualified":
			frappe.db.set_value(
				BID, b.name, {"status": "Not Awarded", "award": award.name}, update_modified=False
			)
		else:
			# disqualified bidders hear the outcome too
			frappe.db.set_value(BID, b.name, "award", award.name, update_modified=False)
	amount, percent = savings(tender.estimated_budget, award.total_amount)
	tender.db_set(
		{
			"status": "Awarded",
			"award": award.name,
			"awarded_value": award.total_amount,
			"savings": amount,
			"savings_percent": percent,
			"awarded_on": now_datetime(),
		},
		update_modified=False,
	)
	days = setting_int("standstill_days", 3)
	if days > 0:
		award.db_set(
			{"status": "Standstill", "standstill_until": add_days(now_datetime(), days)},
			update_modified=False,
		)
		_notices(award, "Intent")
	else:
		_notices(award, None)
		confirm(award.name)
	for s in {line.supplier for line in award.items}:
		from procure_hub.utils.vendors import refresh_stats

		refresh_stats(s)
	publish("award", tender=award.tender)


def _notices(award, winners_outcome: str | None) -> None:
	"""Winners get the notice of intent (during the standstill); the others a regret letter."""
	for b in frappe.get_all(
		BID, filters={"tender": award.tender, "award": award.name}, fields=["name", "status", "supplier"]
	):
		bid = frappe.get_doc(BID, b.name)
		if b.status in ("Awarded", "Partially Awarded"):
			if winners_outcome:
				emails.award_notice(award, bid, winners_outcome)
		elif setting_int("send_regret_letters", 1):
			emails.award_notice(award, bid, "Regret")


def on_cancel(award) -> None:
	award.db_set("status", "Cancelled", update_modified=False)
	tender = frappe.get_doc(TENDER, award.tender)
	for b in frappe.get_all(
		BID, filters={"tender": tender.name, "award": award.name}, fields=["name", "status"]
	):
		values = {"award": None, "awarded_amount": 0}
		if b.status in ("Awarded", "Partially Awarded", "Not Awarded"):
			values["status"] = "Qualified"
		frappe.db.set_value(BID, b.name, values, update_modified=False)
	tender.db_set(
		{
			"status": "Evaluated",
			"award": None,
			"awarded_value": 0,
			"savings": 0,
			"savings_percent": 0,
			"awarded_on": None,
		},
		update_modified=False,
	)
	publish("award", tender=award.tender)


def lodge_complaint(award_name: str, supplier: str, grounds: str) -> str:
	award = frappe.get_doc(AWARD, award_name)
	if award.status not in ("Standstill", "On Hold"):
		frappe.throw(_("Complaints can be lodged during the standstill period only."))
	if not frappe.db.exists(
		BID,
		{
			"tender": award.tender,
			"supplier": supplier,
			"status": ("not in", ("Draft", "Submitted", "Withdrawn")),
		},
	):
		frappe.throw(_("Only bidders of this tender can complain about its award."), frappe.PermissionError)
	if len((grounds or "").strip()) < 20:
		frappe.throw(_("Please explain the grounds of your complaint."))
	doc = frappe.get_doc(
		{
			"doctype": "Procure Complaint",
			"award": award.name,
			"supplier": supplier,
			"grounds": grounds.strip()[:20000],
			"status": "Open",
			"lodged_on": now_datetime(),
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	award.db_set(
		{"status": "On Hold", "hold_reason": _("Complaint {0} by {1}").format(doc.name, supplier)},
		update_modified=False,
	)
	notify(
		users_with_roles((MANAGER,)),
		_("Complaint against the award of {0}").format(award.tender_title or award.tender),
		grounds[:300],
		"Procure Complaint",
		doc.name,
	)
	publish("award", tender=award.tender)
	return doc.name


def on_complaint_decided(doc) -> None:
	"""A dismissed complaint (and no other open one) lets the award go on."""
	award = frappe.get_doc(AWARD, doc.award)
	if award.status != "On Hold" or doc.status != "Dismissed":
		return
	if frappe.db.exists(
		"Procure Complaint", {"award": award.name, "status": ("in", ("Open", "Under Review", "Upheld"))}
	):
		return
	award.db_set({"status": "Standstill", "hold_reason": None}, update_modified=False)
	if award.standstill_until and now_datetime() >= award.standstill_until:
		confirm(award.name)


def finish_standstills() -> int:
	names = frappe.get_all(
		AWARD,
		filters={"docstatus": 1, "status": "Standstill", "standstill_until": ("<=", now_datetime())},
		pluck="name",
	)
	for name in names:
		frappe.db.savepoint("procure_standstill")
		try:
			confirm(name)
		except Exception:
			frappe.db.rollback(save_point="procure_standstill")
			frappe.log_error(title=f"ProcureHub: confirming {name} failed")
	return len(names)


def confirm(award_name: str) -> list[str]:
	award = frappe.get_doc(AWARD, award_name)
	if award.status not in ("Standstill", "Approved", "Confirmed"):
		frappe.throw(_("This award is {0}.").format(_(award.status).lower()))
	if award.status != "Confirmed":
		award.db_set({"status": "Confirmed", "confirmed_on": now_datetime()}, update_modified=False)
	return create_orders(award.name)


# ---------------------------------------------------------------- ERPNext orders
def create_orders(award_name: str) -> list[str]:
	"""A Purchase Order (or a Blanket Order for framework agreements) per supplier for the lines without one."""
	award = frappe.get_doc(AWARD, award_name)
	tender = frappe.get_doc(TENDER, award.tender)
	by_supplier: dict = {}
	for line in award.items:
		if not (line.purchase_order or line.blanket_order):
			by_supplier.setdefault(line.supplier, []).append(line)
	made, failed = [], []
	for supplier, lines in by_supplier.items():
		frappe.db.savepoint("procure_order")
		try:
			if tender.tender_type == "Framework Agreement":
				name = _blanket_order(tender, award, supplier, lines)
				field = "blanket_order"
			else:
				name = _purchase_order(tender, award, supplier, lines)
				field = "purchase_order"
			for line in lines:
				frappe.db.set_value("Procure Award Item", line.name, field, name, update_modified=False)
			made.append(name)
		except Exception as e:
			frappe.db.rollback(save_point="procure_order")
			frappe.clear_last_message()
			failed.append(f"{supplier}: {frappe.utils.strip_html(str(e))}")
			frappe.log_error(title=f"ProcureHub: order for {supplier} on {award.name} failed")
	award.reload()
	done = all(line.purchase_order or line.blanket_order for line in award.items)
	award.db_set(
		{
			"status": "Ordered" if done else "Confirmed",
			"orders_created": len(
				{line.purchase_order or line.blanket_order for line in award.items} - {None, ""}
			),
		},
		update_modified=False,
	)
	if failed:
		notify(
			[tender.buyer or award.owner],
			_("Some orders for {0} could not be created").format(tender.title),
			"\n".join(failed),
			AWARD,
			award.name,
		)
	if made:
		for b in {line.bid for line in award.items}:
			bid = frappe.get_doc(BID, b)
			orders = sorted(
				{line.purchase_order or line.blanket_order for line in award.items if line.bid == b}
				- {None, ""}
			)
			emails.award_notice(award, bid, "Confirmed", orders)
	publish("award", tender=award.tender)
	return made


def _warehouse(tender) -> str | None:
	return tender.deliver_to or setting("default_warehouse")


def _item_code(line) -> str:
	code = line.item_code or setting("default_item")
	if not code:
		frappe.throw(
			_("Line {0} has no item: set 'Item for Lines Without an Item' in ProcureHub Settings.").format(
				line.idx
			)
		)
	return code


def _purchase_order(tender, award, supplier: str, lines: list) -> str:
	items = {r.name: r for r in tender.items}
	today = getdate(nowdate())
	bid_lead = {
		b.name: cint(b.lead_time_days)
		for b in frappe.get_all(BID, filters={"tender": tender.name}, fields=["name", "lead_time_days"])
	}
	po = frappe.new_doc("Purchase Order")
	po.update(
		{
			"supplier": supplier,
			"company": tender.company,
			"transaction_date": today,
			"currency": lines[0].bid_currency or tender.currency,
			"ignore_pricing_rule": 1,
			"procure_tender": tender.name,
			"procure_award": award.name,
		}
	)
	for line in lines:
		item = items.get(line.tender_item)
		code = _item_code(line)
		due = (
			getdate(item.required_by)
			if item and item.required_by
			else add_days(today, bid_lead.get(line.bid) or 14)
		)
		row = {
			"item_code": code,
			"qty": flt(line.qty),
			"uom": line.uom,
			"rate": flt(line.rate),
			"schedule_date": max(due, today),
			"description": line.description,
		}
		if frappe.get_cached_value("Item", code, "is_stock_item"):
			warehouse = _warehouse(tender)
			if not warehouse:
				frappe.throw(
					_(
						"Set the tender's 'Deliver To' warehouse (or a default warehouse in ProcureHub Settings)."
					)
				)
			row["warehouse"] = warehouse
		if item and item.material_request:
			row.update(
				material_request=item.material_request, material_request_item=item.material_request_item
			)
		po.append("items", row)
	po.schedule_date = min(r.schedule_date for r in po.items)
	po.flags.ignore_permissions = True
	po.run_method("set_missing_values")
	po.insert()
	if setting_int("submit_purchase_orders", 0):
		po.submit()
	return po.name


def _blanket_order(tender, award, supplier: str, lines: list) -> str:
	today = getdate(nowdate())
	bo = frappe.get_doc(
		{
			"doctype": "Blanket Order",
			"blanket_order_type": "Purchasing",
			"supplier": supplier,
			"company": tender.company,
			"from_date": tender.framework_from or today,
			"to_date": tender.framework_to or add_days(today, 365),
			"procure_tender": tender.name,
			"procure_award": award.name,
			"items": [
				{"item_code": _item_code(line), "qty": flt(line.qty), "rate": flt(line.rate)}
				for line in lines
			],
		}
	)
	bo.flags.ignore_permissions = True
	bo.insert()
	if setting_int("submit_purchase_orders", 0):
		bo.submit()
	return bo.name


def on_order_cancel(doc, method=None) -> None:
	"""A cancelled Purchase or Blanket Order frees its award lines, so the order can be made again."""
	field = "purchase_order" if doc.doctype == "Purchase Order" else "blanket_order"
	awards = set()
	for row in frappe.get_all("Procure Award Item", filters={field: doc.name}, fields=["name", "parent"]):
		frappe.db.set_value("Procure Award Item", row.name, field, None, update_modified=False)
		awards.add(row.parent)
	for name in awards:
		if frappe.db.get_value(AWARD, name, "status") == "Ordered":
			frappe.db.set_value(AWARD, name, "status", "Confirmed", update_modified=False)
		publish("award", award=name)
