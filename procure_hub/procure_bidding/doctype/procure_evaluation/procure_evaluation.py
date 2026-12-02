# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from procure_hub.utils.permissions import is_manager


class ProcureEvaluation(Document):
	def validate(self):
		for row in self.scores:
			if row.criterion_type == "Pass/Fail":
				row.score = 0
			elif row.score not in (None, "") and not 0 <= flt(row.score) <= flt(row.max_score or 10):
				frappe.throw(
					_("Row {0}: score {1} out of {2}?").format(row.idx, row.score, row.max_score or 10)
				)
		if self.no_conflict and any(c.has_conflict for c in self.conflicts):
			frappe.throw(_("You declared a conflict with a bidder: untick 'I have no conflict of interest'."))

	def before_submit(self):
		if self.evaluator != frappe.session.user and not is_manager():
			frappe.throw(
				_("Only {0} can submit this evaluation.").format(self.evaluator_name or self.evaluator),
				frappe.PermissionError,
			)
		status = frappe.db.get_value("Procure Tender", self.tender, "status")
		if status != "Under Evaluation":
			frappe.throw(_("The evaluation of this tender is over."))
		if not self.no_conflict and not any(c.has_conflict for c in self.conflicts):
			frappe.throw(
				_("Declare your conflicts of interest first (or that you have none)."),
				title=_("Declaration Needed"),
			)
		conflicted = {c.supplier for c in self.conflicts if c.has_conflict}
		for c in self.conflicts:
			if c.has_conflict and not (c.details or "").strip():
				frappe.throw(_("Describe your conflict with {0}.").format(c.vendor_name or c.supplier))
		# a blank score is stored as 0, so a real zero needs a comment: that is how unscored lines are caught
		missing = [
			row.idx
			for row in self.scores
			if row.supplier not in conflicted
			and (
				(row.criterion_type == "Pass/Fail" and not row.passed)
				or (
					row.criterion_type != "Pass/Fail"
					and not flt(row.score)
					and not (row.comment or "").strip()
				)
			)
		]
		if missing:
			frappe.throw(
				_("Score every line first: rows {0} have no score (a score of 0 needs a comment).").format(
					", ".join(map(str, missing[:20]))
				),
				title=_("Scores Missing"),
			)
		self.submitted_on = now_datetime()

	def on_submit(self):
		from procure_hub.utils.evaluation import consolidate

		consolidate(self.tender)

	def on_cancel(self):
		from procure_hub.utils.evaluation import consolidate

		if frappe.db.get_value("Procure Tender", self.tender, "status") != "Under Evaluation":
			frappe.throw(_("The evaluation of this tender is over."))
		consolidate(self.tender)
