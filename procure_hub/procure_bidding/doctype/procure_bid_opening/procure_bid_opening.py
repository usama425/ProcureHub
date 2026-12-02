# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ProcureBidOpening(Document):
	def validate(self):
		users = [a.user for a in self.attendees]
		if len(users) != len(set(users)):
			frappe.throw(_("A committee member is listed twice."))
		if self.status == "Opened" and not self.flags.ignore_permissions:
			before = self.get_doc_before_save()
			if before and len(before.register) != len(self.register):
				frappe.throw(_("The opening register can't be changed."))

	def on_trash(self):
		if self.status == "Opened":
			frappe.throw(_("An opening that took place is part of the tender record."))
