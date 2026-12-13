"""ProcureHub's emails. A failed email never stops the action that sent it."""

import frappe
from frappe import _
from frappe.utils import format_datetime, get_url, get_url_to_form

from procure_hub.utils.identity import suppliers_of
from procure_hub.utils.notify import can_send_email, users_with_roles
from procure_hub.utils.permissions import MANAGER, OFFICER


def _send(recipients, subject: str, template: str, args: dict, reference: tuple | None = None) -> bool:
	recipients = [r for r in dict.fromkeys(recipients or []) if r and r not in ("Administrator", "Guest")]
	if not recipients or not can_send_email() or frappe.flags.in_test:
		return False
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args={"site_url": get_url(), **args},
			reference_doctype=reference[0] if reference else None,
			reference_name=reference[1] if reference else None,
			delayed=True,
		)
	except Exception:
		frappe.log_error(title=f"ProcureHub: could not send {template}")
		return False
	else:
		return True


def vendor_recipients(supplier: str) -> list[str]:
	"""The vendor's primary email and the portal users who speak for it."""
	out = []
	primary = frappe.db.get_value("Procure Vendor", supplier, "primary_email")
	if primary:
		out.append(primary)
	contacts = frappe.get_all(
		"Dynamic Link",
		filters={"parenttype": "Contact", "link_doctype": "Supplier", "link_name": supplier},
		pluck="parent",
	)
	for c in frappe.get_all(
		"Contact", filters={"name": ("in", contacts or [""])}, fields=["user", "email_id"]
	):
		email = c.user or c.email_id
		if email and supplier in suppliers_of(email):
			out.append(email)
	return list(dict.fromkeys(out))


def desk_link(doctype: str, name: str) -> str:
	# the desk is at /app on Frappe 14 and 15 and at /desk on 16: Frappe builds the right address
	return get_url_to_form(doctype, name)


def portal_link(path: str) -> str:
	return get_url(path)


# ---------------------------------------------------------------- vendor registration
def verify_email(reg, key: str) -> bool:
	return _send(
		[reg.contact_email],
		_("Confirm your email to finish registering {0}").format(reg.company_name),
		"procure_verify_email",
		{"reg": reg, "link": portal_link(f"/vendor-registration?verify={key}&id={reg.name}")},
		("Procure Vendor Registration", reg.name),
	)


def registration_received(reg) -> bool:
	return _send(
		users_with_roles((MANAGER, OFFICER)),
		_("New vendor registration: {0}").format(reg.company_name),
		"procure_registration_received",
		{"reg": reg, "link": desk_link("Procure Vendor Registration", reg.name)},
		("Procure Vendor Registration", reg.name),
	)


def registration_decision(reg, decision: str, message: str | None = None, link: str | None = None) -> bool:
	subjects = {
		"Approved": _("Welcome aboard: {0} is an approved vendor"),
		"Rejected": _("Your vendor registration for {0}"),
		"More Information Needed": _("We need a little more information about {0}"),
	}
	return _send(
		[reg.contact_email],
		subjects.get(decision, subjects["Rejected"]).format(reg.company_name),
		"procure_registration_decision",
		{"reg": reg, "decision": decision, "message": message, "link": link or portal_link("/tenders")},
		("Procure Vendor Registration", reg.name),
	)


def document_expiry(vendor, documents: list) -> bool:
	return _send(
		vendor_recipients(vendor.name),
		_("Please renew your documents with us"),
		"procure_document_expiry",
		{"vendor": vendor, "documents": documents, "link": portal_link("/vendor-profile")},
		("Procure Vendor", vendor.name),
	)


# ---------------------------------------------------------------- tenders
def invitation(tender, supplier: str) -> bool:
	return _send(
		vendor_recipients(supplier),
		_("Invitation to bid: {0}").format(tender.title),
		"procure_tender_invitation",
		{
			"tender": tender,
			"vendor_name": frappe.db.get_value("Supplier", supplier, "supplier_name"),
			"deadline": format_datetime(tender.submission_deadline),
			"link": portal_link(f"/tenders/{tender.name}"),
		},
		("Procure Tender", tender.name),
	)


