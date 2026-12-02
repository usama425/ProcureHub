import frappe
from frappe import _

from procure_hub.portal import tender_detail

no_cache = 1


def get_context(context):
	context.no_cache = 1
	name = frappe.form_dict.get("name")
	try:
		context.t = tender_detail(name)
	except (frappe.DoesNotExistError, frappe.PermissionError):
		frappe.clear_messages()
		context.t = None
	context.title = context.t["title"] if context.t else _("Tender")
	context.signed_in = frappe.session.user != "Guest"
