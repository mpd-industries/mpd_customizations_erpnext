<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { call } from '../api.js'
import { formatDuration } from '../recorder.js'
import Kanban from '../components/Kanban.vue'
import MeetingPanel from '../components/MeetingPanel.vue'
import TaskDrawer from '../components/TaskDrawer.vue'
import TaskEditor from '../components/TaskEditor.vue'

const route = useRoute()
const router = useRouter()

const board = ref(null)
const error = ref('')
const starting = ref(false)
const drawer = ref(null) // task name open in the drawer
const editing = ref(null) // task, or 'new'

const project = computed(() => route.params.project)
const openMeeting = computed(() => route.query.meeting || null)

// People filter lives in the URL (?people=a@x,b@y) so it survives reloads and can be shared.
const selected = computed(() => (route.query.people ? String(route.query.people).split(',') : []))
const UNASSIGNED = '__none__'

function setPeople(users) {
  const query = { ...route.query }
  if (users.length) query.people = users.join(',')
  else delete query.people
  router.replace({ query })
}

function togglePerson(u) {
  setPeople(selected.value.includes(u) ? selected.value.filter((x) => x !== u) : [...selected.value, u])
}

const people = computed(() => {
  if (!board.value) return []
  const counts = {}
  const overdue = {}
  let unassigned = 0
  for (const t of board.value.tasks) {
    if (t.status === 'Completed') continue
    if (!t.assigned_to.length) unassigned += 1
    for (const u of t.assigned_to) {
      counts[u] = (counts[u] || 0) + 1
      if (t.status === 'Overdue') overdue[u] = (overdue[u] || 0) + 1
    }
  }
  const list = Object.keys(counts)
    .map((u) => ({ user: u, name: board.value.user_names[u] || u, open: counts[u], overdue: overdue[u] || 0 }))
    .sort((a, b) => b.open - a.open)
  if (unassigned) list.push({ user: UNASSIGNED, name: 'Unassigned', open: unassigned, overdue: 0 })
  return list
})

const visibleTasks = computed(() => {
  if (!board.value) return []
  if (!selected.value.length) return board.value.tasks
  return board.value.tasks.filter((t) =>
    selected.value.some((u) => (u === UNASSIGNED ? !t.assigned_to.length : t.assigned_to.includes(u))),
  )
})

const overdueCount = computed(() => visibleTasks.value.filter((t) => t.status === 'Overdue').length)

const meetingChip = {
  Recording: 'bg-red-50 text-red-700',
  Transcribing: 'bg-amber-50 text-amber-700',
  Processing: 'bg-amber-50 text-amber-700',
  Completed: 'bg-green-50 text-green-700',
  Failed: 'bg-red-50 text-red-700',
}

