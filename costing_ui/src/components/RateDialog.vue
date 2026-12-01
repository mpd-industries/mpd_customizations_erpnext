<script setup>
// Records a supplier's rate for one raw material without leaving the costing.
import { computed, reactive, ref, watch } from "vue";
import { Button, Dialog, ErrorMessage } from "frappe-ui";

import SupplierInput from "./SupplierInput.vue";
import { call } from "../api.js";
import { __, date, money } from "../format.js";

const open = defineModel("open", { type: Boolean, default: false });
const props = defineProps({
	item: { type: String, default: "" },
	label: { type: String, default: "" },
	city: { type: String, default: "" },
	uom: { type: String, default: "Kg" },
	lastPurchase: { type: Object, default: null },
	canSubmit: { type: Boolean, default: false },
});
const emit = defineEmits(["saved"]);

const form = reactive({ supplier: "", rate: null, credit_days: 30, valid_from: "", valid_to: "", notes: "", everyCity: false });
const saving = ref(false);
const error = ref(null);

function monthEnd() {
	const d = new Date();
	return new Date(d.getFullYear(), d.getMonth() + 1, 0).toISOString().slice(0, 10);
}

watch(open, (o) => {
	if (!o) return;
	error.value = null;
	Object.assign(form, {
		supplier: props.lastPurchase?.supplier_id || "",
		rate: null,
		credit_days: 30,
		valid_from: new Date().toISOString().slice(0, 10),
		valid_to: monthEnd(),
		notes: "",
		everyCity: !props.city,
	});
});

function useLastPurchase() {
	if (!props.lastPurchase) return;
	form.rate = Math.round(props.lastPurchase.rate * 100) / 100;
	form.supplier = props.lastPurchase.supplier_id || form.supplier;
	form.notes = __("From purchase invoice {0} of {1}", [props.lastPurchase.invoice, date(props.lastPurchase.date)]);
}

const valid = computed(() => form.supplier && form.rate > 0 && form.valid_from);

async function save() {
	saving.value = true;
	error.value = null;
	try {
		const res = await call("add_material_rate", {
			data: { item: props.item, ...form, city: form.everyCity ? null : props.city },
			submit: props.canSubmit ? 1 : 0,
		});
		open.value = false;
		emit("saved", res);
	} catch (e) {
		error.value = e?.message || String(e);
	} finally {
		saving.value = false;
	}
}

const cls = "h-8 w-full rounded border-outline-gray-2 bg-surface-base px-2 text-sm focus:border-outline-gray-4 focus:ring-0";
</script>

<template>
	<Dialog v-model:open="open" :title="__('Add a rate for {0}', [label || item])" size="lg">
		<div class="flex flex-col gap-3 text-sm">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<p class="text-ink-gray-5">{{ __("All-in delivered price, per {0}.", [uom]) }}</p>
				<div v-if="city" class="flex overflow-hidden rounded-md border border-outline-gray-2 text-xs">
					<button type="button" class="px-2 py-1" :class="!form.everyCity ? 'bg-surface-gray-3 font-medium' : ''" @click="form.everyCity = false">{{ __("Only {0}", [city]) }}</button>
					<button type="button" class="px-2 py-1" :class="form.everyCity ? 'bg-surface-gray-3 font-medium' : ''" @click="form.everyCity = true">{{ __("Every city") }}</button>
				</div>
			</div>
			<button
				v-if="lastPurchase"
				type="button"
				class="flex items-center justify-between rounded-md border border-dashed border-outline-gray-3 px-3 py-2 text-left hover:bg-surface-gray-1"
				@click="useLastPurchase"
			>
				<span>
					<span class="block font-medium text-ink-gray-8">{{ __("Use last purchase") }}</span>
					<span class="block text-xs text-ink-gray-5">{{ lastPurchase.supplier }} · {{ date(lastPurchase.date) }} · {{ lastPurchase.invoice }}</span>
				</span>
				<span class="font-semibold tabular-nums">{{ money(lastPurchase.rate) }}</span>
			</button>
			<label>
				<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Supplier") }}</span>
				<SupplierInput v-model="form.supplier" :input-class="cls" />
			</label>
			<div class="grid grid-cols-2 gap-3">
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Delivered rate (₹ per {0})", [uom]) }}</span>
					<input v-model.number="form.rate" type="number" step="0.01" :class="cls" />
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Supplier credit (days)") }}</span>
					<input v-model.number="form.credit_days" type="number" :class="cls" />
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Valid from") }}</span>
					<input v-model="form.valid_from" type="date" :class="cls" />
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Valid to") }}</span>
					<input v-model="form.valid_to" type="date" :class="cls" />
				</label>
			</div>
			<label>
				<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Notes") }}</span>
				<input v-model="form.notes" :class="cls" />
			</label>
			<p v-if="!canSubmit" class="rounded-md bg-surface-gray-2 px-3 py-2 text-xs text-ink-gray-6">
				{{ __("Saved as a draft for a Rate Manager to submit. The costing picks it up once it is submitted.") }}
			</p>
			<ErrorMessage :message="error" />
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button :label="__('Cancel')" @click="open = false" />
				<Button variant="solid" :disabled="!valid" :loading="saving" :label="canSubmit ? __('Save and use') : __('Save draft')" @click="save" />
			</div>
		</template>
	</Dialog>
</template>
