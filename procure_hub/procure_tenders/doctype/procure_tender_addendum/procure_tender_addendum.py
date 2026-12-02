# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime


class ProcureTenderAddendum(Document):
	def validate(self):
		tender = frappe.db.get_value(
			"Procure Tender", self.tender, ["docstatus", "status", "submission_deadline"], as_dict=True
		)
		if not tender or tender.docstatus != 1 or tender.status != "Published":
			frappe.throw(_("Addenda are issued for published tenders that are still open."))
		now = now_datetime()
		if self.new_submission_deadline and get_datetime(self.new_submission_deadline) <= now:
			frappe.throw(_("The new bid deadline must be in the future."))
		deadline = get_datetime(self.new_submission_deadline or tender.submission_deadline)
		if self.new_clarification_deadline:
			if get_datetime(self.new_clarification_deadline) <= now:
				frappe.throw(_("The new question deadline must be in the future."))
			if get_datetime(self.new_clarification_deadline) > deadline:
				frappe.throw(_("Questions must close before the bids do."))

	def on_submit(self):
		from procure_hub.utils.tenders import on_addendum

		self.db_set("issued_on", now_datetime(), update_modified=False)
		on_addendum(self)

	def on_cancel(self):
		frappe.msgprint(_("The addendum is withdrawn; any dates it moved stay as they are."), alert=True)
