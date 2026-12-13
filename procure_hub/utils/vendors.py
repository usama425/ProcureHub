"""Vendor onboarding and upkeep.

- Registration on the website, confirmed through a link sent to the contact's email.
- Review in the desk: ask for more information (the vendor gets a private link to update the registration),
  reject, or approve.
- Approval creates the ERPNext records: Supplier, Address, Contact, a website user with the Supplier role
  (also listed as a Portal User on ERPNext 15+), Bank and Bank Account, and the Procure Vendor.
- Compliance: documents with expiry dates, the vendor's compliance status, reminders before they expire.
- Status: suspending or blacklisting a vendor puts the ERPNext Supplier on hold.
"""

import secrets

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, cint, getdate, now_datetime, nowdate, validate_email_address

from procure_hub.utils import emails, files
from procure_hub.utils.calculations import compliance, document_state, duplicate_signals
from procure_hub.utils.identity import suppliers_of
from procure_hub.utils.notify import notify, publish, users_with_roles
from procure_hub.utils.permissions import SUPPLIER
from procure_hub.utils.settings import setting, setting_int

REG = "Procure Vendor Registration"
OPEN_REG = ("Pending Verification", "Submitted", "Under Review", "More Information Needed")
FIELDS = (
	"company_name",
	"legal_type",
	"country",
	"tax_id",
	"registration_number",
	"year_established",
	"website",
	"business_description",
	"address_line1",
	"address_line2",
	"city",
	"state",
	"pincode",
	"contact_name",
	"contact_designation",
	"contact_email",
	"contact_phone",
	"bank_name",
	"bank_account_name",
	"bank_account_no",
	"iban",
	"swift_code",
)


def _key() -> str:
	return secrets.token_urlsafe(24)


# ---------------------------------------------------------------- documents vendors must hold
def required_documents(categories) -> list[tuple[str, bool]]:
	"""[(document type, mandatory)] for these categories, plus the documents every vendor must hold."""
	active = set(frappe.get_all("Procure Document Type", filters={"is_active": 1}, pluck="name"))
	out: dict = {}
	for name in frappe.get_all(
		"Procure Document Type", filters={"is_active": 1, "required_for_all": 1}, pluck="name"
	):
		out[name] = True
	if categories:
		for r in frappe.get_all(
			"Procure Category Document",
			filters={"parenttype": "Procure Category", "parent": ("in", list(categories))},
			fields=["document_type", "mandatory"],
		):
			out[r.document_type] = out.get(r.document_type, False) or bool(r.mandatory)
	return [(name, mandatory) for name, mandatory in out.items() if name in active]


def _documents_in(uploads) -> list[tuple[dict, bytes]]:
	"""Check and decode uploaded documents before anything is saved."""
	out = []
	for d in uploads or []:
		if not d.get("data"):
			continue
		if not frappe.db.get_value("Procure Document Type", d.get("document_type"), "is_active"):
			frappe.throw(_("Unknown document type {0}.").format(d.get("document_type")))
		out.append((d, files.decode(d.get("file_name"), d["data"])))
	return out


def _attach_documents(doc, decoded, status: str = "Pending Review") -> None:
	for d, content in decoded:
		url = files.attach(doc.doctype, doc.name, d.get("file_name"), content)
		doc.append(
			"documents",
			{
				"document_type": d["document_type"],
				"document_number": (d.get("document_number") or "").strip()[:140] or None,
				"issue_date": d.get("issue_date") or None,
				"expiry_date": d.get("expiry_date") or None,
				"attachment": url,
				"status": status,
			},
		)


