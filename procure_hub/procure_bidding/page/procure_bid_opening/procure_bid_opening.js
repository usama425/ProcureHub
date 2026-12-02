// Bid Opening: the committee confirms who is present; with a quorum, after the deadline, the sealed bids are
// opened together. Every seal is checked and the opening register is shown to everyone at once.
frappe.pages["procure-bid-opening"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Bid Opening"), single_column: true });
	wrapper.bid_opening = new procure_hub.BidOpening(page);
};

frappe.pages["procure-bid-opening"].on_page_show = function (wrapper) {
	wrapper.bid_opening && wrapper.bid_opening.show();
};

frappe.pages["procure-bid-opening"].on_page_hide = function (wrapper) {
	wrapper.bid_opening && wrapper.bid_opening.hide();
};

frappe.provide("procure_hub");

procure_hub.BidOpening = class BidOpening {
	constructor(page) {
		this.page = page;
		page.set_primary_action(__("Refresh"), () => this.load(), "refresh");
		this.$root = $(`<div class="ph-opening"><div class="ph-opening__body"></div></div>`).appendTo(page.main);
		this.$body = this.$root.find(".ph-opening__body");
		this.$root.on("click", "[data-action]", (e) => {
			const fn = this[`on_${$(e.currentTarget).attr("data-action")}`];
			if (fn) fn.call(this, $(e.currentTarget).attr("data-value"));
		});
	}

	show() {
		const opening = (frappe.route_options && frappe.route_options.opening) || frappe.utils.get_url_arg("opening");
		frappe.route_options = null;
		if (opening) this.opening = opening;
		this.load();
		this.stop_watch = procure_hub.watch(() => this.load(), (d) => !this.opening || d.opening === this.opening || d.kind === "opening");
	}

	hide() {
		this.stop_watch && this.stop_watch();
	}

	async load() {
		if (!this.opening) return this.render_list();
		this.state = await procure_hub.call("opening_state", { opening: this.opening });
		this.render();
	}

	async render_list() {
		const rows = (await procure_hub.call("openings_for_me")) || [];
		this.page.set_title(__("Bid Opening"));
		this.$body.html(
			rows.length
				? `<div class="ph-card"><h5>${__("Openings waiting for you")}</h5>${rows
						.map(
							(r) => `<div class="ph-row"><div><b>${procure_hub.e(r.tender_title || r.tender)}</b>
								<div class="text-muted small">${procure_hub.e(r.tender)} · ${__(r.envelope === "All" ? "All envelopes" : r.envelope + " envelope")}
								· ${frappe.datetime.str_to_user(r.scheduled_on)}</div></div>
								<button type="button" class="btn btn-sm btn-primary" data-action="choose" data-value="${procure_hub.e(r.name)}">${__("Go to the opening")}</button></div>`
						)
						.join("")}</div>`
				: `<div class="ph-empty">${__("No bid openings are waiting for you.")}</div>`
		);
	}

	on_choose(name) {
		this.opening = name;
		this.load();
	}

	render() {
		const s = this.state;
		const t = s.tender;
		this.page.set_title(__("Opening: {0}", [t.title]));
		const me = s.attendees.find((a) => a.me);
		const can_open = s.status === "Scheduled" && s.quorum_met && s.deadline_passed && ((me && me.confirmed) || frappe.user.has_role(["Procurement Manager", "System Manager"]));
		const pct = Math.min(100, Math.round((s.confirmed / Math.max(s.quorum, 1)) * 100));
		const attendees = s.attendees
			.map(
				(a) => `<div class="ph-attendee ${a.confirmed ? "present" : ""}">
					<span class="ph-attendee__dot"></span>
					<div><b>${procure_hub.e(a.full_name)}</b>${a.me ? ` <span class="text-muted">(${__("you")})</span>` : ""}
						<div class="text-muted small">${a.confirmed ? __("Present since {0}", [frappe.datetime.str_to_user(a.confirmed_on)]) : __("Not confirmed")}</div></div>
				</div>`
			)
			.join("");
		let action = "";
		if (s.status === "Scheduled") {
			if (!s.deadline_passed) {
				action = `<div class="ph-note">${__("Bids are open until {0}. The opening can start after that.", [frappe.datetime.str_to_user(t.submission_deadline)])}</div>`;
			} else if (me && !me.confirmed) {
				action = `<button type="button" class="btn btn-primary" data-action="confirm">${__("I am present")}</button>`;
			} else if (!me && !frappe.user.has_role(["Procurement Manager", "System Manager"])) {
				action = `<div class="ph-note">${__("You are not on this opening committee.")}</div>`;
			}
			if (can_open) {
				action += ` <button type="button" class="btn btn-danger" data-action="open">${__("Open {0} sealed bid(s)", [s.sealed_bids])}</button>`;
			} else if (s.deadline_passed && !s.quorum_met) {
				action += `<div class="ph-note">${__("Waiting for {0} more member(s) to confirm.", [Math.max(s.quorum - s.confirmed, 0)])}</div>`;
			}
		}
		const register = s.register.length
			? `<table class="table table-bordered ph-register"><thead><tr><th>#</th><th>${__("Bidder")}</th><th>${__("Submitted")}</th><th>${__("Revision")}</th>
				${s.envelope === "Technical" ? "" : `<th class="text-right">${__("Total as read out")}</th>`}<th>${__("Seal")}</th></tr></thead>
				<tbody>${s.register
					.map(
						(r, i) => `<tr class="${r.seal_ok ? "" : "ph-bad"}"><td>${i + 1}</td><td>${procure_hub.e(r.vendor_name || r.supplier)}</td>
							<td>${frappe.datetime.str_to_user(r.submitted_on)}</td><td>${cint(r.revision)}</td>
							${s.envelope === "Technical" ? "" : `<td class="text-right">${r.total_amount == null ? "—" : procure_hub.money(r.total_amount, r.currency)}</td>`}
							<td>${r.seal_ok ? procure_hub.pill(__("Intact"), "green") : procure_hub.pill(__("Broken"), "red")}</td></tr>`
					)
					.join("")}</tbody></table>
				${s.seal_failures ? `<div class="ph-alert">${__("{0} seal(s) didn't match the bidder's receipt: the content changed after submission.", [s.seal_failures])}</div>` : ""}`
			: "";
		this.$body.html(`
			<div class="ph-card ph-opening__head">
				<div><div class="text-muted">${procure_hub.link("Procure Tender", t.name)} · ${__(s.envelope === "All" ? "All envelopes" : s.envelope + " envelope")}</div>
					<h4>${procure_hub.e(t.title)}</h4>
					<div>${procure_hub.pill(s.status)} ${s.opened_on ? __("Opened {0}", [frappe.datetime.str_to_user(s.opened_on)]) : ""}</div></div>
				<div class="ph-sealed"><div class="ph-sealed__count">${s.status === "Opened" ? s.register.length : s.sealed_bids}</div>
					<div class="text-muted">${s.status === "Opened" ? __("bids opened") : __("sealed bids")}</div></div>
			</div>
			<div class="ph-card">
				<h5>${__("Committee")} <span class="text-muted">${__("{0} of {1} needed present", [s.confirmed, s.quorum])}</span></h5>
				<div class="ph-quorum"><span style="width:${pct}%"></span></div>
				<div class="ph-attendees">${attendees}</div>
				<div class="ph-actions">${action}</div>
			</div>
			${register ? `<div class="ph-card"><h5>${__("Opening register")}</h5>${register}
				<div class="ph-actions"><a class="btn btn-default btn-sm" target="_blank" rel="noopener" href="${procure_hub.print_url("Procure Bid Opening", s.name, "Procure Opening Minutes")}">${__("Print the minutes")}</a>
				<a class="btn btn-default btn-sm" href="/desk/procure-comparison?tender=${encodeURIComponent(t.name)}">${__("Go to the comparison")}</a></div></div>` : ""}
		`);
	}

	async on_confirm() {
		frappe.prompt(
			[{ fieldname: "remark", fieldtype: "Data", label: __("Remark (optional)") }],
			async (v) => {
				this.state = await procure_hub.call("confirm_presence", { opening: this.opening, remark: v.remark });
				this.render();
			},
			__("Confirm you are present"),
			__("Confirm")
		);
	}

	on_open() {
		frappe.confirm(
			__("Open the sealed bids now? Every seal will be checked and the register is final."),
			async () => {
				this.state = await procure_hub.call("open_bids", { opening: this.opening }, { freeze: true, freeze_message: __("Opening the envelopes...") });
				this.render();
				frappe.show_alert({ message: __("Bids opened"), indicator: "green" });
			}
		);
	}
};
