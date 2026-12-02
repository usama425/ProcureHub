# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from procure_hub.utils.awards import totals

ENGINE_STATUS = ("Pending Approval", "Approved", "Rejected")


class ProcureAward(Document):
	def validate(self):
		if self.is_new():
			self.status = "Draft"
		tender = frappe.db.get_value(
			"Procure Tender",
			self.tender,
			["status", "currency", "award_basis", "estimated_budget"],
			as_dict=True,
		)
		if not tender:
			frappe.throw(_("Unknown tender."))
		self.currency = tender.currency
		self.award_basis = tender.award_basis
		self.estimated_budget = tender.estimated_budget
		for line in self.items:
			bid = frappe.db.get_value("Procure Bid", line.bid, ["tender", "supplier", "status"], as_dict=True)
			if not bid or bid.tender != self.tender:
				frappe.throw(_("Row {0}: bid {1} isn't a bid on this tender.").format(line.idx, line.bid))
			if line.supplier != bid.supplier:
				frappe.throw(_("Row {0}: bid {1} is from {2}.").format(line.idx, line.bid, bid.supplier))
			if self.docstatus == 0 and bid.status != "Qualified":
				frappe.throw(_("Row {0}: bid {1} is {2}.").format(line.idx, line.bid, _(bid.status).lower()))
			if flt(line.qty) <= 0:
				frappe.throw(_("Row {0}: the quantity must be more than 0.").format(line.idx))
			line.amount = flt(flt(line.rate) * flt(line.qty), 2)
		lines = [line.tender_item for line in self.items]
		if len(lines) != len(set(lines)):
			frappe.throw(_("An item is awarded twice."))
		if any((line.rank or 0) > 1 for line in self.items) and not (self.justification or "").strip():
			frappe.throw(
				_("Some lines don't go to the best-ranked bid: explain why under Justification."),
				title=_("Justification Needed"),
			)
		before = self.get_doc_before_save()
		if before and not self.flags.procure_action and self.docstatus == 0:
			if before.status != self.status:
				self.status = before.status
			changed = flt(before.total_amount) != flt(
				sum(flt(i.amount_tender_currency) for i in self.items)
			) or len(before.items) != len(self.items)
			if changed and self.status in ENGINE_STATUS:
				self.status = "Draft"
				self.set("approvals", [])
				frappe.msgprint(_("The award changed: request approval again."), alert=True)
		totals(self)

	def before_submit(self):
		if self.status != "Approved":
			frappe.throw(_("The award must be approved first."))

	def on_submit(self):
		from procure_hub.utils.awards import on_submit

		on_submit(self)

	def before_cancel(self):
		orders = {line.purchase_order or line.blanket_order for line in self.items} - {None, ""}
		live = [
			o
			for o in orders
			if frappe.db.get_value("Purchase Order", o, "docstatus") == 1
			or frappe.db.get_value("Blanket Order", o, "docstatus") == 1
		]
		if live:
			frappe.throw(_("Cancel the orders first: {0}").format(", ".join(sorted(live))))

	def on_cancel(self):
		from procure_hub.utils.awards import on_cancel

		on_cancel(self)
