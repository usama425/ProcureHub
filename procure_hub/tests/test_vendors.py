"""Vendor onboarding: registration, email confirmation, duplicate checks, approval into ERPNext."""

import base64

import frappe

from procure_hub.tests.base import ProcureTestCase
from procure_hub.utils import vendors
from procure_hub.utils.identity import suppliers_of

PDF = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 test").decode()


def registration(company="_PH Test Traders", email="sales@ph-test-traders.example", tax_id="PH-TAX-001"):
	documents = [
		{"document_type": t, "file_name": f"{frappe.scrub(t)}.pdf", "data": PDF, "expiry_date": "2099-12-31"}
		for t, _m in vendors.required_documents(["General Supplies"])
	]
	return {
		"company_name": company,
		"country": frappe.db.get_value("Country", {}, "name"),
		"contact_name": "Tess Trader",
		"contact_email": email,
		"tax_id": tax_id,
		"categories": ["General Supplies"],
		"documents": documents,
		"accept_code_of_conduct": 1,
		"no_conflict_of_interest": 1,
		"declared_by": "Tess Trader",
		"address_line1": "1 Market Street",
		"city": "Springfield",
	}


class TestVendors(ProcureTestCase):
	def test_registration_waits_for_the_email_to_be_confirmed(self):
		out = vendors.register(registration())
		reg = frappe.get_doc("Procure Vendor Registration", out["name"])
		self.assertEqual(reg.status, "Pending Verification")
		self.assertEqual(len(reg.documents), len(vendors.required_documents(["General Supplies"])))
		with self.assertRaises(frappe.PermissionError):
			vendors.verify(reg.name, "wrong")
		self.assertEqual(vendors.verify(reg.name, reg.verification_key), "Submitted")

	def test_missing_documents_are_refused(self):
		data = registration()
		data["documents"] = []
		with self.assertRaises(frappe.ValidationError):
			vendors.register(data)

	def test_approval_creates_the_erpnext_records(self):
		frappe.db.set_single_value("ProcureHub Settings", "require_email_verification", 0)
		self.reset()
		name = vendors.register(registration())["name"]
		vendors.review(name, "approve")
		reg = frappe.get_doc("Procure Vendor Registration", name)
		self.assertEqual(reg.status, "Approved")
		self.assertTrue(frappe.db.exists("Supplier", reg.supplier))
		vendor = frappe.get_doc("Procure Vendor", reg.vendor)
		self.assertEqual((vendor.status, vendor.compliance_status), ("Active", "Compliant"))
		self.assertIn(reg.supplier, suppliers_of(reg.contact_email))
		self.assertIn("Supplier", frappe.get_roles(reg.contact_email))
		self.assertEqual(frappe.db.get_value("Supplier", reg.supplier, "procure_status"), "Active")

	def test_duplicates_are_pointed_out(self):
		frappe.db.set_single_value("ProcureHub Settings", "require_email_verification", 0)
		self.reset()
		vendors.register(registration())
		second = vendors.register(registration("PH Test Traders Ltd", "info@ph-test-traders.example"))
		warnings = (
			frappe.db.get_value("Procure Vendor Registration", second["name"], "duplicate_warnings") or ""
		)
		self.assertIn("tax ID", warnings)

	def test_suspension_puts_the_supplier_on_hold(self):
		frappe.db.set_single_value("ProcureHub Settings", "require_email_verification", 0)
		self.reset()
		name = vendors.register(registration())["name"]
		vendors.review(name, "approve")
		supplier = frappe.db.get_value("Procure Vendor Registration", name, "supplier")
		vendors.set_status(
			supplier, "Suspended", "Late deliveries", frappe.utils.add_days(frappe.utils.nowdate(), 30)
		)
		self.assertEqual(frappe.db.get_value("Supplier", supplier, "on_hold"), 1)
		vendors.set_status(supplier, "Active", "Back in good standing")
		self.assertEqual(frappe.db.get_value("Supplier", supplier, "on_hold"), 0)
