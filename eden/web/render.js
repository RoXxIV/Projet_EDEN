/* Rendu pixel art procédural d'une vue figée du monde (aucun asset externe). */
(function () {
  const T = 32, M = 0;   // la carte occupe tout le canevas ; les coordonnées sont dessinées autour, en HTML
  function colName(x) { let s = ''; x += 1; while (x) { const r = (x - 1) % 26; s = String.fromCharCode(65 + r) + s; x = Math.floor((x - 1) / 26); } return s; }

  function hash(x, y, s) {
    let h = (x * 374761393 + y * 668265263 + (s || 0) * 2147483647) | 0;
    h = (h ^ (h >>> 13)) * 1274126177;
    return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
  }
  function px(ctx, x, y, w, h, c) { ctx.fillStyle = c; ctx.fillRect(x, y, w, h); }

  function grass(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x, y, T, T, (gx + gy) % 2 ? '#4f8a35' : '#538f38');
    for (let i = 0; i < 10; i++) {
      const r = hash(gx, gy, i);
      const c = r < .5 ? '#5fa043' : '#447a2d';
      px(ctx, x + Math.floor(hash(gx, gy, i + 20) * 30), y + Math.floor(hash(gx, gy, i + 40) * 30), 2, 2, c);
    }
    if (hash(gx, gy, 99) > .93) {
      const fx = x + 6 + Math.floor(hash(gx, gy, 7) * 18), fy = y + 6 + Math.floor(hash(gx, gy, 8) * 18);
      px(ctx, fx, fy, 3, 3, hash(gx, gy, 9) > .5 ? '#f2e46b' : '#f08fb0');
      px(ctx, fx + 1, fy + 3, 1, 3, '#2f5e22');
    }
  }

  function wall(ctx, gx, gy, hits, max) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x, y, T, T, '#6d6f78');
    ctx.fillStyle = '#5a5c64';
    for (let r = 0; r < 4; r++) {
      const off = r % 2 ? 8 : 0;
      ctx.fillRect(x, y + r * 8 + 7, T, 1);
      for (let c = 0; c < 2; c++) ctx.fillRect(x + off + c * 16, y + r * 8, 1, 8);
    }
    px(ctx, x, y, T, 2, '#8a8c95');
    px(ctx, x, y + T - 2, T, 2, '#45474e');
    if (hits > 0) {
      ctx.strokeStyle = '#1d1e22'; ctx.lineWidth = 2; ctx.beginPath();
      const paths = [[[16, 2], [13, 10], [18, 16]], [[18, 16], [12, 24], [15, 30]], [[13, 10], [6, 14], [3, 20]], [[18, 16], [26, 19], [29, 26]]];
      for (let i = 0; i < Math.min(hits, paths.length); i++) {
        const p = paths[i]; ctx.moveTo(x + p[0][0], y + p[0][1]);
        for (let k = 1; k < p.length; k++) ctx.lineTo(x + p[k][0], y + p[k][1]);
      }
      ctx.stroke();
      ctx.fillStyle = '#ffd54a'; ctx.font = 'bold 10px Consolas'; ctx.fillText(hits + '/' + max, x + 2, y + 11);
    }
  }

  function rubble(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x, y, T, T, '#7b6a52');
    for (let i = 0; i < 7; i++) {
      px(ctx, x + Math.floor(hash(gx, gy, i) * 26), y + Math.floor(hash(gx, gy, i + 9) * 26), 5, 4, i % 2 ? '#8e9098' : '#5f6168');
    }
  }

  function house(ctx, gx, gy, roof) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x + 4, y + 14, 24, 16, '#d8c49a');
    px(ctx, x + 4, y + 28, 24, 2, '#9d8962');
    ctx.fillStyle = roof; ctx.beginPath(); ctx.moveTo(x + 1, y + 15); ctx.lineTo(x + 16, y + 2); ctx.lineTo(x + 31, y + 15); ctx.fill();
    ctx.fillStyle = 'rgba(0,0,0,.25)'; ctx.fillRect(x + 1, y + 14, 30, 2);
    px(ctx, x + 13, y + 20, 7, 10, '#6b4a2b');
    px(ctx, x + 6, y + 18, 5, 5, '#9fd3f0');
    px(ctx, x + 22, y + 18, 5, 5, '#9fd3f0');
  }

  function well(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    ctx.fillStyle = '#8a8c95'; ctx.beginPath(); ctx.arc(x + 16, y + 18, 12, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#2f7fc1'; ctx.beginPath(); ctx.arc(x + 16, y + 18, 8, 0, Math.PI * 2); ctx.fill();
    px(ctx, x + 11, y + 15, 5, 2, '#8fd0ff'); px(ctx, x + 17, y + 20, 4, 2, '#8fd0ff');
  }

  function garden(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x + 1, y + 1, 30, 30, '#6e4b2c');
    for (let r = 0; r < 3; r++) {
      px(ctx, x + 3, y + 5 + r * 9, 26, 3, '#5a3d23');
      for (let c = 0; c < 4; c++) {
        px(ctx, x + 4 + c * 7, y + 2 + r * 9, 4, 4, '#4fae3e');
        if ((r + c) % 2) px(ctx, x + 5 + c * 7, y + 6 + r * 9, 2, 2, '#e8892d');
      }
    }
  }

  function plate(ctx, gx, gy, lit, kind) {
    const x = M + gx * T, y = M + gy * T;
    if (lit) { ctx.fillStyle = kind === 'button' ? 'rgba(255,213,74,.35)' : 'rgba(110,230,255,.35)'; ctx.fillRect(x - 2, y - 2, T + 4, T + 4); }
    if (kind === 'button') {
      ctx.fillStyle = '#7d7f88'; ctx.beginPath(); ctx.arc(x + 16, y + 16, 11, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = lit ? '#ffd54a' : '#a3a5ad'; ctx.beginPath(); ctx.arc(x + 16, y + 16, 7, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#222'; ctx.font = 'bold 9px Consolas'; ctx.fillText('B', x + 13, y + 19);
    } else {
      px(ctx, x + 4, y + 4, 24, 24, '#8b8d96'); px(ctx, x + 6, y + 6, 20, 20, lit ? '#7fe7ff' : '#a7a9b1');
      ctx.strokeStyle = '#3b3d44'; ctx.lineWidth = 2; ctx.beginPath();
      ctx.moveTo(x + 16, y + 9); ctx.lineTo(x + 16, y + 23); ctx.moveTo(x + 10, y + 14); ctx.lineTo(x + 22, y + 14); ctx.stroke();
    }
  }

  function library(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x + 5, y + 8, 22, 20, '#7c5632'); px(ctx, x + 7, y + 11, 18, 14, '#3e2a18');
    const cols = ['#c0392b', '#2e86c1', '#f1c40f', '#27ae60'];
    for (let i = 0; i < 4; i++) px(ctx, x + 8 + i * 4, y + 13, 3, 11, cols[i]);
    px(ctx, x + 3, y + 5, 26, 4, '#5e3f22');
  }

  function arch(ctx, gx, gy, open) {
    const x = M + gx * T, y = M + gy * T;
    px(ctx, x, y, T, T, '#6d6f78');
    ctx.fillStyle = open ? '#fff3b0' : '#2a2b31'; ctx.beginPath();
    ctx.moveTo(x + 7, y + T); ctx.lineTo(x + 7, y + 13); ctx.arc(x + 16, y + 13, 9, Math.PI, 0); ctx.lineTo(x + 25, y + T); ctx.fill();
    ctx.strokeStyle = '#c9a54a'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x + 16, y + 13, 11, Math.PI, 0); ctx.stroke();
    if (open) { ctx.fillStyle = 'rgba(255,240,150,.35)'; ctx.fillRect(x - 6, y, T + 12, T + 8); }
  }

  function item(ctx, it, i) {
    const x = M + it.pos[0] * T + 4 + (i % 3) * 8, y = M + it.pos[1] * T + 20;
    if (it.kind === 'water') { px(ctx, x, y, 6, 7, '#4aa3e0'); px(ctx, x + 1, y - 2, 4, 2, '#8fd0ff'); }
    else if (it.kind === 'food') { px(ctx, x, y, 6, 6, '#e8892d'); px(ctx, x + 2, y - 2, 2, 2, '#4fae3e'); }
    else if (it.kind === 'pickaxe') { px(ctx, x, y + 4, 12, 2, '#7c5632'); px(ctx, x + 9, y, 3, 9, '#c0c3cc'); }
    else if (it.kind === 'basket') { px(ctx, x, y + 2, 10, 6, '#c89a52'); px(ctx, x + 2, y - 1, 6, 3, '#a87b3a'); }
    else if (it.kind === 'stone') {
      const cx = M + it.pos[0] * T + (it.carried ? 25 : 16), cy = M + it.pos[1] * T + (it.carried ? 24 : 17), r = it.carried ? 7 : 10;
      ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.beginPath(); ctx.ellipse(cx + 1, cy + r - 1, r, 3, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#8a8478'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#a9a396'; ctx.beginPath(); ctx.arc(cx - r / 3, cy - r / 3, r / 2.5, 0, Math.PI * 2); ctx.fill();
    }
  }

  function shut(ctx, gx, gy) {
    const x = M + gx * T, y = M + gy * T;
    ctx.fillStyle = 'rgba(70,70,78,.85)'; ctx.fillRect(x + 3, y + 3, T - 6, T - 6);
    ctx.strokeStyle = '#2a2b31'; ctx.lineWidth = 2;
    for (let i = 7; i < T - 3; i += 6) { ctx.beginPath(); ctx.moveTo(x + i, y + 4); ctx.lineTo(x + i, y + T - 4); ctx.stroke(); }
  }

  function person(ctx, a, idx) {
    const small = a.stage !== 'adulte';
    const x = M + a.pos[0] * T + 8 + (idx % 3) * 6 - 6, y = M + a.pos[1] * T + (small ? 12 : 6);
    const body = a.sex === 'F' ? '#d9576b' : '#4f7bd9';
    const s = small ? 0.65 : 1;
    ctx.fillStyle = 'rgba(0,0,0,.3)'; ctx.fillRect(x + 2, y + 24 * s, 14 * s, 3);
    px(ctx, x + 4 * s, y + 9 * s, 10 * s, 11 * s, body);
    px(ctx, x + 5 * s, y + 20 * s, 3 * s, 5 * s, '#3a2f2a'); px(ctx, x + 10 * s, y + 20 * s, 3 * s, 5 * s, '#3a2f2a');
    px(ctx, x + 5 * s, y + 1 * s, 8 * s, 8 * s, '#f1c9a5');
    px(ctx, x + 5 * s, y, 8 * s, 3 * s, a.sex === 'F' ? '#7a3b1f' : '#3d2a1a');
    if (a.sex === 'F') px(ctx, x + 3 * s, y + 1 * s, 3 * s, 9 * s, '#7a3b1f');
    px(ctx, x + 7 * s, y + 4 * s, 1, 1, '#222'); px(ctx, x + 10 * s, y + 4 * s, 1, 1, '#222');
  }

  function label(ctx, text, cx, y, bg, fg) {
    ctx.font = 'bold 11px Segoe UI, sans-serif';
    const w = ctx.measureText(text).width + 8;
    const x = Math.max(2, Math.min(ctx.canvas.width - w - 2, cx - w / 2));
    y = Math.max(12, y);
    ctx.fillStyle = bg; ctx.fillRect(x, y - 11, w, 14);
    ctx.fillStyle = fg; ctx.fillText(text, x + 4, y);
  }

  // Petit signe « il parle » (bulle crème) ou « il pense » (trois ronds violets) au coin de l'habitant.
  function marker(ctx, x, y, thought) {
    ctx.save();
    if (thought) {
      ctx.fillStyle = '#c7b8e8'; ctx.strokeStyle = 'rgba(30,20,50,.8)'; ctx.lineWidth = 1;
      [[0, 0, 4.5], [-6, 7, 2.6], [-9, 11, 1.6]].forEach(([dx, dy, r]) => {
        ctx.beginPath(); ctx.arc(x + dx, y + dy, r, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      });
    } else {
      ctx.fillStyle = '#fff6dc'; ctx.strokeStyle = 'rgba(40,30,10,.85)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.roundRect(x - 8, y - 6, 16, 11, 3); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(x - 5, y + 5); ctx.lineTo(x - 8, y + 9); ctx.lineTo(x - 1, y + 5); ctx.fill();
      ctx.fillStyle = '#3a2f18';
      [-4, 0, 4].forEach(dx => { ctx.beginPath(); ctx.arc(x + dx, y - 0.5, 1.2, 0, Math.PI * 2); ctx.fill(); });
    }
    ctx.restore();
  }

  // Trace le contour d'un ensemble de cases (« x,y ») ; les bords de la carte ne sont pas tracés.
  function outline(ctx, cells, W, H, color, width, dash) {
    ctx.save();
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.setLineDash(dash); ctx.lineCap = 'square';
    ctx.shadowColor = 'rgba(0,0,0,.8)'; ctx.shadowBlur = 3;
    ctx.beginPath();
    const has = (x, y) => cells.has(x + ',' + y);
    cells.forEach(k => {
      const [x, y] = k.split(',').map(Number), X = M + x * T, Y = M + y * T;
      if (y > 0 && !has(x, y - 1)) { ctx.moveTo(X, Y); ctx.lineTo(X + T, Y); }
      if (y < H - 1 && !has(x, y + 1)) { ctx.moveTo(X, Y + T); ctx.lineTo(X + T, Y + T); }
      if (x > 0 && !has(x - 1, y)) { ctx.moveTo(X, Y); ctx.lineTo(X, Y + T); }
      if (x < W - 1 && !has(x + 1, y)) { ctx.moveTo(X + T, Y); ctx.lineTo(X + T, Y + T); }
    });
    ctx.stroke();
    ctx.restore();
  }

  function wrapText(ctx, text, maxW, maxLines) {
    const words = text.split(/\s+/), lines = [];
    let cur = '';
    for (const w of words) {
      const t = cur ? cur + ' ' + w : w;
      if (ctx.measureText(t).width <= maxW || !cur) cur = t;
      else { lines.push(cur); cur = w; }
    }
    if (cur) lines.push(cur);
    if (lines.length > maxLines) {
      lines.length = maxLines;
      lines[maxLines - 1] = lines[maxLines - 1].replace(/.{0,2}$/, '') + '…';
    }
    return lines;
  }

  // Bulle au-dessus de l'habitant, ou en dessous s'il est trop près du haut ;
  // décalée si elle chevauche une bulle déjà posée.
  // thought = true : bulle de pensée (nuage violet, texte en italique, petits ronds au lieu de la pointe).
  function bubble(ctx, text, cx, agentTop, placed, thought) {
    ctx.font = (thought ? 'italic ' : '') + '11px Segoe UI, sans-serif';
    const lines = wrapText(ctx, text, 210, 3);
    const w = Math.max(...lines.map(l => ctx.measureText(l).width)) + 12, h = lines.length * 13 + 6;
    const CW = ctx.canvas.width, CH = ctx.canvas.height;
    const x = Math.max(2, Math.min(CW - w - 2, cx - w / 2));
    let below = agentTop - 8 - h < 2;
    let y = below ? agentTop + T + 8 : agentTop - 8 - h;
    const hit = yy => placed.some(r => x < r.x + r.w && r.x < x + w && yy < r.y + r.h + 2 && r.y < yy + h + 2);
    for (let n = 0; n < 12 && hit(y); n++) y += below ? 8 : -8;
    if (!below && y < 2) { below = true; y = agentTop + T + 8; for (let n = 0; n < 12 && hit(y); n++) y += 8; }
    y = Math.max(2, Math.min(CH - h - 2, y));
    placed.push({ x, y, w, h });
    const px0 = Math.max(x + 6, Math.min(x + w - 6, cx));
    if (thought) {
      const round = (rx, ry, rw, rh, r) => { ctx.beginPath(); ctx.roundRect(rx, ry, rw, rh, r); ctx.fill(); };
      ctx.fillStyle = 'rgba(0,0,0,.35)'; round(x + 2, y + 2, w, h, 9);
      ctx.fillStyle = '#e9dcff'; round(x, y, w, h, 9);
      ctx.strokeStyle = '#8a63d2'; ctx.lineWidth = 1.5; ctx.setLineDash([3, 2]);
      ctx.beginPath(); ctx.roundRect(x + .5, y + .5, w - 1, h - 1, 9); ctx.stroke(); ctx.setLineDash([]);
      // Petits ronds de plus en plus petits vers l'habitant.
      const ty = below ? y : y + h, dir = below ? -1 : 1, base = below ? agentTop + T : agentTop;
      [[4, .3], [3, .6], [2, .85]].forEach(([r, f]) => {
        ctx.beginPath(); ctx.arc(px0 + (cx - px0) * f, ty + (base - ty) * f + dir * 0, r, 0, 7);
        ctx.fillStyle = '#e9dcff'; ctx.fill(); ctx.strokeStyle = '#8a63d2'; ctx.lineWidth = 1; ctx.stroke();
      });
      ctx.fillStyle = '#3b2370';
    } else {
      ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.fillRect(x + 2, y + 2, w, h);
      ctx.fillStyle = '#fffbe8'; ctx.fillRect(x, y, w, h);
      ctx.beginPath();
      if (below) { ctx.moveTo(px0 - 5, y); ctx.lineTo(px0 + 5, y); ctx.lineTo(cx, agentTop + T + 1); }
      else { ctx.moveTo(px0 - 5, y + h); ctx.lineTo(px0 + 5, y + h); ctx.lineTo(cx, agentTop - 1); }
      ctx.fill();
      ctx.fillStyle = '#222';
    }
    lines.forEach((l, i) => ctx.fillText(l, x + 6, y + 14 + i * 13));
  }

  function draw(ctx, v) {
    const W = v.width, H = v.height;
    // Le canevas prend la taille de la carte (les mondes peuvent avoir des cartes de tailles différentes).
    const cw = 2 * M + W * T, ch = 2 * M + H * T;
    if (ctx.canvas.width !== cw || ctx.canvas.height !== ch) { ctx.canvas.width = cw; ctx.canvas.height = ch; }
    ctx.imageSmoothingEnabled = false;
    px(ctx, 0, 0, ctx.canvas.width, ctx.canvas.height, '#0b0f11');
    const open = new Set(v.open);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const c = v.cells[y][x], k = x + ',' + y;
      if (c === '#' ) wall(ctx, x, y, v.hits[k] || 0, v.hits_to_open);
      else if (c === 'O' || open.has(k)) rubble(ctx, x, y);
      else if (c === 'A') {/* dessinée avec les objets */ wall(ctx, x, y, 0, 0); }
      else grass(ctx, x, y);
    }
    const holders = v.holders || {};
    for (const o of v.objects) {
      const [x, y] = o.pos;
      if (o.kind === 'house') house(ctx, x, y, o.id.includes('ouest') ? '#b8432f' : '#2f6fb8');
      else if (o.kind === 'well') { well(ctx, x, y); if (o.open === false) shut(ctx, x, y); }
      else if (o.kind === 'garden') { garden(ctx, x, y); if (o.open === false) shut(ctx, x, y); }
      else if (o.kind === 'button' || o.kind === 'slab') plate(ctx, x, y, (holders[o.id] || []).length > 0, o.kind);
      else if (o.kind === 'plate') plate(ctx, x, y, !!o.pressed, 'slab');
      else if (o.kind === 'library') library(ctx, x, y);
      else if (o.kind === 'arch') arch(ctx, x, y, v.arch_open);
    }
    v.items.forEach((it, i) => item(ctx, it, i));

    if (v.perspective) {
      const known = new Set(v.perspective.known), vis = new Set(v.perspective.visible);
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
        const k = x + ',' + y;
        if (!known.has(k)) px(ctx, M + x * T, M + y * T, T, T, 'rgba(5,7,9,.92)');
        else if (!vis.has(k)) px(ctx, M + x * T, M + y * T, T, T, 'rgba(5,7,9,.45)');
      }
    }

    if (v.perspective) {
      const me = v.agents.find(a => a.id === v.perspective.id);
      if (me) {
        // Limite de l'ouïe : les cases à portée de voix (cercle, le mur ne l'arrête pas).
        const r = v.hearing_radius || 0, hear = new Set();
        for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
          if ((x - me.pos[0]) ** 2 + (y - me.pos[1]) ** 2 <= r * r) hear.add(x + ',' + y);
        outline(ctx, hear, W, H, '#ffd75e', 2, [7, 5]);
        // Limite de la vue : les cases réellement visibles (le mur coupe la vue).
        outline(ctx, new Set(v.perspective.visible), W, H, '#4fe3ff', 3, []);
      }
    }

    const byCell = {};
    const agents = v.perspective
      ? v.agents.filter(a => a.id === v.perspective.id || new Set(v.perspective.visible).has(a.pos.join(',')))
      : v.agents;
    agents.forEach(a => { const k = a.pos.join(','); byCell[k] = (byCell[k] || 0); person(ctx, a, byCell[k]); byCell[k]++; });
    const groups = {};
    agents.forEach(a => { const k = a.pos.join(','); (groups[k] = groups[k] || []).push(a); });
    Object.values(groups).forEach(g => {
      const a = g[0], one = g.length === 1;
      label(ctx, g.map(x => x.name).join(', '), M + a.pos[0] * T + 16, M + a.pos[1] * T + 2,
        one ? (a.sex === 'F' ? 'rgba(125,35,53,.9)' : 'rgba(35,63,125,.9)') : 'rgba(40,40,40,.9)', '#fff');
    });
    const recent = x => (x.step === undefined || x.step >= v.step - 6);
    if (v.sideText) {
      // Le texte est dans les colonnes à côté de la carte : ici, un simple signe au-dessus de l'habitant.
      const talking = new Set((v.speech || []).filter(recent).map(s => s.agent));
      const thinking = new Set(v.showThoughts !== false ? (v.thoughts || []).filter(recent).map(t => t.agent) : []);
      agents.forEach(a => {
        const x = M + a.pos[0] * T + T - 3, y = M + a.pos[1] * T + 3;
        if (talking.has(a.id)) marker(ctx, x, y, false);
        else if (thinking.has(a.id)) marker(ctx, x, y, true);
      });
      return;
    }
    const latest = {};
    (v.speech || []).filter(recent).forEach(s => { latest[s.agent] = s; });
    const placed = [];
    Object.values(latest).forEach(s => {
      const a = agents.find(x => x.id === s.agent);
      if (a) bubble(ctx, a.name + ' : ' + s.text, M + a.pos[0] * T + 16, M + a.pos[1] * T, placed);
    });
    if (v.showThoughts !== false) (v.thoughts || []).filter(recent).forEach(t => {
      const a = agents.find(x => x.id === t.agent);
      if (a) bubble(ctx, a.name + ' pense : ' + t.text, M + a.pos[0] * T + 16, M + a.pos[1] * T, placed, true);
    });
  }

  window.EdenRender = { draw, T, M, colName };
})();