# ---------------------------------------------------------------- registration on the website
def _apply(reg, data) -> None:
	for field in FIELDS:
		if field in data:
			value = data.get(field)
			reg.set(field, value.strip() if isinstance(value, str) else value)
	reg.contact_email = (reg.contact_email or "").strip().lower()
	categories = [
		c
		for c in dict.fromkeys(data.get("categories") or [])
		if frappe.db.get_value("Procure Category", c, "is_active")
	]
	if not categories:
		frappe.throw(_("Choose at least one category you supply."))
	reg.set("categories", [{"category": c} for c in categories])
	if not cint(data.get("accept_code_of_conduct")):
		frappe.throw(_("Please accept the supplier code of conduct."))
	if not cint(data.get("no_conflict_of_interest")) and not (data.get("conflict_details") or "").strip():
		frappe.throw(_("Declare that there is no conflict of interest, or describe it."))
	reg.update(
		{
			"accept_code_of_conduct": 1,
			"no_conflict_of_interest": cint(data.get("no_conflict_of_interest")),
			"conflict_details": (data.get("conflict_details") or "").strip() or None,
			"declared_by": (data.get("declared_by") or reg.contact_name or "").strip()[:140],
			"declared_on": now_datetime(),
		}
	)


def _check_mandatory(categories, decoded, already=()) -> None:
	provided = {d["document_type"] for d, _content in decoded} | set(already)
	missing = [t for t, mandatory in required_documents(categories) if mandatory and t not in provided]
	if missing:
		frappe.throw(_("Please upload: {0}").format(", ".join(missing)), title=_("Documents Missing"))


def register(data: dict, ip: str | None = None) -> dict:
	"""A registration sent from the website. It waits for the email to be confirmed (if required)."""
	if not setting_int("vendor_registration_open", 1):
		frappe.throw(_("Vendor registration is closed at the moment."))
	data = frappe._dict(data or {})
	email = (data.contact_email or "").strip().lower()
	validate_email_address(email, throw=True)
	if frappe.db.exists(REG, {"contact_email": email, "status": ("in", OPEN_REG)}):
		frappe.throw(_("A registration for {0} is already being processed. Check your inbox.").format(email))
	if suppliers_of(email):
		frappe.throw(_("{0} already belongs to a registered vendor: sign in instead.").format(email))
	decoded = _documents_in(data.documents)
	_check_mandatory(data.categories or [], decoded)
	reg = frappe.new_doc(REG)
	_apply(reg, data)
	now = now_datetime()
	reg.update({"access_key": _key(), "ip_address": (ip or "")[:140] or None})
	verify = setting_int("require_email_verification", 1)
	if verify:
		reg.update(
			{
				"status": "Pending Verification",
				"verification_key": _key(),
				"key_expires_on": add_to_date(now, hours=48),
			}
		)
	else:
		reg.update({"status": "Submitted", "submitted_on": now})
	reg.flags.ignore_permissions = True
	reg.insert()
	if decoded:
		_attach_documents(reg, decoded)
		reg.save()
	if verify:
		emails.verify_email(reg, reg.verification_key)
	else:
		_received(reg)
	return {"name": reg.name, "status": reg.status}


def verify(name: str, key: str) -> str:
	reg = frappe.get_doc(REG, name)
	if reg.status != "Pending Verification":
		return reg.status
	if not key or not secrets.compare_digest(key, reg.verification_key or ""):
		frappe.throw(_("This confirmation link isn't valid."), frappe.PermissionError)
	if reg.key_expires_on and now_datetime() > reg.key_expires_on:
		frappe.throw(_("This confirmation link has expired. Please register again."))
	now = now_datetime()
	reg.update(
		{"status": "Submitted", "email_verified_on": now, "submitted_on": now, "verification_key": None}
	)
	reg.flags.ignore_permissions = True
	reg.save()
	_received(reg)
	return reg.status


def _by_access(name: str, key: str):
	reg = frappe.get_doc(REG, name)
	if not key or not secrets.compare_digest(key, reg.access_key or ""):
		frappe.throw(_("This link isn't valid."), frappe.PermissionError)
	if reg.key_expires_on and now_datetime() > reg.key_expires_on and reg.status == "More Information Needed":
		frappe.throw(_("This link has expired. Please contact us for a new one."))
	return reg


