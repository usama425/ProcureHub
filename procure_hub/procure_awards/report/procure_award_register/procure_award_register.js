// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Award Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -365) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Draft", "Pending Approval", "Approved", "Rejected", "Standstill", "On Hold", "Confirmed", "Ordered"] },
		{ fieldname: "supplier", label: __("Vendor"), fieldtype: "Link", options: "Supplier" },
		{ fieldname: "tender", label: __("Tender"), fieldtype: "Link", options: "Procure Tender" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "rank" && data.rank > 1) value = `<span style="color: var(--orange-600); font-weight: 700">${value}</span>`;
		return value;
	},
};
