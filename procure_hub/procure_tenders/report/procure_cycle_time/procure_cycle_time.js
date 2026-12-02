// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Cycle Time"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "from_date", label: __("Published From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -365) },
		{ fieldname: "to_date", label: __("Published To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Procure Category" },
		{ fieldname: "tender_type", label: __("Type"), fieldtype: "Select", options: ["", "Open Tender", "Restricted Tender", "Request for Quotation", "Framework Agreement"] },
	],
};
