// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Tender Clarification", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Answer"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Answer the question"),
				fields: [
					{ fieldtype: "HTML", options: `<p class="text-muted">${frappe.utils.escape_html(frm.doc.question)}</p>` },
					{ fieldname: "answer", fieldtype: "Text Editor", label: __("Answer"), reqd: 1 },
					{ fieldname: "publish_to_all", fieldtype: "Check", label: __("Publish to every bidder (without saying who asked)"), default: 1 },
				],
				primary_action_label: __("Send"),
				primary_action: async (v) => {
					await procure_hub.call("answer_clarification", { name: frm.doc.name, answer: v.answer, publish_to_all: v.publish_to_all ? 1 : 0 });
					d.hide();
					frm.reload_doc();
				},
			});
			d.show();
		}).addClass("btn-primary");
	},
});
