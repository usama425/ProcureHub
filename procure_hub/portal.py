"""Endpoints for the vendor portal (the website pages in www/). Guests can register and browse open tenders;
everything else needs the login of a registered vendor and only ever touches that vendor's own records."""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, get_datetime, now_datetime

from procure_hub.utils import awards, bidding, files, tenders, vendors
from procure_hub.utils.calculations import seconds_left
from procure_hub.utils.identity import require_vendor, vendor_of
from procure_hub.utils.settings import setting


def _dict(value) -> dict:
	return json.loads(value) if isinstance(value, str) else dict(value or {})


# ---------------------------------------------------------------- registration (guests)
@frappe.whitelist(allow_guest=True)
def registration_options() -> dict:
	categories = frappe.get_all(
		"Procure Category",
		filters={"is_active": 1},
		fields=["name", "parent_category", "description"],
		order_by="name asc",
	)
	return {
		"open": cint(setting("vendor_registration_open", 1)),
		"categories": categories,
		"document_types": frappe.get_all(
			"Procure Document Type",
			filters={"is_active": 1},
			fields=["name", "has_expiry", "required_for_all", "description"],
			order_by="name asc",
		),
		"category_documents": frappe.get_all(
			"Procure Category Document",
			filters={"parenttype": "Procure Category"},
			fields=["parent", "document_type", "mandatory"],
		),
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def register_vendor(data) -> dict:
	return vendors.register(_dict(data), getattr(frappe.local, "request_ip", None))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def verify_registration(name: str, key: str) -> str:
	return vendors.verify(name, key)


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=30, seconds=60 * 60)
def registration_for_update(name: str, key: str) -> dict:
	return vendors.for_update(name, key)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def update_registration(name: str, key: str, data) -> str:
	return vendors.update(name, key, _dict(data))


# ---------------------------------------------------------------- tenders
def _vendor_or_none():
	return vendor_of() if frappe.session.user != "Guest" else None


def _visible(name: str):
	tender = frappe.get_doc("Procure Tender", name)
	vendor = _vendor_or_none()
	if not tenders.visible_to(tender, vendor.name if vendor else None):
		frappe.throw(_("This tender doesn't exist or is by invitation only."), frappe.PermissionError)
	return tender, vendor


@frappe.whitelist(allow_guest=True)
def tender_list(search: str | None = None, category: str | None = None, show: str = "open") -> list:
	vendor = _vendor_or_none()
	filters = {"docstatus": 1, "status": "Published" if show == "open" else ("in", tenders.LIVE)}
	if category:
		filters["category"] = category
	if search:
		filters["title"] = ("like", f"%{search.strip()[:100]}%")
	rows = frappe.get_all(
		"Procure Tender",
		filters=filters,
		fields=[
			"name",
			"title",
			"tender_type",
			"category",
			"submission_deadline",
			"status",
			"published_on",
			"currency",
		],
		order_by="submission_deadline asc",
		limit=200,
	)
	invited = set()
	bids = {}
	if vendor:
		invited = set(
			frappe.get_all(
				"Procure Tender Invitation",
				filters={"parenttype": "Procure Tender", "supplier": vendor.name},
				pluck="parent",
			)
		)
		bids = {
			b.tender: b.status
			for b in frappe.get_all(
				"Procure Bid", filters={"supplier": vendor.name}, fields=["tender", "status"]
			)
		}
	now = now_datetime()
	out = []
	for t in rows:
		if t.tender_type not in tenders.PUBLIC_TYPES and t.name not in invited:
			continue
		out.append(
			{
				**t,
				"submission_deadline": str(t.submission_deadline),
				"seconds_left": seconds_left(now, get_datetime(t.submission_deadline)),
				"invited": t.name in invited,
				"my_bid": bids.get(t.name),
			}
		)
	return out


