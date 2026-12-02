# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class ProcureTenderClarification(Document):
	def validate(self):
		if self.status == "Answered":
			if not frappe.utils.strip_html(self.answer or "").strip():
				frappe.throw(_("Write the answer."))
			if self.has_value_changed("status") or not self.answered_on:
				self.answered_by = frappe.session.user
				self.answered_on = now_datetime()

	def on_update(self):
		if self.status == "Answered" and self.has_value_changed("status"):
			from procure_hub.utils.tenders import on_answer

			on_answer(self)
