# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

from procure_hub.utils.evaluation import matrix
from procure_hub.utils.permissions import is_office


def execute(filters=None):
	"""A tender's item-by-item price comparison: every bidder's unit price in the tender's currency, the lowest
	price and who offered it, against the target price."""
	filters = frappe._dict(filters or {})
	if not filters.tender:
		return [], []
	if not is_office():
		frappe.throw(_("Prices are for procurement managers and officers."), frappe.PermissionError)
	m = matrix(filters.tender)
	if not m["show_prices"]:
		frappe.msgprint(_("The prices of this tender haven't been opened yet."))
		return [], []
	bids = [b for b in m["bids"] if b.get("lines")]
	cols = [
		{"fieldname": "description", "label": _("Item"), "fieldtype": "Data", "width": 220},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 70},
		{
			"fieldname": "target_rate",
			"label": _("Target"),
			"fieldtype": "Currency",
			"options": "currency",
			"width": 100,
		},
	]
	for i, b in enumerate(bids):
		cols.append(
			{
				"fieldname": f"b{i}",
				"label": b["vendor_name"],
				"fieldtype": "Currency",
				"options": "currency",
				"width": 130,
			}
		)
	cols += [
		{
			"fieldname": "lowest",
			"label": _("Lowest"),
			"fieldtype": "Currency",
			"options": "currency",
			"width": 110,
		},
		{"fieldname": "lowest_by", "label": _("Lowest By"), "fieldtype": "Data", "width": 160},
		{"fieldname": "against_target", "label": _("vs Target %"), "fieldtype": "Percent", "width": 100},
		{
			"fieldname": "currency",
			"label": _("Currency"),
			"fieldtype": "Link",
			"options": "Currency",
			"hidden": 1,
		},
	]
	rows = []
	for item in m["items"]:
		row = {
			"description": item["description"],
			"qty": item["qty"],
			"target_rate": item["target_rate"],
			"currency": m["tender"]["currency"],
		}
		best, best_by = None, None
		for i, b in enumerate(bids):
			line = b["lines"].get(item["key"])
			rate = (
				flt(line["rate_tc"])
				if line and line["compliance"] != "No Bid" and flt(line["rate_tc"]) > 0
				else None
			)
			row[f"b{i}"] = rate
			if rate is not None and (best is None or rate < best):
				best, best_by = rate, b["vendor_name"]
		row.update(lowest=best, lowest_by=best_by)
		if best and flt(item["target_rate"]):
			row["against_target"] = round(
				(best - flt(item["target_rate"])) / flt(item["target_rate"]) * 100, 1
			)
		rows.append(row)
	total = {"description": _("Evaluated total"), "currency": m["tender"]["currency"]}
	for i, b in enumerate(bids):
		total[f"b{i}"] = b["evaluated_total"]
	rows.append(total)
	summary = [
		{
			"label": b["vendor_name"],
			"value": f"{_('Rank')} {b['rank'] or '—'} · {flt(b['combined_score'], 1)}",
			"datatype": "Data",
			"indicator": "green" if b["rank"] == 1 else "blue",
		}
		for b in bids
	]
	return cols, rows, None, None, summary
