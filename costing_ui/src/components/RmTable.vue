<script setup>
// The raw materials of one formulation, biggest cost first, each with what we know about
// its price: the rate used, the quote behind it, what we last paid, the trend and the stock.
import { computed } from "vue";
import { Tooltip } from "frappe-ui";

import Sparkline from "./Sparkline.vue";
import StatusBadge from "./StatusBadge.vue";
import { __, date, daysUntil, delta, fine, money, pct, qty } from "../format.js";

const props = defineProps({
	materials: { type: Array, required: true },
	rateLines: { type: Object, required: true }, // item → rate line
	rm: { type: Object, required: true }, // item → summary
	previousRates: { type: Object, default: () => ({}) }, // item → rate in the costing started from
	total: { type: Number, default: 0 },
	editable: { type: Boolean, default: false },
	canAddRates: { type: Boolean, default: false },
	processor: { type: String, default: "" },
});
const emit = defineEmits(["open", "change", "add-rate"]);

const rows = computed(() =>
	props.materials
		.filter((m) => !m.is_scrap)
		.map((m) => {
			const rl = props.rateLines[m.item] || {};
			const s = props.rm[m.item] || {};
			const paid = s.last_purchase?.rate;
			const left = daysUntil(rl.rate_valid_to);
			let state = rl.freshness || "Missing";
			if (state === "Current" && left !== null && left <= 15) state = "Expiring";
			return {
				...m,
				rl,
				s,
				state,
				share: props.total ? (m.amount / props.total) * 100 : 0,
				vsPaid: paid ? delta(rl.working_rate ?? m.rate, paid) : null,
				vsPrevious: props.previousRates[m.item] ? delta(m.rate, props.previousRates[m.item]) : null,
			};
		})
		.sort((a, b) => b.amount - a.amount)
);
const gross = computed(() => rows.value.reduce((t, r) => t + r.amount, 0));

function setRate(r, value) {
	const v = parseFloat(value);
	if (Number.isNaN(v) || Math.abs(v - (r.rl.working_rate || 0)) < 0.005) return;
	emit("change", { item: r.item, working_rate: v });
}
</script>

