// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.views.calendar["Procure Tender"] = {
	field_map: {
		start: "submission_deadline",
		end: "submission_deadline",
		id: "name",
		title: "title",
	},
	filters: [
		{ fieldtype: "Link", fieldname: "category", options: "Procure Category", label: __("Category") },
		{ fieldtype: "Select", fieldname: "status", options: "\nDraft\nPublished\nClosed\nUnder Evaluation\nEvaluated\nAwarded", label: __("Status") },
	],
	get_events_method: "frappe.desk.calendar.get_events",
};
