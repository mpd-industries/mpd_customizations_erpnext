<script setup>
import { computed, ref } from "vue";
import { ErrorMessage, Skeleton, TabButtons } from "frappe-ui";

import Sparkline from "../components/Sparkline.vue";
import StatusBadge from "../components/StatusBadge.vue";
import { go, useResource } from "../api.js";
import { __, date, money, pct, qty } from "../format.js";

const list = useResource("get_rm_list");
const txt = ref("");
const filter = ref("all");
const sortKey = ref("label");
const sortDir = ref(1);

const filters = computed(() => {
	const all = list.data || [];
	const n = (f) => all.filter(f).length;
	return [
		{ value: "all", label: __("All {0}", [all.length]) },
		{ value: "missing", label: __("No valid rate {0}", [n((r) => state(r) !== "Current")]) },
		{ value: "rising", label: __("Rising {0}", [n((r) => (r.change_30d_pct || 0) > 0.5)]) },
		{ value: "stock", label: __("In stock {0}", [n((r) => r.stock > 0)]) },
	];
});

function state(r) {
	const m = r.material_rate;
	if (!m) return "Missing";
	return m.freshness === "Current" ? "Current" : "Expired";
}

const rows = computed(() => {
	const q = txt.value.trim().toLowerCase();
	let out = (list.data || []).filter(
		(r) => !q || r.label.toLowerCase().includes(q) || r.item.toLowerCase().includes(q)
	);
	if (filter.value === "missing") out = out.filter((r) => state(r) !== "Current");
	if (filter.value === "rising") out = out.filter((r) => (r.change_30d_pct || 0) > 0.5);
	if (filter.value === "stock") out = out.filter((r) => r.stock > 0);
	const key = sortKey.value;
	const val = (r) =>
		key === "rate"
			? r.material_rate?.delivered_rate ?? -1
			: key === "paid"
				? r.last_purchase?.rate ?? -1
				: key === "label"
					? r.label.toLowerCase()
					: r[key] ?? -Infinity;
	return [...out].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * sortDir.value);
});

function sortBy(key) {
	if (sortKey.value === key) sortDir.value *= -1;
	else {
		sortKey.value = key;
		sortDir.value = key === "label" ? 1 : -1;
	}
}

const COLUMNS = [
	{ key: "label", label: __("Material"), align: "left" },
	{ key: "rate", label: __("Quoted rate"), align: "right" },
	{ key: "paid", label: __("Last paid"), align: "right" },
	{ key: "change_30d_pct", label: __("30 days"), align: "right" },
	{ key: "change_90d_pct", label: __("90 days"), align: "right" },
	{ key: "stock", label: __("In stock"), align: "right" },
	{ key: "formulations", label: __("Used in"), align: "right" },
];
</script>

<template>
	<div class="mx-auto max-w-7xl px-5 py-6 sm:px-8">
		<button type="button" class="mb-3 inline-flex items-center gap-1 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="go()">
			<span class="lucide-arrow-left size-4" aria-hidden="true" /> {{ __("Costing") }}
		</button>
		<header class="mb-5">
			<h1 class="text-2xl font-semibold text-ink-gray-9">{{ __("Raw materials") }}</h1>
			<p class="text-base text-ink-gray-5">{{ __("Every material in an active formulation: quoted rate, what we paid, trend and stock.") }}</p>
		</header>

		<div class="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center">
			<div class="flex flex-1 items-center gap-2 rounded-md border border-outline-gray-2 px-3">
				<span class="lucide-search size-4 text-ink-gray-5" aria-hidden="true" />
				<input v-model="txt" class="h-9 w-full border-0 bg-transparent p-0 text-sm focus:outline-none focus:ring-0" :placeholder="__('Find a material…')" />
			</div>
			<TabButtons v-model="filter" :options="filters" size="sm" />
		</div>

		<Skeleton v-if="list.loading && !list.data" class="h-96 rounded-lg" />
		<ErrorMessage v-else-if="list.error" :message="list.error" />
		<div v-else class="overflow-x-auto rounded-lg border border-outline-gray-2">
			<table class="w-full min-w-[56rem] text-sm">
				<thead class="bg-surface-gray-1 text-xs text-ink-gray-5">
					<tr>
						<th
							v-for="c in COLUMNS"
							:key="c.key"
							class="cursor-pointer select-none px-3 py-2 font-medium"
							:class="c.align === 'right' ? 'text-right' : 'text-left'"
							@click="sortBy(c.key)"
						>
							{{ c.label }}
							<span v-if="sortKey === c.key" :class="sortDir > 0 ? 'lucide-arrow-up' : 'lucide-arrow-down'" class="inline-block size-3 align-middle" aria-hidden="true" />
						</th>
						<th class="px-3 py-2 text-left font-medium">{{ __("Trend, 12 months") }}</th>
					</tr>
				</thead>
				<tbody class="divide-y divide-outline-gray-1">
					<tr v-for="r in rows" :key="r.item" class="cursor-pointer hover:bg-surface-gray-1" @click="go('rm', r.item)">
						<td class="px-3 py-2">
							<div class="font-medium text-ink-gray-8">{{ r.label }}</div>
							<div class="text-xs text-ink-gray-5">{{ r.item }}</div>
						</td>
						<td class="px-3 py-2 text-right">
							<div class="tabular-nums">{{ r.material_rate ? money(r.material_rate.delivered_rate) : "—" }}</div>
							<StatusBadge :status="state(r)" />
						</td>
						<td class="px-3 py-2 text-right">
							<div class="tabular-nums">{{ r.last_purchase ? money(r.last_purchase.rate) : "—" }}</div>
							<div class="whitespace-nowrap text-xs text-ink-gray-5">{{ r.last_purchase ? date(r.last_purchase.date) : "" }}</div>
						</td>
						<td class="px-3 py-2 text-right tabular-nums" :class="r.change_30d_pct > 0.5 ? 'text-ink-red-7' : r.change_30d_pct < -0.5 ? 'text-ink-green-7' : ''">{{ pct(r.change_30d_pct, { sign: true }) }}</td>
						<td class="px-3 py-2 text-right tabular-nums" :class="r.change_90d_pct > 0.5 ? 'text-ink-red-7' : r.change_90d_pct < -0.5 ? 'text-ink-green-7' : ''">{{ pct(r.change_90d_pct, { sign: true }) }}</td>
						<td class="px-3 py-2 text-right tabular-nums" :class="r.stock < 0 ? 'text-ink-red-7' : ''">{{ r.stock ? qty(r.stock, r.stock_uom) : "—" }}</td>
						<td class="px-3 py-2 text-right tabular-nums">{{ r.formulations }}</td>
						<td class="px-3 py-2"><Sparkline :values="r.spark" /></td>
					</tr>
					<tr v-if="!rows.length">
						<td :colspan="COLUMNS.length + 1" class="px-3 py-8 text-center text-ink-gray-5">{{ __("No material matches.") }}</td>
					</tr>
				</tbody>
			</table>
		</div>
	</div>
</template>
