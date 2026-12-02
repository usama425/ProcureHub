# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from procure_hub.utils.reports import conditions, period, tender_condition


def execute(filters=None):
	"""Questions from bidders and how fast they were answered."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 90)
	where, values = conditions(
		filters, {"tender": "c.tender", "status": "c.status", "supplier": "c.supplier"}
	)
	where += tender_condition("c.tender")
	values.update(start=start, end=end)
	rows = frappe.db.sql(
		f"""select c.name, c.tender, c.tender_title, c.supplier, c.vendor_name, c.status, c.question, c.asked_on, c.answered_on,
			c.answered_by, c.publish_to_all
		from `tabProcure Tender Clarification` c
		where c.asked_on between %(start)s and %(end)s{where}
		order by c.asked_on desc""",
		values,
		as_dict=True,
	)
	now = now_datetime()
	for r in rows:
		end_time = r.answered_on or now
		r.hours = round((end_time - r.asked_on).total_seconds() / 3600, 1) if r.asked_on else None
	answered = [flt(r.hours) for r in rows if r.status == "Answered" and r.hours is not None]
	summary = [
		{"label": _("Questions"), "value": len(rows), "datatype": "Int", "indicator": "blue"},
		{
			"label": _("Still open"),
			"value": sum(1 for r in rows if r.status == "Open"),
			"datatype": "Int",
			"indicator": "orange",
		},
		{
			"label": _("Average hours to answer"),
			"value": round(sum(answered) / len(answered), 1) if answered else 0,
			"datatype": "Float",
			"indicator": "green",
		},
	]
	return columns(), rows, None, None, summary


def columns():
	return [
		{
			"fieldname": "name",
			"label": _("Question"),
			"fieldtype": "Link",
			"options": "Procure Tender Clarification",
			"width": 140,
		},
		{
			"fieldname": "tender",
			"label": _("Tender"),
			"fieldtype": "Link",
			"options": "Procure Tender",
			"width": 130,
		},
		{"fieldname": "vendor_name", "label": _("Asked By"), "fieldtype": "Data", "width": 150},
		{"fieldname": "question", "label": _("Question"), "fieldtype": "Data", "width": 280},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "asked_on", "label": _("Asked"), "fieldtype": "Datetime", "width": 150},
		{
			"fieldname": "hours",
			"label": _("Hours to Answer"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 120,
		},
		{"fieldname": "publish_to_all", "label": _("Published"), "fieldtype": "Check", "width": 85},
		{
			"fieldname": "answered_by",
			"label": _("Answered By"),
			"fieldtype": "Link",
			"options": "User",
			"width": 150,
		},
	]
