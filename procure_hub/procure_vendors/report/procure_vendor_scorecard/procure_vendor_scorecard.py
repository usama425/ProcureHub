# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	"""Each vendor's latest rating with its measures, and how it moved since the rating before."""
	filters = frappe._dict(filters or {})
	vendor_filters = {"status": ("!=", "Inactive")}
	if filters.vendor:
		vendor_filters["name"] = filters.vendor
	if filters.grade:
		vendor_filters["rating_grade"] = filters.grade
	rows = []
	for v in frappe.get_all(
		"Procure Vendor", filters=vendor_filters, fields=["name", "vendor_name", "status", "rating_grade"]
	):
		ratings = frappe.get_all(
			"Procure Vendor Rating",
			filters={"vendor": v.name},
			fields=["name", "score", "grade", "to_date"],
			order_by="to_date desc, creation desc",
			limit=2,
		)
		if not ratings:
			continue
		latest = ratings[0]
		measures = {
			c.component: c.value
			for c in frappe.get_all(
				"Procure Rating Component",
				filters={"parent": latest.name, "parenttype": "Procure Vendor Rating"},
				fields=["component", "value", "weight"],
			)
			if flt(c.weight)
		}
		rows.append(
			{
				"vendor": v.name,
				"vendor_name": v.vendor_name,
				"status": v.status,
				"rating": latest.name,
				"rated_on": latest.to_date,
				"score": latest.score,
				"grade": latest.grade,
				"change": round(flt(latest.score) - flt(ratings[1].score), 1) if len(ratings) > 1 else None,
				"delivery": measures.get("Delivery"),
				"quality": measures.get("Quality"),
				"price": measures.get("Price"),
				"responsiveness": measures.get("Responsiveness"),
				"feedback": measures.get("Feedback"),
			}
		)
	rows.sort(key=lambda r: -flt(r["score"]))
	grades = {g: sum(1 for r in rows if r["grade"] == g) for g in "ABCD"}
	chart = (
		{
			"data": {
				"labels": list(grades),
				"datasets": [{"name": _("Vendors"), "values": list(grades.values())}],
			},
			"type": "donut",
			"colors": ["#2f9e44", "#1c7ed6", "#f59f00", "#e03131"],
		}
		if rows
		else None
	)
	return columns(), rows, None, chart


def columns():
	pct = {"fieldtype": "Percent", "width": 95}
	return [
		{
			"fieldname": "vendor",
			"label": _("Vendor"),
			"fieldtype": "Link",
			"options": "Procure Vendor",
			"width": 140,
		},
		{"fieldname": "vendor_name", "label": _("Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "grade", "label": _("Grade"), "fieldtype": "Data", "width": 65},
		{"fieldname": "score", "label": _("Score"), **pct},
		{"fieldname": "change", "label": _("Change"), "fieldtype": "Float", "precision": 1, "width": 80},
		{"fieldname": "delivery", "label": _("On Time"), **pct},
		{"fieldname": "quality", "label": _("Quality"), **pct},
		{"fieldname": "price", "label": _("Price"), **pct},
		{"fieldname": "responsiveness", "label": _("Responsive"), **pct},
		{"fieldname": "feedback", "label": _("Feedback"), **pct},
		{"fieldname": "rated_on", "label": _("Rated On"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "rating",
			"label": _("Rating"),
			"fieldtype": "Link",
			"options": "Procure Vendor Rating",
			"width": 140,
		},
	]
