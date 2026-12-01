<script setup>
import { computed } from "vue";
import { Badge } from "frappe-ui";
import { __ } from "../format.js";

const props = defineProps({ status: { type: String, default: "" }, size: { type: String, default: "sm" } });

const THEMES = {
	Draft: "gray",
	"Ready for Working": "amber",
	"Ready to Quote": "blue",
	"Pending Approval": "violet",
	Approved: "green",
	Submitted: "green",
	Rejected: "red",
	Cancelled: "gray",
	Current: "green",
	Expiring: "amber",
	Expired: "amber",
	Missing: "red",
	"Indicative — Rates Missing": "red",
	"Indicative — Rates Expired": "amber",
	"Excluded — Too Expensive": "gray",
};
const LABELS = {
	"Ready for Working": __("Needs work"),
	"Indicative — Rates Missing": __("Rates missing"),
	"Indicative — Rates Expired": __("Rates expired"),
	"Excluded — Too Expensive": __("Too expensive"),
};
const theme = computed(() => THEMES[props.status] || "gray");
const label = computed(() => LABELS[props.status] || __(props.status || "Draft"));
</script>

<template>
	<Badge :theme="theme" :size="size" variant="subtle" :label="label" />
</template>
