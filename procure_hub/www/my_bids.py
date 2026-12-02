import frappe
from frappe import _

from procure_hub.portal import my_bids
from procure_hub.utils.identity import vendor_of

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("My Bids")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/my-bids"
		raise frappe.Redirect
	context.vendor = vendor_of()
	context.bids = my_bids() if context.vendor else []
