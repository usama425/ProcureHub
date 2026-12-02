# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, nowdate, validate_email_address


class ProcureVendorRegistration(Document):
	def validate(self):
		self.company_name = (self.company_name or "").strip()
		if not self.company_name:
			frappe.throw(_("Enter the company name."))
		self.contact_email = (self.contact_email or "").strip().lower()
		validate_email_address(self.contact_email, throw=True)
		if self.iban:
			self.iban = re.sub(r"\s", "", self.iban).upper()
		if self.swift_code:
			self.swift_code = re.sub(r"\s", "", self.swift_code).upper()
		if self.year_established and not 1800 <= cint(self.year_established) <= getdate(nowdate()).year:
			frappe.throw(_("The year established doesn't look right."))
		categories = [c.category for c in self.categories]
		if len(categories) != len(set(categories)):
			frappe.throw(_("A category is listed twice."))

	def on_trash(self):
		if self.status == "Approved":
			frappe.throw(
				_(
					"An approved registration is the record of how the vendor was taken on: it can't be deleted."
				)
			)
