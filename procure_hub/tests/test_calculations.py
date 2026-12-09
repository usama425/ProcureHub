"""Unit tests for the pure evaluation, approval, compliance, rating and seal helpers (no database needed)."""

from datetime import date, datetime, timedelta
from typing import ClassVar

try:
	from frappe.tests import UnitTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as UnitTestCase

from procure_hub.utils.calculations import (
	approval_steps,
	can_act,
	canonical_json,
	compliance,
	current_level,
	document_state,
	duplicate_signals,
	feedback_share,
	grade,
	is_open_for_bids,
	normalise_company,
	on_time_share,
	price_competitiveness,
	quality_share,
	quorum_met,
	rating,
	responsiveness,
	seal_hash,
	seconds_left,
	standstill_end,
)
from procure_hub.utils.scoring import (
	abnormally_low,
	apply_discount,
	check_arithmetic,
	choose_winners,
	combined_scores,
	criterion_weights,
	groups_for,
	outliers,
	price_scores,
	rank,
	savings,
	technical_scores,
)

TODAY = date(2026, 11, 29)
CRITERIA = [
	{"key": "Experience", "type": "Scored", "weight": 60, "max_score": 10},
	{"key": "Method", "type": "Scored", "weight": 40, "max_score": 10},
	{"key": "Licence", "type": "Pass/Fail"},
]


def marks(evaluator, bid, experience, method, licence="Pass"):
	return [
		{"evaluator": evaluator, "bid": bid, "criterion": "Experience", "score": experience},
		{"evaluator": evaluator, "bid": bid, "criterion": "Method", "score": method},
		{"evaluator": evaluator, "bid": bid, "criterion": "Licence", "passed": licence},
	]


class TestPrices(UnitTestCase):
	def test_unit_rate_prevails(self):
		lines, total, corrected = check_arithmetic(
			[
				{"key": "1", "qty": 10, "rate": 12.5, "amount": 120},
				{"key": "2", "qty": 2, "rate": 40, "amount": 80},
			]
		)
		self.assertTrue(corrected)
		self.assertEqual([line["amount"] for line in lines], [125.0, 80.0])
		self.assertEqual(lines[0]["quoted_amount"], 120.0)
		self.assertEqual(total, 205.0)

	def test_no_correction_needed(self):
		_lines, total, corrected = check_arithmetic([{"key": "1", "qty": 3, "rate": 2.5, "amount": 7.5}])
		self.assertEqual((total, corrected), (7.5, False))
		self.assertFalse(check_arithmetic([{"key": "1", "qty": 3, "rate": 2.5}])[2])

	def test_discount(self):
		self.assertEqual(apply_discount(1000, 5), 950.0)
		self.assertEqual(apply_discount(1000, 0), 1000.0)

	def test_price_scores(self):
		self.assertEqual(price_scores({"A": 100, "B": 125, "C": 200}), {"A": 100.0, "B": 80.0, "C": 50.0})
		self.assertEqual(price_scores({"A": 0, "B": 50}), {"A": 0.0, "B": 100.0})
		self.assertEqual(price_scores({"A": None}), {"A": 0.0})

	def test_abnormally_low(self):
		self.assertEqual(abnormally_low({"A": 100, "B": 105, "C": 60}, 30), {"C"})
		self.assertEqual(abnormally_low({"A": 100, "B": 95}, 30), set())
		self.assertEqual(abnormally_low({"A": 10, "B": 100}, 0), set())

	def test_savings(self):
		self.assertEqual(savings(1000, 850), (150.0, 15.0))
		self.assertEqual(savings(0, 850), (0.0, 0.0))
		self.assertEqual(savings(1000, 1100), (-100.0, -10.0))


