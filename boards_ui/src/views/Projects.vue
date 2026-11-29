<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { call } from '../api.js'
import UserPicker from '../components/UserPicker.vue'

const router = useRouter()

const projects = ref([])
const loading = ref(true)
const error = ref('')
const q = ref('')

const filtered = computed(() => {
  const term = q.value.trim().toLowerCase()
  if (!term) return projects.value
  return projects.value.filter(
    (p) => p.name.toLowerCase().includes(term) || (p.project_name || '').toLowerCase().includes(term),
  )
})

onMounted(async () => {
  try {
    projects.value = await call('list_projects')
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="mx-auto max-w-5xl px-6 py-8">
    <div class="mb-6 flex items-center justify-between gap-4">
      <h1 class="text-2xl font-semibold text-gray-900">Projects</h1>
      <a href="/desk" target="_top" class="text-sm text-gray-500 hover:text-gray-800">Back to desk</a>
    </div>
    <div class="mb-6 rounded-xl border border-gray-200 bg-white p-4">
      <div class="mb-2 text-sm font-medium text-gray-700">Tasks for a person</div>
      <UserPicker placeholder="Who is in front of you?" @pick="(u) => router.push({ name: 'person', params: { user: u.name } })" />
      <p class="mt-1.5 text-xs text-gray-400">See and reassign everything they have, across all projects.</p>
    </div>
    <input
      v-model="q"
      autofocus
      placeholder="Find a project…"
      class="mb-6 w-full rounded-lg border border-gray-300 bg-white px-4 py-3 text-base focus:border-gray-500 focus:outline-none"
    />
    <p v-if="loading" class="text-gray-500">Loading…</p>
    <p v-else-if="error" class="text-red-600">{{ error }}</p>
    <p v-else-if="!filtered.length" class="text-gray-500">No open projects.</p>
    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <router-link
        v-for="p in filtered"
        :key="p.name"
        :to="{ name: 'board', params: { project: p.name } }"
        class="rounded-xl border border-gray-200 bg-white p-4 transition hover:border-gray-400 hover:shadow-sm"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="font-medium text-gray-900">{{ p.project_name || p.name }}</div>
          <span
            v-if="p.live_meeting"
            class="flex shrink-0 items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700"
          >
            <span class="h-1.5 w-1.5 animate-pulse rounded-full bg-red-600"></span> Live
          </span>
        </div>
        <div class="mt-1 text-xs text-gray-500">{{ p.name }}</div>
        <div class="mt-3 flex items-center gap-2 text-sm text-gray-600">
          {{ p.open_tasks }} open task{{ p.open_tasks === 1 ? '' : 's' }}
          <span v-if="p.overdue_tasks" class="rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700">
            {{ p.overdue_tasks }} overdue
          </span>
        </div>
      </router-link>
    </div>
  </div>
</template>
