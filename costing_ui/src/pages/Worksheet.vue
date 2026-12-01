<script setup>
import { computed, ref, watch } from "vue";
import { Badge, Button, Dialog, Dropdown, ErrorMessage, Skeleton } from "frappe-ui";

import FormulationCards from "../components/FormulationCards.vue";
import FreightDialog from "../components/FreightDialog.vue";
import InputsPanel from "../components/InputsPanel.vue";
import PriceBuildup from "../components/PriceBuildup.vue";
import RateDialog from "../components/RateDialog.vue";
import RmInsight from "../components/RmInsight.vue";
import RmTable from "../components/RmTable.vue";
import StatusBadge from "../components/StatusBadge.vue";
import { call, go, goNew, openDoc } from "../api.js";
import { __, ago, date, delta, money, pct, qty } from "../format.js";

const props = defineProps({ name: { type: String, required: true } });
const emit = defineEmits(["title"]);

const ws = ref(null);
const loading = ref(true);
const error = ref(null);
const busy = ref(""); // what is running: "save", "recalc", "select", "submit", "approve", "reject"
const focused = ref(null);

async function run(kind, method, args) {
	busy.value = kind;
	error.value = null;
	try {
		ws.value = await call(method, { name: props.name, ...args });
	} catch (e) {
		error.value = e?.message || String(e);
	} finally {
		busy.value = "";
	}
}

async function load() {
	loading.value = true;
	await run("", "get_worksheet");
	loading.value = false;
}
watch(() => props.name, load, { immediate: true });

watch(ws, (w) => {
	if (!w) return;
	emit("title", w.header.title || w.name);
	const boms = w.combinations.map((c) => c.bom);
	if (!focused.value || !boms.includes(focused.value)) {
		const cheapest = [...w.combinations].sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999))[0];
		focused.value = w.selected_bom || cheapest?.bom || null;
	}
});

const h = computed(() => ws.value?.header || {});
const perms = computed(() => ws.value?.perms || {});
const editable = computed(() => !!(perms.value.can_write && h.value.docstatus === 0 && h.value.status !== "Pending Approval" && h.value.status !== "Rejected"));
const combo = computed(() => ws.value?.combinations.find((c) => c.bom === focused.value) || null);
const selectedCombo = computed(() => ws.value?.combinations.find((c) => c.bom === ws.value.selected_bom) || null);
const rateLines = computed(() => Object.fromEntries((ws.value?.rate_lines || []).map((r) => [r.item, r])));
const previousRates = computed(() => (ws.value?.previous?.compared_bom === focused.value ? ws.value.previous.rates : {}) || {});
const notEvaluated = computed(() => ws.value && !ws.value.combinations.length);

// Edits are sent as they happen; each returns the re-costed worksheet.
let queue = Promise.resolve();
function change(patch) {
	queue = queue.then(() => run("save", "update_worksheet", { changes: patch }));
}
function rateChange(e) {
	change({ rates: [e] });
}

// What stops this costing from being quoted, with a way to fix each.
const issues = computed(() => {
	if (!ws.value) return [];
	const out = [];
	for (const r of ws.value.rate_lines) {
		if (r.freshness === "Current") continue;
		const label = ws.value.rm[r.item]?.label || r.item;
		out.push({ kind: "rm", key: r.item, item: r.item, label, state: r.freshness });
	}
	for (const d of ws.value.delivery_lines) {
		if (d.rate_freshness === "Current") continue;
		out.push({ kind: "freight", key: d.name, line: d, label: __("Freight {0} → {1}", [d.source_city || "?", d.destination_city || d.destination_country || "?"]), state: d.rate_freshness || "Missing" });
	}
	for (const p of ws.value.packaging_lines) {
		if (p.rate_freshness === "Current") continue;
		out.push({ kind: "packaging", key: p.name, label: __("Packaging {0}", [p.packaging_material]), state: p.rate_freshness || "Missing" });
	}
	if (!ws.value.processing) out.push({ kind: "processing", key: "proc", label: __("Processing charge at {0}", [h.value.processor]), state: "Missing" });
	return out;
});
const missingCount = computed(() => issues.value.filter((i) => i.state === "Missing").length);

