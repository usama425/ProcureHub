"""Tenders end to end: sealed bids nobody can read, the committee's opening with a quorum and seal checks,
the evaluation, the award's approval and standstill, and the Purchase Orders."""

import frappe
from frappe.utils import add_to_date, now_datetime

from procure_hub.tests.base import ProcureTestCase
from procure_hub.utils import awards, bidding, demo, evaluation, sealing, tenders
from procure_hub.utils.permissions import bid_permission


class TestTendering(ProcureTestCase):
	def setUp(self):
		super().setUp()
		frappe.flags.in_procure_demo = True
		demo._items()
		self.staff = demo._staff()
		self.suppliers = [
			demo._vendor(n, c, "IT Equipment and Software") for n, c, _s, _f in demo.VENDORS[:3]
		]
		self.tender = demo._tender(
			self.company,
			"IT Equipment and Software",
			self.staff,
			"_PH Test laptops",
			"Goods - Quality and Price",
			5,
		)

	def tearDown(self):
		frappe.flags.in_procure_demo = False
		super().tearDown()

	def bid(self, supplier, factor):
		demo._bid(self.tender, supplier, factor)
		return frappe.get_doc("Procure Bid", {"tender": self.tender.name, "supplier": supplier})

	def close(self):
		self.tender.db_set(
			{"submission_deadline": add_to_date(now_datetime(), minutes=-5), "clarification_deadline": None}
		)
		tenders.close(self.tender.name)
		return frappe.db.get_value("Procure Bid Opening", {"tender": self.tender.name, "status": "Scheduled"})

	def test_bids_are_sealed(self):
		bid = self.bid(self.suppliers[0], 1.0)
		self.assertEqual(bid.status, "Submitted")
		self.assertEqual(len(bid.seal_hash), 64)
		self.assertNotIn("900", bid.commercial_payload or "")
		self.assertFalse(bid.items)
		self.assertFalse(bid_permission(bid, "read", frappe.session.user))
		ok, _technical, commercial = sealing.check(bid)
		self.assertTrue(ok)
		self.assertEqual(len(commercial["lines"]), 3)

	def test_withdraw_and_reopen_before_the_deadline(self):
		bid = self.bid(self.suppliers[0], 1.0)
		vendor = frappe.db.get_value("Procure Vendor", bid.supplier, "*", as_dict=True)
		bidding.withdraw(self.tender.name, vendor)
		bidding.reopen(self.tender.name, vendor)
		self.assertEqual(frappe.db.get_value("Procure Bid", bid.name, "status"), "Draft")

	def test_no_bids_after_the_deadline(self):
		self.close()
		with self.assertRaises(frappe.ValidationError):
			self.bid(self.suppliers[0], 1.0)

	def test_opening_needs_a_quorum_and_checks_seals(self):
		self.bid(self.suppliers[0], 1.0)
		tampered = self.bid(self.suppliers[1], 0.9)
		_ok, _technical, commercial = sealing.check(tampered)
		commercial["lines"][0]["rate"] = 1.0
		frappe.db.set_value("Procure Bid", tampered.name, "commercial_payload", sealing.seal(commercial))
		opening = self.close()
		frappe.set_user(self.staff[0][0])
		bidding.confirm_presence(opening)
		with self.assertRaises(frappe.ValidationError):
			bidding.open_envelopes(opening)
		frappe.set_user(self.staff[1][0])
		bidding.confirm_presence(opening)
		state = bidding.open_envelopes(opening)
		frappe.set_user("Administrator")
		self.assertEqual(state["status"], "Opened")
		seals = {r["bid"]: r["seal_ok"] for r in state["register"]}
		self.assertEqual(seals[tampered.name], 0)
		self.assertEqual(sum(seals.values()), 1)
		opened = frappe.get_doc("Procure Bid", tampered.name)
		self.assertEqual(len(opened.items), 3)
		self.assertTrue(frappe.get_all("Procure Evaluation", filters={"tender": self.tender.name}))

	def test_evaluation_award_and_orders(self):
		frappe.db.set_single_value("ProcureHub Settings", "standstill_days", 0)
		self.reset()
		for supplier, factor in zip(self.suppliers, (1.0, 0.9, 1.1), strict=True):
			self.bid(supplier, factor)
		opening = self.close()
		for user, _role in self.staff:
			frappe.set_user(user)
			bidding.confirm_presence(opening)
		frappe.set_user("Administrator")
		bidding.open_envelopes(opening)
		for name in frappe.get_all("Procure Evaluation", filters={"tender": self.tender.name}, pluck="name"):
			sheet = frappe.get_doc("Procure Evaluation", name)
			sheet.no_conflict = 1
			for row in sheet.scores:
				if row.criterion_type == "Pass/Fail":
					row.passed = "Pass"
				else:
					row.score = 8
			sheet.flags.ignore_permissions = True
			sheet.submit()
		evaluation.finish(self.tender.name)
		bids = {
			b.supplier: b
			for b in frappe.get_all(
				"Procure Bid", filters={"tender": self.tender.name}, fields=["supplier", "rank", "status"]
			)
		}
		self.assertEqual(bids[self.suppliers[1]].rank, 1)  # same quality, lowest price
		award = awards.draft(self.tender.name)
		self.assertEqual(awards.request_approval(award), "Pending Approval")
		while frappe.db.get_value("Procure Award", award, "status") == "Pending Approval":
			awards.act(award, "Approved", "ok")
		doc = frappe.get_doc("Procure Award", award)
		doc.submit()
		doc.reload()
		self.assertEqual(doc.status, "Ordered")
		po = doc.items[0].purchase_order
		self.assertEqual(frappe.db.get_value("Purchase Order", po, "supplier"), self.suppliers[1])
		self.assertEqual(frappe.db.get_value("Purchase Order", po, "procure_award"), award)
		self.assertEqual(frappe.db.get_value("Procure Tender", self.tender.name, "status"), "Awarded")
		self.assertEqual(
			frappe.db.get_value(
				"Procure Bid", {"tender": self.tender.name, "supplier": self.suppliers[0]}, "status"
			),
			"Not Awarded",
		)
