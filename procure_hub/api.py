"""Endpoints for ProcureHub's desk pages and form buttons. Each one checks the user's role (and, for tender
work, that they are on the tender's committee or in the procurement office)."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from procure_hub.utils import awards, bidding, evaluation, ratings, tenders, vendors
from procure_hub.utils.permissions import (
	OFFICER,
	is_office,
	on_committee,
	require_role,
	require_tender_access,
)


def _rows(value) -> list:
	return json.loads(value) if isinstance(value, str) else list(value or [])


def _dict(value) -> dict:
	return json.loads(value) if isinstance(value, str) else dict(value or {})


# ---------------------------------------------------------------- vendors
@frappe.whitelist()
def review_registration(name: str, action: str, message: str | None = None) -> str:
	require_role(OFFICER)
	return vendors.review(name, action, message)


@frappe.whitelist()
def enable_supplier(supplier: str, email: str | None = None, contact_name: str | None = None) -> str:
	require_role(OFFICER)
	return vendors.enable_supplier(supplier, email, contact_name)


@frappe.whitelist()
def invite_portal_user(vendor: str, email: str, contact_name: str | None = None) -> str:
	require_role(OFFICER)
	return vendors.invite_user(vendor, email, contact_name)


@frappe.whitelist()
def set_vendor_status(vendor: str, status: str, reason: str | None = None, until: str | None = None) -> None:
	require_role()
	vendors.set_status(vendor, status, reason, until)


@frappe.whitelist()
def refresh_vendor(vendor: str) -> dict:
	require_role(OFFICER)
	vendors.refresh_compliance(vendor)
	vendors.refresh_stats(vendor)
	return {"rating": ratings.rate(vendor)}


@frappe.whitelist()
def category_vendors(category: str) -> list:
	require_role(OFFICER)
	names = tenders.category_vendors(category)
	return frappe.get_all(
		"Procure Vendor",
		filters={"name": ("in", names or [""])},
		fields=["name", "vendor_name", "status", "compliance_status", "rating_grade", "win_rate"],
		order_by="rating_score desc",
	)


# ---------------------------------------------------------------- tenders
@frappe.whitelist()
def tender_from_requests(material_requests, category: str | None = None, title: str | None = None) -> str:
	require_role(OFFICER)
	return tenders.from_material_requests(_rows(material_requests), category, title)


@frappe.whitelist()
def template_criteria(template: str) -> dict:
	t = frappe.get_doc("Procure Evaluation Template", template)
	return {
		"evaluation_method": t.evaluation_method,
		"two_envelope": t.two_envelope,
		"technical_weight": t.technical_weight,
		"pass_mark": t.pass_mark,
		"criteria": [
			{
				"criterion": c.criterion,
				"criterion_type": c.criterion_type,
				"weight": c.weight,
				"max_score": c.max_score,
				"guidance": c.guidance,
			}
			for c in t.criteria
		],
	}


@frappe.whitelist()
def invite_vendors(tender: str, suppliers) -> int:
	require_role(OFFICER)
	doc = frappe.get_doc("Procure Tender", tender)
	doc.check_permission("write")
	if doc.docstatus != 1 or doc.status != "Published":
		frappe.throw(
			_("Vendors can be invited to published tenders only (add them to a draft tender's table).")
		)
	return tenders.invite_suppliers(doc, _rows(suppliers))


@frappe.whitelist()
def close_now(tender: str) -> None:
	"""Close a tender whose deadline has passed without waiting for the scheduler."""
	require_role(OFFICER)
	doc = frappe.get_doc("Procure Tender", tender)
	if now_datetime() < doc.submission_deadline:
		frappe.throw(
			_("Bids are open until {0}.").format(frappe.utils.format_datetime(doc.submission_deadline))
		)
	tenders.close(tender)


@frappe.whitelist()
def answer_clarification(name: str, answer: str, publish_to_all: int = 1) -> None:
	require_role(OFFICER)
	tenders.answer(name, answer, cint(publish_to_all))


@frappe.whitelist()
def tender_summary(tender: str) -> dict:
	"""Counts for the tender form's dashboard (bid counts only: sealed bids stay sealed)."""
	require_tender_access(tender)
	return {
		"invited": frappe.db.count(
			"Procure Tender Invitation",
			{"parenttype": "Procure Tender", "parent": tender, "invited_on": ("is", "set")},
		),
		"viewed": frappe.db.count(
			"Procure Tender Invitation",
			{"parenttype": "Procure Tender", "parent": tender, "viewed_on": ("is", "set")},
		),
		"declined": frappe.db.count(
			"Procure Tender Invitation",
			{"parenttype": "Procure Tender", "parent": tender, "response": "Declined"},
		),
		"drafts": frappe.db.count("Procure Bid", {"tender": tender, "status": "Draft"}),
		"submitted": frappe.db.count("Procure Bid", {"tender": tender, "status": "Submitted"}),
		"questions": frappe.db.count("Procure Tender Clarification", {"tender": tender, "status": "Open"}),
		"openings": frappe.get_all(
			"Procure Bid Opening",
			filters={"tender": tender},
			fields=["name", "envelope", "status"],
			order_by="creation asc",
		),
		"evaluations": evaluation.progress(tender),
		"award": awards.active_award(tender),
	}


