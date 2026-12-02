# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint

from procure_hub.utils.reports import pct, period


def execute(filters=None):
	"""Each vendor's engagement with tenders closed in the period: invited, viewed, declined, bid, qualified, won."""
	filters = frappe._dict(filters or {})
	_f, _t, start, end = period(filters, 365)
	values = {"start": start, "end": end}
	extra = ""
	if filters.category:
		extra = " and t.category = %(category)s"
		values["category"] = filters.category
	invitations = frappe.db.sql(
		f"""select i.supplier, count(*) as invited, sum(i.viewed_on is not null) as viewed, sum(i.response = 'Declined') as declined
		from `tabProcure Tender Invitation` i join `tabProcure Tender` t on t.name = i.parent and i.parenttype = 'Procure Tender'
		where i.invited_on is not null and t.closed_on between %(start)s and %(end)s{extra}
		group by i.supplier""",
		values,
		as_dict=True,
	)
	bids = frappe.db.sql(
		f"""select b.supplier, count(*) as bids, sum(b.status not in ('Draft', 'Submitted', 'Withdrawn')) as opened,
			sum(b.status in ('Qualified', 'Awarded', 'Partially Awarded', 'Not Awarded')) as qualified,
			sum(b.status in ('Awarded', 'Partially Awarded')) as won, sum(b.awarded_amount) as awarded
		from `tabProcure Bid` b join `tabProcure Tender` t on t.name = b.tender
		where b.status not in ('Draft', 'Withdrawn') and t.closed_on between %(start)s and %(end)s{extra}
		group by b.supplier""",
		values,
		as_dict=True,
	)
	rows: dict = {}
	for r in invitations:
		rows[r.supplier] = frappe._dict(
			supplier=r.supplier, invited=r.invited, viewed=r.viewed, declined=r.declined
		)
	for r in bids:
		rows.setdefault(r.supplier, frappe._dict(supplier=r.supplier)).update(r)
	out = []
	for r in rows.values():
		vendor = (
			frappe.db.get_value(
				"Procure Vendor", r.supplier, ["vendor_name", "status", "rating_grade"], as_dict=True
			)
			or {}
		)
		r.vendor_name = vendor.get("vendor_name") or r.supplier
		r.vendor_status = vendor.get("status")
		r.grade = vendor.get("rating_grade")
		r.response_rate = pct(cint(r.get("bids")), cint(r.get("invited")))
		r.win_rate = pct(cint(r.get("won")), cint(r.get("qualified")))
		out.append(r)
	out.sort(key=lambda r: (-cint(r.get("won")), -cint(r.get("bids"))))
	return columns(), out


def columns():
	return [
		{
			"fieldname": "supplier",
			"label": _("Vendor"),
			"fieldtype": "Link",
			"options": "Procure Vendor",
			"width": 140,
		},
		{"fieldname": "vendor_name", "label": _("Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "vendor_status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "grade", "label": _("Grade"), "fieldtype": "Data", "width": 65},
		{"fieldname": "invited", "label": _("Invited"), "fieldtype": "Int", "width": 75},
		{"fieldname": "viewed", "label": _("Viewed"), "fieldtype": "Int", "width": 75},
		{"fieldname": "declined", "label": _("Declined"), "fieldtype": "Int", "width": 80},
		{"fieldname": "bids", "label": _("Bids"), "fieldtype": "Int", "width": 65},
		{"fieldname": "response_rate", "label": _("Response %"), "fieldtype": "Percent", "width": 95},
		{"fieldname": "qualified", "label": _("Qualified"), "fieldtype": "Int", "width": 85},
		{"fieldname": "won", "label": _("Won"), "fieldtype": "Int", "width": 60},
		{"fieldname": "win_rate", "label": _("Win %"), "fieldtype": "Percent", "width": 80},
		{
			"fieldname": "awarded",
			"label": _("Awarded (Bid Currency)"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 150,
		},
	]
