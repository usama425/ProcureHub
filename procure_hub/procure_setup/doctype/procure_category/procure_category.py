# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ProcureCategory(Document):
	def validate(self):
		parent, seen = self.parent_category, {self.name}
		while parent:
			if parent in seen:
				frappe.throw(_("A category can't be its own parent."))
			seen.add(parent)
			parent = frappe.db.get_value("Procure Category", parent, "parent_category")
		types = [d.document_type for d in self.required_documents]
		if len(types) != len(set(types)):
			frappe.throw(_("A document is listed twice."))
		self.vendor_count = (
			frappe.db.count(
				"Procure Vendor Category", {"parenttype": "Procure Vendor", "category": self.name}
			)
			if not self.is_new()
			else 0
		)