class TestTechnical(UnitTestCase):
	def test_weights_are_shares(self):
		self.assertEqual(criterion_weights(CRITERIA), {"Experience": 60.0, "Method": 40.0})
		equal = criterion_weights([{"key": "a", "type": "Scored"}, {"key": "b", "type": "Scored"}])
		self.assertEqual(equal, {"a": 50.0, "b": 50.0})
		self.assertEqual(criterion_weights([{"key": "x", "type": "Pass/Fail"}]), {})

	def test_scores_are_averaged_over_evaluators(self):
		m = marks("e1", "A", 8, 6) + marks("e2", "A", 6, 8) + marks("e1", "B", 4, 4) + marks("e2", "B", 6, 6)
		result = technical_scores(CRITERIA, m, ["A", "B"], pass_mark=60)
		# A: experience 7/10 x 60 + method 7/10 x 40 = 70; B: 5/10 x 100 = 50
		self.assertEqual(result["A"]["score"], 70.0)
		self.assertEqual(result["B"]["score"], 50.0)
		self.assertTrue(result["A"]["qualified"])
		self.assertFalse(result["B"]["qualified"])
		self.assertEqual(result["A"]["averages"], {"Experience": 7.0, "Method": 7.0})
		self.assertEqual(result["A"]["evaluators"], 2)

	def test_pass_fail_by_majority_or_any(self):
		m = marks("e1", "A", 9, 9, "Fail") + marks("e2", "A", 9, 9, "Pass") + marks("e3", "A", 9, 9, "Pass")
		self.assertTrue(technical_scores(CRITERIA, m, ["A"], 50)["A"]["qualified"])
		strict = technical_scores(CRITERIA, m, ["A"], 50, fail_rule="any")["A"]
		self.assertEqual((strict["qualified"], strict["failed"]), (False, ["Licence"]))
		m2 = marks("e1", "A", 9, 9, "Fail") + marks("e2", "A", 9, 9, "Fail")
		self.assertFalse(technical_scores(CRITERIA, m2, ["A"], 50)["A"]["qualified"])

	def test_recused_evaluator_does_not_count(self):
		m = marks("e1", "A", 10, 10) + marks("e2", "A", 10, 10)  # e3 is recused for A: no marks
		self.assertEqual(technical_scores(CRITERIA, m, ["A"])["A"]["score"], 100.0)

	def test_score_is_capped_at_the_maximum(self):
		m = marks("e1", "A", 15, 10)
		self.assertEqual(technical_scores(CRITERIA, m, ["A"])["A"]["score"], 100.0)

	def test_outliers(self):
		m = marks("e1", "A", 9, 7) + marks("e2", "A", 8, 7) + marks("e3", "A", 2, 7)
		found = outliers(m, CRITERIA, 30)
		self.assertEqual([(o["evaluator"], o["criterion"]) for o in found], [("e3", "Experience")])
		self.assertEqual(found[0]["median"], 8.0)
		# two evaluators who disagree are both flagged: there is no way to tell who is off
		pair = marks("e1", "B", 9, 7) + marks("e2", "B", 2, 7)
		self.assertEqual(len(outliers(pair, CRITERIA, 30)), 2)
		self.assertEqual(outliers(m, CRITERIA, 0), [])


class TestRanking(UnitTestCase):
	def test_weighted_combination(self):
		combined = combined_scores({"A": 90, "B": 60}, {"A": 120, "B": 100}, 70)
		# A: 90 x .7 + 83.33 x .3 = 88; B: 60 x .7 + 100 x .3 = 72
		self.assertEqual(combined, {"A": 88.0, "B": 72.0})
		self.assertEqual(
			combined_scores({"A": 90, "B": 60}, {"A": 120, "B": 100}, 70, "Lowest Price"),
			{"A": 83.33, "B": 100.0},
		)

	def test_rank_ties_go_to_the_lower_price_then_the_earlier_bid(self):
		prices = {"A": 100, "B": 90, "C": 90}
		combined = {"A": 80, "B": 80, "C": 80}
		when = {"A": "2026-11-01", "B": "2026-11-03", "C": "2026-11-02"}
		self.assertEqual(rank(prices, combined, when), ["C", "B", "A"])
		self.assertEqual(rank(prices, {}, when, "Lowest Price"), ["C", "B", "A"])

	def test_groups(self):
		items = [{"key": "1", "lot": "L1"}, {"key": "2", "lot": "L2"}, {"key": "3", "lot": "L1"}]
		self.assertEqual(groups_for(items, "Whole Tender"), [("", ["1", "2", "3"])])
		self.assertEqual(groups_for(items, "By Lot"), [("L1", ["1", "3"]), ("L2", ["2"])])
		self.assertEqual([g for g, _k in groups_for(items, "By Item")], ["1", "2", "3"])

	def test_winners_by_item_and_whole_tender(self):
		items = [{"key": "1", "qty": 10}, {"key": "2", "qty": 5}]
		bids = {
			"A": {"technical": 80, "lines": {"1": {"rate": 10, "qty": 10}, "2": {"rate": 30, "qty": 5}}},
			"B": {"technical": 80, "lines": {"1": {"rate": 12, "qty": 10}, "2": {"rate": 20, "qty": 5}}},
			"C": {"technical": 95, "lines": {"1": {"rate": 9, "qty": 10}}},  # doesn't quote item 2
			"D": {
				"technical": 40,
				"qualified": False,
				"lines": {"1": {"rate": 1, "qty": 10}, "2": {"rate": 1, "qty": 5}},
			},
		}
		by_item = choose_winners(items, bids, "By Item", "Lowest Price")
		self.assertEqual([(g["group"], g["winner"]) for g in by_item], [("1", "C"), ("2", "B")])
		whole = choose_winners(items, bids, "Whole Tender", "Lowest Price")[0]
		# A = 100 + 150 = 250, B = 120 + 100 = 220; C can't win the whole tender, D is disqualified
		self.assertEqual(whole["winner"], "B")
		self.assertEqual([r["bid"] for r in whole["ranking"]], ["B", "A"])

	def test_no_bid_lines_and_empty_groups(self):
		items = [{"key": "1", "qty": 1}]
		bids = {"A": {"lines": {"1": {"rate": 5, "compliance": "No Bid"}}}}
		self.assertIsNone(choose_winners(items, bids)[0]["winner"])


