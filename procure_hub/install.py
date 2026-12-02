import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

MANAGER, OFFICER, EVALUATOR, COMMITTEE = (
	"Procurement Manager",
	"Procurement Officer",
	"Tender Evaluator",
	"Tender Committee Member",
)
ROLES = (MANAGER, OFFICER, EVALUATOR, COMMITTEE)
OFFICE = (MANAGER, OFFICER)
EVERYONE = ROLES

# Read access to the ERPNext records ProcureHub's roles work with (link searches and forms need it)
READ_ACCESS = {
	"Supplier": EVERYONE,
	"Supplier Group": OFFICE,
	"Item": EVERYONE,
	"Item Group": OFFICE,
	"UOM": EVERYONE,
	"Material Request": OFFICE,
	"Purchase Order": OFFICE,
	"Blanket Order": OFFICE,
	"Warehouse": OFFICE,
	"Company": OFFICE,
}

DOCUMENT_TYPES = [
	# name, has expiry, required from every vendor, description
	("Certificate of Incorporation", 0, 1, "The company's registration certificate."),
	("Tax Registration Certificate", 1, 1, "Proof of registration with the tax authority, still valid."),
	("Bank Confirmation Letter", 0, 0, "A letter from the bank confirming the account details."),
	("Trade Licence", 1, 0, "The licence to trade in the categories applied for."),
	("Insurance Certificate", 1, 0, "Public liability or professional indemnity insurance."),
]

CATEGORIES = [
	# name, required documents
	("General Supplies", []),
	("IT Equipment and Software", ["Trade Licence"]),
	("Construction and Works", ["Trade Licence", "Insurance Certificate"]),
	("Professional Services", ["Insurance Certificate"]),
	("Logistics and Transport", ["Trade Licence", "Insurance Certificate"]),
]

TEMPLATES = [
	# name, method, two envelopes, technical weight, pass mark, criteria [(criterion, type, weight, max)]
	(
		"Goods - Lowest Price",
		"Lowest Price",
		0,
		0,
		0,
		[
			("Meets the specification", "Pass/Fail", 0, 0),
			("Can deliver by the required date", "Pass/Fail", 0, 0),
		],
	),
	(
		"Goods - Quality and Price",
		"Weighted Score",
		0,
		40,
		60,
		[
			("Product quality and specification", "Scored", 50, 10),
			("Delivery time", "Scored", 25, 10),
			("Warranty and after-sales service", "Scored", 25, 10),
		],
	),
	(
		"Services - Two Envelopes",
		"Weighted Score",
		1,
		70,
		70,
		[
			("Relevant experience", "Scored", 30, 10),
			("Methodology and work plan", "Scored", 40, 10),
			("Team qualifications", "Scored", 30, 10),
			("Valid licences and insurance", "Pass/Fail", 0, 0),
		],
	),
]

APPROVAL_RULES = [
	# name, level, from, up to, role
	("Officer: up to 10,000", 1, 0, 10000, OFFICER),
	("Manager: 10,000 and more", 2, 10000, 0, MANAGER),
	("Finance: 100,000 and more", 3, 100000, 0, "Accounts Manager"),
]


def custom_fields() -> dict:
	"""Fields ProcureHub adds to ERPNext documents (created on install and on every migrate)."""
	ro = {"read_only": 1, "no_copy": 1}
	links = [
		{
			"fieldname": "procure_tender",
			"label": "Tender",
			"fieldtype": "Link",
			"options": "Procure Tender",
			"insert_after": "supplier",
			**ro,
		},
		{
			"fieldname": "procure_award",
			"label": "Tender Award",
			"fieldtype": "Link",
			"options": "Procure Award",
			"insert_after": "procure_tender",
			**ro,
		},
	]
	return {
		"Purchase Order": links,
		"Blanket Order": [dict(f) for f in links],
		"Material Request": [
			{
				"fieldname": "procure_tender",
				"label": "Tender",
				"fieldtype": "Link",
				"options": "Procure Tender",
				"insert_after": "material_request_type",
				**ro,
			}
		],
		"Supplier": [
			{
				"fieldname": "procure_status",
				"label": "Vendor Status",
				"fieldtype": "Data",
				"insert_after": "supplier_group",
				"in_standard_filter": 1,
				**ro,
			},
			{
				"fieldname": "procure_grade",
				"label": "Vendor Grade",
				"fieldtype": "Data",
				"insert_after": "procure_status",
				**ro,
			},
		],
	}