def tender_update(tender, suppliers, kind: str, title: str, body: str | None = None) -> bool:
	"""An addendum, a published answer or a cancellation, to every vendor taking part."""
	recipients = [email for s in suppliers for email in vendor_recipients(s)]
	return _send(
		recipients,
		_("{0}: {1}").format(tender.title, title),
		"procure_tender_update",
		{
			"tender": tender,
			"kind": kind,
			"title": title,
			"body": body,
			"link": portal_link(f"/tenders/{tender.name}"),
		},
		("Procure Tender", tender.name),
	)


def deadline_reminder(tender, supplier: str, hours: int) -> bool:
	return _send(
		vendor_recipients(supplier),
		_("Bids for {0} close in {1} hours").format(tender.title, hours),
		"procure_deadline_reminder",
		{
			"tender": tender,
			"hours": hours,
			"deadline": format_datetime(tender.submission_deadline),
			"link": portal_link(f"/tenders/{tender.name}/bid"),
		},
		("Procure Tender", tender.name),
	)


# ---------------------------------------------------------------- bids
def bid_receipt(bid, tender) -> bool:
	return _send(
		vendor_recipients(bid.supplier),
		_("Receipt for your sealed bid on {0}").format(tender.title),
		"procure_bid_receipt",
		{
			"bid": bid,
			"tender": tender,
			"submitted_on": format_datetime(bid.submitted_on),
			"link": portal_link("/my-bids"),
		},
		("Procure Bid", bid.name),
	)


def opening_result(tender, supplier: str, envelope: str, register: list | None) -> bool:
	return _send(
		vendor_recipients(supplier),
		_("Bids for {0} have been opened").format(tender.title),
		"procure_opening_result",
		{"tender": tender, "envelope": envelope, "register": register or [], "link": portal_link("/my-bids")},
		("Procure Tender", tender.name),
	)


# ---------------------------------------------------------------- committee and approvals
def committee_task(tender, users, task: str, link: str) -> bool:
	subjects = {
		"opening": _("Bids for {0} are ready to be opened"),
		"evaluation": _("Please evaluate the bids for {0}"),
		"commercial": _("Prices for {0} are ready to be opened"),
	}
	return _send(
		users,
		subjects.get(task, subjects["evaluation"]).format(tender.title),
		"procure_committee",
		{"tender": tender, "task": task, "link": link},
		("Procure Tender", tender.name),
	)


def approval_request(award, users) -> bool:
	return _send(
		users,
		_("Approval needed: award of {0}").format(award.tender_title or award.tender),
		"procure_approval_request",
		{"award": award, "link": desk_link("Procure Award", award.name)},
		("Procure Award", award.name),
	)


def award_notice(award, bid, outcome: str, orders: list | None = None) -> bool:
	"""outcome: "Intent" (winner, during the standstill), "Regret" (unsuccessful) or "Confirmed" (orders)."""
	subjects = {
		"Intent": _("Notice of intent to award: {0}"),
		"Regret": _("Outcome of tender {0}"),
		"Confirmed": _("Award confirmed: {0}"),
	}
	tender = frappe.get_doc("Procure Tender", award.tender)
	return _send(
		vendor_recipients(bid.supplier),
		subjects[outcome].format(tender.title),
		"procure_award_notice",
		{
			"award": award,
			"tender": tender,
			"bid": bid,
			"outcome": outcome,
			"orders": orders or [],
			"standstill_until": format_datetime(award.standstill_until) if award.standstill_until else None,
			"link": portal_link("/my-bids"),
		},
		("Procure Award", award.name),
	)


def daily_digest(figures: dict) -> bool:
	return _send(
		users_with_roles((MANAGER,)),
		_("Procurement digest"),
		"procure_digest",
		{"f": figures, "link": get_url("/desk/procurehub")},
	)
