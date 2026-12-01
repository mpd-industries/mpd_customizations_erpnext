<script setup>
// "Cost a product…": search customer products and products with a BOM, pick one to start.
import { onBeforeUnmount, ref, watch } from "vue";
import { Badge } from "frappe-ui";

import { call } from "../api.js";
import { __ } from "../format.js";

const props = defineProps({
	autofocus: { type: Boolean, default: false },
	placeholder: { type: String, default: "" },
});
const emit = defineEmits(["pick"]);

const txt = ref("");
const results = ref([]);
const open = ref(false);
const loading = ref(false);
const active = ref(0);
let timer = null;
let seq = 0;

async function search() {
	const mine = ++seq;
	loading.value = true;
	try {
		const rows = await call("search_products", { txt: txt.value });
		if (mine === seq) {
			results.value = rows;
			active.value = Math.max(0, rows.findIndex((r) => r.can_cost));
		}
	} finally {
		if (mine === seq) loading.value = false;
	}
}

watch(txt, () => {
	clearTimeout(timer);
	open.value = true;
	timer = setTimeout(search, 200);
});
onBeforeUnmount(() => clearTimeout(timer));

// Focus (autofocus included) only preloads; the list opens on a click or on typing.
function focus() {
	if (!results.value.length) search();
}
function show() {
	open.value = true;
	if (!results.value.length) search();
}

function pick(row) {
	if (!row?.can_cost) return;
	open.value = false;
	emit("pick", row);
}

function key(e) {
	if (!open.value) {
		if (e.key === "ArrowDown") show();
		return;
	}
	if (e.key === "ArrowDown") {
		active.value = Math.min(results.value.length - 1, active.value + 1);
		e.preventDefault();
	} else if (e.key === "ArrowUp") {
		active.value = Math.max(0, active.value - 1);
		e.preventDefault();
	} else if (e.key === "Enter") {
		pick(results.value[active.value]);
	} else if (e.key === "Escape") {
		open.value = false;
	}
}

function blur() {
	// Let a click on a result land first.
	setTimeout(() => (open.value = false), 150);
}
</script>

<template>
	<div class="relative">
		<div
			class="flex items-center gap-2 rounded-lg border border-outline-gray-2 bg-surface-base px-3 shadow-sm focus-within:border-outline-gray-4"
		>
			<span class="lucide-search size-4 shrink-0 text-ink-gray-5" aria-hidden="true" />
			<input
				v-model="txt"
				:autofocus="autofocus"
				class="h-11 w-full border-0 bg-transparent p-0 text-base text-ink-gray-9 placeholder:text-ink-gray-4 focus:outline-none focus:ring-0"
				:placeholder="placeholder || __('Cost a product — search customer product, customer or product…')"
				role="combobox"
				:aria-expanded="open"
				@focus="focus"
				@click="show"
				@blur="blur"
				@keydown="key"
			/>
			<span v-if="loading" class="lucide-loader-circle size-4 animate-spin text-ink-gray-4" aria-hidden="true" />
		</div>
		<div
			v-if="open && (results.length || !loading)"
			class="absolute z-20 mt-1 max-h-96 w-full overflow-y-auto rounded-lg border border-outline-gray-2 bg-surface-base p-1 shadow-xl"
			role="listbox"
		>
			<p v-if="!results.length" class="px-3 py-2 text-sm text-ink-gray-5">{{ __("Nothing matches.") }}</p>
			<button
				v-for="(r, i) in results"
				:key="r.type + r.name"
				type="button"
				role="option"
				:aria-selected="i === active"
				class="flex w-full items-center gap-3 rounded-md px-3 py-2 text-left"
				:class="[i === active ? 'bg-surface-gray-2' : '', r.can_cost ? 'cursor-pointer' : 'cursor-not-allowed opacity-60']"
				@mouseenter="active = i"
				@mousedown.prevent="pick(r)"
			>
				<span
					class="size-4 shrink-0 text-ink-gray-5"
					:class="r.type === 'item' ? 'lucide-flask-conical' : 'lucide-building-2'"
					aria-hidden="true"
				/>
				<span class="min-w-0 flex-1">
					<span class="block truncate text-sm font-medium text-ink-gray-8">{{ r.title }}</span>
					<span class="block truncate text-xs text-ink-gray-5">{{ r.subtitle }} · {{ r.name }}</span>
				</span>
				<Badge v-if="!r.can_cost" theme="amber" size="sm" :label="__('Not approved')" />
			</button>
		</div>
	</div>
</template>
