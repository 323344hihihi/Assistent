/* Assistent 网页界面的前端。没有用任何框架，直接操作 DOM。
   页面上的文字一律用 textContent 放进去（el() 的 text 属性），日记里写了 HTML 也不会被当成标签执行。 */
(function () {
  'use strict';

  var DAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  var WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  var ENGINE_NAMES = { cloud: '云端视觉模型', ocr: '本地 OCR', xlsx: 'Excel 单元格', csv: 'CSV', pdf: 'PDF' };
  var KIND_BY_EXT = { png: 'image', jpg: 'image', jpeg: 'image', bmp: 'image', gif: 'image',
    webp: 'image', xlsx: 'xlsx', xls: 'xls', csv: 'csv', pdf: 'pdf' };

  var S = {
    schedules: [], current: null, maxPeriods: 12, engines: {},
    days: [], diaryDate: null, hits: null, keyword: '',
    todoUrgent: false, onPaste: null
  };

  // ---------------- 小工具 ----------------

  function $(sel, root) { return (root || document).querySelector(sel); }

  function el(tag, attrs) {
    var node = document.createElement(tag);
    var rest = Array.prototype.slice.call(arguments, 1);
    // 第二个参数不是普通对象（而是节点或数组）时，它其实是子元素，不是属性
    if (rest.length && rest[0] && typeof rest[0] === 'object' && !rest[0].nodeType && !Array.isArray(rest[0])) {
      attrs = rest.shift();
    } else {
      attrs = {};
    }
    var put = function (child) {
      if (child === null || child === undefined || child === false) return;
      if (Array.isArray(child)) { child.forEach(put); return; }   // 数组要摊开，不能直接 append（会变成文字）
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    };
    for (var k in attrs) {
      var v = attrs[k];
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else if (k.indexOf('on') === 0) node.addEventListener(k.slice(2), v);
      else if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v === true ? '' : v);
    }
    rest.forEach(put);
    return node;
  }

  function api(path, opts) {
    opts = opts || {};
    var init = { method: opts.method || 'GET', headers: {} };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { /* 不是 JSON */ }
        if (!res.ok) throw new Error((data && data.error) || ('请求失败（HTTP ' + res.status + '）'));
        return data;
      });
    });
  }

  function enc(v) { return encodeURIComponent(v); }

  function toast(message, kind) {
    var t = el('div', { class: 'toast' + (kind === 'err' ? ' err' : ''), text: message });
    $('#toast-wrap').append(t);
    setTimeout(function () { t.remove(); }, kind === 'err' ? 6000 : 2800);
  }

  // 把一段异步操作包起来：期间禁用按钮，出错用 toast 提示
  function run(btn, fn) {
    if (btn) btn.disabled = true;
    return Promise.resolve().then(fn).catch(function (e) {
      toast(e && e.message ? e.message : String(e), 'err');
    }).then(function () { if (btn) btn.disabled = false; });
  }

  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function todayStr() { var d = new Date(); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function dateLabel(date) {
    var p = date.split('-').map(Number);
    return p[1] + '月' + p[2] + '日 ' + WEEK[new Date(p[0], p[1] - 1, p[2]).getDay()];
  }
  function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }

  // ---------------- 弹窗 ----------------

  function openModal(node) {
    var wrap = $('#modal');
    wrap.replaceChildren(el('div', { class: 'backdrop', onclick: closeModal }), node);
    wrap.classList.remove('hidden');
  }

  function closeModal() {
    S.onPaste = null;
    var wrap = $('#modal');
    wrap.classList.add('hidden');
    wrap.replaceChildren();
  }

  function card(title, body, foot, wide) {
    var parts = [
      el('div', { class: 'modal-head' },
        el('h2', { text: title }),
        el('button', { class: 'icon', text: '×', title: '关闭', onclick: closeModal })),
      el('div', { class: 'modal-body' }, body)
    ];
    if (foot) parts.push(el('div', { class: 'modal-foot' }, foot));
    return el.apply(null, ['div', { class: 'modal-card' + (wide ? ' wide' : '') }].concat(parts));
  }

  function confirmCard(message, onYes) {
    var yes = el('button', { class: 'danger', text: '确定' });
    yes.addEventListener('click', function () {
      run(yes, function () { closeModal(); return onYes(); });
    });
    openModal(card('请确认', el('p', { text: message }), [
      el('button', { text: '取消', onclick: closeModal }), yes
    ]));
  }

  function promptCard(title, placeholder, value, onOk) {
    var input = el('input', { type: 'text', value: value || '', placeholder: placeholder, maxlength: '60' });
    var err = el('div', { class: 'err' });
    var ok = el('button', { class: 'primary', text: '确定' });
    var submit = function () {
      run(ok, function () {
        var v = input.value.trim();
        if (!v) { err.textContent = '名字不能为空。'; input.focus(); return; }
        return Promise.resolve(onOk(v)).then(closeModal);
      });
    };
    ok.addEventListener('click', submit);
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') submit(); });
    openModal(card(title, el('div', { class: 'form' }, el('label', { text: '名称' }), input, err), [
      el('button', { text: '取消', onclick: closeModal }), ok
    ]));
    input.focus();
    input.select();
  }

  // ---------------- 课表 ----------------

  function renderScheduleList() {
    var list = $('#sch-list');
    list.replaceChildren();
    if (!S.schedules.length) {
      list.append(el('li', { class: 'empty-note', text: '还没有课表。点右上角「＋」新建，或者直接「识别并导入」。' }));
      return;
    }
    S.schedules.forEach(function (s) {
      var li = el('li',
        el('span', {}, el('span', { text: s.name }),
          el('span', { class: 'sub', text: s.count ? s.count + ' 门课' : '空的' })),
        el('span', { class: 'count', text: s.count || '' }));
      if (S.current && S.current.name === s.name) li.classList.add('active');
      li.addEventListener('click', function () { selectSchedule(s.name); });
      list.append(li);
    });
  }

  function selectSchedule(name) {
    return api('/api/schedules/' + enc(name)).then(function (data) {
      S.current = data;
      renderScheduleList();
      renderSchedule();
    }).catch(function (e) { toast(e.message, 'err'); });
  }

  async function refreshSchedules(name) {
    S.schedules = await api('/api/schedules');
    renderScheduleList();
    if (name) await selectSchedule(name); else { S.current = null; renderSchedule(); }
  }

  function renderSchedule() {
    var data = S.current;
    $('#sch-title').textContent = data ? data.name + '（' + data.entries.length + ' 门课）' : '还没有选择课表';
    ['btn-export', 'btn-rename', 'btn-drop-sch'].forEach(function (id) {
      $('#' + id).disabled = !data;
    });
    var sel = $('#max-periods');
    var old = S.maxPeriods;
    var n = Math.max(old, data ? data.max_period || 0 : 0);
    S.maxPeriods = n;
    sel.replaceChildren();
    [6, 8, 10, 12, 14, 16, 18, 20].forEach(function (v) {
      sel.append(el('option', { value: v, text: v, selected: v === n }));
    });
    if (!sel.value) sel.append(el('option', { value: n, text: n, selected: true }));
    renderGrid(data);
    renderUnplaced(data);
  }

  function renderGrid(data) {
    var table = $('#grid');
    table.replaceChildren();
    if (!data) return;
    var n = S.maxPeriods;
    var byDay = {};
    data.entries.forEach(function (e) { (byDay[e.weekday] = byDay[e.weekday] || []).push(e); });
    Object.keys(byDay).forEach(function (d) {
      byDay[d].sort(function (a, b) { return a.start - b.start || a.end - b.end || a.id - b.id; });
    });
    table.append(el('thead', {}, el('tr', {},
      el('th', { class: 'corner', text: '节次' }),
      DAYS.map(function (d) { return el('th', { text: d }); }))));
    var tbody = el('tbody');
    for (var r = 1; r <= n; r++) {
      var tr = el('tr', {}, el('th', { class: 'rowhead', text: '第' + r + '节' }));
      for (var d = 1; d <= 7; d++) {
        var list = byDay[d] || [];
        var startHere = list.filter(function (e) { return e.start === r; });
        var covers = list.filter(function (e) { return e.start < r && e.end >= r; });
        if (!startHere.length && covers.length) continue;       // 被上面合并的格子盖住了
        if (!startHere.length) {
          tr.append(el('td', { class: 'cell empty', title: '添加一门课',
            onclick: emptyClick(d, r) }));
          continue;
        }
        var shown = startHere.concat(covers.filter(function (e) { return startHere.indexOf(e) < 0; }));
        var maxEnd = Math.max.apply(null, shown.map(function (e) { return e.end; }));
        var next = Infinity;
        list.forEach(function (e) { if (e.start > r && e.start < next) next = e.start; });
        var span = Math.max(1, Math.min(maxEnd, next - 1) - r + 1);
        var td = el('td', { class: 'cell span', rowspan: span });
        shown.forEach(function (e) { td.append(lessonNode(e)); });
        tr.append(td);
      }
      tbody.append(tr);
    }
    table.append(tbody);
  }

  function emptyClick(day, start) {
    return function () { lessonModal(null, { weekday: day, start: start, end: start }); };
  }

  function lessonNode(e) {
    var hue = 0;
    for (var i = 0; i < e.course.length; i++) hue = (hue * 31 + e.course.charCodeAt(i)) % 360;
    return el('div', { class: 'lesson', style: 'background:hsl(' + hue + ' 75% 94%)',
      onclick: function () { lessonModal(e); } },
      el('div', { class: 'name', text: e.course }),
      e.teacher ? el('div', { class: 'meta', text: e.teacher }) : null,
      e.location ? el('div', { class: 'meta', text: e.location }) : null,
      e.weeks ? el('div', { class: 'meta weeks', text: e.weeks }) : null);
  }

  function renderUnplaced(data) {
    var box = $('#unplaced');
    box.replaceChildren();
    if (!data || !data.unplaced.length) return;
    box.append(el('p', { class: 'hint', text: '下面 ' + data.unplaced.length + ' 条旧记录的星期或节次不是数字，放不进网格（旧版命令行录入的）。删掉，或者照着它在网格里重新填一遍：' }));
    data.unplaced.forEach(function (u) {
      box.append(el('div', { class: 'row' },
        el('span', { class: 'grow' },
          el('code', { text: u.weekday }), ' 第 ', el('code', { text: u.period }), ' 节：' + u.course),
        el('button', { class: 'danger', text: '删除', onclick: function (ev) {
          var btn = ev.currentTarget;
          run(btn, function () { return api('/api/entries/' + u.id, { method: 'DELETE' }).then(function () { return refreshSchedules(data.name); }); });
        } })));
    });
  }

  function lessonModal(entry, preset) {
    var sch = S.current;
    if (!sch) return;
    var isNew = !entry;
    var v = entry || Object.assign({ weekday: 1, start: 1, end: 1, course: '', teacher: '', location: '', weeks: '' }, preset || {});
    var weekday = el('select', {}, DAYS.map(function (d, i) { return el('option', { value: i + 1, text: d }); }));
    weekday.value = v.weekday;
    var start = el('input', { class: 'num', type: 'number', min: '1', max: '20', value: v.start });
    var end = el('input', { class: 'num', type: 'number', min: '1', max: '20', value: v.end });
    var course = el('input', { value: v.course || '', placeholder: '课程名', maxlength: '100' });
    var teacher = el('input', { value: v.teacher || '', placeholder: '可不填' });
    var location = el('input', { value: v.location || '', placeholder: '可不填' });
    var weeks = el('input', { value: v.weeks || '', placeholder: '比如 1-16周(单)' });
    var err = el('div', { class: 'err' });
    start.addEventListener('input', function () { if (+end.value < +start.value) end.value = start.value; });
    var save = el('button', { class: 'primary', text: '保存' });
    save.addEventListener('click', function () {
      run(save, function () {
        var a = +start.value, b = +end.value;
        var data = { weekday: +weekday.value, start: a, end: b, course: course.value.trim(),
          teacher: teacher.value.trim(), location: location.value.trim(), weeks: weeks.value.trim(),
          source: entry ? entry.source : 'manual' };
        if (!data.course) { err.textContent = '课程名不能为空。'; course.focus(); return; }
        if (!(a >= 1 && a <= 20 && b >= a && b <= 20)) { err.textContent = '节次要填 1 到 20 的整数，结束节不能早于开始节。'; return; }
        var req = isNew
          ? api('/api/schedules/' + enc(sch.name) + '/entries', { method: 'POST', body: { entry: data } })
          : api('/api/entries/' + entry.id, { method: 'PUT', body: { entry: data } });
        return req.then(function () { closeModal(); return refreshSchedules(sch.name); }).then(function () { toast('已保存。'); });
      });
    });
    var foot = [];
    if (!isNew) {
      foot.push(el('button', { class: 'danger', text: '删除这门课', onclick: function () {
        confirmCard('确定从「' + sch.name + '」里删除「' + entry.course + '」吗？', function () {
          return api('/api/entries/' + entry.id, { method: 'DELETE' }).then(function () { return refreshSchedules(sch.name); }).then(function () { toast('已删除。'); });
        });
      } }));
    }
    foot.push(save);
    openModal(card(isNew ? '添加一门课' : '修改课程',
      el('div', { class: 'form' },
        el('label', { text: '课程名' }), course,
        el('label', { text: '星期' }), weekday,
        el('label', { text: '起始节' }), start,
        el('label', { text: '结束节' }), end,
        el('label', { text: '教师' }), teacher,
        el('label', { text: '地点' }), location,
        el('label', { text: '周次' }), weeks,
        err),
      foot));
    course.focus();
  }

  // ---------------- 识别并导入 ----------------

  function importModal() {
    var files = [];
    var nextId = 1;
    var pick = el('button', { class: 'link', text: '选择文件' });
    var drop = el('div', { class: 'drop', tabindex: '0' },
      el('div', {}, el('b', { text: '按 Ctrl+V 粘贴课表截图' }),
        el('span', { text: '，或者把文件拖到这里 ' }),
        pick),
      el('span', { text: '支持截图和图片（PNG / JPG）、Excel（.xlsx、.csv）、PDF。一次可以放好几个文件。' }));
    var fileInput = el('input', { type: 'file', multiple: true, style: 'display:none',
      accept: 'image/*,.xlsx,.xls,.csv,.pdf' });
    pick.addEventListener('click', function () { fileInput.click(); });
    fileInput.addEventListener('change', function () { addFiles(fileInput.files); fileInput.value = ''; });
    ['dragover', 'dragenter'].forEach(function (name) {
      drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.add('over'); });
    });
    ['dragleave', 'drop'].forEach(function (name) {
      drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.remove('over'); });
    });
    drop.addEventListener('drop', function (e) { addFiles(e.dataTransfer.files); });

    var engine = el('select', {},
      el('option', { value: 'auto', text: '自动：有云端密钥就用云端，没有就用本地' }),
      el('option', { value: 'cloud', text: '只用云端视觉模型（更准，要联网和密钥）' + (S.engines.cloud ? '' : ' —— 当前没有配置密钥'), disabled: !S.engines.cloud }),
      el('option', { value: 'local', text: '只用本地 OCR（离线，仅 Windows）' + (S.engines.local ? '' : ' —— 当前系统不支持'), disabled: !S.engines.local }));
    var go = el('button', { class: 'primary', text: '开始识别' });
    go.addEventListener('click', function () { run(go, function () { return recognizeAll(engine.value); }); });
    var fileBox = el('div', { class: 'files' }, el('p', { class: 'hint', text: '还没有文件。' }));
    var target = buildTarget();
    var fill = el('button', { class: 'primary', text: '填入课表' });
    fill.addEventListener('click', function () { run(fill, function () { return fillIn(files, target); }); });

    S.onPaste = function (e) {
      var items = e.clipboardData && e.clipboardData.items ? e.clipboardData.items : [];
      var got = false;
      for (var i = 0; i < items.length; i++) {
        if (items[i].kind === 'file' && /^image\//.test(items[i].type)) {
          var file = items[i].getAsFile();
          if (file) {
            var ext = (items[i].type.split('/')[1] || 'png').replace('jpeg', 'jpg');
            addFiles([new File([file], '截图' + (nextId++) + '.' + ext, { type: items[i].type })]);
            got = true;
          }
        }
      }
      if (got) e.preventDefault();
    };

    openModal(card('识别课表并填入',
      el('div', {}, drop, fileInput,
        el('div', { class: 'inline' }, '图片用哪套方式识别：', engine, go),
        fileBox, target.box),
      [el('button', { text: '关闭', onclick: closeModal }), fill], true));

    function addFiles(list) {
      for (var i = 0; i < list.length; i++) {
        var f = list[i];
        if (!f || !f.name) continue;
        var ext = f.name.indexOf('.') >= 0 ? f.name.split('.').pop().toLowerCase() : '';
        var kind = KIND_BY_EXT[ext] || (/^image\//.test(f.type) ? 'image' : '');
        files.push({ id: nextId++, file: f, name: f.name, size: f.size, kind: kind,
          status: kind ? '等待识别' : '不支持这种文件', error: !kind ? '支持图片、.xlsx、.csv、.pdf。老的 .xls 请另存为 .xlsx。' : null,
          result: null });
      }
      renderFiles();
      if (files.some(function (f) { return f.kind && !f.result && !f.error; })) {
        run(go, function () { return recognizeAll(engine.value); });
      }
    }

    function renderFiles() {
      fileBox.replaceChildren();
      if (!files.length) { fileBox.append(el('p', { class: 'hint', text: '还没有文件。' })); return; }
      files.forEach(function (f) {
        var status = el('span', { class: 'status' + (f.result ? ' ok' : f.error ? ' bad' : ''), text: f.error || f.status });
        var node = el('div', { class: 'file' + (f.status === '识别中…' ? ' busy' : '') },
          el('div', { class: 'head' },
            el('span', { class: 'name', text: f.name }),
            el('span', { class: 'size', text: fmtSize(f.size) }),
            el('span', { class: 'spacer' }),
            status,
            el('button', { class: 'link', text: '移除', onclick: function () {
              files.splice(files.indexOf(f), 1); renderFiles();
            } })));
        if (f.result) {
          if (f.result.warnings.length) {
            node.append(el('ul', { class: 'warnings' }, f.result.warnings.map(function (w) { return el('li', { text: w }); })));
          }
          node.append(recTable(f));
        }
        fileBox.append(node);
      });
    }

    function recognizeAll(mode) {
      var queue = files.filter(function (f) { return f.kind && !f.result && !f.error; });
      var p = Promise.resolve();
      queue.forEach(function (f) {
        p = p.then(function () {
          f.status = '识别中…';
          renderFiles();
          return readB64(f.file).then(function (b64) {
            return api('/api/recognize', { method: 'POST', body: {
              kind: f.kind, filename: f.name, data_b64: b64, engine: mode } });
          }).then(function (res) {
            f.result = res;
            f.status = '识别出 ' + res.records.length + ' 门课（' + (ENGINE_NAMES[res.engine] || res.engine) + '），核对后点「填入课表」。';
          }).catch(function (e) {
            f.error = e.message;
          });
        }).then(renderFiles);
      });
      if (!queue.length) toast(files.length ? '这些文件已经识别过了。' : '先粘贴截图或者选择文件。');
      return p;
    }
  }

  function readB64(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result).split(',')[1] || ''); };
      reader.onerror = function () { reject(new Error('文件读取失败：' + file.name)); };
      reader.readAsDataURL(file);
    });
  }

  function recTable(f) {
    var recs = f.result.records;
    var tbody = el('tbody');
    var render = function () {
      tbody.replaceChildren();
      if (!recs.length) tbody.append(el('tr', {}, el('td', { colspan: '8', class: 'status', text: '没有读出任何课。' })));
      recs.forEach(function (r, i) {
        var wd = el('select', {}, DAYS.map(function (d, k) { return el('option', { value: k + 1, text: d }); }));
        wd.value = r.weekday;
        wd.onchange = function () { r.weekday = +wd.value; };
        var mk = function (key, cls, type) {
          var input = el('input', { class: cls, type: type || 'text', value: r[key] });
          input.oninput = function () { r[key] = type === 'number' ? +input.value : input.value; };
          return input;
        };
        tbody.append(el('tr', {},
          el('td', { class: 'w-sel' }, wd),
          el('td', { class: 'w-num' }, mk('start', 'num', 'number')),
          el('td', { class: 'w-num' }, mk('end', 'num', 'number')),
          el('td', {}, mk('course')),
          el('td', {}, mk('teacher')),
          el('td', {}, mk('location')),
          el('td', {}, mk('weeks')),
          el('td', { class: 'w-del' }, el('button', { class: 'link', text: '删除', onclick: function () {
            recs.splice(i, 1); render();
          } }))));
      });
    };
    render();
    return el('table', { class: 'rec' },
      el('thead', {}, el('tr', {}, ['星期', '开始节', '结束节', '课程名', '教师', '地点', '周次', ''].map(function (h) {
        return el('th', { text: h });
      }))), tbody,
      el('tfoot', {}, el('tr', {}, el('td', { colspan: '8' },
        el('button', { class: 'link', text: '＋ 加一条', onclick: function () {
          recs.push({ weekday: 1, start: 1, end: 1, course: '', teacher: '', location: '', weeks: '', source: 'manual' });
          render();
        } })))));
  }

  function buildTarget() {
    var has = S.schedules.length > 0;
    var current = S.current ? S.current.name : null;
    var name = el('input', { type: 'text', placeholder: '新课表的名字', value: todayStr() + ' 课表', maxlength: '60' });
    var existing = el('select', {}, S.schedules.map(function (s) { return el('option', { value: s.name, text: s.name }); }));
    if (current) existing.value = current;
    var rNew = el('input', { type: 'radio', name: 'target-mode', checked: !has });
    var rExist = el('input', { type: 'radio', name: 'target-mode', checked: has, disabled: !has });
    var rAppend = el('input', { type: 'radio', name: 'fill-mode', checked: true });
    var rReplace = el('input', { type: 'radio', name: 'fill-mode' });
    var box = el('div', { class: 'target' },
      el('div', { class: 'line' },
        el('label', { class: 'inline' }, rNew, '新建课表，名字叫'), name),
      el('div', { class: 'line' },
        el('label', { class: 'inline' }, rExist, '填进已有的课表'), existing,
        el('label', { class: 'inline' }, rAppend, '追加到后面'),
        el('label', { class: 'inline' }, rReplace, '替换掉里面原有的课')));
    return {
      box: box,
      get: function () {
        var modeNew = !has || rNew.checked;
        return { isNew: modeNew, name: modeNew ? name.value.trim() : existing.value, append: rAppend.checked };
      }
    };
  }

  async function fillIn(files, target) {
    var entries = [];
    var skipped = 0;
    files.forEach(function (f) {
      if (!f.result) return;
      f.result.records.forEach(function (r) {
        entries.push({ weekday: r.weekday, start: r.start, end: r.end, course: r.course, teacher: r.teacher,
          location: r.location, weeks: r.weeks, source: r.source || 'manual' });
      });
    });
    if (!entries.length) throw new Error('还没有识别出任何课。');
    var t = target.get();
    if (t.isNew && S.schedules.some(function (s) { return s.name === t.name; })) {
      throw new Error('已经有一张叫「' + t.name + '」的课表。换个名字，或者选「填进已有的课表」。');
    }
    if (!t.isNew && t.append) {
      var cur = await api('/api/schedules/' + enc(t.name));
      var old = cur.entries.map(function (e) {
        return { weekday: e.weekday, start: e.start, end: e.end, course: e.course, teacher: e.teacher,
          location: e.location, weeks: e.weeks, source: e.source };
      });
      var key = function (e) { return [e.weekday, e.start, e.end, e.course, e.weeks || ''].join('|'); };
      var have = {}; old.forEach(function (e) { have[key(e)] = true; });
      var fresh = entries.filter(function (e) { return !have[key(e)]; });
      entries = old.concat(fresh);
      if (!fresh.length) throw new Error('识别出来的课这张课表里都已经有了，没有重复填入。');
      skipped = entries.length - old.length - fresh.length;
    }
    await api('/api/schedules/' + enc(t.name), { method: 'PUT', body: { entries: entries } });
    closeModal();
    await refreshSchedules(t.name);
    toast('已经把课填进「' + t.name + '」，一共 ' + entries.length + ' 门课。'
      + (skipped ? '其中 ' + skipped + ' 门和原有的课完全一样，没有重复填。' : ''));
  }

  // ---------------- 日记 ----------------

  async function loadDiary() {
    S.days = await api('/api/diary/days');
    if (!S.diaryDate) S.diaryDate = S.days.length ? S.days[0].date : todayStr();
    renderDiaryList();
    await showDate(S.diaryDate);
  }

  function renderDiaryList() {
    var list = $('#diary-list');
    list.replaceChildren();
    if (S.hits) {
      if (!S.hits.length) { list.append(el('li', { class: 'empty-note', text: '没有搜到。' })); return; }
      S.hits.forEach(function (h) {
        var snippet = el('span', { class: 'hit' });
        var low = h.snippet.toLowerCase(), k = S.keyword.toLowerCase(), at = 0, found;
        while ((found = low.indexOf(k, at)) >= 0) {
          snippet.append(h.snippet.slice(at, found));
          snippet.append(el('mark', { text: h.snippet.slice(found, found + k.length) }));
          at = found + k.length;
        }
        snippet.append(h.snippet.slice(at));
        var li = el('li', {},
          el('span', {}, el('span', { text: dateLabel(h.date) + '：' + h.title }), snippet));
        if (S.diaryDate === h.date) li.classList.add('active');
        li.addEventListener('click', function () { showDate(h.date); });
        list.append(li);
      });
      return;
    }
    if (!S.days.length) { list.append(el('li', { class: 'empty-note', text: '还没有日记。点「写一篇」开始。' })); return; }
    S.days.forEach(function (d) {
      var li = el('li', {},
        el('span', {}, el('span', { text: dateLabel(d.date) }),
          el('span', { class: 'sub', text: d.titles.length ? d.titles.join(' / ') : '（空）' })),
        el('span', { class: 'count', text: d.count || '' }));
      if (S.diaryDate === d.date) li.classList.add('active');
      li.addEventListener('click', function () { showDate(d.date); });
      list.append(li);
    });
  }

  async function showDate(date) {
    S.diaryDate = date;
    var data = await api('/api/diary/' + date);
    $('#diary-title').textContent = dateLabel(date) + '（' + date + '）';
    var box = $('#diary-entries');
    box.replaceChildren();
    if (!data.entries.length) box.append(el('p', { class: 'hint', text: '这一天还没有日记。' }));
    data.entries.forEach(function (entry) {
      box.append(el('div', { class: 'entry' },
        el('div', { class: 'head' }, el('h3', { text: entry.title }), el('span', { class: 'idx', text: '第 ' + (entry.index + 1) + ' 篇' })),
        el('div', { class: 'body', text: entry.content }),
        el('div', { class: 'actions' },
          el('button', { text: '编辑', onclick: function () { diaryModal(date, entry); } }),
          el('button', { class: 'danger', text: '删除', onclick: function (ev) {
            confirmCard('确定删除「' + entry.title + '」这篇日记吗？删了就找不回来了。', function () {
              return api('/api/diary/' + date + '/' + entry.index, { method: 'DELETE' })
                .then(loadDiary).then(function () { toast('已删除。'); });
            });
          } }))));
    });
    renderDiaryList();
  }

  function diaryModal(date, entry) {
    var isNew = !entry;
    var title = el('input', { value: entry ? entry.title : '', placeholder: '标题', maxlength: '100' });
    var content = el('textarea', { rows: '12', placeholder: '今天做了什么、想了什么……' });
    content.value = entry ? entry.content : '';
    var err = el('div', { class: 'err' });
    var save = el('button', { class: 'primary', text: isNew ? '保存' : '保存修改' });
    save.addEventListener('click', function () {
      run(save, function () {
        var t = title.value.trim() || '未命名';
        var c = content.value.trim();
        if (entry && !c && t !== entry.title) { err.textContent = '正文不能为空。'; content.focus(); return; }
        var req = isNew
          ? api('/api/diary/' + date, { method: 'POST', body: { title: t, content: c } })
          : api('/api/diary/' + date + '/' + entry.index, { method: 'PUT', body: { title: t, content: c } });
        return req.then(function () { closeModal(); return loadDiary(); }).then(function () { toast('已保存。'); });
      });
    });
    openModal(card(isNew ? dateLabel(date) + ' 写一篇' : '编辑日记',
      el('div', { class: 'form' },
        el('label', { text: '标题' }), title,
        el('label', { text: '正文' }), content,
        err),
      [el('button', { text: '取消', onclick: closeModal }), save]));
    if (isNew) title.focus(); else title.select();
  }

  // ---------------- 待办 ----------------

  async function loadTodos() {
    var rows = await api('/api/todos' + (S.todoUrgent ? '?urgent=7' : ''));
    var list = $('#todo-list');
    list.replaceChildren();
    if (!rows.length) list.append(el('li', { class: 'empty-note', text: S.todoUrgent ? '7 天内没有到期的待办。' : '没有待办。' }));
    rows.forEach(function (r) {
      var box = el('input', { type: 'checkbox', title: r.done ? '标记为未完成' : '标记为完成' });
      box.checked = r.done;
      box.addEventListener('change', function () {
        run(null, function () {
          return api('/api/todos/' + r.id, { method: 'PUT', body: { done: box.checked } }).then(loadTodos);
        });
      });
      var left = null;
      if (!r.done && r.left !== null) {
        left = r.left < 0 ? ['overdue', '逾期 ' + (-r.left) + ' 天']
          : r.left === 0 ? ['today', '今天']
            : ['soon', r.left + ' 天后'];
      }
      list.append(el('li', { class: 'todo' + (r.done ? ' done' : '') },
        box,
        el('span', { class: 'grow' },
          el('span', { class: 'title', text: r.title }),
          r.content ? el('span', { class: 'content', text: r.content }) : null),
        el('span', { class: 'date', text: r.date }),
        left ? el('span', { class: 'left ' + left[0], text: left[1] }) : null,
        el('span', { class: 'actions' },
          el('button', { class: 'danger', text: '删除', onclick: function () {
            confirmCard('确定删除「' + r.title + '」吗？', function () {
              return api('/api/todos/' + r.id, { method: 'DELETE' }).then(loadTodos);
            });
          } }))));
    });
  }

  // ---------------- 识别方式状态、页签、启动 ----------------

  function renderEngines() {
    var e = S.engines;
    $('#engines').replaceChildren(
      chip(e.cloud ? 'ok' : 'off', '云端识别' + (e.cloud ? '可用' : '未配置密钥'),
        e.cloud ? '模型：' + e.cloud_model : '设置环境变量 DASHSCOPE_API_KEY 后可用，识别截图更准'),
      chip(e.local ? 'ok' : 'off', '本地识别' + (e.local ? '可用' : '不可用'),
        e.local ? 'Windows 自带 OCR，离线可用' : '本地识别只支持 Windows'),
      chip(e.pdf ? 'ok' : 'off', 'PDF' + (e.pdf ? '可用' : '未装 PyMuPDF'),
        e.pdf ? '已安装 PyMuPDF' : '在启动程序的那个 Python 里执行：python -m pip install PyMuPDF'));
  }

  function chip(cls, text, title) { return el('span', { class: 'chip ' + cls, text: text, title: title }); }

  function switchTab(tab) {
    document.querySelectorAll('.tab').forEach(function (t) { t.classList.toggle('active', t.dataset.tab === tab); });
    document.querySelectorAll('.view').forEach(function (v) { v.classList.toggle('active', v.id === 'view-' + tab); });
    if (tab === 'diary') run(null, loadDiary);
    if (tab === 'todo') run(null, loadTodos);
  }

  function bind() {
    $('#tabs').addEventListener('click', function (e) {
      var b = e.target.closest('.tab');
      if (b) switchTab(b.dataset.tab);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('#modal').classList.contains('hidden')) closeModal();
    });
    document.addEventListener('paste', function (e) {
      if (S.onPaste && !$('#modal').classList.contains('hidden')) S.onPaste(e);
    });

    function newSchedule() {
      promptCard('新建课表', '比如：2026 秋季', '', function (name) {
        return api('/api/schedules', { method: 'POST', body: { name: name } })
          .then(function () { return refreshSchedules(name); }).then(function () { toast('已新建「' + name + '」。'); });
      });
    }
    $('#sch-new').addEventListener('click', newSchedule);
    $('#btn-import').addEventListener('click', importModal);
    $('#btn-export').addEventListener('click', function () {
      if (!S.current) return;
      window.location.href = '/api/schedules/' + enc(S.current.name) + '/xlsx';
      toast('Excel 已经开始下载，文件同时保存在 data/exports/ 里。');
    });
    $('#btn-rename').addEventListener('click', function () {
      var old = S.current && S.current.name;
      if (!old) return;
      promptCard('给课表改名', '', old, function (name) {
        return api('/api/schedules/rename', { method: 'POST', body: { name: old, new_name: name } })
          .then(function () { return refreshSchedules(name); }).then(function () { toast('已改名。'); });
      });
    });
    $('#btn-drop-sch').addEventListener('click', function () {
      var name = S.current && S.current.name;
      if (!name) return;
      confirmCard('确定删除课表「' + name + '」吗？里面的课会一起删掉。', function () {
        return api('/api/schedules/delete', { method: 'POST', body: { name: name } })
          .then(function () { return refreshSchedules(null); })
          .then(function () { return refreshSchedules(S.schedules.length ? S.schedules[0].name : null); })
          .then(function () { toast('已删除。'); });
      });
    });
    $('#max-periods').addEventListener('change', function (ev) {
      S.maxPeriods = +ev.target.value;
      renderSchedule();
    });

    var diarySearch = $('#diary-search'), timer = null;
    diarySearch.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var q = diarySearch.value.trim();
        run(null, async function () {
          S.hits = q ? await api('/api/diary/search?q=' + enc(q)) : null;
          S.keyword = q;
          renderDiaryList();
        });
      }, 250);
    });
    function writeToday() { diaryModal(S.diaryDate || todayStr(), null); }
    $('#diary-new').addEventListener('click', writeToday);
    $('#diary-new-2').addEventListener('click', writeToday);

    $('#todo-urgent').addEventListener('change', function (ev) { S.todoUrgent = ev.target.checked; run(null, loadTodos); });
    $('#todo-form').addEventListener('submit', function (ev) {
      ev.preventDefault();
      var title = $('#todo-title'), date = $('#todo-date'), content = $('#todo-content');
      var btn = ev.target.querySelector('button');
      run(btn, function () {
        if (!title.value.trim()) { title.focus(); return; }
        return api('/api/todos', { method: 'POST', body: { title: title.value, date: date.value, content: content.value } })
          .then(function () { title.value = ''; date.value = ''; content.value = ''; return loadTodos(); });
      });
    });
  }

  async function init() {
    var st = await api('/api/state');
    S.schedules = st.schedules;
    S.engines = st.engines;
    S.maxPeriods = st.default_periods || 12;
    renderEngines();
    renderScheduleList();
    bind();
    if (S.schedules.length) await selectSchedule(S.schedules[0].name); else renderSchedule();
  }

  run(null, init);
})();