def for_update(name: str, key: str) -> dict:
	"""What the vendor entered, to correct it after we asked for more information."""
	reg = _by_access(name, key)
	if reg.status != "More Information Needed":
		frappe.throw(_("This registration is {0}: it can't be changed.").format(_(reg.status).lower()))
	data = {f: reg.get(f) for f in FIELDS}
	data.update(
		categories=[c.category for c in reg.categories],
		documents=[
			{
				"document_type": d.document_type,
				"document_number": d.document_number,
				"expiry_date": d.expiry_date,
			}
			for d in reg.documents
		],
		request_message=reg.request_message,
		no_conflict_of_interest=reg.no_conflict_of_interest,
		conflict_details=reg.conflict_details,
	)
	return data


def update(name: str, key: str, data: dict) -> str:
	reg = _by_access(name, key)
	if reg.status != "More Information Needed":
		frappe.throw(_("This registration is {0}: it can't be changed.").format(_(reg.status).lower()))
	data = frappe._dict(data or {})
	data.contact_email = reg.contact_email  # the verified email stays
	decoded = _documents_in(data.documents)
	_check_mandatory(data.categories or [], decoded, already=[d.document_type for d in reg.documents])
	_apply(reg, data)
	_attach_documents(reg, decoded)
	reg.update({"status": "Submitted", "submitted_on": now_datetime()})
	reg.flags.ignore_permissions = True
	reg.save()
	_received(reg, again=True)
	return reg.status


def _received(reg, again: bool = False) -> None:
	reg.db_set("duplicate_warnings", "\n".join(find_duplicates(reg)) or None, update_modified=False)
	notify(
		users_with_roles(),
		(_("{0} updated their vendor registration") if again else _("New vendor registration: {0}")).format(
			reg.company_name
		),
		doctype=REG,
		name=reg.name,
	)
	emails.registration_received(reg)
	publish("registration")


def find_duplicates(reg) -> list[str]:
	"""Suppliers, vendors and registrations that may be the same company."""
	others = [
		{"label": _("supplier {0}").format(s.name), "company_name": s.supplier_name, "tax_id": s.tax_id}
		for s in frappe.get_all("Supplier", fields=["name", "supplier_name", "tax_id"], limit=5000)
	]
	others.extend(
		{"label": _("vendor {0}").format(v.name), "email": v.primary_email}
		for v in frappe.get_all("Procure Vendor", fields=["name", "primary_email"])
		if v.primary_email
	)
	others.extend(
		{"label": _("supplier {0}").format(b.party), "iban": b.iban, "bank_account_no": b.bank_account_no}
		for b in frappe.get_all(
			"Bank Account", filters={"party_type": "Supplier"}, fields=["party", "iban", "bank_account_no"]
		)
	)
	others.extend(
		{
			"label": _("registration {0}").format(r.name),
			"company_name": r.company_name,
			"tax_id": r.tax_id,
			"registration_number": r.registration_number,
			"email": r.contact_email,
		}
		for r in frappe.get_all(
			REG,
			filters={"name": ("!=", reg.name), "status": ("!=", "Rejected")},
			fields=["name", "company_name", "tax_id", "registration_number", "contact_email"],
			limit=5000,
		)
	)
	candidate = {
		"company_name": reg.company_name,
		"tax_id": reg.tax_id,
		"registration_number": reg.registration_number,
		"iban": reg.iban,
		"bank_account_no": reg.bank_account_no,
		"email": reg.contact_email,
	}
	return duplicate_signals(candidate, others)


