<script setup>
// How the selling price adds up, head by head, against the costing this one started from.
import { computed } from "vue";
import { Tooltip } from "frappe-ui";
import "frappe-ui/charts"; // the --chart-* colour ramp

import { __, delta, money, pct } from "../format.js";

const props = defineProps({
	combo: { type: Object, required: true },
	previous: { type: Object, default: null },
});

const COLORS = {
	gross_rm: 1,
	process_loss: 2,
	processing: 3,
	packaging: 4,
	freight: 5,
	additional: 6,
	credit: 7,
	commission: 8,
	margin: 9,
};

const price = computed(() => props.combo.selling_price_per_kg || 0);
const prevHeads = computed(() => Object.fromEntries((props.previous?.heads || []).map((h) => [h.key, h.amount])));
const sameFormulation = computed(() => props.previous?.compared_bom === props.combo.bom);

const heads = computed(() =>
	props.combo.heads
		.filter((h) => h.amount || prevHeads.value[h.key])
		.map((h) => ({
			...h,
			share: price.value ? (h.amount / price.value) * 100 : 0,
			before: props.previous ? prevHeads.value[h.key] ?? 0 : null,
			color: COLORS[h.key] ? `var(--chart-categorical-${COLORS[h.key]})` : null,
		}))
);
// The bar shows what adds to the price; a scrap credit takes away and is listed only.
const segments = computed(() => heads.value.filter((h) => h.amount > 0 && h.color));
const prevPrice = computed(() => props.previous?.selling_price || null);
const priceChange = computed(() => delta(price.value, prevPrice.value));

function diff(h) {
	if (h.before === null) return null;
	return h.amount - h.before;
}
</script>

<template>
	<section class="rounded-lg border border-outline-gray-2 p-4">
		<div class="mb-3 flex items-baseline justify-between gap-3">
			<h2 class="text-base font-semibold text-ink-gray-8">{{ __("How the price adds up") }}</h2>
			<span v-if="previous" class="text-xs text-ink-gray-5">
				{{ __("Δ against {0}", [previous.name]) }}{{ sameFormulation ? "" : ` (${__("other formulation")})` }}
			</span>
		</div>

		<div class="mb-4 flex h-3 w-full overflow-hidden rounded-full bg-surface-gray-2" role="img" :aria-label="__('Price build-up')">
			<Tooltip v-for="h in segments" :key="h.key" :text="`${__(h.label)}: ${money(h.amount)} (${pct(h.share)})`">
				<div class="h-full" :style="{ width: `${h.share}%`, background: h.color }" />
			</Tooltip>
		</div>

		<table class="w-full text-sm">
			<tbody>
				<tr v-for="h in heads" :key="h.key" class="border-b border-outline-gray-1 last:border-0">
					<td class="py-1.5 pr-2">
						<span class="flex items-center gap-2">
							<span class="size-2.5 shrink-0 rounded-sm" :style="{ background: h.color || 'transparent' }" />
							{{ __(h.label) }}
						</span>
					</td>
					<td class="py-1.5 pr-3 text-right tabular-nums" :class="h.amount < 0 ? 'text-ink-green-7' : 'text-ink-gray-8'">
						{{ money(h.amount) }}
					</td>
					<td class="w-14 py-1.5 pr-3 text-right text-xs tabular-nums text-ink-gray-5">{{ pct(h.share) }}</td>
					<td v-if="previous" class="w-20 py-1.5 text-right text-xs tabular-nums">
						<span
							v-if="diff(h) !== null && Math.abs(diff(h)) >= 0.005"
							:class="diff(h) > 0 ? 'text-ink-red-7' : 'text-ink-green-7'"
						>
							{{ diff(h) > 0 ? "+" : "−" }}{{ money(Math.abs(diff(h))) }}
						</span>
						<span v-else class="text-ink-gray-4">—</span>
					</td>
				</tr>
			</tbody>
			<tfoot>
				<tr class="text-base font-semibold">
					<td class="pt-2.5 pr-2 text-ink-gray-9">{{ __("Selling price") }}</td>
					<td class="pt-2.5 pr-3 text-right tabular-nums text-ink-gray-9">{{ money(price) }}</td>
					<td class="pt-2.5 pr-3 text-right text-xs font-normal text-ink-gray-5">{{ __("per kg") }}</td>
					<td v-if="previous" class="pt-2.5 text-right text-xs tabular-nums">
						<span v-if="priceChange !== null" :class="priceChange > 0 ? 'text-ink-red-7' : 'text-ink-green-7'">
							{{ pct(priceChange, { sign: true }) }}
						</span>
					</td>
				</tr>
			</tfoot>
		</table>
	</section>
</template>
