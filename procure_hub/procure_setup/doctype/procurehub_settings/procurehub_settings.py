# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from procure_hub.utils.settings import clear_cache

PERCENTS = (
	"technical_weight",
	"pass_mark",
	"abnormally_low_percent",
	"outlier_percent",
	"weight_delivery",
	"weight_quality",
	"weight_price",
	"weight_responsiveness",
	"weight_feedback",
	"grade_a",
	"grade_b",
	"grade_c",
)
COUNTS = (
	"submission_days",
	"clarification_days",
	"bid_validity_days",
	"min_bids_warning",
	"opening_quorum",
	"reminder_hours",
	"standstill_days",
	"rating_period_days",
	"document_reminder_days",
	"delete_unverified_after_days",
)


class ProcureHubSettings(Document):
	def validate(self):
		for field in PERCENTS:
			if not 0 <= flt(self.get(field)) <= 100:
				frappe.throw(_("{0} must be between 0 and 100.").format(_(self.meta.get_label(field))))
		for field in COUNTS:
			if cint(self.get(field)) < 0:
				frappe.throw(_("{0} can't be negative.").format(_(self.meta.get_label(field))))
		if not flt(self.grade_a) >= flt(self.grade_b) >= flt(self.grade_c):
			frappe.throw(_("Grade A must start above grade B, and B above C."))
		if cint(self.submission_days) and cint(self.clarification_days) >= cint(self.submission_days):
			frappe.msgprint(
				_("Questions usually close a few days before bids do."), indicator="orange", alert=True
			)
		if self.default_item and frappe.db.get_value("Item", self.default_item, "is_stock_item"):
			frappe.throw(_("The item for lines without an item must be a non-stock item."))

	def on_update(self):
		clear_cache()
