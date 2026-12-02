frappe.listview_settings["Procure Award"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		return procure_hub.indicator(doc.status);
	},
};
