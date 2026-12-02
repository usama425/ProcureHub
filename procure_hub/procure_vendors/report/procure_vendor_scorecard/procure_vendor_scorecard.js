// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Vendor Scorecard"] = {
	filters: [
		{ fieldname: "vendor", label: __("Vendor"), fieldtype: "Link", options: "Procure Vendor" },
		{ fieldname: "grade", label: __("Grade"), fieldtype: "Select", options: ["", "A", "B", "C", "D"] },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "grade" && data.grade) value = procure_hub.pill(data.grade);
		if (data && column.fieldname === "change" && data.change) {
			value = `<span style="color: var(--${data.change > 0 ? "green" : "red"}-600)">${data.change > 0 ? "+" : ""}${value}</span>`;
		}
		return value;
	},
};
