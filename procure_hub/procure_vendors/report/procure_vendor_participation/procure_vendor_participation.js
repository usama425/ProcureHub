// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Vendor Participation"] = {
	filters: [
		{ fieldname: "from_date", label: __("Tenders Closed From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -365) },
		{ fieldname: "to_date", label: __("Tenders Closed To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Procure Category" },
	],
};
