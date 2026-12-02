# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ProcureBid(Document):
	"""A vendor's bid. It is written by the vendor portal and the opening only (see utils/bidding.py)."""

	def validate(self):
		if not self.flags.ignore_permissions:
			frappe.throw(_("Bids are changed by the vendor on the portal and by the opening only."))
		if self.is_new() and frappe.db.exists(
			"Procure Bid", {"tender": self.tender, "supplier": self.supplier}
		):
			frappe.throw(_("{0} already has a bid on {1}.").format(self.supplier, self.tender))

	def on_trash(self):
		if self.status not in ("Draft", "Withdrawn"):
			frappe.throw(_("Submitted and opened bids are part of the tender record and can't be deleted."))
