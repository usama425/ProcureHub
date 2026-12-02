import frappe
from frappe import _

from procure_hub.portal import registration_options
from procure_hub.utils.settings import setting

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("Vendor Registration")
	args = frappe.form_dict
	if args.get("verify") and args.get("id"):
		context.mode = "verify"
	elif args.get("id") and args.get("key"):
		context.mode = "update"
	else:
		context.mode = "register"
	context.reg_id = args.get("id") or ""
	context.reg_key = args.get("key") or args.get("verify") or ""
	context.options = registration_options()
	context.countries = frappe.get_all("Country", pluck="name", order_by="name asc")
	context.intro = setting("registration_intro")
	context.code_of_conduct = setting("code_of_conduct")
	context.signed_in = frappe.session.user != "Guest"
