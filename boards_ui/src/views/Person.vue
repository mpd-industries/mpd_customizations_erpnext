<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { call } from '../api.js'
import Kanban from '../components/Kanban.vue'
import TaskDrawer from '../components/TaskDrawer.vue'
import UserPicker from '../components/UserPicker.vue'

// Everything one person has on their plate, across every project.
const route = useRoute()
const router = useRouter()
const data = ref(null)
const error = ref('')
const drawer = ref(null) // task name open in the drawer
const projectFilter = ref('')

const user = computed(() => route.params.user)

const projects = computed(() => {
  if (!data.value) return []
  const counts = {}
  for (const t of data.value.tasks) if (t.status !== 'Completed') counts[t.project] = (counts[t.project] || 0) + 1
  return Object.entries(counts)
    .map(([name, n]) => ({ name, label: data.value.project_names[name] || name || 'No project', n }))
    .sort((a, b) => b.n - a.n)
})

const tasks = computed(() =>
  !data.value ? [] : projectFilter.value ? data.value.tasks.filter((t) => t.project === projectFilter.value) : data.value.tasks,
)
const openCount = computed(() => tasks.value.filter((t) => t.status !== 'Completed').length)
const overdueCount = computed(() => tasks.value.filter((t) => t.status === 'Overdue').length)

async function load() {
  try {
    data.value = await call('get_person_tasks', { user: user.value })
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

function onUpdated(row, names = {}) {
  Object.assign(data.value.user_names, names)
  const i = data.value.tasks.findIndex((t) => t.name === row.name)
  // If they were unassigned from it, it no longer belongs on their board.
  if (!row.assigned_to.includes(user.value)) {
    if (i >= 0) data.value.tasks.splice(i, 1)
  } else if (i >= 0) data.value.tasks[i] = row
}

onMounted(load)
watch(user, () => {
  projectFilter.value = ''
  load()
})
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex flex-wrap items-center gap-3 border-b border-gray-200 bg-white px-6 py-3">
      <button class="text-sm text-gray-500 hover:text-gray-800" @click="router.back()">← Back</button>
      <h1 class="text-lg font-semibold text-gray-900">{{ data?.person?.full_name || user }}</h1>
      <span class="text-sm text-gray-500">{{ openCount }} open</span>
      <span v-if="overdueCount" class="rounded-full bg-red-50 px-2.5 py-0.5 text-xs font-medium text-red-700">{{ overdueCount }} overdue</span>
      <div class="flex-1"></div>
      <div class="w-64">
        <UserPicker placeholder="Switch person…" @pick="(u) => router.push({ name: 'person', params: { user: u.name } })" />
      </div>
    </header>

    <div v-if="projects.length > 1" class="flex flex-wrap items-center gap-2 border-b border-gray-200 bg-white px-6 py-2.5">
      <span class="mr-1 text-xs text-gray-500">Project</span>
      <button
        class="rounded-full px-3 py-1 text-xs"
        :class="!projectFilter ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
        @click="projectFilter = ''"
      >
        All
      </button>
      <button
        v-for="p in projects"
        :key="p.name"
        class="rounded-full px-3 py-1 text-xs"
        :class="projectFilter === p.name ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
        @click="projectFilter = p.name"
      >
        {{ p.label }} <span class="opacity-60">{{ p.n }}</span>
      </button>
    </div>

    <p v-if="error" class="bg-red-50 px-6 py-2 text-sm text-red-700">{{ error }}</p>
    <p v-if="data && !data.tasks.length" class="px-6 py-8 text-sm text-gray-500">Nothing assigned to {{ data.person.full_name }}.</p>

    <div v-if="data && data.tasks.length" class="flex min-h-0 flex-1">
      <Kanban
        :columns="data.columns"
        :tasks="tasks"
        :user-names="data.user_names"
        :project-names="data.project_names"
        show-project
        @open="drawer = $event.name"
        @updated="onUpdated"
        @error="error = $event"
      />
    </div>

    <TaskDrawer
      v-if="drawer && data"
      :key="drawer"
      :name="drawer"
      :columns="data.columns"
      @close="drawer = null"
      @open="drawer = $event"
      @updated="onUpdated"
    />
  </div>
</template>
