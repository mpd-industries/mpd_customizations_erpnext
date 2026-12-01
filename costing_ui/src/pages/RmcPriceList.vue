<script setup>
// The monthly RMC price list: every product's raw material cost at the latest rates.
import { computed, ref } from "vue";
import { Badge, Button, ErrorMessage, Skeleton, TabButtons, Tooltip } from "frappe-ui";

import { call, go, openDoc, useResource } from "../api.js";
import { __, ago, fine, money, pct } from "../format.js";

const selected = ref(null);
const data = useResource("get_rmc", () => ({ name: selected.value }));
const busy = ref(false);
const txt = ref("");
const show = ref("all");
const open = ref(new Set());

const list = computed(() => data.data?.list);
const monthLabel = (m) => new Date(m).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

function pickMonth(name) {
	selected.value = name;
	open.value = new Set();
	data.reload();
}

async function regenerate() {
	busy.value = true;
	try {
		data.set(await call("generate_rmc"));
		selected.value = data.data?.list?.name;
	} finally {
		busy.value = false;
	}
}

// Products: the default formulation is the row; the others sit under it.
const products = computed(() => {
	const by = new Map();
	for (const r of list.value?.rows || []) {
		if (!by.has(r.item)) by.set(r.item, { item: r.item, label: r.item_label, main: null, others: [] });
		const p = by.get(r.item);
		if (r.is_default && !p.main) p.main = r;
		else p.others.push(r);
	}
	return [...by.values()].map((p) => ({ ...p, main: p.main || p.others.shift() }));
});

const filters = computed(() => {
	const all = products.value;
	const n = (f) => all.filter(f).length;
	return [
		{ value: "all", label: __("All {0}", [all.length]) },
		{ value: "missing", label: __("Rates missing {0}", [n((p) => p.main.rates_missing)]) },
		{ value: "check", label: __("Check BOM {0}", [n((p) => p.main.warning)]) },
		{ value: "moved", label: __("Changed {0}", [n((p) => Math.abs(p.main.change_pct || 0) >= 1)]) },
	];
});

const shown = computed(() => {
	const q = txt.value.trim().toLowerCase();
	let rows = products.value.filter((p) => !q || p.label.toLowerCase().includes(q) || p.item.toLowerCase().includes(q));
	if (show.value === "missing") rows = rows.filter((p) => p.main.rates_missing);
	if (show.value === "check") rows = rows.filter((p) => p.main.warning);
	if (show.value === "moved")
		rows = rows
			.filter((p) => Math.abs(p.main.change_pct || 0) >= 1)
			.sort((a, b) => Math.abs(b.main.change_pct) - Math.abs(a.main.change_pct));
	return rows;
});

function toggle(key) {
	const s = new Set(open.value);
	s.has(key) ? s.delete(key) : s.add(key);
	open.value = s;
}

const SOURCE = {
	material_rate: { label: __("Material Rate"), theme: "green" },
	purchase: { label: __("Last paid"), theme: "blue" },
	purchase_order: { label: __("Purchase order"), theme: "blue" },
	expired: { label: __("Expired rate"), theme: "amber" },
	alternative: { label: __("Item alternative"), theme: "violet" },
	formulation: { label: __("Own formulation"), theme: "violet" },
	missing: { label: __("Missing"), theme: "red" },
};
function openReport() {
	window.frappe.route_options = { rmc_price_list: list.value?.name };
	window.frappe.set_route("query-report", "RMC Price List");
}
function openSource(line) {
	if (!line.ref) return;
	const dt = { material_rate: "Material Rate", expired: "Material Rate", purchase: "Purchase Invoice", purchase_order: "Purchase Order", formulation: "BOM" }[line.source];
	if (dt) openDoc(dt, line.ref);
}
</script>

