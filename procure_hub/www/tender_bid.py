from urllib.parse import quote

import frappe
from frappe import _

from procure_hub.portal import bid_state, tender_detail
from procure_hub.utils.identity import vendor_of
from procure_hub.utils.settings import setting

no_cache = 1


def get_context(context):
	context.no_cache = 1
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(frappe.request.path)
		raise frappe.Redirect
	name = frappe.form_dict.get("name")
	context.t = None
	context.vendor = vendor_of()
	if context.vendor:
		try:
			context.t = tender_detail(name)
			context.state = bid_state(name)
		except (frappe.DoesNotExistError, frappe.PermissionError):
			frappe.clear_messages()
			context.t = None
	context.title = _("Bid: {0}").format(context.t["title"]) if context.t else _("Bid")
	context.code_of_conduct = setting("code_of_conduct")
	context.currencies = frappe.get_all("Currency", filters={"enabled": 1}, pluck="name", order_by="name asc")
