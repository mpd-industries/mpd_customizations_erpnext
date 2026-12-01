<script setup>
// Everything about one raw material: what it's quoted at, what we actually paid, where the
// stock sits, who supplies it and what it goes into.
import { computed, ref, watch } from "vue";
import { Badge, ErrorMessage, Skeleton, TabButtons } from "frappe-ui";
import { ChartCard, LineChart } from "frappe-ui/charts";

import StatusBadge from "./StatusBadge.vue";
import { call, openDoc } from "../api.js";
import { __, date, daysUntil, money, pct, qty } from "../format.js";

const props = defineProps({
	item: { type: String, required: true },
	city: { type: String, default: null },
	// The processor's raw-material warehouse: its row is highlighted in the stock table.
	warehouse: { type: String, default: null },
	months: { type: Number, default: 24 },
});
const emit = defineEmits(["loaded"]);

const data = ref(null);
const error = ref(null);
const loading = ref(false);
const tab = ref("purchases");

async function load() {
	loading.value = true;
	error.value = null;
	try {
		const from = new Date();
		from.setMonth(from.getMonth() - props.months);
		data.value = await call("get_rm_detail", {
			item: props.item,
			city: props.city,
			from_date: from.toISOString().slice(0, 10),
		});
		emit("loaded", data.value);
	} catch (e) {
		error.value = e?.message || String(e);
	} finally {
		loading.value = false;
	}
}
watch(() => [props.item, props.city, props.months], load, { immediate: true });
defineExpose({ reload: load, data });

const s = computed(() => data.value?.summary || {});
const uom = computed(() => s.value.stock_uom || "");
const mr = computed(() => s.value.material_rate);
const mrState = computed(() => {
	if (!mr.value) return "Missing";
	if (mr.value.freshness !== "Current") return "Expired";
	const left = daysUntil(mr.value.valid_to);
	return left !== null && left <= 15 ? "Expiring" : "Current";
});

// One row per date: what we paid that day and the quoted rate in force. A Material Rate draws
// flat across its validity, so it gets a point where it starts and where it ends.
const trend = computed(() => {
	if (!data.value) return [];
	const rows = new Map();
	const row = (d) => {
		if (!rows.has(d)) rows.set(d, { date: d, paid: null, paidN: 0, ordered: null, orderedN: 0, quoted: null, quoted60: null, supplier: "" });
		return rows.get(d);
	};
	for (const p of data.value.purchases) {
		const r = row(p.date);
		r.paid = (r.paid * r.paidN + p.rate) / (r.paidN + 1);
		r.paidN += 1;
		r.supplier = p.supplier_name || p.supplier;
	}
	for (const o of data.value.orders || []) {
		const r = row(o.date);
		r.ordered = (r.ordered * r.orderedN + o.rate) / (r.orderedN + 1);
		r.orderedN += 1;
		r.supplier = r.supplier || o.supplier_name || o.supplier;
	}
	const today = new Date().toISOString().slice(0, 10);
	for (const m of data.value.material_rates) {
		const end = m.valid_to && m.valid_to < today ? m.valid_to : today;
		for (const d of [m.valid_from, end]) {
			const r = row(d);
			r.quoted = m.delivered_rate;
			r.quoted60 = m.rate_60d_equivalent;
		}
	}
	return [...rows.values()]
		.sort((a, b) => (a.date < b.date ? -1 : 1))
		.map(({ paidN, orderedN, ...r }) => r);
});
const hasTrend = computed(() => trend.value.length > 1);

const series = {
	paid: { label: __("Paid (purchase invoice)"), showDataPoints: true },
	ordered: { label: __("Ordered (purchase order)"), showDataPoints: true, dashed: true },
	quoted: { label: __("Quoted (Material Rate)") },
	quoted60: { label: __("Quoted at 60-day credit"), dashed: true },
};

