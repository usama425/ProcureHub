import frappe
from frappe import _

from procure_hub.portal import vendor_profile
from procure_hub.utils.identity import vendor_of

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("Vendor Profile")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/vendor-profile"
		raise frappe.Redirect
	context.p = vendor_profile() if vendor_of() else None
