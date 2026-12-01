<script setup>
import { computed, reactive, ref, watch } from "vue";
import { Badge, Button, ErrorMessage, FormControl, Skeleton } from "frappe-ui";
import { LineChart } from "frappe-ui/charts";

import ProductSearch from "../components/ProductSearch.vue";
import StatusBadge from "../components/StatusBadge.vue";
import { call, go, goNew, openDoc } from "../api.js";
import { __, date, perKg, qty } from "../format.js";

const props = defineProps({ query: { type: Object, default: () => ({}) } });

const ctx = ref(null);
const loading = ref(false);
const error = ref(null);
const creating = ref(false);
const form = reactive({ processor: "", quantity_kg: null, solids_content_pct: null, priority: "Normal", notes: "" });
// The costing to start from, or "" to start fresh.
const startFrom = ref("");

const target = computed(() =>
	props.query.cp ? { customer_product: props.query.cp } : props.query.item ? { item: props.query.item } : null
);

watch(
	target,
	async (t) => {
		ctx.value = null;
		if (!t) return;
		loading.value = true;
		error.value = null;
		try {
			const data = await call("get_new_context", t);
			ctx.value = data;
			Object.assign(form, {
				processor: data.defaults.processor || "",
				quantity_kg: data.defaults.quantity_kg || null,
				solids_content_pct: data.defaults.solids_content_pct || null,
				priority: "Normal",
				notes: "",
			});
			// `?from=` comes from "New costing from this" on a worksheet.
			const from = props.query.from;
			startFrom.value = from && data.history.some((h) => h.name === from) ? from : data.suggested_copy_from || "";
		} catch (e) {
			error.value = e?.message || String(e);
		} finally {
			loading.value = false;
		}
	},
	{ immediate: true }
);

const cp = computed(() => ctx.value?.customer_product);
const title = computed(() => cp.value?.label || cp.value?.code || ctx.value?.product?.label || "");
const processorOptions = computed(() => [
	{ label: __("Decide later"), value: "" },
	...(ctx.value?.processors || []).map((p) => ({ label: `${p.name} · ${p.city}`, value: p.name })),
]);
const reusable = computed(() => (ctx.value?.history || []).filter((h) => h.mode !== "Rejected"));
const source = computed(() => reusable.value.find((h) => h.name === startFrom.value));
const sameSite = computed(() => !source.value || source.value.processor === form.processor);

// Past selling prices, oldest first, for the trend above the history.
const priceTrend = computed(() =>
	(ctx.value?.history || [])
		.filter((h) => h.confirmed_selling_price_per_kg)
		.map((h) => ({ date: String(h.creation).slice(0, 10), price: h.confirmed_selling_price_per_kg }))
		.reverse()
);

const canCreate = computed(() => !cp.value || cp.value.status === "Approved");

async function create() {
	creating.value = true;
	error.value = null;
	try {
		const res = await call("create_costing", {
			data: { ...target.value, ...form },
			copy_from: startFrom.value || null,
			start_fresh: startFrom.value ? 0 : 1,
		});
		go(res.pricing_calculation);
	} catch (e) {
		error.value = e?.message || String(e);
	} finally {
		creating.value = false;
	}
}

function pick(row) {
	goNew(row.type === "item" ? { item: row.name } : { cp: row.name });
}
</script>

