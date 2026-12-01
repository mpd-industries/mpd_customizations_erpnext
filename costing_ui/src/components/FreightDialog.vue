<script setup>
// Records the freight for one delivery route of the costing.
import { reactive, ref, watch } from "vue";
import { Button, Dialog, ErrorMessage } from "frappe-ui";

import { call } from "../api.js";
import { __ } from "../format.js";

const open = defineModel("open", { type: Boolean, default: false });
const props = defineProps({
	costing: { type: String, required: true },
	line: { type: Object, default: null },
	canSubmit: { type: Boolean, default: false },
});
const emit = defineEmits(["saved"]);

const form = reactive({ freight_per_kg: null, valid_from: "", valid_to: "", notes: "" });
const saving = ref(false);
const error = ref(null);

watch(open, (o) => {
	if (!o) return;
	error.value = null;
	Object.assign(form, {
		freight_per_kg: props.line?.working_freight_per_kg || null,
		valid_from: new Date().toISOString().slice(0, 10),
		valid_to: "",
		notes: "",
	});
});

async function save() {
	saving.value = true;
	error.value = null;
	try {
		const res = await call("add_freight_rate", {
			name: props.costing,
			row: props.line.name,
			data: form,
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
	<Dialog v-model:open="open" :title="__('Add a freight rate')" size="md">
		<div v-if="line" class="flex flex-col gap-3 text-sm">
			<p class="text-ink-gray-6">
				{{ line.source_city }} → {{ line.destination_city || line.destination_country }} · {{ line.transport_mode }}{{ line.incoterms ? ` · ${line.incoterms}` : "" }}
			</p>
			<label>
				<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Freight (₹ per kg)") }}</span>
				<input v-model.number="form.freight_per_kg" type="number" step="0.01" :class="cls" />
			</label>
			<div class="grid grid-cols-2 gap-3">
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Valid from") }}</span>
					<input v-model="form.valid_from" type="date" :class="cls" />
				</label>
				<label>
					<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Valid to") }}</span>
					<input v-model="form.valid_to" type="date" :class="cls" :placeholder="__('End of quarter')" />
				</label>
			</div>
			<label>
				<span class="mb-1 block text-xs text-ink-gray-5">{{ __("Notes") }}</span>
				<input v-model="form.notes" :class="cls" />
			</label>
			<p v-if="!canSubmit" class="rounded-md bg-surface-gray-2 px-3 py-2 text-xs text-ink-gray-6">
				{{ __("Saved as a draft for a Rate Manager or Dispatch Manager to submit.") }}
			</p>
			<ErrorMessage :message="error" />
		</div>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button :label="__('Cancel')" @click="open = false" />
				<Button variant="solid" :disabled="!(form.freight_per_kg > 0)" :loading="saving" :label="canSubmit ? __('Save and use') : __('Save draft')" @click="save" />
			</div>
		</template>
	</Dialog>
</template>
