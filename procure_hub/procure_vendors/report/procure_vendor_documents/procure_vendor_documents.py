# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, nowdate


def execute(filters=None):
	"""Vendor compliance documents that have expired, expire soon or wait to be checked."""
	filters = frappe._dict(filters or {})
	days = cint(filters.days) if filters.days not in (None, "") else 60
	today = getdate(nowdate())
	values = {"until": add_days(today, days)}
	where = ""
	if filters.document_type:
		where += " and d.document_type = %(document_type)s"
		values["document_type"] = filters.document_type
	if filters.vendor:
		where += " and v.name = %(vendor)s"
		values["vendor"] = filters.vendor
	rows = frappe.db.sql(
		f"""select v.name as vendor, v.vendor_name, v.status as vendor_status, v.compliance_status, d.document_type,
			d.document_number, d.expiry_date, d.status, d.verified, d.attachment
		from `tabProcure Vendor Document` d join `tabProcure Vendor` v on v.name = d.parent and d.parenttype = 'Procure Vendor'
		where v.status != 'Inactive' and (d.status = 'Pending Review' or (d.expiry_date is not null and d.expiry_date <= %(until)s)){where}
		order by d.expiry_date asc""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.days_left = (getdate(r.expiry_date) - today).days if r.expiry_date else None
	summary = [
		{
			"label": _("Expired"),
			"value": sum(1 for r in rows if r.days_left is not None and r.days_left < 0),
			"datatype": "Int",
			"indicator": "red",
		},
		{
			"label": _("Expiring within {0} days").format(days),
			"value": sum(1 for r in rows if r.days_left is not None and r.days_left >= 0),
			"datatype": "Int",
			"indicator": "orange",
		},
		{
			"label": _("Waiting to be checked"),
			"value": sum(1 for r in rows if r.status == "Pending Review"),
			"datatype": "Int",
			"indicator": "blue",
		},
	]
	return columns(), rows, None, None, summary


def columns():
	return [
		{
			"fieldname": "vendor",
			"label": _("Vendor"),
			"fieldtype": "Link",
			"options": "Procure Vendor",
			"width": 140,
		},
		{"fieldname": "vendor_name", "label": _("Name"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "document_type",
			"label": _("Document"),
			"fieldtype": "Link",
			"options": "Procure Document Type",
			"width": 180,
		},
		{"fieldname": "document_number", "label": _("Number"), "fieldtype": "Data", "width": 120},
		{"fieldname": "expiry_date", "label": _("Expires"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days_left", "label": _("Days Left"), "fieldtype": "Int", "width": 85},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "verified", "label": _("Verified"), "fieldtype": "Check", "width": 80},
		{
			"fieldname": "compliance_status",
			"label": _("Vendor Compliance"),
			"fieldtype": "Data",
			"width": 150,
		},
	]
