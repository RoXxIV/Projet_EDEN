/* Tabula Rasa — interface : le fichier en grand, les mesures et l'historique à droite. */
Vue.createApp({
  data() { return { s: null, detail: null, freshFrom: Infinity, lastIt: null }; },
  computed: {
    lines() { return this.s && this.s.text ? this.s.text.split('\n') : []; },
    spark() {
      const v = this.s.sizes, max = Math.max(this.s.max_chars, ...v, 1);
      return v.map((y, i) => `${(i / (v.length - 1)) * 200},${40 - (y / max) * 38}`).join(' ');
    },
  },
  methods: {
    async get(url) { const r = await fetch(url, { cache: 'no-store' }); if (!r.ok) throw new Error(r.status); return r.json(); },
    async post(what) { await fetch('/api/' + what, { method: 'POST' }); this.poll(); },
    async reset() {
      if (!confirm("Réinitialiser l'expérience ? Le fichier repart vide ; l'expérience actuelle est rangée dans le dossier archives du monde.")) return;
      await this.post('reset');
    },
    preview(h) {
      if (h.action === 'WRITE' || h.action === 'REPLACE') return (h.content || '').replace(/\s+/g, ' ').slice(0, 70);
      if (h.action === 'DELETE') return `lignes ${h.start} à ${h.end}`;
      return h.outcome || '';
    },
    async open(n) { this.detail = await this.get('/api/iteration?n=' + n); },
    async poll() {
      try {
        const old = this.s;
        const s = await this.get('/api/state');
        if (old && s.iteration !== this.lastIt && s.last && s.last.action === 'WRITE') {
          // surligne les lignes ajoutées par la dernière écriture
          const before = (old.text || '').split('\n').length;
          this.freshFrom = !old.text ? 0 : (old.text.endsWith('\n') ? before - 1 : before);
        } else if (old && s.iteration !== this.lastIt) {
          this.freshFrom = Infinity;
        }
        this.lastIt = s.iteration;
        const page = this.$refs.page;
        const atBottom = !page || page.scrollHeight - page.scrollTop - page.clientHeight < 40;
        this.s = s;
        this.$nextTick(() => { const p = this.$refs.page; if (p && atBottom) p.scrollTop = p.scrollHeight; });
      } catch (e) { /* serveur arrêté : on réessaie */ }
    },
  },
  mounted() {
    this.poll();
    setInterval(this.poll, 1000);
    window.addEventListener('keydown', e => { if (e.key === 'Escape') this.detail = null; });
  },
}).mount('#app');