<template>
	<div class="mx-auto max-w-7xl px-5 py-6 sm:px-8">
		<button type="button" class="mb-3 inline-flex items-center gap-1 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="go()">
			<span class="lucide-arrow-left size-4" aria-hidden="true" /> {{ __("Costing") }}
		</button>

		<header class="mb-5 flex flex-wrap items-start justify-between gap-4">
			<div>
				<h1 class="text-2xl font-semibold text-ink-gray-9">{{ __("RMC price list") }}</h1>
				<p class="max-w-3xl text-base text-ink-gray-5">
					{{ __("Raw material cost of every product, priced each month at the latest rates: Material Rates, purchase orders and invoices. A new list is made on the 1st.") }}
				</p>
			</div>
			<div class="flex flex-wrap items-center gap-2">
				<select
					v-if="data.data?.months?.length"
					:value="list?.name"
					class="h-8 rounded border-outline-gray-2 bg-surface-base text-sm focus:ring-0"
					:aria-label="__('Month')"
					@change="pickMonth($event.target.value)"
				>
					<option v-for="m in data.data.months" :key="m.name" :value="m.name">{{ monthLabel(m.month) }}</option>
				</select>
				<Button icon-left="lucide-refresh-cw" :loading="busy" :label="__('Re-price now')" :tooltip="__('Rebuild this month\'s list at today\'s rates')" @click="regenerate" />
				<Button
					icon-left="lucide-sheet"
					:label="__('Excel')"
					@click="openReport"
				/>
			</div>
		</header>

		<Skeleton v-if="data.loading && !data.data" class="h-96 rounded-lg" />
		<ErrorMessage v-else-if="data.error" :message="data.error" />
		<div v-else-if="!list" class="rounded-lg border border-outline-gray-2 p-8 text-center">
			<p class="mb-3 text-ink-gray-6">{{ __("No RMC price list yet.") }}</p>
			<Button variant="solid" :loading="busy" :label="__('Make this month\'s list')" @click="regenerate" />
		</div>

		<template v-else>
			<div class="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Products") }}</div>
					<div class="text-lg font-semibold tabular-nums">{{ list.products }}</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Every RM priced") }}</div>
					<div class="text-lg font-semibold tabular-nums">{{ list.complete }} <span class="text-sm font-normal text-ink-gray-5">/ {{ list.products }}</span></div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Priced") }}</div>
					<div class="text-lg font-semibold">{{ ago(list.generated_on) }}</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3 text-xs text-ink-gray-6">{{ list.notes }}</div>
			</div>

			<div class="mb-3 flex flex-col gap-3 sm:flex-row sm:items-center">
				<div class="flex flex-1 items-center gap-2 rounded-md border border-outline-gray-2 px-3">
					<span class="lucide-search size-4 text-ink-gray-5" aria-hidden="true" />
					<input v-model="txt" class="h-9 w-full border-0 bg-transparent p-0 text-sm focus:outline-none focus:ring-0" :placeholder="__('Find a product…')" />
				</div>
				<TabButtons v-model="show" :options="filters" size="sm" />
			</div>

			<div class="overflow-x-auto rounded-lg border border-outline-gray-2">
				<table class="w-full min-w-[52rem] text-sm">
					<thead class="bg-surface-gray-1 text-xs text-ink-gray-5">
						<tr>
							<th class="px-3 py-2 text-left font-medium">{{ __("Product") }}</th>
							<th class="px-3 py-2 text-left font-medium">{{ __("Formulation") }}</th>
							<th class="px-3 py-2 text-right font-medium">{{ __("RMC") }}</th>
							<th class="px-3 py-2 text-right font-medium">{{ __("Last month") }}</th>
							<th class="px-3 py-2 text-left font-medium">{{ __("Rates used") }}</th>
						</tr>
					</thead>
					<tbody>
						<template v-for="p in shown" :key="p.item">
							<template v-for="(r, i) in [p.main, ...(open.has(p.item) ? p.others : [])]" :key="r.bom">
								<tr
									class="cursor-pointer border-t border-outline-gray-1 hover:bg-surface-gray-1"
									:class="i ? 'bg-surface-gray-1/50' : ''"
									@click="toggle(r.bom)"
								>
									<td class="px-3 py-2">
										<template v-if="!i">
											<div class="font-medium text-ink-gray-8">{{ p.label }}</div>
											<div class="text-xs text-ink-gray-5">{{ p.item }}</div>
										</template>
										<span v-else class="pl-4 text-xs text-ink-gray-5">{{ __("other formulation") }}</span>
									</td>
									<td class="px-3 py-2">
										<span class="text-ink-gray-8">{{ r.formulation_id }}</span>
										<Badge v-if="r.is_default" class="ml-1" theme="gray" size="sm" :label="__('Default')" />
										<button
											v-if="!i && p.others.length"
											type="button"
											class="ml-2 text-xs text-ink-blue-7 hover:underline"
											@click.stop="toggle(p.item)"
										>
											{{ open.has(p.item) ? __("hide others") : __("+{0} more", [p.others.length]) }}
										</button>
									</td>
									<td class="px-3 py-2 text-right">
										<Tooltip :text="r.rates_missing ? __('At least this: {0} raw material(s) have no rate', [r.rates_missing]) : ''" :disabled="!r.rates_missing">
											<span class="font-semibold tabular-nums" :class="r.warning || r.rates_missing ? 'text-ink-amber-7' : 'text-ink-gray-9'">{{ r.rates_missing ? "≥ " : "" }}{{ money(r.rmc_per_unit) }}</span>
										</Tooltip>
										<span class="text-xs text-ink-gray-5">/{{ r.uom || "kg" }}</span>
									</td>
									<td class="px-3 py-2 text-right tabular-nums">
										<template v-if="r.prev_rmc_per_unit">
											<div class="text-ink-gray-6">{{ money(r.prev_rmc_per_unit) }}</div>
											<div class="text-xs" :class="r.change_pct > 0.5 ? 'text-ink-red-7' : r.change_pct < -0.5 ? 'text-ink-green-7' : 'text-ink-gray-5'">{{ pct(r.change_pct, { sign: true }) }}</div>
										</template>
										<span v-else class="text-ink-gray-4">—</span>
									</td>
									<td class="px-3 py-2">
										<div class="flex flex-wrap items-center gap-1">
											<Badge v-if="r.rates_material_rate" theme="green" size="sm" :label="__('{0} quoted', [r.rates_material_rate])" />
											<Badge v-if="r.rates_purchase_order" theme="blue" size="sm" :label="__('{0} PO', [r.rates_purchase_order])" />
											<Badge v-if="r.rates_purchase" theme="blue" size="sm" :label="__('{0} last paid', [r.rates_purchase])" />
											<Badge v-if="r.rates_expired" theme="amber" size="sm" :label="__('{0} expired', [r.rates_expired])" />
											<Badge v-if="r.rates_alternative" theme="violet" size="sm" :label="__('{0} via alternative', [r.rates_alternative])" />
											<Badge v-if="r.rates_formulation" theme="violet" size="sm" :label="__('{0} own BOM', [r.rates_formulation])" />
											<Tooltip v-if="r.rates_missing" :text="r.missing_items">
												<Badge theme="red" size="sm" :label="__('{0} missing', [r.rates_missing])" />
											</Tooltip>
										</div>
										<div v-if="r.warning" class="mt-1 text-xs text-ink-amber-7">{{ r.warning }}</div>
									</td>
								</tr>
								<tr v-if="open.has(r.bom)" class="bg-surface-gray-1/60">
									<td colspan="5" class="px-3 py-2">
										<table class="w-full text-xs">
											<thead class="text-ink-gray-5">
												<tr>
													<th class="py-1 text-left font-normal">{{ __("Raw material") }}</th>
													<th class="py-1 text-right font-normal">{{ __("Per unit") }}</th>
													<th class="py-1 text-right font-normal">{{ __("Rate") }}</th>
													<th class="py-1 text-left font-normal">&nbsp;{{ __("From") }}</th>
													<th class="py-1 text-right font-normal">{{ __("Cost") }}</th>
												</tr>
											</thead>
											<tbody>
												<tr v-for="l in [...r.breakdown].sort((a, b) => b.amount - a.amount)" :key="l.item" class="border-t border-outline-gray-1">
													<td class="py-1">
														<button type="button" class="text-left hover:underline" @click.stop="go('rm', l.item)">{{ l.label }}</button>
													</td>
													<td class="py-1 text-right tabular-nums">{{ fine(l.qty) }}</td>
													<td class="py-1 text-right tabular-nums">{{ l.source === "missing" ? "—" : money(l.rate) }}</td>
													<td class="py-1">
														&nbsp;<button type="button" :disabled="!l.ref" @click.stop="openSource(l)">
															<Badge :theme="SOURCE[l.source].theme" size="sm" :label="SOURCE[l.source].label" />
														</button>
													</td>
													<td class="py-1 text-right font-medium tabular-nums">{{ money(l.amount) }}</td>
												</tr>
											</tbody>
										</table>
										<p class="mt-1 text-xs text-ink-gray-5">
											{{ __("Raw materials {0} + process loss {1}% = {2}", [money(r.gross_rm_per_unit), r.process_loss_pct || 0, money(r.rmc_per_unit)]) }}
											· <button type="button" class="underline" @click.stop="openDoc('BOM', r.bom)">{{ __("Open BOM") }}</button>
										</p>
									</td>
								</tr>
							</template>
						</template>
						<tr v-if="!shown.length">
							<td colspan="5" class="px-3 py-8 text-center text-ink-gray-5">{{ __("No product matches.") }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</template>
	</div>
</template>
