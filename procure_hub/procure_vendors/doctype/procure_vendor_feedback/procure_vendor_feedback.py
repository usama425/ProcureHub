# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ProcureVendorFeedback(Document):
	def validate(self):
		marks = [flt(v) for v in (self.quality, self.delivery, self.communication) if flt(v) > 0]
		if not marks:
			frappe.throw(_("Rate at least one of quality, delivery or communication."))
		self.overall = round(sum(marks) / len(marks), 4)
		self.given_by = self.given_by or frappe.session.user
		if (
			self.purchase_order
			and frappe.db.get_value("Purchase Order", self.purchase_order, "supplier") != self.vendor
		):
			frappe.throw(_("Purchase Order {0} is not from this vendor.").format(self.purchase_order))
