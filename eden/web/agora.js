/* Agora — interface : 3 habitants à gauche, 3 à droite, l'espace commun au centre. */
const COLORS = ['#7fc8f8', '#f4a261', '#9ad28a', '#e9a0d0', '#f2d06b', '#b3a4f0', '#6fd3c1', '#f28482', '#c0c0c0', '#a8dadc', '#ffb4a2', '#cdb4db'];

const AgentCard = {
  props: ['a', 's', 'show', 'sel'],
  emits: ['pick'],
  computed: {
    col() { return COLORS[(parseInt(this.a.id.slice(1), 10) - 1) % COLORS.length]; },
    thinking() { return this.s.status.thinking === this.a.id; },
    fresh() { return x => x && this.s.round - 1 - x.round <= 1; },
  },
  template: `
  <div class="agent" :class="{ sel, thinking }" :style="{ borderLeftColor: col }" @click="$emit('pick', a.id)">
    <div class="name"><b :style="{ color: col }">{{ a.name }}</b> <span class="traits">{{ a.traits }}</span>
      <span class="busy" v-if="thinking">réfléchit…</span></div>
    <div class="say" v-if="a.last_say" :class="{ old: !fresh(a.last_say) }">
      <span class="to" v-if="a.last_say.to">→ {{ a.last_say.to }} (privé)</span>
      « {{ a.last_say.text }} » <span class="when">{{ a.last_say.t }}</span>
    </div>
    <div class="thought" v-if="show && a.last_thought" :class="{ old: !fresh(a.last_thought) }">
      {{ a.name }} pense : {{ a.last_thought.text }}
    </div>
    <div class="act" v-if="a.last_act">{{ a.last_act.txt }} → {{ a.last_act.res }}</div>
    <div class="stats">{{ a.turns }} actions · {{ a.memories }} souvenirs · {{ a.notes }} notes<span v-if="a.projects.length"> · projets : {{ a.projects.join(', ') }}</span></div>
  </div>`,
};

const app = Vue.createApp({
  components: { AgentCard },
  data() {
    return {
      s: null, events: [], lastEvent: 0, tab: 'salle', sel: null, detail: null, book: null,
      showThoughts: localStorage.getItem('agora.thoughts') !== '0',
    };
  },
  computed: {
    half() { return this.s ? Math.ceil(this.s.agents.length / 2) : 0; },
    left() { return this.s ? this.s.agents.slice(0, this.half) : []; },
    right() { return this.s ? this.s.agents.slice(this.half) : []; },
    memEvery() { return this.s ? this.s.mem_every : 8; },
    tabs() {
      const s = this.s || { room: [], board: [], projects: [], library: [], dms: [] };
      return [
        { id: 'salle', label: 'Salle commune', count: s.room.length },
        { id: 'tableau', label: 'Tableau', count: s.board.length },
        { id: 'projets', label: 'Projets', count: s.projects.length },
        { id: 'biblio', label: 'Bibliothèque', count: s.library.length },
        { id: 'prives', label: 'Messages privés', count: s.dms.length },
        { id: 'journal', label: 'Journal' },
        { id: 'regles', label: 'Règles' },
      ];
    },
  },
  watch: {
    showThoughts(v) { localStorage.setItem('agora.thoughts', v ? '1' : '0'); },
  },
  methods: {
    color(id) { return COLORS[(parseInt(String(id).slice(1), 10) - 1) % COLORS.length]; },
    async get(url) { const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(r.status); return r.json(); },
    async post(what) { await fetch('/api/' + what, { method: 'POST' }); this.poll(); },
    async poll() {
      try {
        const room = this.$refs.room;
        const atBottom = !room || room.scrollHeight - room.scrollTop - room.clientHeight < 40;
        this.s = await this.get('/api/state');
        const ev = await this.get('/api/events?after=' + this.lastEvent);
        if (ev.length) { this.events = this.events.concat(ev).slice(-600); this.lastEvent = ev[ev.length - 1].id; }
        if (this.detail) this.detail = await this.get('/api/agent?id=' + this.detail.id);
        this.$nextTick(() => { const r = this.$refs.room; if (r && atBottom) r.scrollTop = r.scrollHeight; });
      } catch (e) { /* serveur arrêté : on réessaie */ }
    },
    async pick(id) { this.sel = id; this.detail = await this.get('/api/agent?id=' + id); },
    async openBook(id) { this.book = await this.get('/api/book?id=' + id); },
  },
  mounted() {
    this.poll();
    setInterval(this.poll, 1500);
    window.addEventListener('keydown', e => { if (e.key === 'Escape') this.detail = null; });
  },
});
app.mount('#app');
