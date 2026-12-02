import frappe
from frappe import _

from procure_hub.portal import tender_list

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("Tenders")
	args = frappe.form_dict
	context.search = (args.get("q") or "").strip()
	context.category = args.get("category") or ""
	context.show = "all" if args.get("show") == "all" else "open"
	context.tenders = tender_list(context.search, context.category, context.show)
	context.categories = frappe.get_all(
		"Procure Category", filters={"is_active": 1}, pluck="name", order_by="name asc"
	)
	context.signed_in = frappe.session.user != "Guest"
