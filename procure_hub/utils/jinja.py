"""Helpers for ProcureHub's print formats and emails."""

import frappe
from frappe.utils import flt

from procure_hub.utils.permissions import is_office


def procure_company(company: str | None = None) -> frappe._dict:
	"""The company's name, logo and address for letterheads."""
	company = company or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return frappe._dict(name="", logo=None, address="")
	address = frappe.db.sql(
		"""select a.address_line1, a.address_line2, a.city, a.country from `tabAddress` a
		join `tabDynamic Link` l on l.parent = a.name and l.parenttype = 'Address'
		where l.link_doctype = 'Company' and l.link_name = %s order by a.is_primary_address desc limit 1""",
		company,
		as_dict=True,
	)
	text = (
		", ".join(
			filter(
				None,
				[address[0].address_line1, address[0].address_line2, address[0].city, address[0].country],
			)
		)
		if address
		else ""
	)
	return frappe._dict(
		name=company, logo=frappe.get_cached_value("Company", company, "company_logo"), address=text
	)


def procure_ranking(tender: str) -> list:
	"""Opened bids of a tender, best first, for the evaluation report."""
	rows = frappe.get_all(
		"Procure Bid",
		filters={"tender": tender, "status": ("not in", ("Draft", "Submitted", "Withdrawn"))},
		fields=[
			"name",
			"supplier",
			"vendor_name",
			"status",
			"technical_score",
			"price_score",
			"combined_score",
			"rank",
			"currency",
			"total_amount",
			"evaluated_total",
			"abnormally_low",
			"arithmetic_corrected",
			"seal_verified",
			"disqualified_reason",
		],
	)
	if not is_office():
		# printing a tender is allowed to its committee, prices are not
		for r in rows:
			r.update(
				price_score=None, combined_score=None, rank=None, total_amount=None, evaluated_total=None
			)
	return sorted(
		rows, key=lambda r: (r.rank or 999, -flt(r.combined_score), flt(r.evaluated_total) or float("inf"))
	)


def procure_bid_lines(bid: str) -> list:
	return frappe.get_all(
		"Procure Bid Item",
		filters={"parent": bid, "parenttype": "Procure Bid"},
		fields=["description", "item_code", "qty", "uom", "rate", "amount", "compliance", "lead_time_days"],
		order_by="idx asc",
	)


def procure_award_lines(award: str, supplier: str | None = None) -> list:
	filters = {"parent": award, "parenttype": "Procure Award"}
	if supplier:
		filters["supplier"] = supplier
	return frappe.get_all(
		"Procure Award Item",
		filters=filters,
		fields=[
			"description",
			"item_code",
			"lot",
			"supplier",
			"vendor_name",
			"qty",
			"uom",
			"rate",
			"bid_currency",
			"amount",
			"purchase_order",
			"blanket_order",
		],
		order_by="idx asc",
	)
