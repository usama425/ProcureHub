# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


def check_criteria(doc) -> float:
	"""Shared by templates and tenders: names unique, scores sensible, weights of scored criteria adding up to
	100 for the weighted method. Returns the total weight."""
	names = [c.criterion.strip() for c in doc.criteria]
	if len(names) != len({n.lower() for n in names}):
		frappe.throw(_("Each criterion must have a different name."))
	total = 0.0
	for c in doc.criteria:
		c.criterion = c.criterion.strip()
		if c.criterion_type == "Pass/Fail":
			c.weight = 0
			continue
		if cint(c.max_score) <= 0:
			c.max_score = 10
		if flt(c.weight) < 0:
			frappe.throw(_("Row {0}: the weight can't be negative.").format(c.idx))
		total += flt(c.weight)
	scored = [c for c in doc.criteria if c.criterion_type != "Pass/Fail"]
	if doc.evaluation_method == "Weighted Score" and scored and abs(total - 100) > 0.01:
		frappe.throw(
			_("The weights of the scored criteria add up to {0}%: make them 100%.").format(round(total, 2))
		)
	for field in ("technical_weight", "pass_mark"):
		if not 0 <= flt(doc.get(field)) <= 100:
			frappe.throw(_("{0} must be between 0 and 100.").format(_(doc.meta.get_label(field))))
	if doc.two_envelope and not scored and not doc.criteria:
		frappe.throw(_("Two envelopes need technical criteria to open the prices on."))
	return total


class ProcureEvaluationTemplate(Document):
	def validate(self):
		self.total_weight = check_criteria(self)
