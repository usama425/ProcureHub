"""Who sees what.

- Procurement managers and officers see every tender; evaluators and committee members see the tenders whose
  committee they sit on.
- Sealed bids (draft, submitted or withdrawn) are visible to nobody in the desk, managers included: their
  envelopes are encrypted and the documents attached to them stay private until the opening.
- Evaluators see only their own evaluation sheets (blind scoring); managers see all, officers the submitted
  ones.
- Prices and budgets are permlevel-1 fields: technical evaluators never see them.
"""

import frappe
from frappe import _

from procure_hub.utils.settings import request_cache

MANAGER = "Procurement Manager"
OFFICER = "Procurement Officer"
EVALUATOR = "Tender Evaluator"
COMMITTEE = "Tender Committee Member"
SUPPLIER = "Supplier"
PROCURE_ROLES = (MANAGER, OFFICER, EVALUATOR, COMMITTEE)
OFFICE = {"System Manager", MANAGER, OFFICER}
# ERPNext's buying roles may read tenders (not bids)
BUYING = {"Purchase Manager", "Purchase User"}
SEALED = ("Draft", "Submitted", "Withdrawn")


def roles(user: str | None = None) -> set:
	return set(frappe.get_roles(user or frappe.session.user))


def is_office(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(roles(user) & OFFICE)


def is_manager(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(roles(user) & {"System Manager", MANAGER})


def has_any_role(*names: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(names) & roles(user))


def require_role(*names: str):
	if not has_any_role("System Manager", MANAGER, *names):
		frappe.throw(_("You are not permitted to do this."), frappe.PermissionError)


def has_app_permission() -> bool:
	return has_any_role("System Manager", *PROCURE_ROLES, *BUYING)


def committee_tenders(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	cache = request_cache("committee")
	if user not in cache:
		cache[user] = frappe.get_all(
			"Procure Tender Committee",
			filters={"parenttype": "Procure Tender", "user": user},
			pluck="parent",
			distinct=True,
		)
	return cache[user]


def on_committee(tender: str, user: str | None = None, role: str | None = None) -> bool:
	"""Is the user on the tender's committee (for `role`: Opening or Evaluation)?"""
	user = user or frappe.session.user
	rows = frappe.get_all(
		"Procure Tender Committee",
		filters={"parenttype": "Procure Tender", "parent": tender, "user": user},
		pluck="committee_role",
	)
	if not rows:
		return False
	if not role:
		return True
	return any(r == "Chair" or role in r for r in rows)


def require_tender_access(tender: str, user: str | None = None):
	user = user or frappe.session.user
	if is_office(user) or on_committee(tender, user):
		return
	frappe.throw(_("You are not on the committee of tender {0}.").format(tender), frappe.PermissionError)


def _listed(names) -> str:
	return ", ".join(frappe.db.escape(n) for n in names) or "''"


# ---------------------------------------------------------------- hooks
def tender_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_office(user) or roles(user) & BUYING:
		return ""
	return f"`tabProcure Tender`.`name` in ({_listed(committee_tenders(user))})"


def tender_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_office(user) or roles(user) & BUYING:
		return True
	return doc.name in committee_tenders(user)


def _tender_child_query(table: str):
	def query(user=None, doctype=None):
		user = user or frappe.session.user
		if is_office(user):
			return ""
		return f"`tab{table}`.`tender` in ({_listed(committee_tenders(user))})"

	return query


def tender_child_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_office(user):
		return True
	return bool(doc.get("tender")) and doc.tender in committee_tenders(user)


clarification_query = _tender_child_query("Procure Tender Clarification")
addendum_query = _tender_child_query("Procure Tender Addendum")
opening_query = _tender_child_query("Procure Bid Opening")


def bid_query(user=None, doctype=None):
	user = user or frappe.session.user
	sealed = f"`tabProcure Bid`.`status` not in ({_listed(SEALED)})"
	if is_office(user):
		return sealed
	return f"{sealed} and `tabProcure Bid`.`tender` in ({_listed(committee_tenders(user))})"


def bid_permission(doc, ptype=None, user=None):
	"""Sealed bids are nobody's business in the desk (only Administrator bypasses has_permission, and their
	envelopes are encrypted anyway)."""
	user = user or frappe.session.user
	if doc.get("status") in SEALED:
		return False
	if is_office(user):
		return True
	return doc.get("tender") in committee_tenders(user)


def evaluation_query(user=None, doctype=None):
	user = user or frappe.session.user
	if is_manager(user):
		return ""
	mine = f"`tabProcure Evaluation`.`evaluator` = {frappe.db.escape(user)}"
	if OFFICER in roles(user):
		return f"({mine} or `tabProcure Evaluation`.`docstatus` = 1)"
	return mine


def evaluation_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if is_manager(user) or doc.get("evaluator") == user:
		return True
	return (
		OFFICER in roles(user)
		and doc.get("docstatus") == 1
		and ptype in (None, "read", "print", "report", "export")
	)
