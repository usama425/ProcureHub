# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

from procure_hub.utils.reports import conditions, pct, period

GROUPS = {
	"Tender": "t.name",
	"Category": "t.category",
	"Buyer": "t.buyer",
	"Month": "date_format(t.awarded_on, '%%Y-%%m')",
}


def execute(filters=None):
	"""What tendering saved: awarded value against the estimated budget, and against the lowest prices offered."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 365)
	group_by = filters.group_by if filters.group_by in GROUPS else "Tender"
	where, values = conditions(
		filters, {"company": "t.company", "category": "t.category", "buyer": "t.buyer"}
	)
	values.update(start=start, end=end)
	rows = frappe.db.sql(
		f"""select {GROUPS[group_by]} as grp, count(*) as tenders, sum(t.estimated_budget) as budget,
			sum(t.awarded_value) as awarded, sum(a.lowest_total) as lowest, sum(t.bids_received) as bids,
			max(t.currency) as currency, max(t.title) as title
		from `tabProcure Tender` t
		left join `tabProcure Award` a on a.name = t.award
		where t.docstatus = 1 and t.status = 'Awarded' and t.awarded_on between %(start)s and %(end)s{where}
		group by grp order by awarded desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.group = r.grp or _("Not set")
		budgeted = flt(r.budget)
		r.savings = round(budgeted - flt(r.awarded), 2) if budgeted else None
		r.savings_percent = pct(budgeted - flt(r.awarded), budgeted) if budgeted else None
		r.above_lowest = round(flt(r.awarded) - flt(r.lowest), 2) if flt(r.lowest) else None
	chart = (
		{
			"data": {
				"labels": [str(r.title if group_by == "Tender" else r.group) for r in rows[:15]],
				"datasets": [
					{"name": _("Budget"), "values": [flt(r.budget) for r in rows[:15]]},
					{"name": _("Awarded"), "values": [flt(r.awarded) for r in rows[:15]]},
				],
			},
			"type": "bar",
			"colors": ["#adb5bd", "#2f9e44"],
		}
		if rows
		else None
	)
	budget = sum(flt(r.budget) for r in rows if flt(r.budget))
	awarded_budgeted = sum(flt(r.awarded) for r in rows if flt(r.budget))
	summary = [
		{
			"label": _("Awarded"),
			"value": sum(flt(r.awarded) for r in rows),
			"datatype": "Currency",
			"indicator": "blue",
		},
		{
			"label": _("Saved against the budget"),
			"value": budget - awarded_budgeted,
			"datatype": "Currency",
			"indicator": "green",
		},
		{
			"label": _("Saving %"),
			"value": pct(budget - awarded_budgeted, budget) or 0,
			"datatype": "Percent",
			"indicator": "green",
		},
	]
	return columns(group_by), rows, None, chart, summary


def columns(group_by):
	group = {"fieldname": "group", "label": _(group_by), "fieldtype": "Data", "width": 160}
	if group_by == "Tender":
		group.update(fieldtype="Link", options="Procure Tender")
	return [
		group,
		{
			"fieldname": "title",
			"label": _("Title"),
			"fieldtype": "Data",
			"width": 200,
			"hidden": int(group_by != "Tender"),
		},
		{"fieldname": "tenders", "label": _("Tenders"), "fieldtype": "Int", "width": 80},
		{"fieldname": "bids", "label": _("Bids"), "fieldtype": "Int", "width": 70},
		{"fieldname": "budget", "label": _("Budget"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "awarded", "label": _("Awarded"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "savings", "label": _("Saved"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "savings_percent", "label": _("Saved %"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "lowest", "label": _("At the Lowest Prices"), "fieldtype": "Currency", "width": 150},
		{
			"fieldname": "above_lowest",
			"label": _("Paid Above the Lowest"),
			"fieldtype": "Currency",
			"width": 160,
		},
	]