# ---------------------------------------------------------------- review
def review(name: str, action: str, message: str | None = None) -> str:
	reg = frappe.get_doc(REG, name)
	reg.check_permission("write")
	message = (message or "").strip()
	now = now_datetime()
	reviewer = {"reviewed_by": frappe.session.user, "reviewed_on": now}
	if action == "start":
		if reg.status != "Submitted":
			frappe.throw(_("Only submitted registrations can be taken up."))
		reg.update({"status": "Under Review", **reviewer})
	elif action == "request_info":
		if reg.status not in ("Submitted", "Under Review"):
			frappe.throw(_("This registration is {0}.").format(_(reg.status).lower()))
		if not message:
			frappe.throw(_("Say what information you need."))
		reg.update(
			{
				"status": "More Information Needed",
				"request_message": message,
				"access_key": _key(),
				"key_expires_on": add_days(now, 14),
				**reviewer,
			}
		)
	elif action == "reject":
		if reg.status not in ("Submitted", "Under Review", "More Information Needed"):
			frappe.throw(_("This registration is {0}.").format(_(reg.status).lower()))
		if not message:
			frappe.throw(_("Give the reason for the rejection."))
		reg.update({"status": "Rejected", "rejection_reason": message, "access_key": None, **reviewer})
	elif action == "approve":
		if reg.status not in ("Submitted", "Under Review"):
			frappe.throw(_("Only submitted registrations can be approved."))
		reg.update(reviewer)
		approve(reg)
		return reg.status
	else:
		frappe.throw(_("Unknown action {0}.").format(action))
	reg.flags.ignore_permissions = True
	reg.save()
	if action == "request_info":
		link = emails.portal_link(f"/vendor-registration?id={reg.name}&key={reg.access_key}")
		emails.registration_decision(reg, "More Information Needed", message, link)
	elif action == "reject":
		emails.registration_decision(reg, "Rejected", message)
	publish("registration")
	return reg.status


def approve(reg) -> str:
	"""Create the ERPNext supplier and everything around it, and the Procure Vendor."""
	supplier = _supplier(reg)
	if reg.address_line1 and reg.city:
		_address(reg, supplier)
	user = (
		_portal_user(reg.contact_email, reg.contact_name) if setting_int("create_portal_users", 1) else None
	)
	_contact(supplier, reg.contact_email, reg.contact_name, reg.contact_phone, reg.contact_designation, user)
	if user:
		_link_portal_user(supplier, user)
	bank_account = _bank_account(reg, supplier)
	vendor = _vendor(reg, supplier, bank_account)
	reg.update({"status": "Approved", "supplier": supplier, "vendor": vendor, "portal_user": user})
	reg.flags.ignore_permissions = True
	reg.save()
	emails.registration_decision(reg, "Approved", link=emails.portal_link("/tenders"))
	publish("registration")
	return vendor


def _supplier_group(categories) -> str:
	for c in categories:
		group = frappe.db.get_value("Procure Category", c, "supplier_group")
		if group:
			return group
	return (
		setting("supplier_group")
		or frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
		or frappe.db.get_value("Supplier Group", {}, "name")
	)


def _supplier(reg) -> str:
	"""A new ERPNext Supplier, or the existing one of the same name (the duplicate check pointed it out)."""
	existing = frappe.db.get_value("Supplier", {"supplier_name": reg.company_name}, "name")
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Supplier",
			"supplier_name": reg.company_name,
			"supplier_group": _supplier_group([c.category for c in reg.categories]),
			"supplier_type": reg.legal_type or "Company",
			"country": reg.country,
			"tax_id": reg.tax_id,
			"website": reg.website,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc.name


def _address(reg, supplier: str) -> str | None:
	frappe.db.savepoint("procure_address")
	try:
		doc = frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": reg.company_name,
				"address_type": "Billing",
				"address_line1": reg.address_line1,
				"address_line2": reg.address_line2,
				"city": reg.city,
				"state": reg.state,
				"pincode": reg.pincode,
				"country": reg.country,
				"email_id": reg.contact_email,
				"phone": reg.contact_phone,
				"links": [{"link_doctype": "Supplier", "link_name": supplier}],
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
	except frappe.ValidationError:
		frappe.db.rollback(save_point="procure_address")
		frappe.clear_last_message()
		frappe.log_error(title=f"ProcureHub: address not created for {supplier}")
		return None
	else:
		return doc.name


def _portal_user(email: str, full_name: str | None) -> str:
	"""A website user with ERPNext's Supplier role (an existing user just gets the role)."""
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
		if SUPPLIER not in {r.role for r in user.roles}:
			user.append("roles", {"role": SUPPLIER})
			user.flags.ignore_permissions = True
			user.save()
		return email
	first, _sep, last = (full_name or email.split("@", maxsplit=1)[0]).strip().partition(" ")
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first or email,
			"last_name": last or None,
			"send_welcome_email": 0 if (frappe.flags.in_test or frappe.flags.in_procure_demo) else 1,
			"roles": [{"role": SUPPLIER}],
		}
	)
	user.flags.ignore_permissions = True
	user.insert()
	return user.name


