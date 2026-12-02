# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from procure_hub.utils.reports import conditions, period


def execute(filters=None):
	"""Every award line: who won what, at which rank, the approvals and the orders created."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 365)
	where, values = conditions(
		filters, {"status": "a.status", "supplier": "i.supplier", "tender": "a.tender"}
	)
	values.update(start=start, end=end)
	rows = frappe.db.sql(
		f"""select a.name as award, a.tender, a.tender_title, a.status, a.creation, i.supplier, i.vendor_name, i.description,
			i.qty, i.uom, i.rate, i.bid_currency, i.amount, i.amount_tender_currency, i.rank, i.is_lowest, i.purchase_order,
			i.blanket_order, a.currency as tender_currency,
			(select group_concat(concat(p.approver_role, ': ', p.status) order by p.level separator ', ') from `tabProcure Award Approval` p
				where p.parent = a.name and p.parenttype = 'Procure Award') as approvals
		from `tabProcure Award` a join `tabProcure Award Item` i on i.parent = a.name and i.parenttype = 'Procure Award'
		where a.docstatus < 2 and a.creation between %(start)s and %(end)s{where}
		order by a.creation desc, i.idx asc""",
		values,
		as_dict=True,
	)
	summary = [
		{"label": _("Awards"), "value": len({r.award for r in rows}), "datatype": "Int", "indicator": "blue"},
		{
			"label": _("Lines not to the best bid"),
			"value": sum(1 for r in rows if (r.rank or 0) > 1),
			"datatype": "Int",
			"indicator": "orange",
		},
		{
			"label": _("Lines without an order"),
			"value": sum(
				1
				for r in rows
				if r.status in ("Confirmed", "Ordered") and not (r.purchase_order or r.blanket_order)
			),
			"datatype": "Int",
			"indicator": "red",
		},
	]
	return columns(), rows, None, None, summary


def columns():
	return [
		{
			"fieldname": "award",
			"label": _("Award"),
			"fieldtype": "Link",
			"options": "Procure Award",
			"width": 130,
		},
		{"fieldname": "tender_title", "label": _("Tender"), "fieldtype": "Data", "width": 180},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "vendor_name", "label": _("Vendor"), "fieldtype": "Data", "width": 160},
		{"fieldname": "description", "label": _("Item"), "fieldtype": "Data", "width": 180},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 70},
		{
			"fieldname": "rate",
			"label": _("Rate"),
			"fieldtype": "Currency",
			"options": "bid_currency",
			"width": 100,
		},
		{
			"fieldname": "amount_tender_currency",
			"label": _("Amount (Tender Currency)"),
			"fieldtype": "Currency",
			"options": "tender_currency",
			"width": 160,
		},
		{"fieldname": "rank", "label": _("Rank"), "fieldtype": "Int", "width": 60},
		{"fieldname": "is_lowest", "label": _("Lowest"), "fieldtype": "Check", "width": 70},
		{"fieldname": "approvals", "label": _("Approvals"), "fieldtype": "Data", "width": 220},
		{
			"fieldname": "purchase_order",
			"label": _("Purchase Order"),
			"fieldtype": "Link",
			"options": "Purchase Order",
			"width": 140,
		},
		{
			"fieldname": "blanket_order",
			"label": _("Blanket Order"),
			"fieldtype": "Link",
			"options": "Blanket Order",
			"width": 130,
		},
		{
			"fieldname": "bid_currency",
			"label": _("Bid Currency"),
			"fieldtype": "Link",
			"options": "Currency",
			"hidden": 1,
		},
		{
			"fieldname": "tender_currency",
			"label": _("Tender Currency"),
			"fieldtype": "Link",
			"options": "Currency",
			"hidden": 1,
		},
	]
