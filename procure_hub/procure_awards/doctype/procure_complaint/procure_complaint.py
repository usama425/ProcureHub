# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class ProcureComplaint(Document):
	def validate(self):
		if self.status in ("Upheld", "Dismissed"):
			if not (self.decision or "").strip():
				frappe.throw(_("Write the decision."))
			if self.has_value_changed("status"):
				self.decided_by = frappe.session.user
				self.decided_on = now_datetime()

	def on_update(self):
		if self.status in ("Upheld", "Dismissed") and self.has_value_changed("status"):
			from procure_hub.utils.awards import on_complaint_decided

			on_complaint_decided(self)
