# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime

from procure_hub.procure_setup.doctype.procure_evaluation_template.procure_evaluation_template import (
	check_criteria,
)

OPENING_ROLES = ("Opening", "Opening and Evaluation", "Chair")
SCHEDULE = ("submission_deadline", "clarification_deadline", "opening_on")


class ProcureTender(Document):
	def validate(self):
		if self.docstatus == 0:
			self.status = "Draft"
		if self.company and not self.currency:
			self.currency = frappe.get_cached_value("Company", self.company, "default_currency")
		for row in self.items:
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: the quantity must be more than 0.").format(row.idx))
			if not row.description and row.item_code:
				row.description = row.item_name or row.item_code
		self.check_schedule()
		check_criteria(self)
		if self.evaluation_method == "Lowest Price":
			self.technical_weight = 0
		if self.tender_type == "Framework Agreement":
			if not (self.framework_from and self.framework_to) or getdate(self.framework_to) <= getdate(
				self.framework_from
			):
				frappe.throw(_("Give the period of the framework agreement."))
		users = [r.user for r in self.committee]
		if len(users) != len(set(users)):
			frappe.throw(_("A committee member is listed twice."))
		suppliers = [r.supplier for r in self.invitations]
		if len(suppliers) != len(set(suppliers)):
			frappe.throw(_("A vendor is invited twice."))
		if self.category and not frappe.db.get_value("Procure Category", self.category, "is_active"):
			frappe.throw(_("Category {0} isn't active.").format(self.category))

	def check_schedule(self):
		deadline = get_datetime(self.submission_deadline) if self.submission_deadline else None
		if self.clarification_deadline and deadline and get_datetime(self.clarification_deadline) > deadline:
			frappe.throw(_("Questions must close before the bids do."))
		if self.opening_on and deadline and get_datetime(self.opening_on) < deadline:
			frappe.throw(_("Bids can't be opened before they close."))

	def before_submit(self):
		"""Publishing: everything a bidder needs must be there, and the deadline in the future."""
		if get_datetime(self.submission_deadline) <= now_datetime():
			frappe.throw(_("The bid deadline must be in the future."))
		if self.clarification_deadline and get_datetime(self.clarification_deadline) <= now_datetime():
			frappe.throw(_("The question deadline has passed: move it or clear it."))
		if self.tender_type in ("Restricted Tender", "Request for Quotation") and not self.invitations:
			frappe.throw(_("Invite the vendors of this restricted tender first."))
		for row in self.invitations:
			status = frappe.db.get_value("Procure Vendor", row.supplier, "status")
			if not status:
				frappe.throw(_("{0} isn't a ProcureHub vendor yet.").format(row.supplier))
			if status not in ("Active", "Under Watch"):
				frappe.throw(_("{0} is {1} and can't be invited.").format(row.supplier, _(status).lower()))
		members = [r for r in self.committee if r.committee_role in OPENING_ROLES]
		if not members:
			frappe.throw(_("Name the committee members who will open the bids."))
		self.opening_quorum = min(cint(self.opening_quorum) or 2, len(members))
		if self.evaluation_method == "Weighted Score" and not [
			c for c in self.criteria if c.criterion_type != "Pass/Fail"
		]:
			frappe.throw(_("The weighted method needs scored technical criteria."))
		if self.criteria and not [
			r for r in self.committee if r.committee_role in ("Evaluation", "Opening and Evaluation", "Chair")
		]:
			frappe.throw(_("Name the committee members who will evaluate the bids."))

	def on_submit(self):
		from procure_hub.utils.tenders import on_publish

		on_publish(self)

	def before_update_after_submit(self):
		before = self.get_doc_before_save()
		if before and not self.flags.from_addendum:
			for field in SCHEDULE:
				if str(before.get(field) or "") != str(self.get(field) or ""):
					frappe.throw(_("Published dates change only with an addendum, so every bidder is told."))
		users = [r.user for r in self.committee]
		if len(users) != len(set(users)):
			frappe.throw(_("A committee member is listed twice."))

	def on_cancel(self):
		from procure_hub.utils.tenders import on_cancel

		if frappe.db.exists("Procure Award", {"tender": self.name, "docstatus": 1}):
			frappe.throw(_("Cancel the award first."))
		on_cancel(self)
