app_name = "procure_hub"
app_title = "ProcureHub"
app_publisher = "Usama Abdullah"
app_description = "Procurement on ERPNext: vendor self-registration and compliance, open and restricted tenders, sealed bids opened by a committee, weighted bid evaluation, value-based award approval with a standstill period, Purchase Orders and Blanket Orders, and vendor ratings"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe", "erpnext"]

add_to_apps_screen = [
	{
		"name": "procure_hub",
		"logo": "/assets/procure_hub/images/procurehub-logo.svg",
		"title": "ProcureHub",
		"route": "/desk/procurehub",
		"has_permission": "procure_hub.utils.permissions.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/procure_hub/css/procure_hub.css"
app_include_js = "/assets/procure_hub/js/procure_hub.js"
web_include_css = "/assets/procure_hub/css/procure_hub_web.css"

# ProcureHub buttons on ERPNext's forms
doctype_js = {
	"Material Request": "public/js/material_request.js",
	"Supplier": "public/js/supplier.js",
	"Purchase Order": "public/js/purchase_order.js",
}

# Installation
after_install = "procure_hub.install.after_install"
after_migrate = "procure_hub.install.after_migrate"
before_uninstall = "procure_hub.install.before_uninstall"
before_tests = "procure_hub.install.before_tests"

# The vendor portal: ERPNext's Supplier role
portal_menu_items = [
	{"title": "Tenders", "route": "/tenders", "role": "Supplier"},
	{"title": "My Bids", "route": "/my-bids", "role": "Supplier"},
	{"title": "Vendor Profile", "route": "/vendor-profile", "role": "Supplier"},
]

website_route_rules = [
	{"from_route": "/tenders/<name>/bid", "to_route": "tender-bid"},
	{"from_route": "/tenders/<name>", "to_route": "tender"},
]

# Committees see their tenders; sealed bids are nobody's; evaluators see their own sheets
_P = "procure_hub.utils.permissions."
permission_query_conditions = {
	"Procure Tender": _P + "tender_query",
	"Procure Tender Clarification": _P + "clarification_query",
	"Procure Tender Addendum": _P + "addendum_query",
	"Procure Bid Opening": _P + "opening_query",
	"Procure Bid": _P + "bid_query",
	"Procure Evaluation": _P + "evaluation_query",
}

has_permission = {
	"Procure Tender": _P + "tender_permission",
	"Procure Tender Clarification": _P + "tender_child_permission",
	"Procure Tender Addendum": _P + "tender_child_permission",
	"Procure Bid Opening": _P + "tender_child_permission",
	"Procure Bid": _P + "bid_permission",
	"Procure Evaluation": _P + "evaluation_permission",
}

# A cancelled order frees its award lines
doc_events = {
	"Purchase Order": {"on_cancel": "procure_hub.utils.awards.on_order_cancel"},
	"Blanket Order": {"on_cancel": "procure_hub.utils.awards.on_order_cancel"},
}

scheduler_events = {
	"cron": {
		# bids close and standstill periods end on time
		"*/10 * * * *": ["procure_hub.tasks.every_ten_minutes"],
		"0 8 * * *": ["procure_hub.tasks.send_daily_digest"],
	},
	"hourly": ["procure_hub.tasks.hourly"],
	"daily": ["procure_hub.tasks.daily"],
	"monthly": ["procure_hub.tasks.monthly"],
}

calendars = ["Procure Tender"]

jinja = {
	"methods": [
		"procure_hub.utils.jinja.procure_company",
		"procure_hub.utils.jinja.procure_ranking",
		"procure_hub.utils.jinja.procure_bid_lines",
		"procure_hub.utils.jinja.procure_award_lines",
	],
}