@frappe.whitelist(allow_guest=True)
def tender_detail(name: str) -> dict:
	tender, vendor = _visible(name)
	if vendor:
		tenders.record_view(tender, vendor.name)
	out = {
		"name": tender.name,
		"title": tender.title,
		"tender_type": tender.tender_type,
		"category": tender.category,
		"status": tender.status,
		"currency": tender.currency,
		"description": tender.description,
		"instructions": tender.instructions,
		"delivery_terms": tender.delivery_terms,
		"payment_terms": tender.payment_terms,
		"delivery_address": tender.delivery_address,
		"award_basis": tender.award_basis,
		"evaluation_method": tender.evaluation_method,
		"two_envelope": tender.two_envelope,
		"technical_weight": tender.technical_weight if tender.evaluation_method == "Weighted Score" else None,
		"pass_mark": tender.pass_mark,
		"submission_deadline": str(tender.submission_deadline),
		"clarification_deadline": str(tender.clarification_deadline)
		if tender.clarification_deadline
		else None,
		"seconds_left": seconds_left(now_datetime(), get_datetime(tender.submission_deadline)),
		"bid_validity_days": tender.bid_validity_days,
		"framework_from": str(tender.framework_from) if tender.framework_from else None,
		"framework_to": str(tender.framework_to) if tender.framework_to else None,
		"items": [
			{
				"key": r.name,
				"item_code": r.item_code,
				"item_name": r.item_name,
				"description": r.description,
				"lot": r.lot,
				"qty": r.qty,
				"uom": r.uom,
				"required_by": str(r.required_by) if r.required_by else None,
				"specification": r.specification,
			}
			for r in tender.items
		],
		"criteria": [
			{
				"criterion": c.criterion,
				"criterion_type": c.criterion_type,
				"weight": c.weight,
				"guidance": c.guidance,
			}
			for c in tender.criteria
		],
		"answers": tenders.published_answers(tender.name) if vendor else [],
		"addenda": tenders.addenda(tender.name) if vendor else [],
		"documents": files.files_of("Procure Tender", tender.name) if vendor else [],
		"vendor": None,
	}
	if vendor:
		inv = tenders.invitation_of(tender.name, vendor.name)
		out["vendor"] = {
			"name": vendor.name,
			"vendor_name": vendor.vendor_name,
			"invited": bool(inv and inv.invited_on),
			"response": inv.response if inv else None,
			"pending_addenda": tenders.unacknowledged(tender.name, vendor.name),
			"my_questions": frappe.get_all(
				"Procure Tender Clarification",
				filters={"tender": tender.name, "supplier": vendor.name},
				fields=["name", "question", "status", "answer", "asked_on"],
				order_by="asked_on desc",
			),
		}
	return out


@frappe.whitelist()
def tender_file(tender: str, file: str):
	"""Download a tender document (only for vendors who may see the tender)."""
	doc, vendor = _visible(tender)
	if not vendor:
		frappe.throw(_("Sign in to download tender documents."), frappe.PermissionError)
	row = frappe.db.get_value(
		"File", file, ["attached_to_doctype", "attached_to_name", "file_name"], as_dict=True
	)
	allowed = {("Procure Tender", doc.name)}
	allowed |= {("Procure Tender Addendum", a.name) for a in tenders.addenda(doc.name)}
	if not row or (row.attached_to_doctype, row.attached_to_name) not in allowed:
		frappe.throw(_("Unknown document."), frappe.PermissionError)
	content = frappe.get_doc("File", file).get_content()
	frappe.local.response.filename = row.file_name
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60 * 60)
def respond(tender: str, response: str, reason: str | None = None) -> None:
	doc, _vendor = _visible(tender)
	vendor = require_vendor()
	tenders.respond(doc, vendor.name, response, reason)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def ask(tender: str, question: str) -> str:
	doc, _vendor = _visible(tender)
	vendor = require_vendor()
	return tenders.ask(doc, vendor.name, question)


@frappe.whitelist(methods=["POST"])
def acknowledge(addendum: str) -> None:
	tender = frappe.db.get_value("Procure Tender Addendum", addendum, "tender")
	_visible(tender)
	tenders.acknowledge(addendum, require_vendor().name)


