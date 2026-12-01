<script setup>
// Every other input of the costing: terms, processing, packaging, freight, charges, scrap.
// Each field sends its change when the user leaves it (Tab or Enter).
import { computed, ref, watch } from "vue";
import { Badge, Button } from "frappe-ui";

import StatusBadge from "./StatusBadge.vue";
import { __, money } from "../format.js";

const props = defineProps({
	ws: { type: Object, required: true },
	editable: { type: Boolean, default: false },
	canAddFreight: { type: Boolean, default: false },
});
const emit = defineEmits(["change", "add-freight"]);

const MARGIN_TYPES = ["", "% of Ex-Factory Cost", "% of Sale Price", "Per kg of Output", "Per kg of Solids"];
const BASES = ["Per kg of Output", "Per kg of Solids"];

const p = computed(() => props.ws.params);
const proc = computed(() => props.ws.processing);
const cp = computed(() => props.ws.customer_product);

// Charges are edited as a list and sent whole.
const charges = ref([]);
watch(
	() => props.ws.additional_charges,
	(c) => (charges.value = c.map((x) => ({ ...x }))),
	{ immediate: true }
);
function sendCharges() {
	emit("change", { charges: charges.value.filter((c) => c.description) });
}
function addCharge() {
	charges.value.push({ description: "", basis: "Per kg of Output", rate: 0 });
}
function removeCharge(i) {
	charges.value.splice(i, 1);
	sendCharges();
}

const num = (v) => (v === "" || v === null ? null : parseFloat(v));
function param(key, value) {
	const params = { [key]: value };
	// A margin inherited from the customer product becomes this costing's own once edited.
	if (key === "margin_rate" && p.value.margin_from_customer_product) params.margin_type = p.value.margin_type;
	if (key === "margin_type" && p.value.margin_from_customer_product) params.margin_rate = p.value.margin_rate;
	emit("change", { params });
}
function differs(a, b) {
	return Math.abs((a || 0) - (b || 0)) >= 0.005;
}
const procOverridden = computed(
	() =>
		proc.value &&
		(differs(proc.value.working_charge_per_kg, proc.value.fetched_charge_per_kg) ||
			differs(proc.value.working_freight_per_unit, proc.value.fetched_freight_per_unit) ||
			!!proc.value.working_includes_outward_freight !== !!proc.value.fetched_includes_outward_freight)
);

const inputCls =
	"h-8 w-full rounded border-outline-gray-2 bg-surface-base px-2 text-sm tabular-nums focus:border-outline-gray-4 focus:ring-0 disabled:bg-surface-gray-1 disabled:text-ink-gray-5";
</script>