async function load() {
  try {
    board.value = await call('get_board', { project: project.value })
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

function onUpdated(row, names = {}) {
  Object.assign(board.value.user_names, names)
  const i = board.value.tasks.findIndex((t) => t.name === row.name)
  if (i >= 0) board.value.tasks[i] = row
  else board.value.tasks.unshift(row)
}

function onSaved(row, names) {
  editing.value = null
  onUpdated(row, names)
}

async function startMeeting() {
  starting.value = true
  try {
    const m = await call('start_meeting', { project: project.value })
    router.push({ query: { ...route.query, meeting: m.name, record: '1' } })
    load()
  } catch (e) {
    error.value = e.message
  } finally {
    starting.value = false
  }
}

function openMeetingPanel(name) {
  router.push({ query: { ...route.query, meeting: name } })
}

function closePanel() {
  const query = { ...route.query }
  delete query.meeting
  delete query.record
  router.push({ query })
  load()
}

function fmtDate(d) {
  return d ? new Date(d).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : ''
}

onMounted(load)
watch(project, load)
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex flex-wrap items-center gap-3 border-b border-gray-200 bg-white px-6 py-3">
      <router-link to="/" class="text-sm text-gray-500 hover:text-gray-800">← Projects</router-link>
      <h1 class="text-lg font-semibold text-gray-900">{{ board?.project?.project_name || project }}</h1>
      <span v-if="overdueCount" class="rounded-full bg-red-50 px-2.5 py-0.5 text-xs font-medium text-red-700">
        {{ overdueCount }} overdue
      </span>
      <a :href="`/desk/project/${encodeURIComponent(project)}`" target="_top" class="text-xs text-gray-400 hover:text-gray-700">open in desk</a>
      <div class="flex-1"></div>
      <button class="rounded-full border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50" @click="editing = 'new'">
        + Task
      </button>
      <button
        v-if="board?.can_record"
        class="flex items-center gap-2 rounded-full bg-gray-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-gray-700 disabled:opacity-50"
        :disabled="starting"
        @click="startMeeting"
      >
        <span class="h-2.5 w-2.5 rounded-full bg-red-500"></span>
        {{ starting ? 'Starting…' : 'Start meeting' }}
      </button>
    </header>

    <!-- Who's in front of me: filter the board to one or more people -->
    <div v-if="people.length" class="flex flex-wrap items-center gap-2 border-b border-gray-200 bg-white px-6 py-2.5">
      <span class="mr-1 text-xs text-gray-500">Show tasks for</span>
      <button
        class="rounded-full px-3 py-1 text-xs"
        :class="!selected.length ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
        @click="setPeople([])"
      >
        Everyone
      </button>
      <button
        v-for="p in people"
        :key="p.user"
        class="flex items-center gap-1.5 rounded-full px-3 py-1 text-xs"
        :class="selected.includes(p.user) ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
        @click="togglePerson(p.user)"
      >
        {{ p.name }}
        <span class="opacity-60">{{ p.open }}</span>
        <span v-if="p.overdue" class="rounded-full bg-red-500 px-1.5 text-[10px] font-medium text-white">{{ p.overdue }}</span>
      </button>
      <router-link
        v-if="selected.length === 1 && selected[0] !== UNASSIGNED"
        :to="{ name: 'person', params: { user: selected[0] } }"
        class="ml-2 text-xs text-gray-500 underline hover:text-gray-900"
      >
        all their projects →
      </router-link>
    </div>

    <p v-if="error" class="bg-red-50 px-6 py-2 text-sm text-red-700">{{ error }}</p>

    <div class="flex min-h-0 flex-1">
      <Kanban
        v-if="board"
        :columns="board.columns"
        :tasks="visibleTasks"
        :user-names="board.user_names"
        can-add
        @open="drawer = $event.name"
        @add="editing = 'new'"
        @updated="onUpdated"
        @error="error = $event"
      />

      <aside class="hidden w-72 shrink-0 flex-col border-l border-gray-200 bg-white lg:flex">
        <div class="px-4 py-3 text-sm font-medium text-gray-700">Meetings</div>
        <div class="flex-1 overflow-y-auto">
          <p v-if="board && !board.meetings.length" class="px-4 text-sm text-gray-500">
            No meetings yet. Press <b>Start meeting</b> to record one.
          </p>
          <button
            v-for="m in board?.meetings || []"
            :key="m.name"
            class="block w-full border-t border-gray-100 px-4 py-3 text-left hover:bg-gray-50"
            :class="openMeeting === m.name ? 'bg-gray-50' : ''"
            @click="openMeetingPanel(m.name)"
          >
            <div class="truncate text-sm text-gray-900">{{ m.title }}</div>
            <div class="mt-1 flex items-center gap-2 text-xs text-gray-500">
              <span>{{ fmtDate(m.meeting_date) }}</span>
              <span v-if="m.duration_seconds">· {{ formatDuration(m.duration_seconds) }}</span>
              <span class="flex-1"></span>
              <span class="rounded-full px-2 py-0.5" :class="meetingChip[m.status] || 'bg-gray-100 text-gray-600'">{{ m.status }}</span>
            </div>
          </button>
        </div>
      </aside>
    </div>

    <TaskEditor
      v-if="editing && board"
      key="new"
      :task="null"
      :project="project"
      :columns="board.columns"
      :user-names="board.user_names"
      :default-assignees="selected.filter((u) => u !== UNASSIGNED)"
      @close="editing = null"
      @saved="onSaved"
    />

    <TaskDrawer
      v-if="drawer && board"
      :key="drawer"
      :name="drawer"
      :columns="board.columns"
      @close="drawer = null"
      @open="drawer = $event"
      @updated="onUpdated"
    />

    <MeetingPanel
      v-if="openMeeting"
      :key="openMeeting"
      :name="openMeeting"
      :autostart="route.query.record === '1'"
      @close="closePanel"
      @changed="load"
      @show-people="setPeople"
    />
  </div>
</template>
