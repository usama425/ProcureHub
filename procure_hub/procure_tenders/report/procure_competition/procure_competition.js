// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Competition"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "from_date", label: __("Closed From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -180) },
		{ fieldname: "to_date", label: __("Closed To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Category", "Tender Type", "Buyer", "Month"], default: "Category" },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Procure Category" },
	],
};
