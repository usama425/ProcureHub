"""Scheduled jobs. Each item is handled on its own (savepoints), so one problem never stops the others."""

import frappe
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from procure_hub.utils import awards, emails, ratings, tenders, vendors
from procure_hub.utils.settings import setting_int


def every_ten_minutes():
	tenders.close_due()
	awards.finish_standstills()


def hourly():
	tenders.remind()


def daily():
	vendors.daily_documents()
	vendors.release_suspensions()
	vendors.delete_unverified()
	for name in frappe.get_all("Procure Vendor", pluck="name"):
		frappe.db.savepoint("procure_stats")
		try:
			vendors.refresh_stats(name)
		except Exception:
			frappe.db.rollback(save_point="procure_stats")
			frappe.log_error(title=f"ProcureHub: vendor figures failed for {name}")


def monthly():
	ratings.rate_all()


def digest_figures() -> dict:
	now = now_datetime()
	yesterday = add_days(getdate(nowdate()), -1)
	return {
		"published": frappe.db.count(
			"Procure Tender", {"docstatus": 1, "published_on": (">=", f"{yesterday} 00:00:00")}
		),
		"open": frappe.db.count("Procure Tender", {"docstatus": 1, "status": "Published"}),
		"closing": frappe.get_all(
			"Procure Tender",
			filters={
				"docstatus": 1,
				"status": "Published",
				"submission_deadline": ("between", (now, add_days(now, 2))),
			},
			fields=["name", "title", "submission_deadline", "bids_received"],
		),
		"to_open": frappe.db.count("Procure Tender", {"docstatus": 1, "status": "Closed"}),
		"evaluating": frappe.db.count("Procure Tender", {"docstatus": 1, "status": "Under Evaluation"}),
		"to_award": frappe.db.count("Procure Tender", {"docstatus": 1, "status": "Evaluated"}),
		"approvals": frappe.db.count("Procure Award", {"status": "Pending Approval"}),
		"complaints": frappe.db.count("Procure Complaint", {"status": ("in", ("Open", "Under Review"))}),
		"registrations": frappe.db.count(
			"Procure Vendor Registration", {"status": ("in", ("Submitted", "Under Review"))}
		),
		"expired": frappe.db.count("Procure Vendor", {"compliance_status": "Documents Expired"}),
		"awarded_yesterday": flt(
			frappe.db.sql(
				"select coalesce(sum(awarded_value), 0) from `tabProcure Tender` where docstatus = 1 and date(awarded_on) = %s",
				yesterday,
			)[0][0]
		),
	}


def send_daily_digest():
	if not setting_int("daily_digest", 1):
		return
	figures = digest_figures()
	if not any(
		cint(v) if not isinstance(v, list) else v for k, v in figures.items() if k != "awarded_yesterday"
	):
		return
	emails.daily_digest(figures)