# ---------------------------------------------------------------- the vendor's bid
@frappe.whitelist()
def bid_state(tender: str) -> dict:
	doc, _vendor = _visible(tender)
	return bidding.state(doc, require_vendor())


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=60 * 60)
def save_bid(tender: str, data) -> dict:
	return bidding.save_draft(tender, require_vendor(), _dict(data))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def submit_bid(tender: str, data, declaration) -> dict:
	return bidding.submit(tender, require_vendor(), _dict(data), _dict(declaration))


@frappe.whitelist(methods=["POST"])
def withdraw_bid(tender: str) -> None:
	bidding.withdraw(tender, require_vendor())


@frappe.whitelist(methods=["POST"])
def reopen_bid(tender: str) -> None:
	bidding.reopen(tender, require_vendor())


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60 * 60)
def upload_bid_file(tender: str, file_name: str, data: str) -> str:
	return bidding.upload(tender, require_vendor(), file_name, data)


@frappe.whitelist(methods=["POST"])
def remove_bid_file(tender: str, file: str) -> None:
	bidding.remove_file(tender, require_vendor(), file)


@frappe.whitelist()
def my_bids() -> list:
	vendor = require_vendor()
	rows = frappe.get_all(
		"Procure Bid",
		filters={"supplier": vendor.name},
		fields=["name", "tender", "tender_title", "status", "revision", "submitted_on", "seal_hash", "award"],
		order_by="modified desc",
	)
	for r in rows:
		t = frappe.db.get_value(
			"Procure Tender", r.tender, ["status", "submission_deadline", "opening_stage"], as_dict=True
		)
		r.tender_status = t.status
		r.deadline = str(t.submission_deadline)
		r.submitted_on = str(r.submitted_on) if r.submitted_on else None
		r.award_status = frappe.db.get_value("Procure Award", r.award, "status") if r.award else None
		r.can_complain = r.award_status in ("Standstill", "On Hold")
		r.standstill_until = (
			str(frappe.db.get_value("Procure Award", r.award, "standstill_until") or "") if r.award else None
		)
	return rows


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=24 * 60 * 60)
def lodge_complaint(award: str, grounds: str) -> str:
	return awards.lodge_complaint(award, require_vendor().name, grounds)


# ---------------------------------------------------------------- the vendor's profile
@frappe.whitelist()
def vendor_profile() -> dict:
	vendor = require_vendor()
	doc = frappe.get_doc("Procure Vendor", vendor.name)
	required = vendors.required_documents([c.category for c in doc.categories])
	return {
		"name": doc.name,
		"vendor_name": doc.vendor_name,
		"status": doc.status,
		"compliance_status": doc.compliance_status,
		"next_expiry": str(doc.next_expiry) if doc.next_expiry else None,
		"rating_grade": doc.rating_grade,
		"rating_score": doc.rating_score,
		"categories": [c.category for c in doc.categories],
		"documents": [
			{
				"document_type": d.document_type,
				"document_number": d.document_number,
				"expiry_date": str(d.expiry_date) if d.expiry_date else None,
				"status": d.status,
				"verified": d.verified,
			}
			for d in doc.documents
		],
		"required": [{"document_type": t, "mandatory": m} for t, m in required],
		"document_types": frappe.get_all(
			"Procure Document Type", filters={"is_active": 1}, fields=["name", "has_expiry"], order_by="name"
		),
		"stats": {"invited": doc.tenders_invited, "bids": doc.bids_submitted, "won": doc.tenders_won},
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def upload_vendor_document(
	document_type: str,
	file_name: str,
	data: str,
	document_number: str | None = None,
	expiry_date: str | None = None,
	issue_date: str | None = None,
) -> None:
	vendor = require_vendor()
	vendors.add_document(
		vendor.name,
		{
			"document_type": document_type,
			"file_name": file_name,
			"data": data,
			"document_number": document_number,
			"expiry_date": expiry_date or None,
			"issue_date": issue_date or None,
		},
	)
