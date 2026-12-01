<script setup>
import { computed } from "vue";
import { Button, Skeleton } from "frappe-ui";

import CostingRows from "../components/CostingRows.vue";
import ProductSearch from "../components/ProductSearch.vue";
import Sparkline from "../components/Sparkline.vue";
import StatusBadge from "../components/StatusBadge.vue";
import { go, goNew, useResource } from "../api.js";
import { __, ago, perKg, pct } from "../format.js";

const home = useResource("get_home");

const inProgress = computed(() =>
	(home.data?.open || []).filter((r) => r.request_status !== "Pending Approval")
);
const pending = computed(() => home.data?.pending_approval || []);
const waitingByItem = computed(() => {
	const groups = new Map();
	for (const r of home.data?.waiting_rates || []) {
		const key = `${r.item}|${r.city}`;
		if (!groups.has(key)) groups.set(key, { ...r, costings: new Set() });
		if (r.pricing_calculation) groups.get(key).costings.add(r.pricing_calculation);
	}
	return [...groups.values()];
});

function start(row) {
	goNew(row.type === "item" ? { item: row.name } : { cp: row.name });
}
</script>

<template>
	<div class="mx-auto max-w-6xl px-5 py-6 sm:px-8">
		<header class="mb-6">
			<h1 class="text-2xl font-semibold text-ink-gray-9">{{ __("Costing") }}</h1>
			<p class="mt-1 text-base text-ink-gray-5">
				{{ __("Price a product from its formulations, live raw material rates and your last costing.") }}
			</p>
		</header>

		<div class="mb-8 flex flex-col gap-3 sm:flex-row sm:items-center">
			<div class="flex-1"><ProductSearch autofocus @pick="start" /></div>
			<Button size="lg" icon-left="lucide-flask-conical" :label="__('Raw materials')" @click="go('rm')" />
			<Button size="lg" icon-left="lucide-receipt-indian-rupee" :label="__('RMC price list')" @click="go('rmc')" />
		</div>

		<div v-if="home.loading && !home.data" class="grid gap-4 md:grid-cols-3">
			<Skeleton v-for="i in 3" :key="i" class="h-40 rounded-lg" />
		</div>

		<div v-else-if="home.data" class="grid gap-6 lg:grid-cols-3">
			<div class="flex flex-col gap-6 lg:col-span-2">
				<section v-if="pending.length" class="rounded-lg border border-outline-violet-3 bg-surface-violet-2/40">
					<h2 class="flex items-center gap-2 border-b border-outline-violet-3 px-4 py-3 text-base font-semibold text-ink-gray-8">
						<span class="lucide-stamp size-4 text-ink-violet-7" aria-hidden="true" />
						{{ __("Waiting for approval") }}
						<span class="text-ink-gray-5">· {{ pending.length }}</span>
					</h2>
					<CostingRows :rows="pending" />
				</section>

				<section class="rounded-lg border border-outline-gray-2">
					<h2 class="flex items-center justify-between border-b border-outline-gray-2 px-4 py-3 text-base font-semibold text-ink-gray-8">
						<span>{{ __("Costings in progress") }}</span>
						<Button variant="ghost" icon="lucide-refresh-cw" :tooltip="__('Refresh')" @click="home.reload()" />
					</h2>
					<CostingRows v-if="inProgress.length" :rows="inProgress" />
					<p v-else class="px-4 py-8 text-center text-sm text-ink-gray-5">
						{{ __("Nothing in progress. Search a product above to start a costing.") }}
					</p>
				</section>

				<section v-if="home.data.approved.length" class="rounded-lg border border-outline-gray-2">
					<h2 class="border-b border-outline-gray-2 px-4 py-3 text-base font-semibold text-ink-gray-8">
						{{ __("Recently submitted") }}
					</h2>
					<CostingRows :rows="home.data.approved" />
				</section>
			</div>

			<aside class="flex flex-col gap-6">
				<section class="rounded-lg border border-outline-gray-2">
					<h2 class="flex items-center gap-2 border-b border-outline-gray-2 px-4 py-3 text-base font-semibold text-ink-gray-8">
						<span class="lucide-hourglass size-4 text-ink-amber-7" aria-hidden="true" />
						{{ __("Waiting for rates") }}
						<span class="text-ink-gray-5">· {{ waitingByItem.length }}</span>
					</h2>
					<ul v-if="waitingByItem.length" class="max-h-96 divide-y divide-outline-gray-1 overflow-y-auto">
						<li v-for="r in waitingByItem" :key="r.item + r.city">
							<button
								type="button"
								class="flex w-full items-start justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface-gray-1"
								@click="go('rm', r.item)"
							>
								<span class="min-w-0">
									<span class="block truncate text-sm font-medium text-ink-gray-8">{{ r.item_name || r.item }}</span>
									<span class="block text-xs text-ink-gray-5">
										{{ r.city }} · {{ __("asked {0}", [ago(r.requested_on)]) }}
										<template v-if="r.costings.size"> · {{ __("{0} costing(s)", [r.costings.size]) }}</template>
									</span>
								</span>
								<StatusBadge v-if="r.priority && r.priority !== 'Normal'" :status="r.priority === 'Urgent' ? 'Missing' : 'Expiring'" />
							</button>
						</li>
					</ul>
					<p v-else class="px-4 py-6 text-center text-sm text-ink-gray-5">{{ __("Every requested rate is in.") }}</p>
				</section>

				<section class="rounded-lg border border-outline-gray-2">
					<h2 class="border-b border-outline-gray-2 px-4 py-3 text-base font-semibold text-ink-gray-8">
						{{ __("Raw material movers") }}
						<span class="block text-xs font-normal text-ink-gray-5">{{ __("Biggest price changes in 30 days") }}</span>
					</h2>
					<ul v-if="home.data.movers.length" class="divide-y divide-outline-gray-1">
						<li v-for="m in home.data.movers" :key="m.item">
							<button
								type="button"
								class="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-surface-gray-1"
								@click="go('rm', m.item)"
							>
								<span class="min-w-0 flex-1">
									<span class="block truncate text-sm font-medium text-ink-gray-8">{{ m.label }}</span>
									<span class="block text-xs text-ink-gray-5">{{ perKg(m.price) }}</span>
								</span>
								<Sparkline :values="m.spark" :width="64" :height="20" />
								<span
									class="w-14 text-right text-sm font-medium tabular-nums"
									:class="m.change_30d_pct > 0 ? 'text-ink-red-7' : 'text-ink-green-7'"
								>
									{{ pct(m.change_30d_pct, { sign: true }) }}
								</span>
							</button>
						</li>
					</ul>
					<p v-else class="px-4 py-6 text-center text-sm text-ink-gray-5">{{ __("Prices held steady.") }}</p>
				</section>
			</aside>
		</div>
	</div>
</template>

