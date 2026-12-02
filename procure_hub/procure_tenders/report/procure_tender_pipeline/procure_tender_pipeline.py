# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import now_datetime

from procure_hub.utils.reports import conditions, tender_condition


def execute(filters=None):
	"""Every tender with its stage, deadline, how vendors responded and the bids it got."""
	filters = frappe._dict(filters or {})
	where, values = conditions(
		filters,
		{
			"status": "t.status",
			"category": "t.category",
			"tender_type": "t.tender_type",
			"buyer": "t.buyer",
			"company": "t.company",
		},
	)
	if not filters.include_closed:
		where += " and t.status not in ('Awarded', 'No Award', 'Cancelled')"
	where += tender_condition("t.name")
	rows = frappe.db.sql(
		f"""select t.name, t.title, t.status, t.tender_type, t.category, t.buyer, t.published_on, t.submission_deadline,
			t.bids_received, t.bids_opened, t.qualified_bids, t.recommended_supplier, t.award, t.awarded_value, t.currency,
			(select count(*) from `tabProcure Tender Invitation` i where i.parent = t.name and i.parenttype = 'Procure Tender' and i.invited_on is not null) as invited,
			(select count(*) from `tabProcure Tender Invitation` i where i.parent = t.name and i.parenttype = 'Procure Tender' and i.viewed_on is not null) as viewed,
			(select count(*) from `tabProcure Tender Invitation` i where i.parent = t.name and i.parenttype = 'Procure Tender' and i.response = 'Declined') as declined,
			(select count(*) from `tabProcure Tender Clarification` c where c.tender = t.name and c.status = 'Open') as open_questions
		from `tabProcure Tender` t
		where t.docstatus < 2{where}
		order by t.submission_deadline asc""",
		values,
		as_dict=True,
	)
	now = now_datetime()
	for r in rows:
		r.days_left = (
			round((r.submission_deadline - now).total_seconds() / 86400, 1)
			if r.status == "Published" and r.submission_deadline
			else None
		)
	stages = {}
	for r in rows:
		stages[r.status] = stages.get(r.status, 0) + 1
	chart = (
		{
			"data": {
				"labels": [_(s) for s in stages],
				"datasets": [{"name": _("Tenders"), "values": list(stages.values())}],
			},
			"type": "bar",
			"colors": ["#3b5bdb"],
		}
		if rows
		else None
	)
	summary = [
		{
			"label": _("Open for bids"),
			"value": stages.get("Published", 0),
			"datatype": "Int",
			"indicator": "blue",
		},
		{
			"label": _("Waiting to be opened"),
			"value": stages.get("Closed", 0),
			"datatype": "Int",
			"indicator": "orange",
		},
		{
			"label": _("Being evaluated"),
			"value": stages.get("Under Evaluation", 0),
			"datatype": "Int",
			"indicator": "purple",
		},
		{
			"label": _("Ready to award"),
			"value": stages.get("Evaluated", 0),
			"datatype": "Int",
			"indicator": "green",
		},
	]
	return columns(), rows, None, chart, summary


def columns():
	return [
		{
			"fieldname": "name",
			"label": _("Tender"),
			"fieldtype": "Link",
			"options": "Procure Tender",
			"width": 140,
		},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 220},
		{"fieldname": "status", "label": _("Stage"), "fieldtype": "Data", "width": 120},
		{"fieldname": "tender_type", "label": _("Type"), "fieldtype": "Data", "width": 130},
		{
			"fieldname": "category",
			"label": _("Category"),
			"fieldtype": "Link",
			"options": "Procure Category",
			"width": 150,
		},
		{"fieldname": "submission_deadline", "label": _("Bids Due"), "fieldtype": "Datetime", "width": 150},
		{
			"fieldname": "days_left",
			"label": _("Days Left"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 85,
		},
		{"fieldname": "invited", "label": _("Invited"), "fieldtype": "Int", "width": 75},
		{"fieldname": "viewed", "label": _("Viewed"), "fieldtype": "Int", "width": 75},
		{"fieldname": "declined", "label": _("Declined"), "fieldtype": "Int", "width": 80},
		{"fieldname": "bids_received", "label": _("Bids"), "fieldtype": "Int", "width": 65},
		{"fieldname": "qualified_bids", "label": _("Qualified"), "fieldtype": "Int", "width": 80},
		{"fieldname": "open_questions", "label": _("Open Questions"), "fieldtype": "Int", "width": 110},
		{
			"fieldname": "recommended_supplier",
			"label": _("Recommended"),
			"fieldtype": "Link",
			"options": "Supplier",
			"width": 150,
		},
		{"fieldname": "buyer", "label": _("Buyer"), "fieldtype": "Link", "options": "User", "width": 150},
	]