// The next step, as one primary action.
const next = computed(() => {
	const s = h.value.status;
	if (!ws.value) return null;
	if (s === "Approved" || s === "Rejected") return { label: __("New costing from this"), icon: "lucide-copy-plus", do: newFromThis };
	if (s === "Pending Approval") return perms.value.can_approve ? { label: __("Approve"), icon: "lucide-check", do: approve, theme: "green" } : null;
	if (!editable.value) return null;
	if (!h.value.selling_price || !ws.value.selected_bom) return null;
	if (h.value.mode === "Ready to Quote" && selectedCombo.value?.status !== "Indicative — Rates Missing")
		return { label: __("Submit for approval"), icon: "lucide-send", do: submit };
	return null;
});
const hint = computed(() => {
	const s = h.value.status;
	if (s === "Pending Approval") return perms.value.can_approve ? __("Check the numbers, then approve or reject.") : __("Waiting for a Costing Approver.");
	if (s === "Approved") return __("Approved. Valid till {0}. The Standard Costed price list has this price.", [date(h.value.valid_until)]);
	if (s === "Rejected") return __("Rejected: {0}", [h.value.rejection_reason || __("no reason given")]);
	if (!ws.value?.selected_bom) return __("Pick the formulation to quote with.");
	if (missingCount.value) return __("Fill the missing rates to quote. Until then the price is indicative.");
	if (issues.value.length) return __("Some rates have expired. You can quote, but check them first.");
	return __("Ready. Submit it for approval.");
});

async function select(bom) {
	focused.value = bom;
	await run("select", "select_formulation", { bom });
}
async function submit() {
	await run("submit", "submit_for_approval");
}
async function approve() {
	await run("approve", "approve");
}
const rejectOpen = ref(false);
const rejectReason = ref("");
async function reject() {
	await run("reject", "reject", { reason: rejectReason.value });
	if (!error.value) rejectOpen.value = false;
}
function newFromThis() {
	const query = h.value.customer_product ? { cp: h.value.customer_product } : { item: h.value.item };
	goNew({ ...query, from: props.name });
}

// The RM drawer.
const drawerItem = ref(null);
const drawerOpen = computed({ get: () => !!drawerItem.value, set: (v) => !v && (drawerItem.value = null) });
const drawerSummary = computed(() => (drawerItem.value ? ws.value?.rm[drawerItem.value] : null));
const drawerLine = computed(() => (drawerItem.value ? rateLines.value[drawerItem.value] : null));
function usePaid() {
	const lp = drawerSummary.value?.last_purchase;
	if (!lp) return;
	rateChange({
		item: drawerItem.value,
		working_rate: Math.round(lp.rate * 100) / 100,
		override_reason: __("Last purchase {0}, {1}", [lp.invoice, date(lp.date)]),
	});
	drawerItem.value = null;
}

// Add-a-rate dialogs.
const rateFor = ref(null);
const rateOpen = computed({ get: () => !!rateFor.value, set: (v) => !v && (rateFor.value = null) });
const rateSummary = computed(() => (rateFor.value ? ws.value?.rm[rateFor.value] : null));
const freightLine = ref(null);
const freightOpen = computed({ get: () => !!freightLine.value, set: (v) => !v && (freightLine.value = null) });
function rateSaved() {
	run("recalc", "recalculate");
}
function fix(issue) {
	if (issue.kind === "rm") rateFor.value = issue.item;
	else if (issue.kind === "freight") freightLine.value = issue.line;
	else if (issue.kind === "packaging") window.frappe.new_doc("Packaging Rate");
	else if (issue.kind === "processing") openDoc("Processor", h.value.processor);
}

const moreMenu = computed(() => [
	{ label: __("Open Pricing Calculation form"), icon: "lucide-file-text", onClick: () => openDoc("Pricing Calculation", props.name) },
	h.value.request?.name && { label: __("Open Pricing Request"), icon: "lucide-file-text", onClick: () => openDoc("Pricing Request", h.value.request.name) },
	h.value.customer_product && { label: __("Open Customer Product"), icon: "lucide-building-2", onClick: () => openDoc("Customer Product", h.value.customer_product) },
	editable.value && { label: __("Undo every change"), icon: "lucide-undo-2", onClick: () => change({ revert_all: true }) },
].filter(Boolean));

const priceVsPrevious = computed(() => delta(h.value.selling_price, ws.value?.previous?.selling_price));
</script>

