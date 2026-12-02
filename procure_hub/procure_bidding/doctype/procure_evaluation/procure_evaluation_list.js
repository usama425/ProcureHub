frappe.listview_settings["Procure Evaluation"] = {
	get_indicator(doc) {
		return doc.docstatus === 1 ? [__("Submitted"), "green", "docstatus,=,1"] : [__("Scoring"), "orange", "docstatus,=,0"];
	},
};