# ---------------------------------------------------------------- the opening
def _opening_access(opening: str) -> str:
	tender = frappe.db.get_value("Procure Bid Opening", opening, "tender")
	if not tender:
		frappe.throw(_("Unknown opening."))
	require_tender_access(tender)
	return tender


@frappe.whitelist()
def opening_state(opening: str) -> dict:
	_opening_access(opening)
	return bidding.opening_state(opening)


@frappe.whitelist()
def openings_for_me() -> list:
	"""Scheduled openings the user can take part in."""
	rows = frappe.get_all(
		"Procure Bid Opening",
		filters={"status": "Scheduled"},
		fields=["name", "tender", "tender_title", "envelope", "scheduled_on", "quorum"],
		order_by="scheduled_on asc",
	)
	return [r for r in rows if is_office() or on_committee(r.tender, role="Opening")]


@frappe.whitelist()
def confirm_presence(opening: str, remark: str | None = None) -> dict:
	_opening_access(opening)
	return bidding.confirm_presence(opening, remark)


@frappe.whitelist()
def open_bids(opening: str) -> dict:
	_opening_access(opening)
	return bidding.open_envelopes(opening)


# ---------------------------------------------------------------- evaluation
@frappe.whitelist()
def create_evaluation_sheets(tender: str) -> list:
	require_role(OFFICER)
	return evaluation.create_sheets(tender)


@frappe.whitelist()
def consolidate(tender: str) -> dict:
	require_role(OFFICER)
	evaluation.consolidate(tender)
	return evaluation.matrix(tender)


@frappe.whitelist()
def finish_technical(tender: str, force: int = 0) -> str | None:
	require_role(OFFICER)
	if cint(force):
		require_role()
	return evaluation.finish_technical(tender, cint(force))


@frappe.whitelist()
def finish_evaluation(tender: str, force: int = 0) -> dict:
	require_role(OFFICER)
	if cint(force):
		require_role()
	return evaluation.finish(tender, cint(force))


@frappe.whitelist()
def comparison(tender: str) -> dict:
	require_tender_access(tender)
	return evaluation.matrix(tender)


@frappe.whitelist()
def tenders_to_compare() -> list:
	rows = frappe.get_all(
		"Procure Tender",
		filters={"docstatus": 1, "status": ("in", ("Under Evaluation", "Evaluated", "Awarded"))},
		fields=["name", "title", "status", "opening_stage"],
		order_by="modified desc",
		limit=100,
	)
	return [r for r in rows if is_office() or on_committee(r.name)]


@frappe.whitelist()
def disqualify_bid(bid: str, reason: str) -> None:
	require_role(OFFICER)
	bidding.disqualify(bid, reason)


@frappe.whitelist()
def requalify_bid(bid: str) -> None:
	require_role(OFFICER)
	bidding.requalify(bid)


# ---------------------------------------------------------------- awards
@frappe.whitelist()
def draft_award(tender: str, selections=None) -> str:
	require_role(OFFICER)
	return awards.draft(tender, _dict(selections))


@frappe.whitelist()
def request_award_approval(award: str) -> str:
	require_role(OFFICER)
	return awards.request_approval(award)


@frappe.whitelist()
def act_on_award(award: str, decision: str, remarks: str | None = None) -> str:
	return awards.act(award, decision, remarks)


@frappe.whitelist()
def confirm_award(award: str) -> list:
	"""Confirm before the standstill ends (managers), or retry orders that failed."""
	require_role()
	return awards.confirm(award)


@frappe.whitelist()
def decide_complaint(name: str, status: str, decision: str) -> None:
	require_role()
	if status not in ("Upheld", "Dismissed"):
		frappe.throw(_("Uphold or dismiss the complaint."))
	doc = frappe.get_doc("Procure Complaint", name)
	if not (decision or "").strip():
		frappe.throw(_("Write the decision."))
	doc.update({"status": status, "decision": decision})
	doc.save()


