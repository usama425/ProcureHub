"""Vendor ratings from what actually happened: deliveries on time and accepted (ERPNext Purchase Receipts
against Purchase Orders), price competitiveness in tenders, answering invitations, and buyers' feedback."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from procure_hub.utils.calculations import (
	feedback_share,
	on_time_share,
	price_competitiveness,
	quality_share,
	rating,
	responsiveness,
)
from procure_hub.utils.notify import notify, users_with_roles
from procure_hub.utils.permissions import MANAGER
from procure_hub.utils.settings import setting, setting_float, setting_int

GRADE_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3}


def measures(supplier: str, from_date, to_date) -> dict:
	deliveries = frappe.db.sql(
		"""select pr.posting_date, poi.schedule_date
		from `tabPurchase Receipt Item` pri
		join `tabPurchase Receipt` pr on pr.name = pri.parent
		join `tabPurchase Order Item` poi on poi.name = pri.purchase_order_item
		where pr.supplier = %(s)s and pr.docstatus = 1 and pr.is_return = 0
			and pr.posting_date between %(from)s and %(to)s""",
		{"s": supplier, "from": from_date, "to": to_date},
	)
	received, rejected = frappe.db.sql(
		"""select coalesce(sum(pri.received_qty), 0), coalesce(sum(pri.rejected_qty), 0)
		from `tabPurchase Receipt Item` pri join `tabPurchase Receipt` pr on pr.name = pri.parent
		where pr.supplier = %(s)s and pr.docstatus = 1 and pr.is_return = 0
			and pr.posting_date between %(from)s and %(to)s""",
		{"s": supplier, "from": from_date, "to": to_date},
	)[0]
	pairs = []
	for b in frappe.db.sql(
		"""select b.tender, b.evaluated_total from `tabProcure Bid` b
		where b.supplier = %(s)s and b.evaluated_total > 0 and date(b.commercial_opened_on) between %(from)s and %(to)s""",
		{"s": supplier, "from": from_date, "to": to_date},
		as_dict=True,
	):
		lowest = frappe.db.sql(
			"""select min(evaluated_total) from `tabProcure Bid` where tender = %s and evaluated_total > 0
			and status not in ('Disqualified')""",
			b.tender,
		)[0][0]
		pairs.append((lowest, b.evaluated_total))
	tenders = frappe.db.sql_list(
		"""select distinct i.parent from `tabProcure Tender Invitation` i join `tabProcure Tender` t on t.name = i.parent
		where i.supplier = %(s)s and i.parenttype = 'Procure Tender' and i.invited_on is not null
			and date(t.closed_on) between %(from)s and %(to)s""",
		{"s": supplier, "from": from_date, "to": to_date},
	)
	bids = (
		frappe.db.count(
			"Procure Bid",
			{"supplier": supplier, "tender": ("in", tenders), "status": ("not in", ("Draft", "Withdrawn"))},
		)
		if tenders
		else 0
	)
	feedback = frappe.get_all(
		"Procure Vendor Feedback",
		filters={"vendor": supplier, "feedback_date": ("between", (from_date, to_date))},
		pluck="overall",
	)
	return {
		"deliveries": len(deliveries),
		"on_time": sum(1 for r, d in deliveries if r and d and getdate(r) <= getdate(d)),
		"received_qty": flt(received),
		"rejected_qty": flt(rejected),
		"invitations": len(tenders),
		"bids": bids,
		"feedback_count": len(feedback),
		"components": {
			"Delivery": on_time_share(deliveries),
			"Quality": quality_share(received, rejected),
			"Price": price_competitiveness(pairs),
			"Responsiveness": responsiveness(len(tenders), bids),
			"Feedback": feedback_share(feedback),
		},
	}


def rate(supplier: str, to_date=None) -> str | None:
	"""A rating of the vendor over the rating period. Nothing is saved when there is no data at all."""
	to_date = getdate(to_date or nowdate())
	from_date = add_days(to_date, -setting_int("rating_period_days", 90))
	m = measures(supplier, from_date, to_date)
	weights = {
		"Delivery": setting_float("weight_delivery", 35),
		"Quality": setting_float("weight_quality", 30),
		"Price": setting_float("weight_price", 15),
		"Responsiveness": setting_float("weight_responsiveness", 10),
		"Feedback": setting_float("weight_feedback", 10),
	}
	result = rating(
		m["components"],
		weights,
		(setting_float("grade_a", 85), setting_float("grade_b", 70), setting_float("grade_c", 50)),
	)
	if result["score"] is None:
		return None
	evidence = {
		"Delivery": _("{0} of {1} lines on time").format(m["on_time"], m["deliveries"]),
		"Quality": _("{0} rejected of {1}").format(flt(m["rejected_qty"]), flt(m["received_qty"])),
		"Price": "",
		"Responsiveness": _("{0} bids for {1} invitations").format(m["bids"], m["invitations"]),
		"Feedback": _("{0} reviews").format(m["feedback_count"]),
	}
	doc = frappe.get_doc(
		{
			"doctype": "Procure Vendor Rating",
			"vendor": supplier,
			"from_date": from_date,
			"to_date": to_date,
			"score": result["score"],
			"grade": result["grade"],
			"rated_items": m["deliveries"] + m["invitations"] + m["feedback_count"],
			"components": [
				{**line, "value": line["value"] or 0, "evidence": evidence.get(line["component"], "")}
				for line in result["lines"]
			],
			**{
				k: m[k]
				for k in (
					"deliveries",
					"on_time",
					"received_qty",
					"rejected_qty",
					"invitations",
					"bids",
					"feedback_count",
				)
			},
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	frappe.db.set_value(
		"Procure Vendor",
		supplier,
		{"rating_score": result["score"], "rating_grade": result["grade"], "rated_on": to_date},
		update_modified=False,
	)
	if frappe.db.exists("Supplier", supplier):
		frappe.db.set_value("Supplier", supplier, "procure_grade", result["grade"], update_modified=False)
	_watch(supplier, result["grade"])
	return doc.name


def _watch(supplier: str, grade: str) -> None:
	limit = setting("watch_below_grade", "D")
	if not limit or GRADE_ORDER.get(grade, 0) < GRADE_ORDER.get(limit, 3):
		return
	if frappe.db.get_value("Procure Vendor", supplier, "status") != "Active":
		return
	from procure_hub.utils.vendors import set_status

	set_status(supplier, "Under Watch", _("Rated {0}").format(grade))
	notify(
		users_with_roles((MANAGER,)),
		_("{0} is now under watch (grade {1})").format(supplier, grade),
		doctype="Procure Vendor",
		name=supplier,
	)


def rate_all() -> int:
	done = 0
	for supplier in frappe.get_all(
		"Procure Vendor", filters={"status": ("in", ("Active", "Under Watch"))}, pluck="name"
	):
		frappe.db.savepoint("procure_rating")
		try:
			if rate(supplier):
				done += 1
		except Exception:
			frappe.db.rollback(save_point="procure_rating")
			frappe.log_error(title=f"ProcureHub: rating {supplier} failed")
	return done
