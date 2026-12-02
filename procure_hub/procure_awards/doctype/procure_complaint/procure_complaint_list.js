frappe.listview_settings["Procure Complaint"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		return procure_hub.indicator(doc.status);
	},
};
