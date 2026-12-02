// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Bid Comparison"] = {
	filters: [
		{ fieldname: "tender", label: __("Tender"), fieldtype: "Link", options: "Procure Tender", reqd: 1,
			get_query: () => ({ filters: { docstatus: 1, status: ["in", ["Under Evaluation", "Evaluated", "Awarded"]] } }) },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && /^b\d+$/.test(column.fieldname) && data[column.fieldname] != null && data.lowest != null && Math.abs(data[column.fieldname] - data.lowest) < 0.0001) {
			value = `<span style="color: var(--green-600); font-weight: 700">${value}</span>`;
		}
		return value;
	},
};
