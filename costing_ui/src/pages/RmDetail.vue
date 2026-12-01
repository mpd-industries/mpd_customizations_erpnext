<script setup>
import { ref } from "vue";
import { Button, TabButtons } from "frappe-ui";

import RmInsight from "../components/RmInsight.vue";
import { go, openDoc } from "../api.js";
import { __ } from "../format.js";

const props = defineProps({ item: { type: String, required: true } });
const emit = defineEmits(["title"]);

const months = ref(24);
const ranges = [
	{ value: 6, label: __("6 months") },
	{ value: 12, label: __("1 year") },
	{ value: 24, label: __("2 years") },
];
const label = ref(props.item);

function loaded(data) {
	label.value = data.summary?.label || props.item;
	emit("title", label.value);
}
</script>

<template>
	<div class="mx-auto max-w-6xl px-5 py-6 sm:px-8">
		<button type="button" class="mb-3 inline-flex items-center gap-1 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="go('rm')">
			<span class="lucide-arrow-left size-4" aria-hidden="true" /> {{ __("Raw materials") }}
		</button>
		<header class="mb-5 flex flex-wrap items-start justify-between gap-3">
			<div class="min-w-0">
				<h1 class="text-2xl font-semibold text-ink-gray-9">{{ label }}</h1>
				<p class="text-sm text-ink-gray-5">{{ item }}</p>
			</div>
			<div class="flex items-center gap-2">
				<TabButtons v-model="months" :options="ranges" size="sm" />
				<Button icon-left="lucide-external-link" :label="__('Item')" @click="openDoc('Item', item)" />
			</div>
		</header>
		<RmInsight :item="item" :months="months" @loaded="loaded" />
	</div>
</template>
