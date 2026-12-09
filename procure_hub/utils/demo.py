"""Sample data, made through ProcureHub's real flows: vendors register and are approved, a tender is published,
vendors submit sealed bids, the committee opens them and scores them, and the award is approved and in its
standstill period. A second tender is still open for bids. Needs ERPNext's setup wizard (a company)."""

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from procure_hub.utils import awards, bidding, evaluation, files, tenders, vendors
from procure_hub.utils.settings import clear_cache

DOMAIN = "procurehub.example"
STAFF = [
	# email, first name, roles, committee role
	(
		f"buyer@{DOMAIN}",
		"Bina Buyer",
		["Procurement Officer", "Tender Committee Member"],
		"Opening and Evaluation",
	),
	(
		f"engineer@{DOMAIN}",
		"Emre Engineer",
		["Tender Evaluator", "Tender Committee Member"],
		"Opening and Evaluation",
	),
]
VENDORS = [
	# company, country-agnostic contact, technical scores (quality, delivery, warranty), price factor
	("Northwind Computers Ltd", "Nadia North", (8, 7, 9), 1.00),
	("Bluepeak Systems", "Ben Peak", (7, 9, 6), 0.92),
	("Cedar Office Tech", "Chen Cedar", (5, 6, 5), 0.85),
	("Delta Digital Supplies", "Dana Delta", (9, 8, 8), 1.12),
]
ITEMS = [
	("PH-LAPTOP", 'Business Laptop 14"', 25, 900.0),
	("PH-MONITOR", '27" Monitor', 25, 230.0),
	("PH-DOCK", "USB-C Docking Station", 25, 140.0),
]
PDF = b"%PDF-1.4\n% ProcureHub sample document\n"


def load() -> dict:
	frappe.flags.in_procure_demo = True
	user = frappe.session.user
	try:
		return _load()
	finally:
		frappe.set_user(user)
		frappe.flags.in_procure_demo = False
		clear_cache()


def _company() -> str:
	company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
		"Company", {}, "name"
	)
	if not company:
		frappe.throw(_("Run the ERPNext setup wizard first: the sample data needs a company."))
	return company


def _staff() -> list[tuple[str, str]]:
	out = []
	for email, name, roles, committee_role in STAFF:
		if not frappe.db.exists("User", email):
			first, _sep, last = name.partition(" ")
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": first,
					"last_name": last,
					"send_welcome_email": 0,
					"roles": [{"role": r} for r in roles],
				}
			).insert(ignore_permissions=True)
		out.append((email, committee_role))
	return out


def _items() -> None:
	group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
	uom = "Nos" if frappe.db.exists("UOM", "Nos") else frappe.db.get_value("UOM", {}, "name")
	for code, name, _qty, rate in ITEMS:
		if not frappe.db.exists("Item", code):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": code,
					"item_name": name,
					"item_group": group,
					"stock_uom": uom,
					"is_stock_item": 0,
					"is_purchase_item": 1,
					"valuation_rate": rate,
				}
			).insert(ignore_permissions=True)


def _vendor(company_name: str, contact: str, category: str) -> str:
	if frappe.db.exists("Supplier", {"supplier_name": company_name}):
		supplier = frappe.db.get_value("Supplier", {"supplier_name": company_name}, "name")
		if frappe.db.exists("Procure Vendor", supplier):
			return supplier
	email = f"{contact.split(maxsplit=1)[0].lower()}@{company_name.split(maxsplit=1)[0].lower()}.{DOMAIN}"
	reg = frappe.get_doc(
		{
			"doctype": "Procure Vendor Registration",
			"company_name": company_name,
			"legal_type": "Company",
			"country": frappe.db.get_value("Company", _company(), "country") or "United Kingdom",
			"contact_name": contact,
			"contact_email": email,
			"tax_id": f"TX-{abs(hash(company_name)) % 10**7:07d}",
			"business_description": _("IT hardware and accessories"),
			"status": "Submitted",
			"submitted_on": now_datetime(),
			"categories": [{"category": category}],
			"accept_code_of_conduct": 1,
			"no_conflict_of_interest": 1,
			"declared_by": contact,
			"declared_on": now_datetime(),
		}
	)
	reg.flags.ignore_permissions = True
	reg.insert()
	for document_type, _mandatory in vendors.required_documents([category]):
		url = files.attach(reg.doctype, reg.name, f"{frappe.scrub(document_type)}.pdf", PDF)
		has_expiry = frappe.db.get_value("Procure Document Type", document_type, "has_expiry")
		reg.append(
			"documents",
			{
				"document_type": document_type,
				"document_number": f"DOC-{reg.name[-5:]}",
				"attachment": url,
				"expiry_date": add_days(nowdate(), 300) if has_expiry else None,
			},
		)
	reg.save()
	reg.update({"reviewed_by": frappe.session.user, "reviewed_on": now_datetime()})
	return vendors.approve(reg)