class TestApprovals(UnitTestCase):
	RULES: ClassVar[list[dict]] = [
		{
			"name": "Buyer",
			"level": 1,
			"min_amount": 0,
			"max_amount": 10000,
			"approver_role": "Procurement Officer",
		},
		{"name": "Manager", "level": 2, "min_amount": 10000, "approver_role": "Procurement Manager"},
		{"name": "Director", "level": 3, "min_amount": 100000, "approver_user": "cfo@example.com"},
		{"name": "Off", "level": 4, "min_amount": 0, "approver_role": "X", "enabled": 0},
		{"name": "Other company", "level": 5, "min_amount": 0, "approver_role": "Y", "company": "Other"},
	]

	def test_steps_by_amount(self):
		self.assertEqual([s["rule"] for s in approval_steps(5000, self.RULES, "Main")], ["Buyer"])
		self.assertEqual([s["rule"] for s in approval_steps(50000, self.RULES, "Main")], ["Manager"])
		self.assertEqual(
			[s["rule"] for s in approval_steps(250000, self.RULES, "Main")], ["Manager", "Director"]
		)
		self.assertEqual([s["rule"] for s in approval_steps(10000, self.RULES, "Main")], ["Buyer", "Manager"])
		self.assertIn("Other company", [s["rule"] for s in approval_steps(1, self.RULES, "Other")])

	def test_current_level_and_who_may_act(self):
		approvals = [
			{"level": 1, "status": "Approved"},
			{"level": 2, "status": "Pending"},
			{"level": 3, "status": "Pending"},
		]
		self.assertEqual(current_level(approvals), 2)
		self.assertIsNone(current_level([{"level": 1, "status": "Approved"}]))
		self.assertTrue(can_act({"approver_role": "Procurement Manager"}, "a@x", ["Procurement Manager"]))
		self.assertFalse(can_act({"approver_role": "Procurement Manager"}, "a@x", ["Procurement Officer"]))
		self.assertFalse(can_act({"approver_user": "cfo@example.com"}, "a@x", ["Procurement Manager"]))


class TestCompliance(UnitTestCase):
	def test_document_state(self):
		self.assertEqual(document_state(None, TODAY), "Valid")
		self.assertEqual(document_state(TODAY - timedelta(days=1), TODAY), "Expired")
		self.assertEqual(document_state(TODAY + timedelta(days=10), TODAY, 30), "Expiring")
		self.assertEqual(document_state("2027-06-30", TODAY, 30), "Valid")

	def test_vendor_compliance(self):
		docs = [
			{"document_type": "Tax Certificate", "expiry_date": TODAY + timedelta(days=200)},
			{"document_type": "Trade Licence", "expiry_date": TODAY - timedelta(days=3)},
			{"document_type": "Trade Licence", "expiry_date": TODAY + timedelta(days=20)},  # renewal
		]
		status, upcoming = compliance(docs, ["Tax Certificate", "Trade Licence"], TODAY, 30)
		self.assertEqual(status, "Documents Expiring")
		self.assertEqual(upcoming, TODAY + timedelta(days=20))
		self.assertEqual(
			compliance(docs[:2], ["Tax Certificate", "Trade Licence"], TODAY)[0], "Documents Expired"
		)
		self.assertEqual(compliance(docs, ["Insurance"], TODAY)[0], "Missing Documents")
		self.assertEqual(compliance(docs[:1], ["Tax Certificate"], TODAY)[0], "Compliant")