<template>
	<div class="flex flex-col divide-y divide-outline-gray-2 rounded-lg border border-outline-gray-2">
		<!-- Terms -->
		<details open class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				{{ __("Price terms") }}
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<div class="mt-3 grid grid-cols-2 gap-3 text-sm">
				<label class="col-span-2 sm:col-span-1">
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Margin") }}</span>
					<select :value="p.margin_type" :disabled="!editable" :class="inputCls" @change="param('margin_type', $event.target.value)">
						<option v-for="t in MARGIN_TYPES" :key="t" :value="t">{{ t ? __(t) : __("No margin") }}</option>
					</select>
				</label>
				<label class="col-span-2 sm:col-span-1">
					<span class="mb-1 block text-xs text-ink-gray-5">{{ p.margin_type?.startsWith("%") ? __("Margin %") : __("Margin ₹") }}</span>
					<input type="number" step="0.01" :value="p.margin_rate" :disabled="!editable || !p.margin_type" :class="inputCls" @change="param('margin_rate', num($event.target.value))" />
				</label>
				<p v-if="p.margin_from_customer_product" class="col-span-2 -mt-1 text-xs text-ink-gray-4">
					{{ __("From the customer product. Change it here to use a different margin for this costing.") }}
				</p>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Customer credit (days)") }}</span>
					<input type="number" :value="p.credit_days" :disabled="!editable || p.credit_days_from_customer_product" :class="inputCls" @change="param('credit_days', num($event.target.value))" />
					<span v-if="p.credit_days_from_customer_product" class="mt-0.5 block text-xs text-ink-gray-4">{{ __("From the customer product") }}</span>
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Credit cost (% a year)") }}</span>
					<input type="number" step="0.1" :value="p.customer_credit_rate_pct" :disabled="!editable" :class="[inputCls, differs(p.customer_credit_rate_pct, p.fetched_customer_credit_rate_pct) ? 'bg-surface-amber-2' : '']" @change="param('customer_credit_rate_pct', num($event.target.value))" />
					<span class="mt-0.5 block text-xs text-ink-gray-4">{{ __("First 30 days free") }}</span>
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Solids %") }}</span>
					<input type="number" step="0.1" :value="p.solids_content_pct" :disabled="!editable" :class="inputCls" @change="param('solids_content_pct', num($event.target.value))" />
				</label>
			</div>
			<div v-if="cp?.commissions?.length" class="mt-3 text-xs text-ink-gray-6">
				<span class="text-ink-gray-5">{{ __("Commission (from the customer product)") }}:</span>
				<span v-for="c in cp.commissions" :key="c.description" class="ml-2 font-medium">{{ c.description || c.commission_type }} {{ c.rate }}{{ c.commission_type.startsWith("%") ? "%" : "/kg" }}</span>
			</div>
		</details>

		<!-- Processing -->
		<details open class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				<span class="flex items-center gap-2">
					{{ __("Processing") }} <span class="text-sm font-normal text-ink-gray-5">· {{ ws.header.processor }}</span>
					<Badge v-if="procOverridden" theme="amber" size="sm" :label="__('Changed')" />
				</span>
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<p v-if="!proc" class="mt-2 text-sm text-ink-red-7">{{ __("No processing charge for this processor and product. Add one on the Processor.") }}</p>
			<div v-else class="mt-3 grid grid-cols-2 gap-3 text-sm">
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Charge per kg of solids") }}</span>
					<input type="number" step="0.01" :value="proc.working_charge_per_kg" :disabled="!editable" :class="[inputCls, differs(proc.working_charge_per_kg, proc.fetched_charge_per_kg) ? 'bg-surface-amber-2' : '']" @change="emit('change', { processing: { working_charge_per_kg: num($event.target.value) } })" />
					<span class="mt-0.5 block text-xs text-ink-gray-4">{{ __("Rate card {0}", [money(proc.fetched_charge_per_kg)]) }}</span>
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Outward freight per kg") }}</span>
					<input type="number" step="0.01" :value="proc.working_freight_per_unit" :disabled="!editable || !!proc.working_includes_outward_freight" :class="inputCls" @change="emit('change', { processing: { working_freight_per_unit: num($event.target.value) } })" />
				</label>
				<label class="col-span-2 flex items-center gap-2 text-sm text-ink-gray-7">
					<input type="checkbox" :checked="!!proc.working_includes_outward_freight" :disabled="!editable" @change="emit('change', { processing: { working_includes_outward_freight: $event.target.checked ? 1 : 0 } })" />
					{{ __("The processing charge includes outward freight") }}
				</label>
				<div v-if="procOverridden && editable" class="col-span-2">
					<Button size="sm" variant="ghost" icon-left="lucide-undo-2" :label="__('Back to the rate card')" @click="emit('change', { processing: { revert: true } })" />
				</div>
			</div>
		</details>

		<!-- Packaging -->
		<details v-if="ws.packaging_lines.length" open class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				{{ __("Packaging") }}
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<div v-for="pk in ws.packaging_lines" :key="pk.name" class="mt-3 grid grid-cols-2 items-end gap-3 text-sm">
				<div class="col-span-2 flex items-center justify-between">
					<span class="font-medium text-ink-gray-8">{{ pk.packaging_material }} <span class="font-normal text-ink-gray-5">· {{ __("{0} kg fill", [pk.fill_quantity_kg]) }}</span></span>
					<StatusBadge :status="pk.rate_freshness || 'Missing'" />
				</div>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Cost per package") }}</span>
					<input type="number" step="0.01" :value="pk.working_rate_per_unit" :disabled="!editable" :class="[inputCls, differs(pk.working_rate_per_unit, pk.fetched_rate_per_unit) ? 'bg-surface-amber-2' : '']" @change="emit('change', { packaging: [{ name: pk.name, working_rate_per_unit: num($event.target.value) }] })" />
				</label>
				<div class="pb-1.5 text-right text-ink-gray-7">
					= <span class="font-semibold tabular-nums">{{ money(pk.packaging_cost_per_kg) }}</span>/kg
					<button v-if="editable && differs(pk.working_rate_per_unit, pk.fetched_rate_per_unit)" type="button" class="ml-2 text-xs underline" @click="emit('change', { packaging: [{ name: pk.name, revert: true }] })">{{ __("undo") }}</button>
				</div>
			</div>
		</details>

		<!-- Delivery -->
		<details v-if="ws.delivery_lines.length" open class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				{{ __("Delivery freight") }}
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<div v-for="d in ws.delivery_lines" :key="d.name" class="mt-3 grid grid-cols-2 items-end gap-3 text-sm">
				<div class="col-span-2 flex items-center justify-between gap-2">
					<span class="font-medium text-ink-gray-8">
						{{ d.source_city || "?" }} → {{ d.destination_city || d.destination_country || "?" }}
						<span class="font-normal text-ink-gray-5">· {{ d.transport_mode }}{{ d.incoterms ? ` · ${d.incoterms}` : "" }}</span>
					</span>
					<StatusBadge :status="d.rate_freshness || 'Missing'" />
				</div>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Freight per kg") }}</span>
					<input type="number" step="0.01" :value="d.working_freight_per_kg" :disabled="!editable" :class="[inputCls, differs(d.working_freight_per_kg, d.fetched_freight_per_kg) ? 'bg-surface-amber-2' : '']" @change="emit('change', { delivery: [{ name: d.name, working_freight_per_kg: num($event.target.value) }] })" />
				</label>
				<div class="pb-0.5 text-right">
					<Button v-if="canAddFreight && d.rate_freshness !== 'Current'" size="sm" icon-left="lucide-plus" :label="__('Add freight rate')" @click="emit('add-freight', d)" />
					<button v-else-if="editable && differs(d.working_freight_per_kg, d.fetched_freight_per_kg)" type="button" class="text-xs underline" @click="emit('change', { delivery: [{ name: d.name, revert: true }] })">{{ __("undo") }}</button>
				</div>
			</div>
		</details>

		<!-- Additional charges -->
		<details :open="charges.length > 0" class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				<span>{{ __("Additional charges") }} <span class="text-sm font-normal text-ink-gray-5">· {{ charges.length }}</span></span>
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<div class="mt-3 flex flex-col gap-2 text-sm">
				<div v-for="(c, i) in charges" :key="i" class="grid grid-cols-12 items-center gap-2">
					<input v-model="c.description" :disabled="!editable" :class="[inputCls, 'col-span-5']" :placeholder="__('e.g. Testing, Inspection')" @change="sendCharges" />
					<select v-model="c.basis" :disabled="!editable" :class="[inputCls, 'col-span-4']" @change="sendCharges">
						<option v-for="b in BASES" :key="b" :value="b">{{ __(b) }}</option>
					</select>
					<input v-model.number="c.rate" type="number" step="0.01" :disabled="!editable" :class="[inputCls, 'col-span-2']" @change="sendCharges" />
					<button v-if="editable" type="button" class="lucide-x col-span-1 size-4 justify-self-center text-ink-gray-5 hover:text-ink-red-7" :aria-label="__('Remove')" @click="removeCharge(i)" />
				</div>
				<Button v-if="editable" class="self-start" size="sm" variant="ghost" icon-left="lucide-plus" :label="__('Add charge')" @click="addCharge" />
			</div>
		</details>

		<!-- Scrap -->
		<details v-if="ws.scrap_lines.length" open class="group px-4 py-3">
			<summary class="flex cursor-pointer list-none items-center justify-between text-base font-semibold text-ink-gray-8">
				<span>{{ __("Scrap and by-products") }}</span>
				<span class="lucide-chevron-down size-4 text-ink-gray-5 transition-transform group-open:rotate-180" aria-hidden="true" />
			</summary>
			<p class="mt-1 text-xs text-ink-gray-5">{{ __("What a kg of scrap fetches. Negative if it costs money to dispose of.") }}</p>
			<div v-for="sl in ws.scrap_lines" :key="sl.item" class="mt-2 grid grid-cols-3 items-center gap-2 text-sm">
				<span class="col-span-2 truncate">{{ sl.label }}</span>
				<input type="number" step="0.01" :value="sl.rate_per_kg" :disabled="!editable" :class="inputCls" @change="emit('change', { scrap: [{ item: sl.item, rate_per_kg: num($event.target.value) }] })" />
			</div>
		</details>
	</div>
</template>
