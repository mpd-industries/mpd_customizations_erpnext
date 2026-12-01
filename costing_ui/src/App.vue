<script setup>
import { computed, watch } from "vue";

import Home from "./pages/Home.vue";
import NewCosting from "./pages/NewCosting.vue";
import Worksheet from "./pages/Worksheet.vue";
import RmExplorer from "./pages/RmExplorer.vue";
import RmDetail from "./pages/RmDetail.vue";
import RmcPriceList from "./pages/RmcPriceList.vue";
import { __ } from "./format.js";

// Desk passes the URL below /app/costing as `route`, and the query string as `query`.
const props = defineProps({
	route: { type: Array, default: () => [] },
	query: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["title", "actions"]);

const page = computed(() => {
	const [first, second] = props.route.map((p) => decodeURIComponent(p));
	if (!first) return { is: Home, title: __("Costing") };
	if (first === "new") return { is: NewCosting, title: __("New Costing"), props: { query: props.query } };
	if (first === "rm" && second) return { is: RmDetail, title: __("Raw Material"), props: { item: second } };
	if (first === "rm") return { is: RmExplorer, title: __("Raw Materials") };
	if (first === "rmc") return { is: RmcPriceList, title: __("RMC Price List") };
	return { is: Worksheet, title: first, props: { name: first } };
});

const menu = [
	{ label: __("Material Rates"), onClick: () => window.frappe.set_route("List", "Material Rate") },
	{ label: __("Freight Rates"), onClick: () => window.frappe.set_route("List", "Freight Rate") },
	{ label: __("Customer Products"), onClick: () => window.frappe.set_route("List", "Customer Product") },
	{ label: __("RMC Price List"), onClick: () => window.frappe.set_route("costing", "rmc") },
	{ label: __("Item Rate History"), onClick: () => window.frappe.set_route("query-report", "Item Rate History") },
	{ label: __("Costing Settings"), onClick: () => window.frappe.set_route("Form", "Costing Configuration") },
];

watch(
	page,
	(p) => {
		emit("title", p.title);
		emit("actions", menu);
	},
	{ immediate: true }
);

function setTitle(title) {
	emit("title", title);
}
</script>

<template>
	<div class="costing-root h-full overflow-y-auto bg-surface-base text-ink-gray-8">
		<component :is="page.is" v-bind="page.props" :key="route.join('/')" @title="setTitle" />
	</div>
</template>