<template>
	<section class="rounded-lg border border-outline-gray-2">
		<div class="flex items-baseline justify-between gap-3 border-b border-outline-gray-2 px-4 py-3">
			<h2 class="text-base font-semibold text-ink-gray-8">
				{{ __("Raw materials") }} <span class="text-ink-gray-5">· {{ rows.length }}</span>
			</h2>
			<span class="text-xs text-ink-gray-5">{{ __("Each rate is the newest price: Material Rate, purchase order or invoice, at 60-day credit. Click a material for its history.") }}</span>
		</div>
		<div class="overflow-x-auto">
			<table class="w-full min-w-[60rem] text-sm">
				<thead class="text-xs text-ink-gray-5">
					<tr class="border-b border-outline-gray-1">
						<th class="px-4 py-2 text-left font-normal">{{ __("Material") }}</th>
						<th class="px-2 py-2 text-right font-normal">{{ __("Per kg out") }}</th>
						<th class="px-2 py-2 text-right font-normal">{{ __("Rate used") }}</th>
						<th class="px-2 py-2 text-right font-normal">{{ __("Last paid") }}</th>
						<th class="px-2 py-2 text-left font-normal">{{ __("12-month trend") }}</th>
						<th class="px-2 py-2 text-right font-normal">{{ __("Stock") }}</th>
						<th class="px-4 py-2 text-right font-normal">{{ __("Cost per kg") }}</th>
					</tr>
				</thead>
				<tbody>
					<template v-for="r in rows" :key="r.item">
						<tr class="group border-b border-outline-gray-1 align-top hover:bg-surface-gray-1">
							<td class="px-4 py-2.5">
								<button type="button" class="text-left" @click="emit('open', r.item)">
									<span class="block font-medium text-ink-gray-8 group-hover:underline">{{ r.label }}</span>
									<span class="flex flex-wrap items-center gap-1.5 text-xs text-ink-gray-5">
										<StatusBadge :status="r.state" />
										<span>{{ r.rl.supplier || __("no supplier") }}</span>
										<span v-if="r.rl.alternative_item" class="rounded bg-surface-violet-2 px-1 text-ink-violet-7">{{ __("via alternative {0}", [rm[r.rl.alternative_item]?.label || r.rl.alternative_item]) }}</span>
										<span v-if="r.rl.rate_source_type === 'Purchase Order'" class="rounded bg-surface-blue-2 px-1 text-ink-blue-7">{{ __("PO") }} {{ r.rl.rate_source_ref }}</span>
										<span v-else-if="r.rl.rate_source_type === 'Purchase Invoice'" class="rounded bg-surface-gray-2 px-1 text-ink-gray-7">{{ __("Invoice") }} {{ r.rl.rate_source_ref }}</span>
										<span v-if="r.rl.rate_valid_to">· {{ __("till {0}", [date(r.rl.rate_valid_to)]) }}</span>
										<span v-if="r.rl.quote_count > 1">· {{ __("{0} live quotes", [r.rl.quote_count]) }}</span>
									</span>
								</button>
								<button
									v-if="canAddRates && r.state !== 'Current'"
									type="button"
									class="mt-0.5 inline-flex items-center gap-1 text-xs font-medium text-ink-blue-7 hover:underline"
									@click="emit('add-rate', r.item)"
								>
									<span class="lucide-plus size-3" aria-hidden="true" />{{ __("Add rate") }}
								</button>
							</td>
							<td class="px-2 py-2.5 text-right tabular-nums text-ink-gray-7">{{ fine(r.qty_per_kg) }}</td>
							<td class="px-2 py-2.5 text-right">
								<input
									v-if="editable"
									:value="(r.rl.working_rate ?? r.rate).toFixed(2)"
									type="number"
									step="0.01"
									class="w-24 rounded border-outline-gray-2 bg-surface-base px-2 py-1 text-right text-sm tabular-nums focus:border-outline-gray-4 focus:ring-0"
									:class="r.rl.is_overridden ? 'border-outline-amber-3 bg-surface-amber-2 font-semibold' : ''"
									:aria-label="__('Rate used for {0}', [r.label])"
									@change="setRate(r, $event.target.value)"
									@keydown.enter="$event.target.blur()"
								/>
								<span v-else class="font-medium tabular-nums">{{ money(r.rate) }}</span>
								<div class="mt-0.5 text-xs text-ink-gray-5">
									<template v-if="r.rl.is_overridden">
										{{ __("quote {0}", [money(r.rl.fetched_rate)]) }}
										<button v-if="editable" type="button" class="ml-1 underline" @click="emit('change', { item: r.item, revert: true })">
											{{ __("undo") }}
										</button>
									</template>
									<Tooltip v-else-if="r.vsPrevious !== null && Math.abs(r.vsPrevious) >= 0.5" :text="__('Against the costing this started from')">
										<span :class="r.vsPrevious > 0 ? 'text-ink-red-7' : 'text-ink-green-7'">{{ pct(r.vsPrevious, { sign: true }) }} {{ __("vs last") }}</span>
									</Tooltip>
								</div>
							</td>
							<td class="px-2 py-2.5 text-right">
								<template v-if="r.s.last_purchase">
									<div class="tabular-nums text-ink-gray-8">{{ money(r.s.last_purchase.rate) }}</div>
									<div class="whitespace-nowrap text-xs text-ink-gray-5">{{ date(r.s.last_purchase.date) }}</div>
									<Tooltip
										v-if="r.vsPaid !== null && Math.abs(r.vsPaid) >= 5"
										:text="r.vsPaid < 0 ? __('Costed below what we last paid: the price may be too low.') : __('Costed above what we last paid.')"
									>
										<span class="text-xs font-medium" :class="r.vsPaid < 0 ? 'text-ink-amber-7' : 'text-ink-gray-5'">
											{{ r.vsPaid < 0 ? __("{0} under paid", [pct(-r.vsPaid, { digits: 0 })]) : __("{0} over paid", [pct(r.vsPaid, { digits: 0 })]) }}
										</span>
									</Tooltip>
								</template>
								<span v-else class="text-xs text-ink-gray-4">{{ __("never bought") }}</span>
							</td>
							<td class="px-2 py-2.5">
								<div class="flex items-center gap-2">
									<Sparkline :values="r.s.spark || []" />
									<span
										class="text-xs tabular-nums"
										:class="r.s.change_30d_pct > 0.5 ? 'text-ink-red-7' : r.s.change_30d_pct < -0.5 ? 'text-ink-green-7' : 'text-ink-gray-5'"
									>{{ r.s.change_30d_pct != null ? pct(r.s.change_30d_pct, { sign: true }) : "" }}</span>
								</div>
							</td>
							<td class="px-2 py-2.5 text-right">
								<div class="tabular-nums" :class="(r.s.stock || 0) < 0 ? 'text-ink-red-7' : 'text-ink-gray-8'">
									{{ r.s.stock ? qty(r.s.stock, r.s.stock_uom) : "—" }}
								</div>
								<Tooltip v-if="processor" :text="__('At {0}', [processor])">
									<div class="text-xs text-ink-gray-5">{{ r.rl.stock_at_processor ? __("{0} here", [qty(r.rl.stock_at_processor)]) : "" }}</div>
								</Tooltip>
							</td>
							<td class="px-4 py-2.5 text-right">
								<div class="font-semibold tabular-nums text-ink-gray-9">{{ money(r.amount) }}</div>
								<div class="ml-auto mt-1 h-1 w-20 overflow-hidden rounded-full bg-surface-gray-2">
									<div class="h-full rounded-full bg-surface-gray-7" :style="{ width: `${Math.min(100, r.share)}%` }" />
								</div>
								<div class="text-xs tabular-nums text-ink-gray-5">{{ pct(r.share) }}</div>
							</td>
						</tr>
						<tr v-if="r.rl.is_overridden" class="border-b border-outline-gray-1 bg-surface-amber-2/30">
							<td colspan="7" class="px-4 py-1.5">
								<label class="flex items-center gap-2 text-xs text-ink-gray-6">
									<span class="lucide-pencil size-3" aria-hidden="true" />
									<span class="shrink-0">{{ __("Why this rate?") }}</span>
									<input
										:value="r.rl.override_reason || ''"
										:disabled="!editable"
										class="h-7 flex-1 rounded border-outline-gray-2 bg-surface-base px-2 text-xs focus:border-outline-gray-4 focus:ring-0"
										:placeholder="__('e.g. negotiated with supplier, last purchase price…')"
										@change="emit('change', { item: r.item, override_reason: $event.target.value })"
										@keydown.enter="$event.target.blur()"
									/>
								</label>
							</td>
						</tr>
					</template>
				</tbody>
				<tfoot>
					<tr class="font-semibold">
						<td class="px-4 py-2.5 text-ink-gray-8" colspan="6">{{ __("Raw materials before loss and scrap") }}</td>
						<td class="px-4 py-2.5 text-right tabular-nums text-ink-gray-9">{{ money(gross) }}</td>
					</tr>
				</tfoot>
			</table>
		</div>
	</section>
</template>