# ---------------------------------------------------------------- cockpit
@frappe.whitelist()
def cockpit() -> dict:
	from procure_hub.utils.permissions import has_app_permission

	if not has_app_permission():
		frappe.throw(_("Not permitted."), frappe.PermissionError)
	office = is_office()
	visible = (
		None
		if office
		else set(
			frappe.get_all(
				"Procure Tender Committee",
				filters={"user": frappe.session.user, "parenttype": "Procure Tender"},
				pluck="parent",
			)
		)
	)

	def mine(rows, key="name"):
		return [r for r in rows if visible is None or r[key] in visible]

	now = now_datetime()
	live = mine(
		frappe.get_all(
			"Procure Tender",
			filters={
				"docstatus": 1,
				"status": ("in", ("Published", "Closed", "Under Evaluation", "Evaluated")),
			},
			fields=[
				"name",
				"title",
				"status",
				"opening_stage",
				"tender_type",
				"submission_deadline",
				"bids_received",
				"category",
				"buyer",
			],
			order_by="submission_deadline asc",
		)
	)
	year_start = f"{getdate(nowdate()).year}-01-01"
	savings = (
		frappe.db.sql(
			"""select coalesce(sum(savings), 0), coalesce(sum(awarded_value), 0), count(*) from `tabProcure Tender`
		where docstatus = 1 and status = 'Awarded' and awarded_on >= %s""",
			year_start,
		)[0]
		if office
		else (0, 0, 0)
	)
	return {
		"kpis": {
			"open": sum(1 for t in live if t.status == "Published"),
			"closing_soon": sum(
				1
				for t in live
				if t.status == "Published"
				and t.submission_deadline
				and t.submission_deadline <= add_days(now, 3)
			),
			"to_open": sum(1 for t in live if t.status == "Closed"),
			"evaluating": sum(1 for t in live if t.status == "Under Evaluation"),
			"to_award": sum(1 for t in live if t.status == "Evaluated"),
			"registrations": frappe.db.count(
				"Procure Vendor Registration", {"status": ("in", ("Submitted", "Under Review"))}
			)
			if office
			else 0,
			"approvals": frappe.db.count("Procure Award", {"status": "Pending Approval"}),
			"complaints": frappe.db.count("Procure Complaint", {"status": ("in", ("Open", "Under Review"))})
			if office
			else 0,
			"savings": flt(savings[0]),
			"awarded": flt(savings[1]),
			"awards": cint(savings[2]),
		},
		"tenders": live[:50],
		"openings": openings_for_me(),
		"my_evaluations": frappe.get_all(
			"Procure Evaluation",
			filters={"evaluator": frappe.session.user, "docstatus": 0},
			fields=["name", "tender", "tender_title", "creation"],
		),
		"approvals": [
			a
			for a in frappe.get_all(
				"Procure Award",
				filters={"status": "Pending Approval"},
				fields=["name", "tender", "tender_title", "total_amount", "currency"],
			)
			if _can_approve(a.name)
		],
		"registrations": frappe.get_all(
			"Procure Vendor Registration",
			filters={"status": ("in", ("Submitted", "Under Review"))},
			fields=["name", "company_name", "country", "status", "submitted_on", "duplicate_warnings"],
			order_by="submitted_on asc",
			limit=10,
		)
		if office
		else [],
		"expiring": frappe.get_all(
			"Procure Vendor",
			filters={
				"compliance_status": ("in", ("Documents Expiring", "Documents Expired", "Missing Documents"))
			},
			fields=["name", "vendor_name", "compliance_status", "next_expiry"],
			order_by="next_expiry asc",
			limit=10,
		)
		if office
		else [],
		"standstill": frappe.get_all(
			"Procure Award",
			filters={"status": ("in", ("Standstill", "On Hold"))},
			fields=["name", "tender_title", "status", "standstill_until", "hold_reason"],
		)
		if office
		else [],
		"office": office,
	}


def _can_approve(award: str) -> bool:
	from procure_hub.utils.calculations import can_act, current_level

	doc = frappe.get_doc("Procure Award", award)
	level = current_level([a.as_dict() for a in doc.approvals])
	roles = frappe.get_roles()
	return any(
		a.status == "Pending" and cint(a.level) == level and can_act(a.as_dict(), frappe.session.user, roles)
		for a in doc.approvals
	)


@frappe.whitelist()
def load_sample_data() -> dict:
	require_role()
	from procure_hub.utils import demo

	return demo.load()
