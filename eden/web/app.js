/* Interface observateur EDEN (Vue 3, sans build). */
const { createApp } = Vue;

const STATE_LABELS = {
  demarrage: 'Démarrage', en_cours: 'En cours', reflexion: 'Réflexion', pause: 'En pause',
  attente_ollama: 'Ollama indisponible', telechargement: 'Téléchargement du modèle', fin: 'Monde terminé', erreur: 'Erreur', chronique: 'Chronique en cours',
};
const MINOR = new Set(['collecte', 'consommation', 'soin', 'impact', 'objet']);

createApp({
  data() {
    return {
      st: {}, view: null, perspective: '', autoView: Number(localStorage.getItem('eden.autoView')) || 1000,
      showThoughts: localStorage.getItem('eden.showThoughts') !== '0', showRules: false, sideText: true,
      selected: null, agent: null,
      events: [], lastId: 0, worldShown: null, fAgent: '', fType: '', hideMinor: true,
      tab: 'chronique', tabs: [
        { id: 'chronique', label: 'Chronique' }, { id: 'agent', label: 'Habitant' }, { id: 'genealogie', label: 'Généalogie' },
        { id: 'stats', label: 'Statistiques' }, { id: 'mondes', label: 'Parties et branches' },
        { id: 'regles', label: 'Règles' },
      ],
      genealogy: [], days: [], worlds: [], snapshots: [], chronicles: [],
    };
  },
  watch: {
    autoView(v) { localStorage.setItem('eden.autoView', String(v)); },
    showThoughts(v) { localStorage.setItem('eden.showThoughts', v ? '1' : '0'); this.redraw(); },
  },
  computed: {
    // Paroles (3 dernières, sur 1 h) et dernière pensée de chaque habitant, rangées du côté de la carte où il se trouve.
    talkSides() {
      const v = this.view, out = { left: [], right: [] };
      if (!v) return out;
      const old = x => x.step < v.step - 6;
      const agents = v.perspective ? v.agents.filter(a => a.id === v.perspective.id || (v.perspective.visible || []).includes(a.pos.join(','))) : v.agents;
      agents.forEach(a => {
        const speech = (v.speech || []).filter(s => s.agent === a.id).slice(-3).map(s => ({ ...s, old: old(s) }));
        const t = this.showThoughts ? (v.thoughts || []).find(x => x.agent === a.id) : null;
        if (!speech.length && !t) return;
        out[a.pos[0] < v.width / 2 ? 'left' : 'right'].push({ id: a.id, name: a.name, sex: a.sex, speech, thought: t ? { ...t, old: old(t) } : null });
      });
      return out;
    },
    mapRows() {
      const v = this.view; if (!v) return [];
      return Array.from({ length: v.height }, (_, y) => v.coords === 'lettres' ? y + 1 : y);
    },
    mapCols() {
      const v = this.view; if (!v) return [];
      return Array.from({ length: v.width }, (_, x) => v.coords === 'lettres' ? EdenRender.colName(x) : x);
    },
    w() { return this.st.world; },
    stateLabel() { const s = this.st.status; return s ? (STATE_LABELS[s.state] || s.state) : '…'; },
    livingAgents() { return this.w ? this.w.agents.filter(a => a.alive && !a.left) : []; },
    soonControl() { if (!this.w) return false; const [h] = this.w.time.split(':').map(Number); return h === 17; },
    types() { return [...new Set(this.events.map(e => e.type))].sort(); },
    filteredEvents() {
      return this.events.filter(e => (!this.fAgent || e.agent === this.fAgent) && (!this.fType || e.type === this.fType)
        && (!this.hideMinor || this.fType || !MINOR.has(e.type))).slice(-400);
    },
    genGroups() {
      const g = {};
      this.genealogy.forEach(p => { (g[p.generation] = g[p.generation] || []).push(p); });
      return Object.keys(g).sort((a, b) => a - b).map(k => ({ gen: k, people: g[k] }));
    },
  },
  methods: {
    async api(path, opts) { const r = await fetch(path, opts); return r.ok ? r.json() : null; },
    async poll() {
      try {
        const s = await this.api('/api/status');
        if (s) {
          this.st = s;
          if (s.world && this.worldShown !== s.world.id) { this.worldShown = s.world.id; this.events = []; this.lastId = 0; }
        }
        await this.pollEvents();
        if (this.selected && this.tab === 'agent') this.loadAgent();
      } catch (e) { this.st = { ...this.st, status: { state: 'erreur', message: 'Interface déconnectée : EDEN.exe est-il lancé ?' } }; }
    },
    async pollEvents() {
      if (!this.worldShown) return;
      const evs = await this.api(`/api/events?world=${this.worldShown}&after=${this.lastId}&limit=500`);
      if (evs && evs.length) {
        const log = this.$refs.log;
        const atBottom = log && log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
        this.events.push(...evs);
        if (this.events.length > 3000) this.events = this.events.slice(-2000);
        this.lastId = evs[evs.length - 1].id;
        if (atBottom) this.$nextTick(() => { log.scrollTop = log.scrollHeight; });
      }
    },
    async snap() {
      const v = await this.api('/api/view' + (this.perspective ? '?agent=' + this.perspective : ''));
      if (!v) return;
      this.view = v;
      this.redraw();
    },
    redraw() {
      if (!this.view) return;
      this.view.showThoughts = this.showThoughts;
      this.view.sideText = this.sideText;
      EdenRender.draw(this.$refs.cv.getContext('2d'), this.view);
      this.fitMap();
    },
    // La carte tient dans la hauteur de la fenêtre (sans défilement) ; ce qui est en dessous peut défiler.
    fitMap() {
      const cv = this.$refs.cv, frame = this.$refs.frame;
      if (!cv || !frame) return;
      const top = frame.getBoundingClientRect().top + window.scrollY;
      const availH = Math.max(220, window.innerHeight - top - 14 - 20);   // 20 px : lettres des colonnes
      const availW = Math.max(220, frame.parentElement.clientWidth - 24 - 26); // 26 px : numéros des lignes
      const w = Math.floor(Math.min(availW, availH * cv.width / cv.height));
      cv.style.width = w + 'px';
      // Colonnes de texte à gauche et à droite s'il reste au moins 110 px de chaque côté ; sinon, bulles sur la carte.
      const side = (availW - w) / 2 >= 110;
      if (side !== this.sideText) { this.sideText = side; this.$nextTick(() => this.redraw()); }
    },
    clickMap(ev) {
      if (!this.view) return;
      const r = this.$refs.cv.getBoundingClientRect();
      const sx = this.$refs.cv.width / r.width;
      const gx = Math.floor(((ev.clientX - r.left) * sx - EdenRender.M) / EdenRender.T);
      const gy = Math.floor(((ev.clientY - r.top) * sx - EdenRender.M) / EdenRender.T);
      const a = this.view.agents.find(a => a.pos[0] === gx && a.pos[1] === gy);
      if (a) { this.select(a.id); this.perspective = this.perspective === a.id ? '' : a.id; this.snap(); }
    },
    select(id) { this.selected = id; this.tab = 'agent'; this.loadAgent(); },
    async loadAgent() { if (this.selected) this.agent = await this.api('/api/agent?id=' + this.selected); },
    async loadTab() {
      if (this.tab === 'genealogie') this.genealogy = (await this.api('/api/genealogy')) || [];
      if (this.tab === 'stats') this.days = (await this.api('/api/days')) || [];
      if (this.tab === 'mondes') {
        this.worlds = (await this.api('/api/worlds')) || [];
        this.snapshots = ((await this.api('/api/snapshots')) || []).slice().reverse();
      }
      if (this.tab === 'chronique') this.chronicles = (await this.api('/api/chronicles')) || [];
      if (this.tab === 'agent') this.loadAgent();
    },
    nameOf(id) { const p = this.genealogy.find(x => x.id === id); return p ? p.name : id; },
    async ctl(cmd, extra) {
      await this.api('/api/control', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cmd, ...(extra || {}) }) });
      setTimeout(this.poll, 300);
    },
    async fork(s) {
      if (!confirm(`Créer une nouvelle branche depuis l'instantané #${s.id} (jour ${s.day}) ? Le monde actuel sera conservé, suspendu.`)) return;
      await this.ctl('fork', { snapshot: s.id });
      setTimeout(() => this.loadTab(), 800);
    },
    fmtK(n) { return n > 9999 ? (n / 1000).toFixed(1) + ' k' : n; },
    // Nom d'une case comme les habitants le lisent (C4, ou x,y dans l'ancien format).
    plateLabel(id) {
      const o = this.view && this.view.objects.find(o => o.id === id);
      return o ? this.cell(o.pos) : id.replace('plaque_', '');
    },
    cell(p) {
      if (!p) return '—';
      if (!(this.w && this.w.coords === 'lettres')) return p[0] + ',' + p[1];
      return EdenRender.colName(p[0]) + (p[1] + 1);
    },
    fmtDur(s) { if (s == null) return '—'; if (s < 60) return s.toFixed(0) + ' s'; if (s < 3600) return (s / 60).toFixed(1) + ' min'; return (s / 3600).toFixed(1) + ' h'; },
  },
  mounted() {
    window.addEventListener('keydown', e => { if (e.key === 'Escape') this.showRules = false; });
    if (location.hash === '#regles') this.showRules = true;
    this.fitMap();
    window.addEventListener('resize', () => this.fitMap());
    this.poll();
    setInterval(this.poll, 1000);
    // Actualisation de la vue : boucle à délai fixe, sans requêtes qui se chevauchent.
    const tick = async () => {
      if (this.autoView && !document.hidden) { try { await this.snap(); } catch (e) { /* serveur momentanément indisponible */ } }
      setTimeout(tick, this.autoView || 500);
    };
    setTimeout(tick, 1500);
    setInterval(() => { if (this.tab !== 'agent' && this.tab !== 'regles') this.loadTab(); }, 8000);
    setTimeout(() => this.snap(), 1200);
  },
}).mount('#app');