class TestRating(UnitTestCase):
	def test_measures(self):
		self.assertEqual(on_time_share([("2026-11-01", "2026-11-02"), ("2026-11-05", "2026-11-02")]), 50.0)
		self.assertIsNone(on_time_share([]))
		self.assertEqual(quality_share(200, 10), 95.0)
		self.assertIsNone(quality_share(0, 0))
		self.assertEqual(responsiveness(4, 3), 75.0)
		self.assertIsNone(responsiveness(0, 0))
		self.assertEqual(price_competitiveness([(90, 100), (100, 100)]), 95.0)
		self.assertEqual(feedback_share([0.8, 1.0, None]), 90.0)

	def test_rating_rescales_missing_measures(self):
		result = rating(
			{"Delivery": 90, "Quality": 100, "Price": None}, {"Delivery": 30, "Quality": 30, "Price": 40}
		)
		self.assertEqual(result["score"], 95.0)
		self.assertEqual(result["grade"], "A")
		price = next(line for line in result["lines"] if line["component"] == "Price")
		self.assertEqual((price["value"], price["weight"]), (None, 0.0))
		self.assertIsNone(rating({"Delivery": None}, {"Delivery": 100})["score"])

	def test_grades(self):
		self.assertEqual([grade(s) for s in (90, 85, 70, 69.99, 10)], ["A", "A", "B", "C", "D"])
		self.assertIsNone(grade(None))


class TestDeadlinesAndSeals(UnitTestCase):
	def test_deadlines(self):
		now = datetime(2026, 11, 29, 12, 0)
		deadline = datetime(2026, 11, 29, 14, 30)
		self.assertEqual(seconds_left(now, deadline), 9000)
		self.assertEqual(seconds_left(deadline, now), 0)
		self.assertTrue(is_open_for_bids(now, deadline))
		self.assertFalse(is_open_for_bids(deadline, deadline))
		self.assertTrue(quorum_met(2, 2))
		self.assertFalse(quorum_met(1, 2))
		self.assertTrue(quorum_met(1, 0))
		self.assertEqual(standstill_end(now, 3), datetime(2026, 12, 2, 12, 0))

	def test_seal_is_stable_and_tamper_evident(self):
		commercial = {"lines": [{"key": "1", "rate": 10.0, "qty": 5}], "currency": "USD"}
		one = seal_hash("TND-1", "Acme", 1, {"notes": "x"}, commercial, "2026-11-29 10:00:00")
		reordered = seal_hash(
			"TND-1",
			"Acme",
			1,
			{"notes": "x"},
			{"currency": "USD", "lines": [{"qty": 5, "rate": 10.0, "key": "1"}]},
			"2026-11-29 10:00:00",
		)
		self.assertEqual(one, reordered)
		self.assertEqual(len(one), 64)
		tampered = seal_hash(
			"TND-1", "Acme", 1, {"notes": "x"}, {**commercial, "currency": "EUR"}, "2026-11-29 10:00:00"
		)
		self.assertNotEqual(one, tampered)
		self.assertEqual(canonical_json({"b": 1, "a": 0.1 + 0.2}), '{"a":0.3,"b":1}')


class TestDuplicates(UnitTestCase):
	def test_signals(self):
		candidate = {
			"company_name": "Acme Trading Ltd.",
			"tax_id": "12-345-678",
			"iban": "GB29 NWBK 6016 1331 9268 19",
			"email": "sales@acme.example",
		}
		others = [
			{"label": "SUP-1", "company_name": "ACME", "tax_id": "12345678"},
			{
				"label": "SUP-2",
				"company_name": "Beta",
				"iban": "GB29NWBK60161331926819",
				"email": "info@acme.example",
			},
			{"label": "SUP-3", "company_name": "Gamma", "email": "x@gmail.com"},
		]
		found = duplicate_signals(candidate, others)
		self.assertIn("Same tax ID as SUP-1", found)
		self.assertIn("Similar name to SUP-1", found)
		self.assertIn("Same IBAN as SUP-2", found)
		self.assertIn("Same email domain (acme.example) as SUP-2", found)
		self.assertFalse([f for f in found if "SUP-3" in f])
		gmail = duplicate_signals({"company_name": "Delta", "email": "a@gmail.com"}, others)
		self.assertEqual(gmail, [])

	def test_normalise_company(self):
		self.assertEqual(normalise_company("The Acme Trading Co. (Pvt) Ltd"), "acme")
		self.assertEqual(normalise_company("Müller GmbH"), "m ller")