def _tender(company: str, category: str, staff, title: str, template: str, published_days: int):
	tender = tenders.new_tender(category, company)
	tender.update(
		{
			"title": title,
			"tender_type": "Open Tender",
			"evaluation_template": template,
			"estimated_budget": 32000,
			"description": _(
				"<p>Supply of laptops, monitors and docking stations for the new office, with three years of warranty.</p>"
			),
			"delivery_terms": _("Delivered to our head office within 30 days of the order."),
			"payment_terms": _("30 days after delivery."),
			"submission_deadline": add_to_date(now_datetime(), days=published_days),
			"clarification_deadline": add_to_date(now_datetime(), days=max(published_days - 1, 0), hours=1),
			"committee": [{"user": u, "committee_role": r} for u, r in staff],
			"opening_quorum": 2,
		}
	)
	tenders.apply_template(tender)
	tender.set("items", [])
	for code, name, qty, rate in ITEMS:
		tender.append(
			"items",
			{
				"item_code": code,
				"item_name": name,
				"description": name,
				"qty": qty,
				"uom": frappe.db.get_value("Item", code, "stock_uom"),
				"target_rate": rate,
				"required_by": add_days(nowdate(), 45),
			},
		)
	tender.insert(ignore_permissions=True)
	tender.submit()
	return frappe.get_doc("Procure Tender", tender.name)


def _bid(tender, supplier: str, factor: float, submit: bool = True) -> None:
	vendor = frappe.db.get_value("Procure Vendor", supplier, "*", as_dict=True)
	data = {
		"currency": tender.currency,
		"lead_time_days": 21,
		"payment_terms": _("30 days"),
		"lines": [
			{
				"tender_item": i.name,
				"qty": i.qty,
				"rate": round(i.target_rate * factor, 2),
				"compliance": "Full",
				"lead_time_days": 21,
				"brand": supplier.split(maxsplit=1)[0],
			}
			for i in tender.items
		],
		"responses": [
			{
				"criterion": c.criterion,
				"compliance": "Complies",
				"response": _("See our proposal: {0}").format(c.criterion),
			}
			for c in tender.criteria
		],
		"notes": _("Three-year on-site warranty included."),
	}
	if submit:
		bidding.submit(tender.name, vendor, data, {"accept_terms": 1, "no_collusion": 1})
	else:
		bidding.save_draft(tender.name, vendor, data)


def _load() -> dict:
	company = _company()
	category = "IT Equipment and Software"
	if not frappe.db.exists("Procure Category", category):
		frappe.throw(_("Category {0} is missing: reinstall ProcureHub's starter data.").format(category))
	if frappe.db.exists("Procure Tender", {"title": "Office laptops and screens"}):
		frappe.throw(_("The sample data is already loaded."))
	_items()
	staff = _staff()
	suppliers = [_vendor(name, contact, category) for name, contact, _s, _f in VENDORS]
	template = (
		"Goods - Quality and Price"
		if frappe.db.exists("Procure Evaluation Template", "Goods - Quality and Price")
		else None
	)

	# tender 1: bids in, opened, evaluated and awarded (in its standstill period)
	t1 = _tender(company, category, staff, "Office laptops and screens", template, 7)
	for supplier, (_n, _c, _scores, factor) in zip(suppliers, VENDORS, strict=True):
		_bid(t1, supplier, factor)
	question = tenders.ask(t1, suppliers[0], _("Can we offer a 15-inch model instead of 14-inch?"))
	tenders.answer(question, _("<p>Yes, if it weighs under 1.8 kg.</p>"), 1)
	# the deadline passes
	t1.db_set(
		{
			"submission_deadline": add_to_date(now_datetime(), minutes=-30),
			"clarification_deadline": None,
			"opening_on": None,
		},
		update_modified=False,
	)
	tenders.close(t1.name)
	opening = frappe.db.get_value("Procure Bid Opening", {"tender": t1.name, "status": "Scheduled"})
	for user, _role in staff:
		frappe.set_user(user)
		bidding.confirm_presence(opening, _("Present"))
	frappe.set_user("Administrator")
	bidding.open_envelopes(opening)
	by_supplier = {s: v[2] for s, v in zip(suppliers, VENDORS, strict=True)}
	for name in frappe.get_all(
		"Procure Evaluation", filters={"tender": t1.name, "docstatus": 0}, pluck="name"
	):
		sheet = frappe.get_doc("Procure Evaluation", name)
		sheet.no_conflict = 1
		for row in sheet.scores:
			scores = by_supplier.get(row.supplier, (5, 5, 5))
			index = (
				[c.criterion for c in t1.criteria].index(row.criterion)
				if row.criterion in [c.criterion for c in t1.criteria]
				else 0
			)
			if row.criterion_type == "Pass/Fail":
				row.passed = "Pass"
			else:
				row.score = min(
					scores[index % 3] + (1 if sheet.evaluator.startswith("engineer") else 0),
					row.max_score or 10,
				)
		sheet.flags.ignore_permissions = True
		sheet.submit()
	evaluation.finish(t1.name)
	award = awards.draft(t1.name)
	awards.request_approval(award)
	doc = frappe.get_doc("Procure Award", award)
	while doc.status == "Pending Approval":
		awards.act(award, "Approved", _("Within budget"))
		doc = frappe.get_doc("Procure Award", award)
	doc.submit()

	# tender 2: still open for bids, one bid sealed and one draft
	t2 = _tender(company, category, staff, "Meeting room displays", template, 10)
	_bid(t2, suppliers[1], 0.95)
	_bid(t2, suppliers[2], 0.9, submit=False)

	for supplier in suppliers:
		vendors.refresh_stats(supplier)
	return {
		"vendors": len(suppliers),
		"awarded_tender": t1.name,
		"award": award,
		"open_tender": t2.name,
		"staff": [u for u, _r in staff],
	}
