"""Shared base for ProcureHub's integration tests: they need ERPNext set up (a company, as the setup wizard
leaves it) and run in a transaction rolled back after every test."""

import unittest

import frappe

try:
	from frappe.tests import IntegrationTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from procure_hub import install
from procure_hub.utils.settings import clear_cache

SETTINGS = {
	"require_email_verification": 1,
	"create_portal_users": 1,
	"standstill_days": 2,
	"submit_purchase_orders": 0,
	"share_opening_results": 1,
	"block_expired_documents": 1,
	"daily_digest": 0,
}


class ProcureTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.company = frappe.db.get_single_value(
			"Global Defaults", "default_company"
		) or frappe.db.get_value("Company", {}, "name")
		if not self.company:
			raise unittest.SkipTest(
				"ProcureHub's integration tests need a company: run ERPNext's setup wizard first"
			)
		install.create_roles()
		install.create_masters()
		for key, value in SETTINGS.items():
			frappe.db.set_single_value("ProcureHub Settings", key, value)
		self.reset()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.reset()

	def reset(self):
		clear_cache()
		frappe.clear_document_cache("ProcureHub Settings", "ProcureHub Settings")
