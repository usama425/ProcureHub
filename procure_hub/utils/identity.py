"""Which supplier a portal user speaks for.

ERPNext links website users to suppliers in two ways: a Contact (with the user, or the user's email) linked
to the Supplier, and, since ERPNext 15, the Supplier's Portal Users table. Both are read here, so vendors
created by ProcureHub also see ERPNext's own supplier portal (RFQs, purchase orders).
"""

import frappe
from frappe import _

from procure_hub.utils.settings import request_cache, setting_int

CAN_BID = ("Active", "Under Watch")


def suppliers_of(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return []
	cache = request_cache("suppliers_of")
	if user in cache:
		return cache[user]
	names = set()
	if frappe.db.table_exists("Portal User"):
		names |= set(
			frappe.get_all("Portal User", filters={"user": user, "parenttype": "Supplier"}, pluck="parent")
		)
	contacts = set(frappe.get_all("Contact", filters={"user": user}, pluck="name"))
	contacts |= set(frappe.get_all("Contact", filters={"email_id": user}, pluck="name"))
	if contacts:
		names |= set(
			frappe.get_all(
				"Dynamic Link",
				filters={
					"parenttype": "Contact",
					"parent": ("in", list(contacts)),
					"link_doctype": "Supplier",
				},
				pluck="link_name",
			)
		)
	cache[user] = sorted(names)
	return cache[user]


def vendor_of(user: str | None = None, supplier: str | None = None):
	"""The Procure Vendor record of the user's supplier (the one asked for, if the user has several)."""
	options = suppliers_of(user)
	if supplier and supplier not in options:
		frappe.throw(_("You don't represent {0}.").format(supplier), frappe.PermissionError)
	for name in [supplier] if supplier else options:
		row = frappe.db.get_value("Procure Vendor", name, "*", as_dict=True)
		if row:
			return row
	return None


def require_vendor(user: str | None = None, supplier: str | None = None):
	vendor = vendor_of(user, supplier)
	if not vendor:
		frappe.throw(
			_(
				"Your login isn't linked to a registered vendor yet. Register your company first, or ask your contact in procurement."
			),
			frappe.PermissionError,
		)
	return vendor


def bidding_blocker(vendor) -> str | None:
	"""Why a vendor may not bid right now (None when it may)."""
	if vendor.status not in CAN_BID:
		return _("Your vendor account is {0}.").format(_(vendor.status).lower())
	if setting_int("block_expired_documents", 1) and vendor.compliance_status in (
		"Documents Expired",
		"Missing Documents",
	):
		return _(
			"Some of your compliance documents are missing or expired: update them on your vendor profile first."
		)
	return None
