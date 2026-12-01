<script setup>
// A tiny inline trend: an SVG is far lighter than a chart per table row.
// For a cost, up is bad: rising prices draw red, falling ones green.
import { computed } from "vue";

const props = defineProps({
	values: { type: Array, default: () => [] },
	width: { type: Number, default: 88 },
	height: { type: Number, default: 24 },
});

const shape = computed(() => {
	const pts = props.values.map((v, i) => [i, v]).filter(([, v]) => v !== null && v !== undefined);
	if (pts.length < 2) return null;
	const ys = pts.map(([, v]) => v);
	const min = Math.min(...ys);
	const max = Math.max(...ys);
	const span = max - min || 1;
	const n = props.values.length - 1 || 1;
	const pad = 2;
	const xy = pts.map(([i, v]) => [
		pad + (i / n) * (props.width - pad * 2),
		pad + (1 - (v - min) / span) * (props.height - pad * 2),
	]);
	const first = ys[0];
	const last = ys[ys.length - 1];
	return {
		path: xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" "),
		end: xy[xy.length - 1],
		trend: last > first * 1.005 ? "up" : last < first * 0.995 ? "down" : "flat",
	};
});
</script>

<template>
	<svg
		v-if="shape"
		:width="width"
		:height="height"
		:viewBox="`0 0 ${width} ${height}`"
		class="block overflow-visible"
		:class="{
			'text-ink-red-5': shape.trend === 'up',
			'text-ink-green-5': shape.trend === 'down',
			'text-ink-gray-5': shape.trend === 'flat',
		}"
		aria-hidden="true"
	>
		<path
			:d="shape.path"
			fill="none"
			stroke-width="1.5"
			stroke-linejoin="round"
			stroke-linecap="round"
			style="stroke: currentColor"
		/>
		<circle :cx="shape.end[0]" :cy="shape.end[1]" r="2" style="fill: currentColor" />
	</svg>
	<span v-else class="text-xs text-ink-gray-4">—</span>
</template>