<template>
	<div class="mx-auto max-w-6xl px-5 py-6 sm:px-8">
		<button type="button" class="mb-3 inline-flex items-center gap-1 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="go()">
			<span class="lucide-arrow-left size-4" aria-hidden="true" /> {{ __("Costing") }}
		</button>

		<div v-if="!target" class="max-w-2xl">
			<h1 class="mb-4 text-2xl font-semibold text-ink-gray-9">{{ __("What are we costing?") }}</h1>
			<ProductSearch autofocus @pick="pick" />
		</div>

		<div v-else-if="loading" class="grid gap-6 lg:grid-cols-5">
			<Skeleton class="h-96 rounded-lg lg:col-span-2" />
			<Skeleton class="h-96 rounded-lg lg:col-span-3" />
		</div>

		<ErrorMessage v-else-if="error && !ctx" :message="error" />

		<template v-else-if="ctx">
			<header class="mb-6">
				<h1 class="text-2xl font-semibold text-ink-gray-9">{{ title }}</h1>
				<p class="mt-1 text-base text-ink-gray-5">
					<template v-if="cp">{{ cp.customer_name }} · {{ cp.code }} · {{ cp.name }}</template>
					<template v-else>{{ __("Product without a customer") }} · {{ ctx.product.item }}</template>
				</p>
			</header>

			<div class="grid gap-6 lg:grid-cols-5">
				<!-- What the user fills -->
				<section class="flex flex-col gap-5 rounded-lg border border-outline-gray-2 p-5 lg:col-span-2">
					<div v-if="cp && cp.status !== 'Approved'" class="rounded-md bg-surface-amber-2 px-3 py-2 text-sm text-ink-amber-7">
						{{ __("This customer product is {0}. A Costing Approver must approve it before it can be costed.", [cp.status]) }}
						<button type="button" class="underline" @click="openDoc('Customer Product', cp.name)">{{ __("Open it") }}</button>
					</div>

					<FormControl
						v-model="form.processor"
						type="select"
						:label="__('Processor')"
						:options="processorOptions"
						:description="form.processor ? '' : startFrom ? __('Taken from the costing you start from, if it has one. You can set it while working.') : __('You can set it while working.')"
					/>
					<div class="grid grid-cols-2 gap-3">
						<FormControl v-model="form.quantity_kg" type="number" :label="__('Quantity (kg)')" />
						<FormControl
							v-model="form.solids_content_pct"
							type="number"
							:label="__('Solids %')"
							:description="ctx.defaults.solids_content_pct ? __('From the product') : ''"
						/>
					</div>
					<FormControl
						v-model="form.priority"
						type="select"
						:label="__('Priority')"
						:options="['Urgent', 'High', 'Normal', 'Low']"
					/>
					<FormControl v-model="form.notes" type="textarea" :label="__('Notes')" :placeholder="__('What the customer asked for, target price…')" />

					<fieldset>
						<legend class="mb-2 text-sm font-medium text-ink-gray-7">{{ __("Start from") }}</legend>
						<div class="flex flex-col gap-2">
							<label
								v-for="h in reusable.slice(0, 4)"
								:key="h.name"
								class="flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5"
								:class="startFrom === h.name ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2'"
							>
								<input v-model="startFrom" type="radio" :value="h.name" class="mt-1" />
								<span class="min-w-0 flex-1 text-sm">
									<span class="flex items-center justify-between gap-2">
										<span class="font-medium text-ink-gray-8">{{ h.name }}</span>
										<span class="font-semibold tabular-nums text-ink-gray-8">{{ h.confirmed_selling_price_per_kg ? perKg(h.confirmed_selling_price_per_kg) : __("not priced") }}</span>
									</span>
									<span class="flex items-center gap-2 text-xs text-ink-gray-5">
										<StatusBadge :status="h.docstatus === 2 ? 'Cancelled' : h.docstatus === 1 ? 'Submitted' : h.request_status || h.mode" />
										{{ date(h.creation) }} · {{ h.processor }}
									</span>
								</span>
							</label>
							<label
								class="flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5"
								:class="!startFrom ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2'"
							>
								<input v-model="startFrom" type="radio" value="" class="mt-1" />
								<span class="text-sm">
									<span class="block font-medium text-ink-gray-8">{{ __("Start fresh") }}</span>
									<span class="block text-xs text-ink-gray-5">{{ __("Today's rates and defaults, nothing carried over") }}</span>
								</span>
							</label>
						</div>
						<p v-if="source" class="mt-2 text-xs text-ink-gray-5">
							{{ __("Carries over the chosen formulation, your rate overrides and reasons, scrap rates, charges and margin. Rates themselves are fetched fresh.") }}
							<template v-if="!sameSite">
								<br /><span class="text-ink-amber-7">{{ __("Different processor: processing and freight are fetched for the new one.") }}</span>
							</template>
						</p>
					</fieldset>

					<ErrorMessage :message="error" />
					<Button
						variant="solid"
						size="lg"
						:loading="creating"
						:disabled="!canCreate"
						:label="__('Create costing')"
						icon-right="lucide-arrow-right"
						@click="create"
					/>
				</section>

				<!-- Everything known about the product -->
				<div class="flex flex-col gap-6 lg:col-span-3">
					<section v-if="cp" class="rounded-lg border border-outline-gray-2 p-5">
						<h2 class="mb-3 text-base font-semibold text-ink-gray-8">{{ __("Customer terms") }}</h2>
						<dl class="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
							<div><dt class="text-ink-gray-5">{{ __("Credit") }}</dt><dd class="font-medium">{{ __("{0} days", [cp.credit_days || 0]) }}</dd></div>
							<div><dt class="text-ink-gray-5">{{ __("Margin") }}</dt><dd class="font-medium">{{ cp.margin_rate || 0 }} {{ cp.margin_type || "" }}</dd></div>
							<div><dt class="text-ink-gray-5">{{ __("Incoterms") }}</dt><dd class="font-medium">{{ cp.incoterms || "—" }}</dd></div>
							<div><dt class="text-ink-gray-5">{{ __("Delivery") }}</dt><dd class="font-medium">{{ [cp.delivery_city, cp.delivery_country].filter(Boolean).join(", ") || "—" }}<Badge v-if="cp.is_export" class="ml-1" theme="blue" size="sm" :label="__('Export')" /></dd></div>
							<div><dt class="text-ink-gray-5">{{ __("Transport") }}</dt><dd class="font-medium">{{ cp.transport_mode || "—" }}</dd></div>
							<div><dt class="text-ink-gray-5">{{ __("Packaging") }}</dt><dd class="font-medium">{{ cp.packaging_material || "—" }}<span v-if="cp.fill_quantity_kg" class="text-ink-gray-5"> · {{ qty(cp.fill_quantity_kg, "kg") }}</span></dd></div>
						</dl>
						<div v-if="cp.commissions.length" class="mt-3 text-sm">
							<span class="text-ink-gray-5">{{ __("Commission") }}:</span>
							<span v-for="c in cp.commissions" :key="c.description" class="ml-2 font-medium">{{ c.description || c.commission_type }} {{ c.rate }}{{ c.commission_type.startsWith("%") ? "%" : "/kg" }}</span>
						</div>
						<p v-if="cp.notes" class="mt-3 whitespace-pre-line rounded-md bg-surface-gray-2 px-3 py-2 text-sm text-ink-gray-7">{{ cp.notes }}</p>
					</section>

					<section class="rounded-lg border border-outline-gray-2 p-5">
						<h2 class="mb-3 text-base font-semibold text-ink-gray-8">
							{{ __("Formulations") }} <span class="text-ink-gray-5">· {{ ctx.formulations.length }}</span>
						</h2>
						<p v-if="!ctx.formulations.length" class="text-sm text-ink-red-7">{{ __("No active formulation (BOM). Nothing can be costed.") }}</p>
						<ul class="divide-y divide-outline-gray-1">
							<li v-for="f in ctx.formulations" :key="f.bom" class="flex items-center gap-3 py-2 text-sm">
								<span class="min-w-0 flex-1">
									<span class="block font-medium text-ink-gray-8">{{ f.formulation_id }}</span>
									<span class="block truncate text-xs text-ink-gray-5">{{ f.description || f.item_label }}</span>
								</span>
								<span class="text-xs text-ink-gray-5">{{ f.solids ? __("{0}% solids", [f.solids]) : "" }}</span>
								<span v-if="f.process_loss_pct" class="text-xs text-ink-gray-5">{{ __("{0}% loss", [f.process_loss_pct]) }}</span>
								<Badge v-if="!f.active" theme="amber" size="sm" :label="__('Inactive')" />
								<button type="button" class="lucide-external-link size-4 text-ink-gray-4 hover:text-ink-gray-7" :aria-label="__('Open BOM')" @click="openDoc('BOM', f.bom)" />
							</li>
						</ul>
					</section>

					<section class="rounded-lg border border-outline-gray-2 p-5">
						<h2 class="mb-3 text-base font-semibold text-ink-gray-8">
							{{ __("Costing history") }} <span class="text-ink-gray-5">· {{ ctx.history.length }}</span>
						</h2>
						<div v-if="priceTrend.length > 1" class="mb-4 h-40">
							<LineChart :data="priceTrend" x="date" y="price" :series-config="{ price: { label: __('Price/kg'), showDataPoints: true } }" />
						</div>
						<p v-if="!ctx.history.length" class="text-sm text-ink-gray-5">{{ __("Never costed before. This will be the first one.") }}</p>
						<ul class="divide-y divide-outline-gray-1">
							<li v-for="h in ctx.history" :key="h.name">
								<button type="button" class="flex w-full items-center gap-3 py-2 text-left text-sm hover:bg-surface-gray-1" @click="go(h.name)">
									<span class="w-24 shrink-0 text-ink-gray-5">{{ date(h.creation) }}</span>
									<span class="min-w-0 flex-1 truncate">
										<span class="font-medium text-ink-gray-8">{{ h.name }}</span>
										<span class="text-ink-gray-5"> · {{ h.formulation_id || __("no formulation picked") }} · {{ h.processor }}</span>
									</span>
									<StatusBadge :status="h.docstatus === 2 ? 'Cancelled' : h.docstatus === 1 ? 'Submitted' : h.request_status || h.mode" />
									<span class="w-28 text-right font-semibold tabular-nums">{{ h.confirmed_selling_price_per_kg ? perKg(h.confirmed_selling_price_per_kg) : "—" }}</span>
								</button>
							</li>
						</ul>
						<p v-if="ctx.last_approved" class="mt-3 text-xs text-ink-gray-5">
							{{ __("Last approved at {0} on {1}, for {2}.", [perKg(ctx.last_approved.confirmed_selling_price_per_kg), date(ctx.last_approved.creation), qty(ctx.last_approved.quantity_kg, "kg")]) }}
						</p>
					</section>
				</div>
			</div>
		</template>
	</div>
</template>
