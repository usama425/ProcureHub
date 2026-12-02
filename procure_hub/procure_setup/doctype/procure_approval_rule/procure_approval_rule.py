# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class ProcureApprovalRule(Document):
	def validate(self):
		if not (self.approver_role or self.approver_user):
			frappe.throw(_("Name the approver's role, or the person."))
		if cint(self.level) < 1:
			frappe.throw(_("Levels start at 1."))
		if flt(self.min_amount) < 0 or flt(self.max_amount) < 0:
			frappe.throw(_("Amounts can't be negative."))
		if flt(self.max_amount) and flt(self.max_amount) < flt(self.min_amount):
			frappe.throw(_("'Up To' must be more than 'From'."))