const tabs = computed(() => [
	{ value: "purchases", label: __("Purchases ({0})", [data.value?.purchases.length || 0]) },
	{ value: "orders", label: __("Orders ({0})", [data.value?.orders?.length || 0]) },
	{ value: "rates", label: __("Quotes ({0})", [data.value?.material_rates.length || 0]) },
	{ value: "suppliers", label: __("Suppliers ({0})", [data.value?.suppliers.length || 0]) },
	{ value: "used", label: __("Used in ({0})", [data.value?.where_used.length || 0]) },
]);

const stock = computed(() => data.value?.stock || { warehouses: [], total: 0 });
</script>

<template>
	<div>
		<div v-if="loading && !data" class="flex flex-col gap-4">
			<Skeleton class="h-20 rounded-lg" />
			<Skeleton class="h-72 rounded-lg" />
		</div>
		<ErrorMessage v-else-if="error" :message="error" />
		<div v-else-if="data" class="flex flex-col gap-5">
			<!-- The numbers that matter, at a glance -->
			<div class="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="flex items-center justify-between text-xs text-ink-gray-5">
						{{ __("Quoted rate") }} <StatusBadge :status="mrState" />
					</div>
					<div class="mt-1 text-lg font-semibold tabular-nums text-ink-gray-9">{{ mr ? money(mr.delivered_rate) : "—" }}</div>
					<div class="truncate text-xs text-ink-gray-5">
						<template v-if="mr">{{ mr.supplier }}{{ mr.city ? "" : ` · ${__("every city")}` }} · {{ mr.valid_to ? __("till {0}", [date(mr.valid_to)]) : __("open-ended") }}</template>
						<template v-else>{{ __("No Material Rate") }}{{ city ? ` · ${city}` : "" }}</template>
					</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Last paid") }}</div>
					<div class="mt-1 text-lg font-semibold tabular-nums text-ink-gray-9">{{ s.last_purchase ? money(s.last_purchase.rate) : "—" }}</div>
					<div class="truncate text-xs text-ink-gray-5">
						<template v-if="s.last_purchase">{{ s.last_purchase.supplier }} · {{ date(s.last_purchase.date) }}</template>
						<template v-else>{{ __("Never bought") }}</template>
					</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Last ordered") }}</div>
					<div class="mt-1 text-lg font-semibold tabular-nums text-ink-gray-9">{{ s.last_order ? money(s.last_order.rate) : "—" }}</div>
					<div class="truncate text-xs text-ink-gray-5">
						<template v-if="s.last_order">{{ s.last_order.supplier }} · {{ date(s.last_order.date) }} · {{ __("{0}d credit", [s.last_order.credit_days]) }}</template>
						<template v-else>{{ __("No purchase order") }}</template>
					</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Avg paid, 90 days") }}</div>
					<div class="mt-1 text-lg font-semibold tabular-nums text-ink-gray-9">{{ money(s.avg_purchase_90d) }}</div>
					<div class="text-xs text-ink-gray-5">{{ __("weighted by quantity") }}</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("Price change") }}</div>
					<div class="mt-1 flex items-baseline gap-2 text-lg font-semibold tabular-nums">
						<span :class="s.change_30d_pct > 0.05 ? 'text-ink-red-7' : s.change_30d_pct < -0.05 ? 'text-ink-green-7' : 'text-ink-gray-9'">
							{{ pct(s.change_30d_pct, { sign: true }) }}
						</span>
						<span class="text-xs font-normal text-ink-gray-5">{{ __("30d") }}</span>
					</div>
					<div class="text-xs text-ink-gray-5">{{ pct(s.change_90d_pct, { sign: true }) }} {{ __("in 90 days") }}</div>
				</div>
				<div class="rounded-lg bg-surface-gray-1 p-3">
					<div class="text-xs text-ink-gray-5">{{ __("In stock") }}</div>
					<div class="mt-1 text-lg font-semibold tabular-nums text-ink-gray-9">{{ qty(stock.total, uom) }}</div>
					<div class="text-xs text-ink-gray-5">{{ __("{0} projected", [qty(s.stock_projected, uom)]) }}</div>
				</div>
			</div>

			<ChartCard class="h-80">
				<LineChart
					v-if="hasTrend"
					:title="__('Price per {0}', [uom || 'unit'])"
					:subtitle="__('What we paid against what suppliers quoted')"
					:data="trend"
					x="date"
					:y="['paid', 'ordered', 'quoted', 'quoted60']"
					:series-config="series"
					:tooltip-columns="[{ name: 'supplier', label: __('Supplier') }]"
					connect-nulls
				/>
				<div v-else class="flex h-full items-center justify-center text-sm text-ink-gray-5">
					{{ __("Not enough history to draw a trend yet.") }}
				</div>
			</ChartCard>

			<!-- Stock by warehouse -->
			<section>
				<h3 class="mb-2 text-sm font-semibold text-ink-gray-8">{{ __("Stock by warehouse") }}</h3>
				<p v-if="!stock.warehouses.length" class="text-sm text-ink-gray-5">{{ __("No stock anywhere.") }}</p>
				<div v-else class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Warehouse") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("In stock") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Reserved") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Projected") }}</th>
								<th class="py-1.5 text-right font-normal">{{ __("Valuation") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="w in stock.warehouses" :key="w.warehouse" :class="w.warehouse === warehouse ? 'bg-surface-blue-2/50' : ''">
								<td class="py-1.5 pr-3">
									{{ w.warehouse }}
									<Badge v-if="w.warehouse === warehouse" theme="blue" size="sm" class="ml-1" :label="__('This processor')" />
								</td>
								<td class="py-1.5 pr-3 text-right tabular-nums" :class="w.actual_qty < 0 ? 'text-ink-red-7' : ''">{{ qty(w.actual_qty, uom) }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums text-ink-gray-5">{{ w.reserved_qty ? qty(w.reserved_qty) : "—" }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ qty(w.projected_qty) }}</td>
								<td class="py-1.5 text-right tabular-nums text-ink-gray-6">{{ money(w.valuation_rate) }}</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>

			<section>
				<TabButtons v-model="tab" :options="tabs" size="sm" class="mb-3" />

				<div v-if="tab === 'purchases'" class="overflow-x-auto">
					<p v-if="!data.purchases.length" class="text-sm text-ink-gray-5">{{ __("No purchase invoices in this period.") }}</p>
					<table v-else class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Date") }}</th>
								<th class="py-1.5 pr-3 font-normal">{{ __("Supplier") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Qty") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Rate") }}</th>
								<th class="py-1.5 font-normal">{{ __("Invoice") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="p in [...data.purchases].reverse().slice(0, 25)" :key="p.invoice + p.date + p.rate">
								<td class="py-1.5 pr-3 whitespace-nowrap">{{ date(p.date) }}</td>
								<td class="py-1.5 pr-3">{{ p.supplier_name || p.supplier }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ qty(p.qty, uom) }}</td>
								<td class="py-1.5 pr-3 text-right font-medium tabular-nums">{{ money(p.rate) }}</td>
								<td class="py-1.5">
									<button type="button" class="text-ink-gray-6 underline-offset-2 hover:underline" @click="openDoc('Purchase Invoice', p.invoice)">{{ p.invoice }}</button>
								</td>
							</tr>
						</tbody>
					</table>
				</div>

				<div v-else-if="tab === 'orders'" class="overflow-x-auto">
					<p v-if="!data.orders?.length" class="text-sm text-ink-gray-5">{{ __("No purchase orders in this period.") }}</p>
					<table v-else class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Date") }}</th>
								<th class="py-1.5 pr-3 font-normal">{{ __("Supplier") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Qty") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Credit") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Rate") }}</th>
								<th class="py-1.5 font-normal">{{ __("Order") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="o in [...data.orders].reverse().slice(0, 25)" :key="o.order + o.date + o.rate">
								<td class="py-1.5 pr-3 whitespace-nowrap">{{ date(o.date) }}</td>
								<td class="py-1.5 pr-3">{{ o.supplier_name || o.supplier }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ qty(o.qty, uom) }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums text-ink-gray-6">{{ __("{0}d", [o.credit_days]) }}</td>
								<td class="py-1.5 pr-3 text-right font-medium tabular-nums">{{ money(o.rate) }}</td>
								<td class="py-1.5">
									<button type="button" class="text-ink-gray-6 underline-offset-2 hover:underline" @click="openDoc('Purchase Order', o.order)">{{ o.order }}</button>
								</td>
							</tr>
						</tbody>
					</table>
				</div>

				<div v-else-if="tab === 'rates'" class="overflow-x-auto">
					<p v-if="!data.material_rates.length" class="text-sm text-ink-gray-5">{{ __("No submitted Material Rates in this period.") }}</p>
					<table v-else class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Valid") }}</th>
								<th class="py-1.5 pr-3 font-normal">{{ __("Supplier") }}</th>
								<th class="py-1.5 pr-3 font-normal">{{ __("City") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Credit") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Delivered") }}</th>
								<th class="py-1.5 text-right font-normal">{{ __("@ 60 days") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="m in [...data.material_rates].reverse()" :key="m.name" class="cursor-pointer hover:bg-surface-gray-1" @click="openDoc('Material Rate', m.name)">
								<td class="py-1.5 pr-3 whitespace-nowrap">{{ date(m.valid_from) }} – {{ m.valid_to ? date(m.valid_to) : "…" }}</td>
								<td class="py-1.5 pr-3">{{ m.supplier }}</td>
								<td class="py-1.5 pr-3 text-ink-gray-6">{{ m.city || __("Every city") }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums text-ink-gray-6">{{ __("{0}d", [m.credit_days || 0]) }}</td>
								<td class="py-1.5 pr-3 text-right font-medium tabular-nums">{{ money(m.delivered_rate) }}</td>
								<td class="py-1.5 text-right tabular-nums text-ink-gray-6">{{ money(m.rate_60d_equivalent) }}</td>
							</tr>
						</tbody>
					</table>
				</div>

				<div v-else-if="tab === 'suppliers'" class="overflow-x-auto">
					<p v-if="!data.suppliers.length" class="text-sm text-ink-gray-5">{{ __("Not bought in this period.") }}</p>
					<table v-else class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Supplier") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Bought") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Avg rate") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Invoices") }}</th>
								<th class="py-1.5 text-right font-normal">{{ __("Last") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="sp in data.suppliers" :key="sp.supplier">
								<td class="py-1.5 pr-3">{{ sp.supplier }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ qty(sp.qty, uom) }}</td>
								<td class="py-1.5 pr-3 text-right font-medium tabular-nums">{{ money(sp.avg_rate) }}</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ sp.invoices }}</td>
								<td class="py-1.5 text-right whitespace-nowrap text-ink-gray-6">{{ date(sp.last_date) }}</td>
							</tr>
						</tbody>
					</table>
				</div>

				<div v-else class="overflow-x-auto">
					<p v-if="!data.where_used.length" class="text-sm text-ink-gray-5">{{ __("Not in any active formulation.") }}</p>
					<table v-else class="w-full text-sm">
						<thead class="text-left text-xs text-ink-gray-5">
							<tr>
								<th class="py-1.5 pr-3 font-normal">{{ __("Product") }}</th>
								<th class="py-1.5 pr-3 font-normal">{{ __("Formulation") }}</th>
								<th class="py-1.5 pr-3 text-right font-normal">{{ __("Per kg") }}</th>
								<th class="py-1.5 text-right font-normal">{{ __("₹1 rise adds") }}</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-outline-gray-1">
							<tr v-for="u in data.where_used" :key="u.bom">
								<td class="py-1.5 pr-3">
									{{ u.product_label }}
									<span v-if="u.customer_products.length" class="text-xs text-ink-gray-5"> · {{ __("{0} customer product(s)", [u.customer_products.length]) }}</span>
								</td>
								<td class="py-1.5 pr-3">
									<button type="button" class="underline-offset-2 hover:underline" @click="openDoc('BOM', u.bom)">{{ u.formulation_id || u.bom }}</button>
								</td>
								<td class="py-1.5 pr-3 text-right tabular-nums">{{ qty(u.qty_per_kg, uom) }}</td>
								<td class="py-1.5 text-right tabular-nums text-ink-gray-6">{{ money(u.qty_per_kg) }}/kg</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>
		</div>
	</div>
</template>