def after_install():
	create_roles()
	create_custom_fields(custom_fields(), update=True)
	grant_read_access()
	create_masters()
	setup_settings()
	frappe.db.commit()
	print(
		_(
			"ProcureHub installed. Open /desk/procurehub to start, and /vendor-registration on your website for vendors."
		)
	)


def after_migrate():
	create_roles()
	create_custom_fields(custom_fields(), update=True)


def before_tests():
	frappe.clear_cache()
	after_install()


def before_uninstall():
	for doctypes, fields in custom_fields().items():
		for doctype in doctypes if isinstance(doctypes, tuple) else (doctypes,):
			for field in fields:
				frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
			frappe.clear_cache(doctype=doctype)


def create_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)
	if not frappe.db.exists("Role", "Supplier"):
		# ERPNext's role for supplier portal users
		frappe.get_doc({"doctype": "Role", "role_name": "Supplier", "desk_access": 0}).insert(
			ignore_permissions=True
		)


def grant_read_access():
	"""Add read-only permission rules (Custom DocPerm) where a role has none yet. Never removes anything."""
	from frappe.permissions import add_permission

	for doctype, roles in READ_ACCESS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			customised = frappe.db.exists("Custom DocPerm", {"parent": doctype})
			source = "Custom DocPerm" if customised else "DocPerm"
			if frappe.db.exists(source, {"parent": doctype, "role": role, "permlevel": 0}):
				continue
			frappe.db.savepoint("procure_perm")
			try:
				add_permission(doctype, role, 0, "read")
			except Exception:
				frappe.db.rollback(save_point="procure_perm")
				frappe.log_error(title=f"ProcureHub: could not grant read on {doctype} to {role}")


def create_masters():
	for name, has_expiry, for_all, description in DOCUMENT_TYPES:
		if not frappe.db.exists("Procure Document Type", name):
			frappe.get_doc(
				{
					"doctype": "Procure Document Type",
					"document_name": name,
					"has_expiry": has_expiry,
					"required_for_all": for_all,
					"description": description,
				}
			).insert(ignore_permissions=True)
	for name, method, two, weight, pass_mark, criteria in TEMPLATES:
		if not frappe.db.exists("Procure Evaluation Template", name):
			frappe.get_doc(
				{
					"doctype": "Procure Evaluation Template",
					"template_name": name,
					"evaluation_method": method,
					"two_envelope": two,
					"technical_weight": weight,
					"pass_mark": pass_mark,
					"criteria": [
						{"criterion": c, "criterion_type": t, "weight": w, "max_score": m or 10}
						for c, t, w, m in criteria
					],
				}
			).insert(ignore_permissions=True)
	for name, documents in CATEGORIES:
		if not frappe.db.exists("Procure Category", name):
			frappe.get_doc(
				{
					"doctype": "Procure Category",
					"category_name": name,
					"default_template": "Services - Two Envelopes"
					if name == "Professional Services"
					else "Goods - Lowest Price",
					"required_documents": [{"document_type": d, "mandatory": 1} for d in documents],
				}
			).insert(ignore_permissions=True)
	for name, level, low, high, role in APPROVAL_RULES:
		if not frappe.db.exists("Procure Approval Rule", name) and frappe.db.exists("Role", role):
			frappe.get_doc(
				{
					"doctype": "Procure Approval Rule",
					"rule_name": name,
					"level": level,
					"min_amount": low,
					"max_amount": high,
					"approver_role": role,
				}
			).insert(ignore_permissions=True)


def setup_settings():
	"""Fill ProcureHub Settings from the DocType defaults and what ERPNext already has."""
	settings = frappe.get_single("ProcureHub Settings")
	for df in settings.meta.fields:
		if (
			df.default
			and df.fieldtype not in ("Section Break", "Column Break", "Tab Break")
			and settings.get(df.fieldname) in (None, "")
		):
			settings.set(df.fieldname, df.default)
	settings.default_evaluation_template = settings.default_evaluation_template or (
		"Goods - Lowest Price"
		if frappe.db.exists("Procure Evaluation Template", "Goods - Lowest Price")
		else None
	)
	company = settings.company or frappe.db.get_single_value("Global Defaults", "default_company")
	if company and frappe.db.exists("Company", company):
		settings.company = company
	if not settings.supplier_group:
		settings.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
	settings.flags.ignore_mandatory = True
	settings.flags.ignore_permissions = True
	settings.save()