def _contact(
	supplier: str,
	email: str,
	full_name: str | None,
	phone: str | None = None,
	designation: str | None = None,
	user: str | None = None,
) -> str:
	"""The supplier's contact for this email (the existing one if it is already linked)."""
	linked = frappe.get_all(
		"Dynamic Link",
		filters={"parenttype": "Contact", "link_doctype": "Supplier", "link_name": supplier},
		pluck="parent",
	)
	existing = frappe.db.get_value("Contact", {"name": ("in", linked or [""]), "email_id": email}, "name")
	if existing:
		if user and not frappe.db.get_value("Contact", existing, "user"):
			frappe.db.set_value("Contact", existing, "user", user)
		return existing
	first, _sep, last = (full_name or email.split("@", maxsplit=1)[0]).strip().partition(" ")
	doc = frappe.get_doc(
		{
			"doctype": "Contact",
			"first_name": first or email,
			"last_name": last or None,
			"designation": designation,
			"user": user,
			"is_primary_contact": 1,
			"email_ids": [{"email_id": email, "is_primary": 1}],
			"phone_nos": [{"phone": phone, "is_primary_phone": 1}] if phone else [],
			"links": [{"link_doctype": "Supplier", "link_name": supplier}],
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc.name


def _link_portal_user(supplier: str, user: str) -> None:
	"""ERPNext 15+ lists the users who may see a supplier's portal pages on the Supplier itself."""
	if not frappe.db.table_exists("Portal User"):
		return
	if frappe.db.exists("Portal User", {"parenttype": "Supplier", "parent": supplier, "user": user}):
		return
	doc = frappe.get_doc("Supplier", supplier)
	doc.append("portal_users", {"user": user})
	doc.flags.ignore_permissions = True
	doc.save()


def _bank_account(reg, supplier: str) -> str | None:
	if not reg.bank_name or not (reg.iban or reg.bank_account_no):
		return None
	frappe.db.savepoint("procure_bank")
	try:
		if not frappe.db.exists("Bank", reg.bank_name):
			bank = frappe.get_doc(
				{"doctype": "Bank", "bank_name": reg.bank_name, "swift_number": reg.swift_code}
			)
			bank.flags.ignore_permissions = True
			bank.insert()
		doc = frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": (reg.bank_account_name or reg.company_name)[:140],
				"bank": reg.bank_name,
				"party_type": "Supplier",
				"party": supplier,
				"bank_account_no": reg.bank_account_no,
				"iban": (reg.iban or "").replace(" ", "") or None,
				"is_company_account": 0,
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
	except frappe.ValidationError as e:
		frappe.db.rollback(save_point="procure_bank")
		frappe.clear_last_message()
		note = _("Bank account not created: {0}").format(frappe.utils.strip_html(str(e)))
		reg.review_notes = "\n".join(filter(None, [reg.review_notes, note]))
		return None
	else:
		return doc.name


def _vendor(reg, supplier: str, bank_account: str | None) -> str:
	if frappe.db.exists("Procure Vendor", supplier):
		vendor = frappe.get_doc("Procure Vendor", supplier)
	else:
		vendor = frappe.get_doc({"doctype": "Procure Vendor", "supplier": supplier, "status": "Active"})
	have = {c.category for c in vendor.categories}
	for c in reg.categories:
		if c.category not in have:
			vendor.append("categories", {"category": c.category})
	today = getdate(nowdate())
	for d in reg.documents:
		vendor.append(
			"documents",
			{
				"document_type": d.document_type,
				"document_number": d.document_number,
				"issue_date": d.issue_date,
				"expiry_date": d.expiry_date,
				"attachment": d.attachment,
				"verified": 1,
				"verified_by": frappe.session.user,
				"verified_on": today,
				"status": document_state(d.expiry_date, today, setting_int("document_reminder_days", 30)),
			},
		)
	vendor.update(
		{
			"registration": reg.name,
			"approved_on": today,
			"primary_email": vendor.primary_email or reg.contact_email,
			"bank_account": bank_account or vendor.bank_account,
			"iban": (reg.iban or "").replace(" ", "") or vendor.iban,
		}
	)
	vendor.flags.ignore_permissions = True
	vendor.save()
	refresh_compliance(vendor.name)
	return vendor.name


# ---------------------------------------------------------------- existing ERPNext suppliers
def enable_supplier(supplier: str, email: str | None = None, contact_name: str | None = None) -> str:
	"""Bring an existing ERPNext supplier into ProcureHub, with a portal login if an email is given."""
	if not frappe.db.exists("Supplier", supplier):
		frappe.throw(_("Supplier {0} does not exist.").format(supplier))
	if not frappe.db.exists("Procure Vendor", supplier):
		doc = frappe.get_doc(
			{
				"doctype": "Procure Vendor",
				"supplier": supplier,
				"status": "Active",
				"approved_on": nowdate(),
				"primary_email": (email or frappe.db.get_value("Supplier", supplier, "email_id") or "")
				.strip()
				.lower()
				or None,
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
	if email:
		invite_user(supplier, email, contact_name)
	refresh_compliance(supplier)
	return supplier


def invite_user(supplier: str, email: str, contact_name: str | None = None) -> str:
	email = (email or "").strip().lower()
	validate_email_address(email, throw=True)
	user = _portal_user(email, contact_name)
	_contact(supplier, email, contact_name, user=user)
	_link_portal_user(supplier, user)
	if not frappe.db.get_value("Procure Vendor", supplier, "primary_email"):
		frappe.db.set_value("Procure Vendor", supplier, "primary_email", email)
	return user


# ---------------------------------------------------------------- compliance and status
def refresh_compliance(name: str) -> str:
	vendor = frappe.get_doc("Procure Vendor", name)
	warn = setting_int("document_reminder_days", 30)
	today = getdate(nowdate())
	for row in vendor.documents:
		if row.verified or row.status != "Pending Review":
			row.status = document_state(row.expiry_date, today, _reminder_days(row.document_type, warn))
	required = [
		t for t, mandatory in required_documents([c.category for c in vendor.categories]) if mandatory
	]
	status, upcoming = compliance(
		[{"document_type": d.document_type, "expiry_date": d.expiry_date} for d in vendor.documents],
		required,
		today,
		warn,
	)
	vendor.compliance_status = status
	vendor.next_expiry = upcoming
	vendor.flags.ignore_permissions = True
	vendor.save()
	return status


def _reminder_days(document_type: str, default: int) -> int:
	return cint(frappe.get_cached_value("Procure Document Type", document_type, "reminder_days")) or default


def add_document(supplier: str, data: dict) -> None:
	"""A document (or a renewal) uploaded by the vendor on its profile page. Officers verify it."""
	decoded = _documents_in([data])
	if not decoded:
		frappe.throw(_("Choose the file to upload."))
	vendor = frappe.get_doc("Procure Vendor", supplier)
	_attach_documents(vendor, decoded)
	vendor.flags.ignore_permissions = True
	vendor.save()
	refresh_compliance(supplier)
	notify(
		users_with_roles(),
		_("{0} uploaded {1}").format(vendor.vendor_name or supplier, data.get("document_type")),
		_("Please verify it."),
		"Procure Vendor",
		supplier,
	)


def set_status(name: str, status: str, reason: str | None = None, until=None) -> None:
	vendor = frappe.get_doc("Procure Vendor", name)
	if status in ("Suspended", "Blacklisted", "Under Watch") and not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	if status == "Suspended" and until and getdate(until) <= getdate(nowdate()):
		frappe.throw(_("A suspension must end in the future."))
	vendor.update(
		{
			"status": status,
			"status_reason": reason,
			"suspended_until": until if status == "Suspended" else None,
		}
	)
	vendor.flags.ignore_permissions = True
	vendor.save()


def sync_supplier(vendor) -> None:
	"""Suspended and blacklisted vendors are put on hold in ERPNext (no new orders, invoices or payments)."""
	if not frappe.db.exists("Supplier", vendor.supplier):
		return
	values = {"procure_status": vendor.status, "procure_grade": vendor.rating_grade}
	if vendor.status in ("Suspended", "Blacklisted"):
		values.update(
			on_hold=1,
			hold_type="All",
			release_date=vendor.suspended_until if vendor.status == "Suspended" else None,
		)
	elif frappe.db.get_value("Supplier", vendor.supplier, "on_hold") and vendor.has_value_changed("status"):
		values.update(on_hold=0, release_date=None)
	frappe.db.set_value("Supplier", vendor.supplier, values, update_modified=False)


def refresh_stats(name: str) -> None:
	invited = frappe.db.count("Procure Tender Invitation", {"parenttype": "Procure Tender", "supplier": name})
	bids = frappe.get_all(
		"Procure Bid",
		filters={"supplier": name, "status": ("not in", ("Draft", "Withdrawn"))},
		fields=["status", "submitted_on"],
		order_by="submitted_on desc",
	)
	won = sum(1 for b in bids if b.status in ("Awarded", "Partially Awarded"))
	decided = sum(1 for b in bids if b.status in ("Awarded", "Partially Awarded", "Not Awarded"))
	value = frappe.db.sql(
		"""select coalesce(sum(i.amount_tender_currency), 0) from `tabProcure Award Item` i
		join `tabProcure Award` a on a.name = i.parent
		where i.supplier = %s and a.docstatus = 1 and a.status not in ('Cancelled')""",
		name,
	)[0][0]
	frappe.db.set_value(
		"Procure Vendor",
		name,
		{
			"tenders_invited": invited,
			"bids_submitted": len(bids),
			"tenders_won": won,
			"win_rate": round(won / decided * 100, 1) if decided else 0,
			"awarded_value": value,
			"last_bid_on": getdate(bids[0].submitted_on) if bids and bids[0].submitted_on else None,
		},
		update_modified=False,
	)


# ---------------------------------------------------------------- daily upkeep
def daily_documents() -> int:
	"""Refresh every vendor's compliance and remind vendors of documents about to expire (30, 7 and 1 days
	before, and on the day)."""
	reminded = 0
	today = getdate(nowdate())
	for name in frappe.get_all("Procure Vendor", filters={"status": ("!=", "Inactive")}, pluck="name"):
		frappe.db.savepoint("procure_vendor_docs")
		try:
			refresh_compliance(name)
			vendor = frappe.get_doc("Procure Vendor", name)
			due = []
			for d in vendor.documents:
				if not d.expiry_date:
					continue
				days = (getdate(d.expiry_date) - today).days
				if days in {
					_reminder_days(d.document_type, setting_int("document_reminder_days", 30)),
					7,
					1,
					0,
				}:
					due.append({"document_type": d.document_type, "expiry_date": d.expiry_date, "days": days})
			if due and emails.document_expiry(vendor, due):
				reminded += 1
		except Exception:
			frappe.db.rollback(save_point="procure_vendor_docs")
			frappe.log_error(title=f"ProcureHub: document check failed for {name}")
	return reminded


def release_suspensions() -> None:
	for name in frappe.get_all(
		"Procure Vendor", filters={"status": "Suspended", "suspended_until": ("<=", nowdate())}, pluck="name"
	):
		set_status(name, "Active", _("Suspension ended"))


def delete_unverified() -> int:
	days = setting_int("delete_unverified_after_days", 7)
	if not days:
		return 0
	names = frappe.get_all(
		REG,
		filters={"status": "Pending Verification", "creation": ("<", add_days(now_datetime(), -days))},
		pluck="name",
	)
	for name in names:
		frappe.delete_doc(REG, name, ignore_permissions=True, force=True)
	return len(names)
