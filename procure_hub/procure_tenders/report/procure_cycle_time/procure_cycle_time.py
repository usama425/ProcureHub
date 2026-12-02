# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

from procure_hub.utils.reports import conditions, days_between, period

STEPS = (
	("publish_to_close", "Open for Bids"),
	("close_to_open", "Waiting to Open"),
	("open_to_evaluated", "Evaluation"),
	("evaluated_to_awarded", "Award Decision"),
	("awarded_to_ordered", "To Orders"),
)


def execute(filters=None):
	"""How long each stage of a tender takes, from publishing to the purchase orders."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 365)
	where, values = conditions(
		filters, {"company": "t.company", "category": "t.category", "tender_type": "t.tender_type"}
	)
	values.update(start=start, end=end)
	rows = frappe.db.sql(
		f"""select t.name, t.title, t.category, t.tender_type, t.published_on, t.closed_on, t.opened_on, t.evaluated_on,
			t.awarded_on, a.confirmed_on, a.status as award_status,
			(select min(po.creation) from `tabPurchase Order` po where po.procure_award = a.name and po.docstatus < 2) as ordered_on
		from `tabProcure Tender` t
		left join `tabProcure Award` a on a.name = t.award
		where t.docstatus = 1 and t.published_on between %(start)s and %(end)s{where}
		order by t.published_on desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.publish_to_close = days_between(r.published_on, r.closed_on)
		r.close_to_open = days_between(r.closed_on, r.opened_on)
		r.open_to_evaluated = days_between(r.opened_on, r.evaluated_on)
		r.evaluated_to_awarded = days_between(r.evaluated_on, r.awarded_on)
		r.awarded_to_ordered = days_between(r.awarded_on, r.ordered_on)
		r.total_days = days_between(r.published_on, r.ordered_on or r.awarded_on)
	averages = {}
	for key, _label in STEPS:
		values_ = [flt(r[key]) for r in rows if r[key] is not None]
		averages[key] = round(sum(values_) / len(values_), 1) if values_ else 0
	chart = (
		{
			"data": {
				"labels": [_(label) for _k, label in STEPS],
				"datasets": [{"name": _("Average days"), "values": [averages[k] for k, _l in STEPS]}],
			},
			"type": "bar",
			"colors": ["#f59f00"],
		}
		if rows
		else None
	)
	totals = [flt(r.total_days) for r in rows if r.total_days is not None]
	summary = [
		{"label": _("Tenders"), "value": len(rows), "datatype": "Int", "indicator": "blue"},
		{
			"label": _("Average days to award or order"),
			"value": round(sum(totals) / len(totals), 1) if totals else 0,
			"datatype": "Float",
			"indicator": "orange",
		},
	]
	return columns(), rows, None, chart, summary


def columns():
	day = {"fieldtype": "Float", "precision": 1, "width": 110}
	return [
		{
			"fieldname": "name",
			"label": _("Tender"),
			"fieldtype": "Link",
			"options": "Procure Tender",
			"width": 140,
		},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 200},
		{
			"fieldname": "category",
			"label": _("Category"),
			"fieldtype": "Link",
			"options": "Procure Category",
			"width": 140,
		},
		{"fieldname": "published_on", "label": _("Published"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "publish_to_close", "label": _("Open for Bids (days)"), **day},
		{"fieldname": "close_to_open", "label": _("To Opening (days)"), **day},
		{"fieldname": "open_to_evaluated", "label": _("Evaluation (days)"), **day},
		{"fieldname": "evaluated_to_awarded", "label": _("Award (days)"), **day},
		{"fieldname": "awarded_to_ordered", "label": _("To Order (days)"), **day},
		{"fieldname": "total_days", "label": _("Total (days)"), **day},
		{"fieldname": "award_status", "label": _("Award"), "fieldtype": "Data", "width": 100},
	]
