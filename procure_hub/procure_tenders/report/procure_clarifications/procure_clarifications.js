// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Clarifications"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -90) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "tender", label: __("Tender"), fieldtype: "Link", options: "Procure Tender" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Open", "Answered", "Rejected"] },
		{ fieldname: "supplier", label: __("Vendor"), fieldtype: "Link", options: "Supplier" },
	],
};
