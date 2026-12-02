// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Tender Pipeline"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Procure Category" },
		{ fieldname: "status", label: __("Stage"), fieldtype: "Select", options: ["", "Draft", "Published", "Closed", "Under Evaluation", "Evaluated", "Awarded", "No Award", "Cancelled"] },
		{ fieldname: "tender_type", label: __("Type"), fieldtype: "Select", options: ["", "Open Tender", "Restricted Tender", "Request for Quotation", "Framework Agreement"] },
		{ fieldname: "buyer", label: __("Buyer"), fieldtype: "Link", options: "User" },
		{ fieldname: "include_closed", label: __("Include finished tenders"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status" && data.status) value = procure_hub.pill(data.status);
		if (data && column.fieldname === "days_left" && data.days_left !== null && data.days_left !== undefined && data.days_left < 2) {
			value = `<span style="color: var(--orange-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
