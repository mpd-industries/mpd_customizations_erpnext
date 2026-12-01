<script setup>
// One card per formulation, cheapest first. Clicking a card shows its numbers below;
// "Use this" makes it the costing's formulation.
import { computed } from "vue";
import { Badge, Button } from "frappe-ui";

import StatusBadge from "./StatusBadge.vue";
import { __, money, pct } from "../format.js";

const props = defineProps({
	combinations: { type: Array, required: true },
	selected: { type: String, default: null },
	focused: { type: String, default: null },
	editable: { type: Boolean, default: false },
	busy: { type: Boolean, default: false },
});
const emit = defineEmits(["focus", "select"]);

const ordered = computed(() =>
	[...props.combinations].sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999) || a.selling_price_per_kg - b.selling_price_per_kg)
);
</script>

<template>
	<section>
		<h2 class="mb-2 text-base font-semibold text-ink-gray-8">
			{{ __("Formulations") }} <span class="text-ink-gray-5">· {{ combinations.length }}</span>
		</h2>
		<div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
			<div
				v-for="c in ordered"
				:key="c.bom"
				role="button"
				tabindex="0"
				class="flex cursor-pointer flex-col gap-2 rounded-lg border p-3 transition-colors"
				:class="[
					c.bom === focused ? 'border-outline-gray-5 bg-surface-gray-1 shadow-sm' : 'border-outline-gray-2 hover:border-outline-gray-3',
					c.status?.startsWith('Excluded') ? 'opacity-70' : '',
				]"
				@click="emit('focus', c.bom)"
				@keydown.enter="emit('focus', c.bom)"
			>
				<div class="flex items-start justify-between gap-2">
					<div class="min-w-0">
						<div class="truncate font-medium text-ink-gray-8">{{ c.formulation_id || c.bom }}</div>
						<div class="truncate text-xs text-ink-gray-5">{{ c.formulation_description || c.bom }}</div>
					</div>
					<span v-if="c.rank === 1" class="shrink-0 text-xs font-medium text-ink-green-7">{{ __("Cheapest") }}</span>
					<span v-else-if="c.delta_pct" class="shrink-0 text-xs tabular-nums text-ink-gray-5">
						{{ pct(c.delta_pct, { sign: true }) }}
					</span>
				</div>
				<div class="flex items-baseline gap-1.5">
					<span class="text-xl font-semibold tabular-nums text-ink-gray-9">{{ money(c.selling_price_per_kg) }}</span>
					<span class="text-xs text-ink-gray-5">/kg</span>
				</div>
				<div class="text-xs text-ink-gray-5">
					{{ __("RM {0} · cost {1}", [money(c.rm_cost_per_kg), money(c.total_cost_per_kg)]) }}
				</div>
				<div class="mt-auto flex flex-wrap items-center gap-1.5">
					<Badge v-if="c.bom === selected" theme="green" size="sm" :label="__('In use')" />
					<Badge v-if="c.is_preferred && c.bom !== selected" theme="blue" size="sm" :label="__('Used last time')" />
					<StatusBadge v-if="c.status !== 'Ready to Quote'" :status="c.status" />
					<Button
						v-if="editable && c.bom !== selected && !c.status?.startsWith('Excluded')"
						class="ml-auto"
						size="sm"
						:loading="busy && c.bom === focused"
						:label="__('Use this')"
						@click.stop="emit('select', c.bom)"
					/>
				</div>
			</div>
		</div>
	</section>
</template>
