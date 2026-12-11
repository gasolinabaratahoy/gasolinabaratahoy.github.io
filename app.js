(function () {
  function dist(a, b, c, d) {
    var p = Math.PI / 180, h = Math.pow(Math.sin((c - a) * p / 2), 2) + Math.cos(a * p) * Math.cos(c * p) * Math.pow(Math.sin((d - b) * p / 2), 2);
    return 12742 * Math.asin(Math.sqrt(h));
  }
  function ubicar(ok, mal) {
    if (!navigator.geolocation) return mal();
    navigator.geolocation.getCurrentPosition(function (p) { ok(p.coords.latitude, p.coords.longitude); }, mal, { timeout: 10000 });
  }
  var $ = function (s, r) { return (r || document).querySelector(s); };

  // Buscador de ciudades
  [].forEach.call(document.querySelectorAll('[data-buscar]'), function (box) {
    var inp = $('input', box), ul = $('ul', box), geo = $('[data-geo]', box), idx = null;
    function cargar(cb) { if (idx) return cb(); fetch('/ciudades.json').then(function (r) { return r.json(); }).then(function (d) { idx = d; cb(); }); }
    function norm(s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
    function esc(s) { return s.replace(/[&<>"]/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }
    inp.addEventListener('focus', function () { cargar(function () {}); });
    inp.addEventListener('input', function () {
      cargar(function () {
        var q = norm(inp.value.trim());
        if (q.length < 2) { ul.hidden = true; return; }
        var r = idx.filter(function (c) { return norm(c[0] + ' ' + c[1]).indexOf(q) > -1; })
          .sort(function (a, b) { return norm(a[0]).indexOf(q) - norm(b[0]).indexOf(q) || b[3] - a[3]; }).slice(0, 8);
        ul.innerHTML = r.length ? r.map(function (c) {
          return '<li><a href="' + c[2] + '"><b>' + esc(c[0]) + '</b><span>' + esc(c[1]) + '</span>' + (c[4] ? '<em>$' + c[4].toFixed(2) + '</em>' : '') + '</a></li>';
        }).join('') : '<li class=vacio>No encontramos esa ciudad todavía</li>';
        ul.hidden = false;
      });
    });
    inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { var a = $('a', ul); if (a) location.href = a.href; } });
    document.addEventListener('click', function (e) { if (!box.contains(e.target)) ul.hidden = true; });
    if (geo) geo.onclick = function () {
      geo.textContent = 'Buscando…';
      ubicar(function (la, lo) {
        cargar(function () {
          var best = null, d = 1e9;
          idx.forEach(function (c) { var x = dist(la, lo, c[5], c[6]); if (x < d) { d = x; best = c; } });
          location.href = best[2];
        });
      }, function () { geo.textContent = 'Ubicación no disponible'; });
    };
  });

  // Tabla de gasolineras
  var t = document.getElementById('t');
  if (!t) return;
  var tb = t.tBodies[0], tabs = document.getElementById('tabs');
  function marcar(b) { [].forEach.call(tabs.querySelectorAll('button'), function (x) { x.classList.remove('on'); }); b.classList.add('on'); }
  function ordenar(i) {
    var r = [].slice.call(tb.rows);
    r.sort(function (a, b) { return i < 0 ? a.dataset.d - b.dataset.d : a.cells[i].dataset.v - b.cells[i].dataset.v; });
    r.forEach(function (x, j) { tb.appendChild(x); $('.pos', x).textContent = j + 1; x.classList.toggle('podio', j < 3); });
    [].forEach.call(t.querySelectorAll('th,td'), function (c) { c.classList.toggle('act', c.cellIndex === i); });
  }
  tabs.addEventListener('click', function (ev) {
    var b = ev.target.closest('button'); if (!b) return;
    if (b.hasAttribute('data-geo')) {
      b.textContent = '📍 Buscando…';
      ubicar(function (la, lo) {
        [].forEach.call(tb.rows, function (x) {
          var d = dist(la, lo, +x.dataset.lat, +x.dataset.lon); x.dataset.d = d;
          $('.km', x).textContent = '· ' + (d < 1 ? Math.round(d * 1000) + ' m' : d.toFixed(1) + ' km');
        });
        b.textContent = '📍 Más cerca de mí'; marcar(b); ordenar(-1);
      }, function () { b.textContent = '📍 Ubicación no disponible'; });
      return;
    }
    marcar(b); ordenar(+b.dataset.i);
  });
  ordenar(2);

  // Mapa (se carga al llegar a él)
  var m = document.getElementById('mapa');
  if (!m || !('IntersectionObserver' in window)) return;
  var io = new IntersectionObserver(function (e) {
    if (!e[0].isIntersecting) return; io.disconnect();
    var l = document.createElement('link'); l.rel = 'stylesheet'; l.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'; document.head.appendChild(l);
    var s = document.createElement('script'); s.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
    s.onload = function () {
      var map = L.map(m, { scrollWheelZoom: false }), g = [], col = { b: '#16a34a', m: '#f59e0b', c: '#dc2626' };
      L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', { attribution: '© OpenStreetMap © CARTO', maxZoom: 19 }).addTo(map);
      [].forEach.call(tb.rows, function (x) {
        var ll = [+x.dataset.lat, +x.dataset.lon], p = x.cells[2].querySelector('.p'), nv = p ? p.className.split(' ')[1] : 'm';
        g.push(ll);
        var precios = [2, 3, 4].map(function (i) { return ['Magna', 'Premium', 'Diésel'][i - 2] + ': <b>' + x.cells[i].textContent + '</b>'; }).join('<br>');
        L.circleMarker(ll, { radius: 9, color: '#fff', weight: 2, fillColor: col[nv], fillOpacity: 1 }).addTo(map)
          .bindPopup('<b>' + $('.nom', x).textContent + '</b><br>' + precios + '<br><a target=_blank rel=noopener href="' + $('.ir', x).href + '">Cómo llegar →</a>');
      });
      map.fitBounds(g, { padding: [24, 24] });
    };
    document.body.appendChild(s);
  }, { rootMargin: '200px' });
  io.observe(m);
})();
