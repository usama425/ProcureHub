// Bid Comparison: technical scores by criterion, prices line by line (lowest highlighted, in the tender's
// currency), combined scores and ranks, evaluators' progress and outliers, and the award builder.
frappe.pages["procure-comparison"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Bid Comparison"), single_column: true });
	wrapper.comparison = new procure_hub.Comparison(page);
};

frappe.pages["procure-comparison"].on_page_show = function (wrapper) {
	wrapper.comparison && wrapper.comparison.show();
};

frappe.pages["procure-comparison"].on_page_hide = function (wrapper) {
	wrapper.comparison && wrapper.comparison.hide();
};

frappe.provide("procure_hub");

procure_hub.Comparison = class Comparison {
	constructor(page) {
		this.page = page;
		this.tender_field = page.add_field({
			fieldname: "tender",
			label: __("Tender"),
			fieldtype: "Link",
			options: "Procure Tender",
			get_query: () => ({ filters: { docstatus: 1, status: ["in", ["Under Evaluation", "Evaluated", "Awarded"]] } }),
			change: () => {
				const value = this.tender_field.get_value();
				if (value && value !== this.tender) {
					this.tender = value;
					this.load();
				}
			},
		});
		page.set_primary_action(__("Refresh"), () => this.load(), "refresh");
		this.$root = $(`<div class="ph-compare"></div>`).appendTo(page.main);
		this.$root.on("click", "[data-action]", (e) => {
			const fn = this[`on_${$(e.currentTarget).attr("data-action")}`];
			if (fn) fn.call(this, $(e.currentTarget).attr("data-value"));
		});
	}

	show() {
		const tender = (frappe.route_options && frappe.route_options.tender) || frappe.utils.get_url_arg("tender");
		frappe.route_options = null;
		if (tender) {
			this.tender = tender;
			this.tender_field.set_value(tender);
		}
		this.load();
		this.stop_watch = procure_hub.watch(() => this.load(), (d) => !this.tender || d.tender === this.tender);
	}

	hide() {
		this.stop_watch && this.stop_watch();
	}

	async load() {
		if (!this.tender) return this.render_list();
		this.m = await procure_hub.call("comparison", { tender: this.tender });
		this.render();
	}

	async render_list() {
		const rows = (await procure_hub.call("tenders_to_compare")) || [];
		this.$root.html(
			rows.length
				? `<div class="ph-card"><h5>${__("Tenders being evaluated")}</h5>${rows
						.map(
							(r) => `<div class="ph-row"><div><b>${procure_hub.e(r.title)}</b> <span class="text-muted">${procure_hub.e(r.name)}</span></div>
								<div>${procure_hub.pill(r.status)} <button type="button" class="btn btn-xs btn-default" data-action="choose" data-value="${procure_hub.e(r.name)}">${__("Compare")}</button></div></div>`
						)
						.join("")}</div>`
				: `<div class="ph-empty">${__("No tender is being evaluated.")}</div>`
		);
	}

	on_choose(name) {
		this.tender = name;
		this.tender_field.set_value(name);
	}

	render() {
		const m = this.m;
		const t = m.tender;
		const office = m.show_prices || frappe.user.has_role(["Procurement Manager", "Procurement Officer", "System Manager"]);
		this.page.set_title(__("Comparison: {0}", [t.title]));
		this.page.clear_inner_toolbar();
		if (office && t.status === "Under Evaluation") {
			this.page.add_inner_button(__("Recalculate"), () => this.act("consolidate"));
			if (t.two_envelope && t.opening_stage === "Technical Opened") {
				this.page.add_inner_button(__("Finish Technical Evaluation"), () => this.finish("finish_technical"));
			}
			if (t.opening_stage === "Opened") {
				this.page.add_inner_button(__("Finish Evaluation"), () => this.finish("finish_evaluation"));
			}
		}
		this.page.add_inner_button(__("Evaluation Report"), () =>
			window.open(procure_hub.print_url("Procure Tender", t.name, "Procure Evaluation Report"))
		);
		const bids = m.bids;
		this.$root.html(`
			<div class="ph-card ph-compare__head">
				<div><div class="text-muted">${procure_hub.link("Procure Tender", t.name)} · ${__(t.evaluation_method)} · ${__(t.award_basis)}
					${t.two_envelope ? " · " + __("two envelopes") : ""}</div>
					<div>${procure_hub.pill(t.status)} ${procure_hub.pill(__(t.opening_stage), "gray")}</div></div>
				<div class="text-right">${t.evaluation_method === "Weighted Score" ? `<div>${__("Technical {0}% · Price {1}%", [t.technical_weight, 100 - t.technical_weight])}</div>` : ""}
					<div>${__("Pass mark {0}%", [t.pass_mark])}</div>
					${t.estimated_budget ? `<div class="text-muted">${__("Budget {0}", [procure_hub.money(t.estimated_budget, t.currency)])}</div>` : ""}</div>
			</div>
			${this.progress_html()}
			${bids.length ? this.technical_html() : `<div class="ph-empty">${__("No bids were opened.")}</div>`}
			${m.show_prices && bids.length ? this.prices_html() : ""}
			${m.show_prices && m.winners.length ? this.award_html() : ""}
			${m.outliers.length ? this.outliers_html() : ""}
		`);
	}

	progress_html() {
		const rows = this.m.progress;
		if (!rows.length) return "";
		return `<div class="ph-card"><h5>${__("Evaluators")}</h5><div class="ph-chips">${rows
			.map((r) => `<span class="ph-chip ${r.docstatus === 1 ? "done" : ""}">${procure_hub.e(r.evaluator_name || r.evaluator)} · ${r.docstatus === 1 ? __("submitted") : __("scoring")}</span>`)
			.join("")}</div></div>`;
	}

	technical_html() {
		const m = this.m;
		const office = m.show_prices || frappe.user.has_role(["Procurement Manager", "Procurement Officer", "System Manager"]);
		const head = m.bids.map((b) => `<th class="text-center">${procure_hub.e(b.vendor_name)}<div>${procure_hub.pill(b.status)}</div></th>`).join("");
		const rows = m.criteria
			.map((c) => {
				const cells = m.bids
					.map((b) => {
						if (c.type === "Pass/Fail") return `<td class="text-center text-muted">${__("pass / fail")}</td>`;
						const avg = b.averages[c.key];
						return `<td class="text-center">${avg == null ? "—" : flt(avg, 2)} <span class="text-muted">/ ${c.max_score || 10}</span></td>`;
					})
					.join("");
				return `<tr><td>${procure_hub.e(c.key)} ${c.type === "Pass/Fail" ? "" : `<span class="text-muted">(${flt(c.weight)}%)</span>`}</td>${cells}</tr>`;
			})
			.join("");
		const totals = m.bids.map((b) => `<td class="text-center"><b>${flt(b.technical_score, 2)}</b></td>`).join("");
		const evaluating = m.tender.status === "Under Evaluation";
		const reasons = m.bids
			.map((b) => {
				let link = "";
				if (office && evaluating) {
					link = b.status === "Disqualified"
						? `<br><a data-action="requalify" data-value="${procure_hub.e(b.bid)}">${__("Requalify")}</a>`
						: `<br><a data-action="disqualify" data-value="${procure_hub.e(b.bid)}">${__("Disqualify")}</a>`;
				}
				return `<td class="small text-muted">${procure_hub.e(b.reason || "")}${link}</td>`;
			})
			.join("");
		return `<div class="ph-card"><h5>${__("Technical evaluation")}</h5><div class="ph-scroll"><table class="table table-bordered ph-matrix">
			<thead><tr><th>${__("Criterion")}</th>${head}</tr></thead>
			<tbody>${rows}<tr class="ph-total"><td>${__("Technical score")}</td>${totals}</tr><tr><td></td>${reasons}</tr></tbody></table></div></div>`;
	}

	prices_html() {
		const m = this.m;
		const t = m.tender;
		const priced = m.bids.filter((b) => b.lines && Object.keys(b.lines).length);
		const head = priced.map((b) => `<th class="text-right">${procure_hub.e(b.vendor_name)}<div class="text-muted small">${procure_hub.e(b.currency)}</div></th>`).join("");
		const rows = m.items
			.map((item) => {
				const rates = priced.map((b) => (b.lines[item.key] && b.lines[item.key].compliance !== "No Bid" ? b.lines[item.key].rate_tc : null)).filter((r) => r);
				const low = rates.length ? Math.min(...rates) : null;
				const cells = priced
					.map((b) => {
						const l = b.lines[item.key];
						if (!l || l.compliance === "No Bid") return `<td class="text-right text-muted">${__("no bid")}</td>`;
						const lowest = low !== null && Math.abs(l.rate_tc - low) < 0.0001;
						return `<td class="text-right ${lowest ? "ph-lowest" : ""}">${procure_hub.money(l.rate, b.currency)}
							${b.currency !== t.currency ? `<div class="text-muted small">${procure_hub.money(l.rate_tc, t.currency)}</div>` : ""}
							${l.compliance === "Partial" ? `<div class="small text-warning">${__("partial")}</div>` : ""}</td>`;
					})
					.join("");
				return `<tr><td>${procure_hub.e(item.description)}${item.lot ? ` <span class="text-muted">· ${procure_hub.e(item.lot)}</span>` : ""}
					<div class="text-muted small">${flt(item.qty)} ${procure_hub.e(item.uom)}${item.target_rate ? " · " + __("target {0}", [procure_hub.money(item.target_rate, t.currency)]) : ""}</div></td>${cells}</tr>`;
			})
			.join("");
		const line = (label, fn) => `<tr class="ph-total"><td>${label}</td>${priced.map((b) => `<td class="text-right">${fn(b)}</td>`).join("")}</tr>`;
		return `<div class="ph-card"><h5>${__("Prices")}</h5><div class="ph-scroll"><table class="table table-bordered ph-matrix">
			<thead><tr><th>${__("Item")}</th>${head}</tr></thead>
			<tbody>${rows}
				${line(__("Total"), (b) => procure_hub.money(b.total, b.currency) + (b.arithmetic_corrected ? `<div class="small text-warning">${__("arithmetic corrected")}</div>` : ""))}
				${line(__("Evaluated ({0})", [t.currency]), (b) => `<b>${procure_hub.money(b.evaluated_total, t.currency)}</b>` + (b.abnormally_low ? `<div class="small text-danger">${__("abnormally low")}</div>` : ""))}
				${line(__("Price score"), (b) => flt(b.price_score, 2))}
				${t.evaluation_method === "Weighted Score" ? line(__("Combined score"), (b) => `<b>${flt(b.combined_score, 2)}</b>`) : ""}
				${line(__("Rank"), (b) => (b.rank ? `<span class="ph-rank r${b.rank}">${b.rank}</span>` : "—"))}
				${line(__("Lead time / valid until"), (b) => `${b.lead_time_days ? __("{0} days", [b.lead_time_days]) : "—"}<div class="text-muted small">${b.validity_until ? frappe.datetime.str_to_user(b.validity_until) : ""}</div>`)}
			</tbody></table></div></div>`;
	}

	award_html() {
		const m = this.m;
		const t = m.tender;
		const names = {};
		m.bids.forEach((b) => (names[b.bid] = b.vendor_name));
		const groups = m.winners
			.map((g) => {
				const label = g.group ? (t.award_basis === "By Item" ? (m.items.find((i) => i.key === g.group) || {}).description || g.group : g.group) : __("Whole tender");
				const options = g.ranking
					.map((r, i) => `<option value="${procure_hub.e(r.bid)}" ${r.bid === g.winner ? "selected" : ""}>${i + 1}. ${procure_hub.e(names[r.bid])} · ${procure_hub.money(r.price, t.currency)}${t.evaluation_method === "Weighted Score" ? " · " + flt(r.combined, 2) : ""}</option>`)
					.join("");
				return `<tr><td>${procure_hub.e(label)}</td><td>${g.ranking.length
					? `<select class="form-control input-sm" data-group="${procure_hub.e(g.group)}" ${m.can_award ? "" : "disabled"}>${options}</select>`
					: `<span class="text-muted">${__("no qualified bid")}</span>`}</td></tr>`;
			})
			.join("");
		const award = m.award ? `<div>${__("Award")}: ${procure_hub.link("Procure Award", m.award.name)} ${procure_hub.pill(m.award.status)}</div>` : "";
		return `<div class="ph-card"><h5>${__("Award")}</h5>
			<table class="table table-bordered"><thead><tr><th>${__(t.award_basis === "By Lot" ? "Lot" : t.award_basis === "By Item" ? "Item" : "Award")}</th><th>${__("To")}</th></tr></thead><tbody>${groups}</tbody></table>
			${award}
			${m.can_award ? `<button type="button" class="btn btn-primary btn-sm" data-action="award">${__("Draft the Award")}</button>
				<span class="text-muted small">${__("Choosing anything but the first-ranked bid needs a justification on the award.")}</span>` : ""}
		</div>`;
	}

	outliers_html() {
		return `<div class="ph-card"><h5>${__("Scores far from the others")}</h5><table class="table table-condensed"><tbody>${this.m.outliers
			.map((o) => `<tr><td>${procure_hub.e(o.evaluator)}</td><td>${procure_hub.e(o.criterion)}</td><td>${procure_hub.e((this.m.bids.find((b) => b.bid === o.bid) || {}).vendor_name || o.bid)}</td>
				<td class="text-right">${flt(o.score, 2)} <span class="text-muted">${__("median {0}", [flt(o.median, 2)])}</span></td></tr>`)
			.join("")}</tbody></table></div>`;
	}

	async act(method) {
		this.m = await procure_hub.call(method, { tender: this.tender }, { freeze: true });
		this.render();
	}

	finish(method) {
		const manager = frappe.user.has_role(["Procurement Manager", "System Manager"]);
		const d = new frappe.ui.Dialog({
			title: method === "finish_technical" ? __("Finish the technical evaluation") : __("Finish the evaluation"),
			fields: [
				{
					fieldtype: "HTML",
					options: `<p>${method === "finish_technical"
						? __("Bids below the pass mark are disqualified and the prices of the others are opened next.")
						: __("Scores become final and the tender can be awarded.")}</p>`,
				},
				manager
					? { fieldname: "force", fieldtype: "Check", label: __("Leave out evaluators who haven't submitted") }
					: { fieldtype: "HTML", options: "" },
			],
			primary_action_label: __("Finish"),
			primary_action: async (v) => {
				d.hide();
				await procure_hub.call(method, { tender: this.tender, force: v.force ? 1 : 0 }, { freeze: true });
				frappe.show_alert({ message: __("Done"), indicator: "green" });
				this.load();
			},
		});
		d.show();
	}

	on_disqualify(bid) {
		frappe.prompt([{ fieldname: "reason", fieldtype: "Small Text", label: __("Why"), reqd: 1 }], async (v) => {
			await procure_hub.call("disqualify_bid", { bid, reason: v.reason });
			this.load();
		}, __("Disqualify the bid"), __("Disqualify"));
	}

	async on_requalify(bid) {
		await procure_hub.call("requalify_bid", { bid });
		this.load();
	}

	async on_award() {
		const selections = {};
		this.$root.find("select[data-group]").each((_, el) => (selections[el.dataset.group] = el.value));
		const name = await procure_hub.call("draft_award", { tender: this.tender, selections }, { freeze: true });
		if (name) frappe.set_route("Form", "Procure Award", name);
	}
};