<template>
	<div class="mx-auto max-w-7xl px-5 py-5 sm:px-8">
		<button type="button" class="mb-3 inline-flex items-center gap-1 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="go()">
			<span class="lucide-arrow-left size-4" aria-hidden="true" /> {{ __("Costing") }}
		</button>

		<div v-if="loading && !ws" class="flex flex-col gap-4">
			<Skeleton class="h-28 rounded-lg" />
			<Skeleton class="h-40 rounded-lg" />
			<Skeleton class="h-96 rounded-lg" />
		</div>
		<ErrorMessage v-else-if="!ws" :message="error" />

		<template v-else>
			<!-- Header: what, for whom, the price, and the next step -->
			<header class="mb-5 flex flex-col gap-4 rounded-lg border border-outline-gray-2 p-4 lg:flex-row lg:items-center">
				<div class="min-w-0 flex-1">
					<div class="flex flex-wrap items-center gap-2">
						<h1 class="truncate text-xl font-semibold text-ink-gray-9">{{ h.title }}</h1>
						<StatusBadge :status="h.status" size="md" />
						<Badge v-if="h.is_export" theme="blue" size="sm" :label="__('Export')" />
					</div>
					<p class="mt-1 text-sm text-ink-gray-5">
						{{ [h.customer_name, h.processor && __("at {0}", [h.processor]), h.city, h.solids_content_pct && __("{0}% solids", [h.solids_content_pct]), h.request?.quantity_kg && qty(h.request.quantity_kg, "kg")].filter(Boolean).join(" · ") }}
					</p>
					<p class="mt-1 text-xs text-ink-gray-4">
						{{ name }}
						<template v-if="ws.previous"> · {{ __("started from") }} <button type="button" class="underline" @click="go(ws.previous.name)">{{ ws.previous.name }}</button></template>
						<template v-if="h.last_evaluated_on"> · {{ __("costed {0}", [ago(h.last_evaluated_on)]) }}</template>
					</p>
				</div>

				<div class="flex items-center gap-5">
					<div class="text-right">
						<div class="text-xs text-ink-gray-5">{{ ws.selected_bom ? __("Selling price") : __("Cheapest, indicative") }}</div>
						<div class="text-3xl font-semibold tabular-nums text-ink-gray-9">
							{{ money(h.selling_price || combo?.selling_price_per_kg) }}<span class="text-base font-normal text-ink-gray-5">/kg</span>
						</div>
						<div class="text-xs tabular-nums">
							<span v-if="priceVsPrevious !== null" :class="priceVsPrevious > 0 ? 'text-ink-red-7' : 'text-ink-green-7'">
								{{ pct(priceVsPrevious, { sign: true }) }} {{ __("vs {0}", [money(ws.previous.selling_price)]) }}
							</span>
							<span v-if="h.request?.quantity_kg && h.selling_price" class="ml-2 text-ink-gray-5">{{ __("{0} total", [money(h.request.quantity_kg * h.selling_price)]) }}</span>
						</div>
					</div>
					<div class="flex flex-col items-stretch gap-2">
						<Button
							v-if="next"
							variant="solid"
							:theme="next.theme || 'gray'"
							size="md"
							:icon-left="next.icon"
							:label="next.label"
							:loading="['submit', 'approve'].includes(busy)"
							@click="next.do"
						/>
						<div class="flex gap-2">
							<Button
								v-if="h.status === 'Pending Approval' && perms.can_approve"
								theme="red"
								:label="__('Reject')"
								@click="rejectOpen = true"
							/>
							<Button
								v-if="editable"
								icon="lucide-refresh-cw"
								:tooltip="__('Fetch rates again and re-cost')"
								:loading="busy === 'recalc'"
								@click="run('recalc', 'recalculate')"
							/>
							<Dropdown :options="moreMenu">
								<Button icon="lucide-ellipsis" :tooltip="__('More')" />
							</Dropdown>
						</div>
					</div>
				</div>
			</header>

			<div class="mb-5 flex flex-wrap items-center gap-2 text-sm" :class="h.status === 'Rejected' ? 'text-ink-red-7' : 'text-ink-gray-6'">
				<span class="lucide-info size-4" aria-hidden="true" /> {{ hint }}
				<span v-if="busy === 'save'" class="ml-auto inline-flex items-center gap-1 text-xs text-ink-gray-5">
					<span class="lucide-loader-circle size-3 animate-spin" aria-hidden="true" /> {{ __("Re-costing…") }}
				</span>
			</div>

			<ErrorMessage v-if="error" class="mb-4" :message="error" />

			<!-- What blocks quoting -->
			<section v-if="issues.length && h.docstatus === 0" class="mb-5 rounded-lg border border-outline-amber-3 bg-surface-amber-2/40 p-4">
				<h2 class="mb-2 flex items-center gap-2 text-sm font-semibold text-ink-gray-8">
					<span class="lucide-triangle-alert size-4 text-ink-amber-7" aria-hidden="true" />
					{{ __("{0} rate(s) missing or expired", [issues.length]) }}
				</h2>
				<ul class="flex flex-wrap gap-2">
					<li v-for="i in issues" :key="i.key">
						<button
							type="button"
							class="inline-flex items-center gap-1.5 rounded-full border border-outline-gray-2 bg-surface-base px-2.5 py-1 text-left text-xs hover:border-outline-gray-4"
							@click="fix(i)"
						>
							<span class="size-1.5 rounded-full" :class="i.state === 'Missing' ? 'bg-surface-red-7' : 'bg-surface-amber-7'" />
							{{ i.label }}
							<span class="text-ink-gray-5">· {{ i.state === "Missing" ? __("missing") : __("expired") }}</span>
							<span class="lucide-plus size-3 text-ink-gray-5" aria-hidden="true" />
						</button>
					</li>
				</ul>
			</section>

			<div v-if="notEvaluated" class="rounded-lg border border-outline-gray-2 p-8 text-center">
				<p class="mb-3 text-ink-gray-6">{{ __("This costing has not been worked out yet.") }}</p>
				<Button variant="solid" :loading="busy === 'recalc'" :label="__('Cost it now')" @click="run('recalc', 'recalculate')" />
			</div>

			<template v-else>
				<div class="mb-5 grid gap-5 xl:grid-cols-3">
					<FormulationCards
						class="xl:col-span-2"
						:combinations="ws.combinations"
						:selected="ws.selected_bom"
						:focused="focused"
						:editable="editable"
						:busy="busy === 'select'"
						@focus="focused = $event"
						@select="select"
					/>
					<PriceBuildup v-if="combo" :combo="combo" :previous="ws.previous" />
				</div>

				<template v-if="combo">
					<div v-if="combo.bom !== ws.selected_bom && ws.selected_bom" class="mb-3 rounded-md bg-surface-blue-2 px-3 py-2 text-sm text-ink-blue-7">
						{{ __("You're looking at {0}. The costing uses {1}.", [combo.formulation_id || combo.bom, selectedCombo?.formulation_id || ws.selected_bom]) }}
					</div>
					<RmTable
						class="mb-5"
						:materials="combo.materials"
						:rate-lines="rateLines"
						:rm="ws.rm"
						:previous-rates="previousRates"
						:total="combo.selling_price_per_kg"
						:editable="editable"
						:can-add-rates="perms.can_add_rates && h.docstatus === 0"
						:processor="h.processor_warehouse || ''"
						@open="drawerItem = $event"
						@change="rateChange"
						@add-rate="rateFor = $event"
					/>
					<InputsPanel
						:ws="ws"
						:editable="editable"
						:can-add-freight="perms.can_add_freight && h.docstatus === 0"
						@change="change"
						@add-freight="freightLine = $event"
					/>
				</template>
			</template>
		</template>

		<!-- One raw material, in full -->
		<Dialog v-model:open="drawerOpen" :title="drawerSummary?.label || drawerItem" size="5xl">
			<RmInsight v-if="drawerItem" :item="drawerItem" :city="h.city" :warehouse="h.processor_warehouse" />
			<template #actions>
				<div class="flex flex-wrap justify-end gap-2">
					<Button :label="__('Full page')" icon-left="lucide-maximize-2" @click="go('rm', drawerItem)" />
					<Button
						v-if="perms.can_add_rates && h.docstatus === 0"
						icon-left="lucide-plus"
						:label="__('Add Material Rate')"
						@click="rateFor = drawerItem; drawerItem = null"
					/>
					<Button
						v-if="editable && drawerSummary?.last_purchase"
						variant="solid"
						:label="__('Cost at last paid, {0}', [money(drawerSummary.last_purchase.rate)])"
						@click="usePaid"
					/>
				</div>
			</template>
		</Dialog>

		<RateDialog
			v-model:open="rateOpen"
			:item="rateFor || ''"
			:label="rateSummary?.label"
			:city="h.city"
			:uom="rateSummary?.stock_uom || 'Kg'"
			:last-purchase="rateSummary?.last_purchase"
			:can-submit="perms.can_submit_rates"
			@saved="rateSaved"
		/>
		<FreightDialog v-model:open="freightOpen" :costing="name" :line="freightLine" :can-submit="perms.can_submit_freight" @saved="rateSaved" />

		<Dialog v-model:open="rejectOpen" :title="__('Reject this costing')" size="md">
			<label class="text-sm">
				<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Why? The costing team sees this.") }}</span>
				<textarea v-model="rejectReason" rows="3" class="w-full rounded border-outline-gray-2 bg-surface-base text-sm focus:border-outline-gray-4 focus:ring-0" />
			</label>
			<template #actions>
				<div class="flex justify-end gap-2">
					<Button :label="__('Cancel')" @click="rejectOpen = false" />
					<Button variant="solid" theme="red" :disabled="!rejectReason.trim()" :loading="busy === 'reject'" :label="__('Reject')" @click="reject" />
				</div>
			</template>
		</Dialog>
	</div>
</template>
