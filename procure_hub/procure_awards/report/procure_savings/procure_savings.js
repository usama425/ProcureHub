// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Savings"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" },
		{ fieldname: "from_date", label: __("Awarded From"), fieldtype: "Date", default: frappe.datetime.get_today().slice(0, 4) + "-01-01" },
		{ fieldname: "to_date", label: __("Awarded To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Tender", "Category", "Buyer", "Month"], default: "Tender" },
		{ fieldname: "category", label: __("Category"), fieldtype: "Link", options: "Procure Category" },
		{ fieldname: "buyer", label: __("Buyer"), fieldtype: "Link", options: "User" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && ["savings", "savings_percent"].includes(column.fieldname) && data[column.fieldname] != null) {
			value = `<span style="color: var(--${data[column.fieldname] >= 0 ? "green" : "red"}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
