# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate, validate_email_address


class ProcureVendor(Document):
	def validate(self):
		if self.primary_email:
			self.primary_email = self.primary_email.strip().lower()
			validate_email_address(self.primary_email, throw=True)
		categories = [c.category for c in self.categories]
		if len(categories) != len(set(categories)):
			frappe.throw(_("A category is listed twice."))
		if (
			self.status == "Suspended"
			and self.suspended_until
			and getdate(self.suspended_until) < getdate(nowdate())
		):
			frappe.throw(_("The suspension end date has passed."))
		if self.status != "Suspended":
			self.suspended_until = None
		if self.status in ("Suspended", "Blacklisted") and not (self.status_reason or "").strip():
			frappe.throw(_("Give the reason for the vendor's status."))
		today = getdate(nowdate())
		for row in self.documents:
			if row.verified and not row.verified_by:
				row.verified_by = frappe.session.user
				row.verified_on = today
			if not row.verified:
				row.verified_by = row.verified_on = None

	def on_update(self):
		from procure_hub.utils.vendors import sync_supplier

		sync_supplier(self)
		if self.has_value_changed("categories") or self.is_new():
			for c in self.categories:
				frappe.db.set_value(
					"Procure Category",
					c.category,
					"vendor_count",
					frappe.db.count(
						"Procure Vendor Category", {"parenttype": "Procure Vendor", "category": c.category}
					),
					update_modified=False,
				)

	def on_trash(self):
		if frappe.db.exists(
			"Procure Bid", {"supplier": self.name, "status": ("not in", ("Draft", "Withdrawn"))}
		):
			frappe.throw(_("The vendor has bids on record: set it to Inactive instead."))
