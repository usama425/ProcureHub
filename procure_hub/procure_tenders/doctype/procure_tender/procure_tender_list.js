frappe.listview_settings["Procure Tender"] = {
	add_fields: ["status", "submission_deadline"],
	get_indicator(doc) {
		return procure_hub.indicator(doc.status);
	},
};
