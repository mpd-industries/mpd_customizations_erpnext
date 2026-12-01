<script setup>
import StatusBadge from "./StatusBadge.vue";
import { go } from "../api.js";
import { ago, perKg } from "../format.js";

defineProps({ rows: { type: Array, required: true } });
</script>

<template>
	<ul class="divide-y divide-outline-gray-1">
		<li v-for="r in rows" :key="r.name">
			<button
				type="button"
				class="flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-surface-gray-1"
				@click="go(r.name)"
			>
				<span class="min-w-0 flex-1">
					<span class="block truncate text-sm font-medium text-ink-gray-8">{{ r.title }}</span>
					<span class="block truncate text-xs text-ink-gray-5">
						{{ [r.customer_name, r.processor, r.name, ago(r.modified)].filter(Boolean).join(" · ") }}
					</span>
				</span>
				<StatusBadge :status="r.docstatus === 2 ? 'Cancelled' : r.docstatus === 1 ? 'Submitted' : r.request_status || r.mode" />
				<span class="hidden w-28 text-right text-sm font-semibold tabular-nums text-ink-gray-8 sm:block">
					{{ r.confirmed_selling_price_per_kg ? perKg(r.confirmed_selling_price_per_kg) : "—" }}
				</span>
			</button>
		</li>
	</ul>
</template>
