// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.query_reports["Procure Vendor Documents"] = {
	filters: [
		{ fieldname: "days", label: __("Expiring Within (Days)"), fieldtype: "Int", default: 60 },
		{ fieldname: "document_type", label: __("Document"), fieldtype: "Link", options: "Procure Document Type" },
		{ fieldname: "vendor", label: __("Vendor"), fieldtype: "Link", options: "Procure Vendor" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "days_left" && data.days_left !== null && data.days_left !== undefined) {
			const color = data.days_left < 0 ? "red" : data.days_left <= 14 ? "orange" : null;
			if (color) value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
