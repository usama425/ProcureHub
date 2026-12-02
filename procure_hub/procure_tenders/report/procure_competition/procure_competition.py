# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt

from procure_hub.utils.reports import conditions, pct, period
from procure_hub.utils.settings import setting_int

GROUPS = {
	"Category": "t.category",
	"Tender Type": "t.tender_type",
	"Buyer": "t.buyer",
	"Month": "date_format(t.closed_on, '%%Y-%%m')",
}


def execute(filters=None):
	"""How much competition tenders get: bids per tender, response to invitations and tenders with too few bids."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 180)
	group_by = filters.group_by if filters.group_by in GROUPS else "Category"
	where, values = conditions(filters, {"company": "t.company", "category": "t.category"})
	values.update(start=start, end=end, few=setting_int("min_bids_warning", 3))
	rows = frappe.db.sql(
		f"""select {GROUPS[group_by]} as grp, count(*) as tenders, sum(t.bids_received) as bids,
			sum(t.bids_received = 0) as no_bids, sum(t.bids_received = 1) as single_bid,
			sum(t.bids_received < %(few)s) as few_bids, sum(t.qualified_bids) as qualified,
			sum((select count(*) from `tabProcure Tender Invitation` i where i.parent = t.name and i.parenttype = 'Procure Tender' and i.invited_on is not null)) as invited
		from `tabProcure Tender` t
		where t.docstatus = 1 and t.closed_on between %(start)s and %(end)s{where}
		group by grp order by tenders desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.group = r.grp or _("Not set")
		r.average_bids = round(flt(r.bids) / cint(r.tenders), 1) if cint(r.tenders) else 0
		r.response_rate = pct(flt(r.bids), flt(r.invited))
		r.competitive_percent = pct(cint(r.tenders) - cint(r.few_bids), cint(r.tenders))
	chart = (
		{
			"data": {
				"labels": [str(r.group) for r in rows],
				"datasets": [{"name": _("Average bids"), "values": [r.average_bids for r in rows]}],
			},
			"type": "bar",
			"colors": ["#3b5bdb"],
		}
		if rows
		else None
	)
	total = sum(cint(r.tenders) for r in rows)
	summary = [
		{"label": _("Tenders closed"), "value": total, "datatype": "Int", "indicator": "blue"},
		{
			"label": _("Average bids"),
			"value": round(sum(flt(r.bids) for r in rows) / total, 1) if total else 0,
			"datatype": "Float",
			"indicator": "green",
		},
		{
			"label": _("With fewer than {0} bids").format(values["few"]),
			"value": sum(cint(r.few_bids) for r in rows),
			"datatype": "Int",
			"indicator": "orange",
		},
		{
			"label": _("Without bids"),
			"value": sum(cint(r.no_bids) for r in rows),
			"datatype": "Int",
			"indicator": "red",
		},
	]
	return columns(group_by), rows, None, chart, summary


def columns(group_by):
	return [
		{"fieldname": "group", "label": _(group_by), "fieldtype": "Data", "width": 170},
		{"fieldname": "tenders", "label": _("Tenders"), "fieldtype": "Int", "width": 80},
		{"fieldname": "invited", "label": _("Invitations"), "fieldtype": "Int", "width": 95},
		{"fieldname": "bids", "label": _("Bids"), "fieldtype": "Int", "width": 70},
		{
			"fieldname": "average_bids",
			"label": _("Bids per Tender"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 120,
		},
		{"fieldname": "response_rate", "label": _("Response Rate %"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "qualified", "label": _("Qualified Bids"), "fieldtype": "Int", "width": 110},
		{"fieldname": "single_bid", "label": _("Single Bid"), "fieldtype": "Int", "width": 90},
		{"fieldname": "no_bids", "label": _("No Bids"), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "competitive_percent",
			"label": _("Competitive %"),
			"fieldtype": "Percent",
			"width": 110,
		},
	]
