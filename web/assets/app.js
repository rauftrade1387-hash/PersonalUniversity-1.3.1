const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fa = (n) => new Intl.NumberFormat("fa-IR").format(n);
const todayISO = () => new Date().toLocaleDateString("en-CA");
const DAYS = ["یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه"];
const J_MONTHS = ["فروردین","اردیبهشت","خرداد","تیر","مرداد","شهریور","مهر","آبان","آذر","دی","بهمن","اسفند"];
/* Gregorian -> Jalali (no Intl: some Android WebViews ship no Persian calendar). */
function jalali(date) {
  const gy = date.getFullYear(), gm = date.getMonth() + 1, gd = date.getDate();
  const g_d_m = [0,31,59,90,120,151,181,212,243,273,304,334];
  let jy = gy <= 1600 ? 0 : 979;
  const gy2 = gy <= 1600 ? gy - 621 : gy - 1600;
  const gy3 = gm > 2 ? gy2 + 1 : gy2;
  let days = 365*gy2 + Math.floor((gy3+3)/4) - Math.floor((gy3+99)/100) + Math.floor((gy3+399)/400)
           - 80 + gd + g_d_m[gm-1];
  jy += 33 * Math.floor(days/12053); days %= 12053;
  jy += 4 * Math.floor(days/1461);   days %= 1461;
  if (days > 365) { jy += Math.floor((days-1)/365); days = (days-1)%365; }
  const jm = days < 186 ? 1 + Math.floor(days/31) : 7 + Math.floor((days-186)/30);
  const jd = 1 + (days < 186 ? days%31 : (days-186)%30);
  return `${fa(jd)} ${J_MONTHS[jm-1]} ${fa(jy)}`;
}

let UID = 1;
const S = { programs: [], dash: null, cache: {} };

/* ---- local data layer: every successful GET is mirrored to IndexedDB so the
   app keeps working with the local engine unreachable (true on a phone/PWA). ---- */
const IDB = {
  db: null,
  async open() {
    if (this.db) return this.db;
    this.db = await new Promise((res) => {
      const r = indexedDB.open("pu-cache", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("kv");
      r.onsuccess = () => res(r.result); r.onerror = () => res(null);
    });
    return this.db;
  },
  async get(k) { const d = await this.open(); if (!d) return null; return new Promise(r => { const q = d.transaction("kv").objectStore("kv").get(k); q.onsuccess = () => r(q.result ?? null); q.onerror = () => r(null); }); },
  async set(k, v) { const d = await this.open(); if (!d) return; d.transaction("kv", "readwrite").objectStore("kv").put(v, k); },
  async del(k) { const d = await this.open(); if (!d) return; d.transaction("kv", "readwrite").objectStore("kv").delete(k); },
  async keys() { const d = await this.open(); if (!d) return []; return new Promise(r => { const q = d.transaction("kv").objectStore("kv").getAllKeys(); q.onsuccess = () => r(q.result); q.onerror = () => r([]); }); }
};
let OFFLINE = !navigator.onLine;

async function api(path, method = "GET", body) {
  const key = "GET:" + path;
  try {
    const r = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || j._body || ("HTTP " + r.status));
    if (method === "GET") { IDB.set(key, j); if (OFFLINE) { OFFLINE = false; renderOffline(); } }
    else { IDB.set("dirty", 1); }
    return j;
  } catch (e) {
    if (method !== "GET") throw e;
    const hit = await IDB.get(key);
    if (hit !== null) { if (!OFFLINE) { OFFLINE = true; renderOffline(); } return hit; }
    throw e;
  }
}
async function flushDirty() {
  // when the engine becomes reachable again, just re-sync the read model
  if (!navigator.onLine || (await IDB.get("dirty")) !== 1) return;
  try { await api("/api/bootstrap"); await IDB.del("dirty"); toast("همگام‌سازی با موتور محلی انجام شد"); } catch (e) {}
}
function toast(msg, bad) {
  $("#toast")?.remove();
  const t = document.createElement("div"); t.id = "toast"; t.className = "toast";
  t.style.borderColor = bad ? "#6a2638" : "#2a3e60"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 3200);
}
const progName = (id) => S.programs.find(p => p.id === id)?.title_fa || id;
const progIcon = { "syrian-law": "⚖️", "british-politics": "🏛", "us-cyber": "🛡", "us-intel": "🕵️" };
const today = todayISO();

async function boot() {
  const b = await api("/api/bootstrap");
  UID = b.user.id; S.programs = b.programs;
  try { S.dash = await api(`/api/dashboard?uid=${UID}`); } catch (e) { console.warn(e); }
  $("#sidePoints").textContent = fa(S.dash?.programs?.reduce((a, p) => a + (p.points || 0), 0) || 0);
  renderOffline();
  flushDirty();
  route();
}
function renderOffline() {
  $("#sideOffline").innerHTML = OFFLINE
    ? `<span class="badge warn">حالت آفلاین</span> نمایش از حافظه محلی دستگاه؛ ثبت‌ها به موتور محلی نیاز دارد.`
    : `<span class="badge ok">آفلاین‌آماده</span> داده‌ها روی همین دستگاه ذخیره می‌شوند.`;
}
window.addEventListener("online", renderOffline); window.addEventListener("offline", renderOffline);

/* ---------------- Dashboard (mobile-first) ---------------- */
async function viewDash() {
  S.dash = await api(`/api/dashboard?uid=${UID}`);
  let reminders = null;
  try { reminders = await api(`/api/reminders?uid=${UID}`); } catch (e) {}
  const totalPts = S.dash.programs.reduce((a, p) => a + (p.points || 0), 0);
  $("#sidePoints").textContent = fa(totalPts);
  const carried = S.dash.programs.filter(p => p.plan.carried.length);
  const first = S.dash.programs.map(p => ({ p, t: p.plan.today })).find(x => x.t && x.t.blocked_by_carryover)
             || S.dash.programs.map(p => ({ p, t: p.plan.today })).find(x => x.t);
  const hour = new Date().getHours();
  const greet = hour < 12 ? "صبح بخیر" : hour < 18 ? "ظهر بخیر" : "شب بخیر";

  $("#view").innerHTML = `
    <div class="row between" style="margin-bottom:14px">
      <div><h1>${greet} 👋</h1>
        <div class="sub">${DAYS[new Date().getDay()]} • ${jalali(new Date())}</div></div>
      <div class="badge ${carried.length ? 'warn' : 'ok'}">${carried.length ? fa(carried.length) + ' درس ناتمام' : 'همه‌چیز مرتب'}</div>
    </div>

    ${first && first.t ? `
      <div class="hero ${first.t.blocked_by_carryover ? 'carry' : ''}" style="margin-bottom:14px">
        <div class="row between" style="margin-bottom:8px">
          <span class="badge ${first.t.blocked_by_carryover ? 'warn' : 'acc'}">
            ${first.t.blocked_by_carryover ? '⏳ درس ناتمام — اولویت امروز' : '▶ ادامه مطالعه'}</span>
          <span class="tiny">${esc(first.p.program.title_fa)}</span>
        </div>
        <div class="speech" style="font-size:17px;line-height:1.5">${esc(first.t.title)}</div>
        <div class="sub" style="margin:5px 0 14px">سرفصل: ${esc(first.t.topic || '—')}</div>
        <div class="row">
          <a class="btn pri" href="#/class?c=${encodeURIComponent(first.t.course_id)}&i=${first.t.topic_index}">🎓 ورود به کلاس</a>
          <button class="btn ok" onclick="markDone('${first.p.program.id}','${first.t.course_id}',${first.t.topic_index},'done')">✓ تکمیل</button>
        </div>
      </div>` : `
      <div class="hero" style="margin-bottom:14px">
        <div class="speech" style="font-size:16px">🏆 همه دروس در دسترس تکمیل شده‌اند</div>
        <div class="sub" style="margin-top:6px">می‌توانید وارد آزمون، شبیه‌سازی یا دفاع جامع شوید.</div>
      </div>`}

    ${reminders && reminders.items.length ? `
      <div class="card tight" style="margin-bottom:14px;border-color:rgba(91,140,255,.3)">
        <div class="row between"><span class="tiny">🔔 یادآوری امروز — ساعت ${esc(reminders.at)}</span>
          <a class="tiny" href="#/settings">تنظیم</a></div>
        <div class="row" style="margin-top:6px;gap:6px">
          ${reminders.items.map(i => `<span class="badge">${esc(i.program_id === 'syrian-law' ? 'حقوق' : i.program_id === 'british-politics' ? 'سیاست' : i.program_id === 'us-cyber' ? 'سایبری' : 'اطلاعات')} · ${fa(i.minutes)}′</span>`).join("")}
        </div>
      </div>` : ""}

    <h2 style="margin-top:6px">رشته‌های من</h2>
    <div class="grid g4">
      ${S.dash.programs.map(p => {
        const t = p.plan.today;
        const isCarry = p.plan.carried.length > 0;
        return `<a class="card tap" href="#/study?p=${p.program.id}" style="display:block;color:inherit">
          <div class="row between" style="margin-bottom:10px">
            <div class="row" style="gap:8px">
              <span style="font-size:22px">${progIcon[p.program.id]}</span>
              <div><div class="speech" style="font-size:13.5px">${esc(p.program.title_fa)}</div>
                <div class="tiny">${fa(p.courses)} درس • ترم ${fa(Math.max(1, Math.ceil((p.courses_done || 0) / 3)))}</div></div>
            </div>
            <div class="ring" style="--p:${Math.min(100, p.progress_pct)};--sz:44px"></div>
          </div>
          ${t ? `<div class="card tight" style="background:rgba(0,0,0,.22);border-color:${isCarry ? 'rgba(255,182,72,.35)' : 'var(--line-soft)'}">
              ${isCarry ? '<span class="badge warn" style="margin-bottom:5px">⏳ ناتمام</span>' : ''}
              <div style="font-size:13px;font-weight:600;line-height:1.5">${esc(t.topic || t.title)}</div>
            </div>` : `<div class="tiny">تکمیل‌شده ✓</div>`}
          <div class="row between" style="margin-top:10px">
            <span class="tiny">معدل ${p.gpa ? fa(p.gpa) : '—'} • ${fa(p.progress_pct)}٪</span>
            <span class="tiny" style="color:var(--brand)">شروع ←</span>
          </div>
        </a>`;
      }).join("")}
    </div>

    <div class="grid g3" style="margin-top:16px">
      <a class="card tap" href="#/defence" style="color:inherit">
        <div style="font-size:24px">🏅</div><div class="speech" style="margin-top:6px;font-size:13px">دفاع جامع پایان ترم</div>
        <div class="tiny">آزمون شفاهی از کل دروس ترم</div></a>
      <a class="card tap" href="#/translate" style="color:inherit">
        <div style="font-size:24px">🌐</div><div class="speech" style="margin-top:6px;font-size:13px">ترجمه منابع</div>
        <div class="tiny">سه‌زبانه با حفظ ساختار</div></a>
      <a class="card tap" href="#/sim" style="color:inherit">
        <div style="font-size:24px">🧪</div><div class="speech" style="margin-top:6px;font-size:13px">شبیه‌سازی</div>
        <div class="tiny">تمرین عملی امن</div></a>
    </div>

    <div class="disclaimer" style="margin-top:18px">
      این برنامه ابزار آموزشی شخصی است و مدرک دانشگاهی رسمی اعطا نمی‌کند.
    </div>`;
}

/* ---------------- Study today (mobile session view) ---------------- */
async function viewStudy(params) {
  const pid = params.get("p") || S.programs[0].id;
  const [plan, budget] = await Promise.all([
    api(`/api/plan?uid=${UID}&program_id=${pid}`),
    api(`/api/settings?uid=${UID}`).catch(() => null)
  ]);
  const t = plan.today;
  const course = t ? await api(`/api/course/${encodeURIComponent(t.course_id)}`) : null;
  const topics = course?.syllabus || [];
  const blk = budget?.budget?.blocks?.find(b => b.program_id === pid);
  $("#view").innerHTML = `
    <div class="row between" style="margin-bottom:10px">
      <div><h1>برنامه امروز</h1><div class="sub">${esc(progName(pid))} • ${jalali(new Date(plan.day + "T00:00:00"))}</div></div>
      ${blk ? `<span class="badge acc">⏱ ${fa(blk.minutes)} دقیقه</span>` : ""}
    </div>
    <div class="tabs">${S.programs.map(p => `<button class="${p.id === pid ? 'on' : ''}" onclick="location.hash='#/study?p=${p.id}'">${progIcon[p.id]} ${esc(p.title_fa.split(' ')[0])}</button>`).join("")}</div>
    ${plan.carried.length ? `<div class="card" style="margin-bottom:12px;border-color:rgba(255,182,72,.4);background:var(--warn-bg)">
      <div class="row between"><b style="color:var(--warn-ink);font-size:13px">⏳ درس ناتمام از روزهای قبل</b><span class="badge warn">${fa(plan.carried.length)}</span></div>
      <ul class="clean" style="margin-top:6px">${plan.carried.map(c => `<li style="color:var(--warn-ink);font-size:12.5px"><b>${esc(c.title)}</b> — ${esc(c.topic || '')}<div class="tiny">از ${esc(c.origin_day)}</div></li>`).join("")}</ul>
      <div class="tiny" style="margin-top:4px">تا تکمیل این درس، درس جدید فعال نمی‌شود.</div>
    </div>` : ""}
    ${!t ? `<div class="empty"><div class="big">🏆</div>همه سرفصل‌ها تکمیل شده‌اند</div>` : `
    <div class="hero ${t.blocked_by_carryover ? 'carry' : ''}">
      <div class="row between" style="margin-bottom:8px">
        <span class="badge ${t.blocked_by_carryover ? 'warn' : 'acc'}">${t.blocked_by_carryover ? 'درس ناتمام' : 'جلسه امروز'}</span>
        <span class="tiny">سرفصل ${fa(t.topic_index + 1)} از ${fa(topics.length)}</span>
      </div>
      <div class="speech" style="font-size:16px;line-height:1.55">${esc(t.title)}</div>
      <div style="font-size:15px;margin:10px 0 4px;line-height:1.7">📌 ${esc(t.topic)}</div>
      ${t.review ? `<div class="sub">🔁 مرور: ${esc(t.review)}</div>` : ""}
      <div class="bar" style="margin-top:12px"><i style="width:${Math.round((t.topic_index / Math.max(1, topics.length)) * 100)}%"></i></div>
    </div>
    <div class="card tight" id="timerCard" style="margin-top:12px">
      <div class="row between">
        <span class="tiny">⏱ زمان مطالعه امروز: <b id="timeToday">—</b></span>
        <button class="btn sm pri" id="timerBtn"
          onclick="toggleTimer('${pid}','${t.course_id}',${t.topic_index})">شروع جلسه</button>
      </div>
      <div class="tiny" style="margin-top:4px" id="timerStatus">زمان واقعی مطالعه ثبت می‌شود</div>
    </div>
    <div class="actionbar">
      <button class="btn ok" style="flex:1" onclick="markDone('${pid}','${t.course_id}',${t.topic_index},'done')">✓ تکمیل کردم</button>
      <button class="btn" onclick="markDone('${pid}','${t.course_id}',${t.topic_index},'carried')">⏸ ناتمام</button>
    </div>
    <div class="grid g2" style="margin-top:14px">
      <a class="btn pri block" href="#/class?c=${encodeURIComponent(t.course_id)}&i=${t.topic_index}">🎓 کلاس استاد</a>
      <a class="btn block" href="#/translate?c=${encodeURIComponent(t.course_id)}&i=${t.topic_index}">🌐 ترجمه جلسه</a>
    </div>
    <div class="card" style="margin-top:14px">
      <h3>سرفصل‌های درس</h3>
      <ol style="margin:6px 0;padding-inline-start:18px;font-size:12.5px;line-height:2">
        ${topics.map((x, i) => `<li style="${i < t.topic_index ? 'color:var(--ink-3);text-decoration:line-through' : i === t.topic_index ? 'color:var(--ink);font-weight:700' : 'color:var(--ink-2)'}">${esc(x)}</li>`).join("")}
      </ol>
    </div>`}`;
}

window.markDone = async (pid, cid, ti, st) => {
  try {
    await api("/api/plan/mark", "POST", { uid: UID, program_id: pid, course_id: cid, topic_index: ti, status: st });
    toast(st === "done" ? "سرفصل ثبت شد — ۱۰ امتیاز" : "به فردا منتقل شد و از بین نمی‌رود");
    if (location.hash.includes("/study")) {
      const p = new URLSearchParams(location.hash.split("?")[1] || "").get("p") || pid;
      await viewStudy(new URLSearchParams({ p }));
    } else { await viewDash(); }
  } catch (e) { toast("خطا: " + e.message, true); }
};

/* ---------------- study timer (real minutes, persisted) ---------------- */
let TIMER = { id: null, t0: 0, tick: null };

async function refreshTodayMinutes() {
  try {
    const t = await api(`/api/study/time?uid=${UID}&days=1`);
    const el = document.querySelector("#timeToday");
    if (el) el.textContent = fa(t.today_minutes) + " دقیقه";
  } catch (e) {}
}
window.toggleTimer = async (pid, cid, ti) => {
  const btn = document.querySelector("#timerBtn");
  const st = document.querySelector("#timerStatus");
  if (TIMER.id) {
    clearInterval(TIMER.tick);
    try {
      const r = await api("/api/study/stop", "POST", { uid: UID, id: TIMER.id });
      toast(`جلسه ثبت شد: ${r.minutes} دقیقه`);
    } catch (e) { toast(e.message, true); }
    TIMER = { id: null, t0: 0, tick: null };
    if (btn) { btn.textContent = "شروع جلسه"; btn.classList.add("pri"); }
    if (st) st.textContent = "زمان واقعی مطالعه ثبت می‌شود";
    refreshTodayMinutes();
    return;
  }
  try {
    const r = await api("/api/study/start", "POST", { uid: UID, program_id: pid, course_id: cid, topic_index: ti });
    TIMER = { id: r.id, t0: Date.now(), tick: null };
    if (btn) { btn.textContent = "پایان جلسه"; btn.classList.remove("pri"); }
    TIMER.tick = setInterval(() => {
      const secs = Math.floor((Date.now() - TIMER.t0) / 1000);
      const m = Math.floor(secs / 60), s2 = secs % 60;
      const el = document.querySelector("#timerStatus");
      if (el) el.textContent = `در حال مطالعه — ${m.toString().padStart(2,"0")}:${s2.toString().padStart(2,"0")}`;
    }, 1000);
  } catch (e) { toast(e.message, true); }
};

/* stops a running timer if the student navigates away */
window.flushTimer = async () => {
  if (!TIMER.id) return;
  clearInterval(TIMER.tick);
  try { await api("/api/study/stop", "POST", { uid: UID, id: TIMER.id }); } catch (e) {}
  TIMER = { id: null, t0: 0, tick: null };
};

/* ---------------- Calendar / weekly ---------------- */
async function viewCalendar() {
  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(); d.setDate(d.getDate() + i);
    days.push({ iso: d.toLocaleDateString("en-CA"), name: DAYS[d.getDay()] });
  }
  const rows = [];
  for (const d of days) {
    const dash = await api(`/api/dashboard?uid=${UID}&day=${d.iso}`);
    rows.push({ ...d, programs: dash.programs });
  }
  $("#view").innerHTML = `
    <h1>تقویم آموزشی ۷ روز آینده</h1>
    <div class="sub" style="margin-bottom:14px">برنامه هر روز از روی درس‌های ناتمام و پیش‌نیازها ساخته می‌شود.</div>
    <div class="grid g3">${rows.map(r => `<div class="card">
      <div class="row between"><h3>${r.name}</h3><span class="badge">${r.iso}</span></div>
      ${r.programs.map(p => `<div style="border-top:1px dashed var(--line);padding:8px 0;font-size:12.5px">
        <b>${progIcon[p.program.id]} ${esc(p.program.title_fa)}</b><br>
        ${p.plan.carried.length ? `<span class="badge warn">ناتمام</span> ${esc(p.plan.carried[0].topic || '')}` :
          p.plan.today ? `<span class="sub">${esc(p.plan.today.topic || '')}</span>` : `<span class="sub">تکمیل‌شده</span>`}
      </div>`).join("")}
    </div>`).join("")}</div>`;
}

/* ---------------- Library ---------------- */
async function viewLibrary() {
  const [res, glos] = await Promise.all([api("/api/resources"), api("/api/glossary")]);
  $("#view").innerHTML = `
    <h1>کتابخانه علمی و منابع سه‌زبانه</h1>
    <div class="sub" style="margin-bottom:12px">${fa(res.length)} منبع ثبت‌شده — دسترسی فقط از مسیرهای قانونی رسمی.</div>
    <div class="card" style="margin-bottom:14px">
      <div class="row"><input id="q" placeholder="جست‌وجو در عنوان/نویسنده/ناشر…" oninput="libFilter()" style="flex:2;min-width:220px">
      <select id="fp" onchange="libFilter()" style="flex:1"><option value="">همه رشته‌ها</option>${S.programs.map(p => `<option value="${p.id}">${esc(p.title_fa)}</option>`).join("")}</select>
      <select id="fl" onchange="libFilter()" style="flex:1"><option value="">همه زبان‌ها</option><option value="ar">عربی</option><option value="en">انگلیسی</option><option value="fa">فارسی</option></select></div>
    </div>
    <div class="grid g2" id="resList">${res.map(resCard).join("")}</div>
    <h2>واژه‌نامه اصطلاحات تخصصی</h2>
    <div class="card"><input placeholder="جست‌وجو در اصطلاحات (انگلیسی/فارسی/عربی)…" oninput="glosFilter(this.value)" style="margin-bottom:10px">
      <div id="glosList">${glos.map(g => `<div class="row" style="border-bottom:1px dashed var(--line);padding:7px 0;font-size:13px"><span class="badge acc mono" style="min-width:150px">${esc(g.term_en)}</span><span>${esc(g.term_fa)}</span><span class="sub">${esc(g.term_ar)}</span></div>`).join("")}</div>
    </div>`;
  window._res = res; window._glos = glos;
}
function resCard(r) {
  const lc = r.legal_status === "copyright-restricted" ? "warn" : "ok";
  const lt = { open: "باز/professional", "public-domain": "مالکیت عمومی", "copyright-restricted": "حق‌نشر" }[r.legal_status] || r.legal_status;
  return `<div class="card" data-prog="${r.program_id || ''}" data-lang="${r.lang}" data-text="${esc((r.title + r.author + r.publisher).toLowerCase())}">
    <div class="row between"><span class="badge ${lc}">${esc(lt)}</span><span class="badge">${r.lang === 'ar' ? 'عربی' : 'انگلیسی'}</span></div>
    <h3 style="margin:8px 0 4px">${esc(r.title)}</h3>
    <div class="sub">${esc(r.author)} — ${esc(r.publisher)} (${r.year})</div>
    <div class="sub" style="margin:6px 0">نوع: ${esc(r.type)} • ${esc(progName(r.program_id))}</div>
    <div class="row between"><span class="sub">دانلود: ${esc(r.download)}</span>
      ${r.url ? `<a class="btn sm" href="${esc(r.url)}" target="_blank" rel="noopener">منبع رسمی ↗</a>` : ""}</div>
  </div>`;
}
window.libFilter = () => {
  const q = $("#q").value.toLowerCase(), p = $("#fp").value, l = $("#fl").value;
  let vis = 0;
  $$("#resList .card").forEach(c => {
    const ok = (!q || c.dataset.text.includes(q)) && (!p || c.dataset.prog === p) && (!l || c.dataset.lang === l);
    c.style.display = ok ? "" : "none"; if (ok) vis++;
  });
  $("#view").querySelector(".sub").textContent = `${fa(vis)} منبع نمایش داده می‌شود — دسترسی فقط از مسیرهای قانونی رسمی.`;
};
window.glosFilter = (q) => {
  q = q.toLowerCase();
  $$("#glosList > div").forEach(d => d.style.display = (!q || d.textContent.toLowerCase().includes(q)) ? "" : "none");
};

/* ---------------- Lecture class ---------------- */
async function viewClass(params) {
  let cid = params.get("c"), ti = +(params.get("i") || 0);
  if (!cid) {
    const first = S.dash?.programs[0]?.plan?.today;
    if (first) cid = first.course_id;
    else { $("#view").innerHTML = `<div class="card">ابتدا از داشبورد یک درس انتخاب کنید.</div>`; return; }
  }
  const [course, lec, quiz] = await Promise.all([
    api(`/api/course/${encodeURIComponent(cid)}`),
    api(`/api/lesson?course_id=${encodeURIComponent(cid)}&topic_index=${ti}`),
    api(`/api/quiz?course_id=${encodeURIComponent(cid)}&topic_index=${ti}&n=4&kind=stage`)
  ]);
  $("#view").innerHTML = `
    <div class="tabs">
      <button onclick="location.hash='#/study?p=${cid.split(':')[0]}'">← بازگشت به برنامه</button>
      <button class="on">کلاس استاد</button>
    </div>
    <div class="row between"><div><h1>${esc(course.title_fa)}</h1><div class="sub">جلسه ${fa(ti + 1)} — ${esc(lec.topic)}</div></div>
      <span class="badge">${lec.generated_by === 'local' ? 'موتور محلی' : lec.generated_by}</span></div>
    <div class="disclaimer" style="margin:12px 0">${esc(lec.disclaimer)}</div>
    <div class="grid g2">
      <div class="card">
        ${lec.paragraphs.map(p => `<div style="margin-bottom:12px">
          <span class="badge ${p.kind === 'pitfall' ? 'warn' : p.kind === 'example' ? 'ok' : p.kind === 'ai-draft' ? 'acc' : ''}">${p.kind}</span>
          <div style="margin-top:6px;font-size:13.5px;line-height:1.9">${esc(p.text)}</div></div>`).join("")}
      </div>
      <div>
        <div class="card" style="margin-bottom:14px"><h3>اهداف یادگیری</h3>
          <ul class="clean" style="font-size:13px">${lec.objectives.map(o => `<li>🎯 ${esc(o)}</li>`).join("")}</ul></div>
        <div class="card"><h3>منبع اصلی (از کتابخانه)</h3>
          <ul class="clean">${lec.sources.map(s => `<li>📗 ${esc(s.title)}<br><a href="${esc(s.url)}" target="_blank" rel="noopener">مشاهده منبع ↗</a></li>`).join("")}</ul>
          <div class="sub">متن بالا تدریس استاد است و جای منبع اصلی را نمی‌گیرد.</div></div>
      </div>
    </div>
    <div class="card" style="margin-top:14px"><h3>آزمون مرحله‌ای این جلسه</h3>
      <form id="qz">${quiz.map((q, i) => `<div style="margin-bottom:10px"><div style="font-size:13px;margin-bottom:4px">${fa(i + 1)}) ${esc(q.q)}</div>
        ${q.type === 'mcq' ? q.options.map((o, j) => `<label class="opt"><input type="radio" name="q${q.qid}" value="${j}"> ${esc(o)}</label>`).join("") : `<textarea name="q${q.qid}" placeholder="پاسخ تشریحی…"></textarea>`}</div>`).join("")}
        <button class="btn pri" type="button" onclick="submitInlineQuiz('${cid}','${lec.topic}')">ثبت آزمون</button></form>
      <div id="qzOut"></div>
    </div>`;
  window._quiz = quiz;
}
window.submitInlineQuiz = async (cid, topic) => {
  const answers = window._quiz.map(q => q.type === "mcq" ? (document.querySelector(`input[name="q${q.qid}"]:checked`) ? +document.querySelector(`input[name="q${q.qid}"]:checked`).value : -1) : (document.querySelector(`textarea[name="q${q.qid}"]`)?.value || ""));
  const r = await api("/api/exam/submit", "POST", { uid: UID, course_id: cid, kind: "stage", title: "آزمون مرحله‌ای: " + topic, answers, items: window._quiz });
  $("#qzOut").innerHTML = `<div class="card ok" style="margin-top:10px">نمره: <b>${fa(r.pct)}٪</b> — ثبت شد. ${r.weak.length ? "نقاط ضعف: " + r.weak.length + " مورد" : "همه پاسخ‌ها درست بود."}</div>`;
};

/* ---------------- Exam center ---------------- */
async function viewExam() {
  $("#view").innerHTML = `
    <h1>آزمون و ارزیابی</h1>
    <div class="sub" style="margin-bottom:14px">آزمون‌ها بر اساس سرفصل درس ساخته می‌شوند و در کارنامه ثبت می‌شوند.</div>
    <div class="card" style="margin-bottom:14px">
      <div class="grid g3">
        <div><label class="sub">رشته</label><select id="ep">${S.programs.map(p => `<option value="${p.id}">${esc(p.title_fa)}</option>`).join("")}</select></div>
        <div><label class="sub">درس</label><select id="ec" onchange="loadExams()"></select></div>
        <div><label class="sub">سرفصل (جلسه)</label><select id="ei" onchange="loadExams()"></select></div>
      </div>
      <div class="row" style="margin-top:12px"><button class="btn pri" onclick="startExam('quiz')">آزمون تستی</button>
        <button class="btn" onclick="startExam('midterm')">میان‌ترم</button>
        <button class="btn" onclick="startExam('final')">پایان‌ترم</button></div>
      <label class="field" style="margin-top:12px"><span>حالت زمان‌دار</span>
        <select id="exTimer"><option value="0">بدون محدودیت</option><option value="300">۵ دقیقه</option>
          <option value="600">۱۰ دقیقه</option><option value="1200">۲۰ دقیقه</option></select></label>
    </div>
    <div id="examOut"></div>`;
  $("#ep").value = S.dash?.programs?.[0]?.program.id || S.programs[0].id;
  await fillCourses($("#ep").value);
  $("#ep").onchange = async () => { await fillCourses($("#ep").value); loadExams(); };
  await loadExams();
}
async function fillCourses(pid) {
  const cs = await api(`/api/programs/${pid}/courses`);
  window._courses = cs;
  $("#ec").innerHTML = cs.map(c => `<option value="${c.id}">${esc(c.title_fa)}</option>`).join("");
  $("#ei").innerHTML = cs[0].syllabus.map((t, i) => `<option value="${i}">${fa(i + 1)}. ${esc(t)}</option>`).join("");
  loadExams();
}
window.loadExams = async () => {
  const cid = $("#ec").value; if (!cid) return;
  const c = window._courses.find(x => x.id === cid);
  $("#ei").innerHTML = c.syllabus.map((t, i) => `<option value="${i}">${fa(i + 1)}. ${esc(t)}</option>`).join("");
  try {
    const t = await api(`/api/transcript?uid=${UID}&program_id=${cid.split(":")[0]}`);
    const mine = t.courses.filter(x => x.course_id === cid);
    $("#examOut").innerHTML = `<h2>سابقه ثبت‌شده</h2>` + (mine.length ? mine.map(m => `<div class="card tight" style="margin-bottom:8px">${esc(m.title)} — نمره <b>${fa(m.score)}</b> (${m.letter})</div>`).join("") : `<div class="card toony"><div class="sub">هنوز نمره‌ای ثبت نشده.</div></div>`);
    $("#examOut").innerHTML = `<h2>وضعیت درس</h2><div class="card"><div class="row between"><span>${esc(c.title_fa)}</span><span class="badge">${mine.length ? "نمره ثبت‌شده: " + fa(mine[0].score) : "در انتظار"}</span></div>
      <div class="sub" style="margin-top:6px">${esc(c.title_en)} — ${fa(c.credits)} واحد — ${esc(c.level)}</div></div><div id="examLive"></div>`;
  } catch (e) {}
};
window.startExam = async (kind) => {
  const cid = $("#ec").value, ti = +$("#ei").value;
  const c = window._courses.find(x => x.id === cid);
  const items = await api(`/api/quiz?course_id=${encodeURIComponent(cid)}&topic_index=${ti}&kind=${encodeURIComponent(kind)}&n=5`);
  window._examQ = { items, kind, cid, topic: c.syllabus[ti] };
  $("#examLive").innerHTML = `<div class="card" style="margin-top:14px"><div class="row between"><h3>${kind === 'quiz' ? 'آزمون تستی' : kind === 'midterm' ? 'میان‌ترم' : 'پایان‌ترم'} — ${esc(c.syllabus[ti])}</h3><span class="badge">${items.length} سؤال</span></div>
    ${items.map((q, i) => `<div style="margin:12px 0"><div style="font-size:13px">${fa(i + 1)}) ${esc(q.q)}</div>
      ${q.type === 'mcq' ? q.options.map((o, j) => `<label class="opt"><input type="radio" name="x${q.qid}" value="${j}"> ${esc(o)}</label>`).join("") : `<textarea name="x${q.qid}" placeholder="پاسخ تشریحی…"></textarea>`}</div>`).join("")}
    <div class="row between" style="margin:10px 0"><span class="badge" id="exClock">—</span>
      <button class="btn pri" onclick="finishExam()">ثبت و نمره‌دهی</button></div><div id="exRes"></div></div>`;
  startExamClock();
  location.hash = "#/exam";
};
window.startExamClock = () => {
  clearInterval(window._exTick);
  const limit = +(document.querySelector("#exTimer")?.value || 0);
  window._examQ.limit = limit;
  window._examQ.t0 = Date.now();
  const el = document.querySelector("#exClock");
  if (!el) return;
  if (!limit) { el.textContent = "بدون محدودیت زمانی"; return; }
  const tick = () => {
    const left = Math.max(0, limit - Math.floor((Date.now() - window._examQ.t0) / 1000));
    const m = Math.floor(left / 60), s2 = left % 60;
    el.textContent = `⏱ ${m}:${String(s2).padStart(2, "0")}`;
    el.className = "badge " + (left < 30 ? "bad" : left < 90 ? "warn" : "acc");
    if (left === 0) { clearInterval(window._exTick); toast("زمان تمام شد — پاسخ‌ها ثبت می‌شود", true); finishExam(); }
  };
  tick();
  window._exTick = setInterval(tick, 1000);
};
window.finishExam = async () => {
  clearInterval(window._exTick);
  const { items, kind, cid, topic } = window._examQ;
  const answers = items.map(q => q.type === "mcq" ? (document.querySelector(`input[name="x${q.qid}"]:checked`) ? +document.querySelector(`input[name="x${q.qid}"]:checked`).value : -1) : (document.querySelector(`textarea[name="x${q.qid}"]`)?.value || ""));
  const elapsed = window._examQ.t0 ? Math.floor((Date.now() - window._examQ.t0) / 1000) : null;
  const r = await api("/api/exam/submit", "POST", { uid: UID, course_id: cid, kind, title: topic,
    answers, items, elapsed_s: elapsed, limit_s: window._examQ.limit || null });
  $("#exRes").innerHTML = `<div class="card ok" style="margin-top:10px"><b>نمره شما: ${fa(r.pct)}٪</b> — در کارنامه ثبت شد.
    ${r.weak.length ? `<div class="sub" style="margin-top:6px">⚠ نیازمند مرور: ${r.weak.map(esc).join('؛ ')}</div>` : `<div class="sub">بدون نقطه ضعف.</div>`}</div>`;
};

/* ---------------- Simulations ---------------- */
async function viewSim() {
  $("#view").innerHTML = `<h1>مرکز شبیه‌سازی</h1><div class="sub" style="margin-bottom:14px">محیط‌های تمرینی ایمن و آموزشی. همه در این برنامه اجرا می‌شوند.</div><div id="simOut"></div>`;
  const out = $("#simOut");
  let html = "";
  for (const p of S.programs) {
    const list = await api(`/api/sim/list?program_id=${p.id}`);
    html += `<h2>${progIcon[p.id]} ${esc(p.title_fa)}</h2><div class="grid g3">${list.map(s => `<div class="card">
      <h3>${esc(s.title)}</h3><div class="sub">${esc(s.brief)}</div>
      <div class="row between" style="margin-top:10px"><span class="badge">${fa(s.steps)} مرحله</span>
        <button class="btn pri sm" onclick="openSim('${p.id}','${s.id}')">شروع</button></div></div>`).join("")}</div>`;
  }
  out.innerHTML = html;
}
window.openSim = async (pid, sid) => {
  const st = await api(`/api/sim/steps?program_id=${pid}&scenario_id=${sid}`);
  window._simActive = { pid, sid, steps: st.steps, title: st.title };
  $("#simOut").innerHTML = `<div class="card"><div class="row between"><h3>${esc(st.title)}</h3><button class="btn sm" onclick="viewSim()">بازگشت</button></div>
    <div class="sub" style="margin-bottom:10px">${esc(st.brief)}</div>
    ${st.steps.map((q, i) => `<div style="margin:10px 0"><div style="font-size:13px">${fa(i + 1)}) ${esc(q.q)}</div>
      ${q.options.map((o, j) => `<label class="opt"><input type="radio" name="s${i}" value="${j}"> ${esc(o)}</label>`).join("")}</div>`).join("")}
    <button class="btn pri" onclick="submitSim()">پایان شبیه‌سازی و ثبت نتیجه</button><div id="simRes"></div></div>`;
};
window.submitSim = async () => {
  const { pid, sid, steps } = window._simActive;
  const answers = steps.map((_, i) => { const el = document.querySelector(`input[name="s${i}"]:checked`); return el ? +el.value : -1; });
  if (answers.includes(-1)) return toast("به همه مراحل پاسخ دهید", true);
  const r = await api("/api/sim/run", "POST", { uid: UID, program_id: pid, scenario_id: sid, answers });
  $("#simRes").innerHTML = `<div class="card ok" style="margin-top:10px"><b>امتیاز: ${fa(r.score)}٪</b> — در کارنامه ثبت شد.
    <ul class="clean" style="margin-top:8px">${r.detail.map(d => `<li>${d.ok ? "✓" : "✗"} ${esc(d.q)}<br><span class="sub">انتخاب شما: ${esc(d.chosen)} — صحیح: ${esc(d.correct)}</span></li>`).join("")}</ul></div>`;
};

/* ---------------- Oral exam ---------------- */
async function viewOral() {
  $("#view").innerHTML = `
    <h1>آزمون شفاهی و دفاع از دانش</h1>
    <div class="sub" style="margin-bottom:14px">ممتحن هوشمند بر اساس سرفصل درس می‌پرسد، استدلال می‌خواهد و حفظی‌بودن را جریمه می‌کند.</div>
    <div class="card" style="margin-bottom:14px"><div class="grid g2">
      <div><label class="sub">رشته</label><select id="op">${S.programs.map(p => `<option value="${p.id}">${esc(p.title_fa)}</option>`).join("")}</select></div>
      <div><label class="sub">درس</label><select id="oc"></select></div></div>
      <div class="row" style="margin-top:12px"><button class="btn pri" onclick="startOral()">شروع جلسه دفاع</button></div>
    </div><div id="oralOut"></div>`;
  $("#op").onchange = async () => fillOralCourses($("#op").value);
  await fillOralCourses($("#op").value);
}
async function fillOralCourses(pid) {
  const cs = await api(`/api/programs/${pid}/courses`);
  window._oralCourses = cs;
  $("#oc").innerHTML = cs.map(c => `<option value="${c.id}">${esc(c.title_fa)}</option>`).join("");
}
window.startOral = async () => {
  const cid = $("#oc").value;
  const s = await api("/api/oral/start", "POST", { uid: UID, course_id: cid, kind: "defense" });
  window._oral = s;
  $("#oralOut").innerHTML = `<div class="card"><h3>پرسش‌های ممتحن</h3>
    <div class="sub" style="margin-bottom:10px">هر پرسش را جداگانه پاسخ دهید؛ ارزیابی به ازای هر پاسخ انجام می‌شود.</div>
    ${s.questions.map((q, i) => `<div style="margin-bottom:14px">
      <div style="font-size:13.5px;margin-bottom:5px">${fa(i + 1)}) ${esc(q.q)}</div>
      <textarea data-oq="${i}" placeholder="پاسخ خود را با استدلال و مثال بنویسید…" style="min-height:70px"></textarea>
    </div>`).join("")}
    <button class="btn pri" onclick="finishOral()">پایان و ارزیابی هر پاسخ</button>
    <div id="oralRes"></div></div>`;
};
window.finishOral = async () => {
  const cid = $("#oc").value;
  const answers = window._oral.questions.map((_, i) => document.querySelector(`textarea[data-oq="${i}"]`)?.value || "");
  if (answers.every(a => !a.trim())) return toast("حداقل به یک پرسش پاسخ دهید", true);
  const transcript = answers.map((a, i) => `پرسش ${i + 1}: ${window._oral.questions[i].q}\nپاسخ: ${a}`).join("\n\n");
  const r = await api("/api/oral/finish", "POST", {
    uid: UID, course_id: cid, kind: "defense", transcript,
    questions: window._oral.questions, answers
  });
  $("#oralRes").innerHTML = `<div class="card ${r.score >= 65 ? 'ok' : 'carried'}" style="margin-top:12px">
    <b>نمره دفاع: ${fa(r.score)} از ۱۰۰</b>
    <div class="sub" style="margin:8px 0">ارزیابی به تفکیک پرسش:</div>
    <ul class="clean">${(r.per_question || []).map((p, i) => `<li>${fa(i + 1)}) <span class="badge ${p.score >= 60 ? 'ok' : 'bad'}">${fa(p.score)}</span> ${esc(p.note)} — ${esc(p.q.slice(0, 60))}…</li>`).join("")}</ul>
    <ul class="clean">${r.feedback.map(f => `<li>💬 ${esc(f)}</li>`).join("")}</ul></div>`;
};

/* ---------------- Translation (FR-04) ---------------- */
async function viewTranslate(params) {
  const cid = params.get("c") || "";
  const ti = +(params.get("i") || 0);
  const [courses, lexicon] = await Promise.all([
    api(`/api/programs/${S.programs[0].id}/courses`).catch(() => []),
    api("/api/lexicon").catch(() => [])
  ]);
  $("#view").innerHTML = `
    <h1>ترجمه منابع و واژه‌نامه</h1>
    <div class="sub" style="margin-bottom:12px">ترجمه واژه‌نامه‌محور با حفظ ساختار: عنوان، شماره، جدول و ارجاع دست‌نخورده می‌مانند.</div>
    <div class="tabs" id="trTabs">${["درس","متن دلخواه","واژه‌نامه"].map((t,i)=>`<button class="${i===0?'on':''}" onclick="trTab(${i},this)">${t}</button>`).join("")}</div>
    <div id="trLesson">
      <div class="card">
        <label class="field"><span>رشته</span>
          <select id="trProg" onchange="trLoadCourses()">${S.programs.map(p=>`<option value="${p.id}">${esc(p.title_fa)}</option>`).join("")}</select></label>
        <label class="field"><span>درس</span><select id="trCourse"></select></label>
        <label class="field"><span>جلسه</span><select id="trTopic"></select></label>
        <label class="field"><span>زبان مقصد</span>
          <select id="trTarget"><option value="fa">فارسی</option><option value="ar">عربی</option><option value="en">انگلیسی</option></select></label>
        <button class="btn pri block" onclick="doTranslateLesson()">🌐 ترجمه جلسه</button>
      </div>
      <div id="trOut" style="margin-top:12px"></div>
    </div>
    <div id="trDoc" style="display:none">
      <div class="card">
        <label class="field"><span>متن مبدأ (Markdown / متن ساده)</span>
          <textarea id="trText" style="min-height:160px" placeholder="# فصل اول&#10;The court has jurisdiction..."></textarea></label>
        <label class="field"><span>زبان مقصد</span>
          <select id="trDocTarget"><option value="fa">فارسی</option><option value="ar">عربی</option></select></label>
        <button class="btn pri block" onclick="doTranslateDoc()">ترجمه متن</button>
      </div>
      <div id="trDocOut" style="margin-top:12px"></div>
    </div>
    <div id="trLex" style="display:none">
      <div class="card">
        <h3>افزودن اصطلاح</h3>
        <label class="field"><span>اصطلاح انگلیسی</span><input id="lxTerm" placeholder="e.g. mens rea"></label>
        <label class="field"><span>معادل فارسی</span><input id="lxTr" placeholder="عنصر معنوی"></label>
        <button class="btn pri block" onclick="addLex()">افزودن</button>
        <div class="tiny" style="margin-top:6px">اصطلاحات شما در ترجمه‌های بعدی استفاده می‌شوند.</div>
      </div>
      <div class="card" style="margin-top:12px"><h3>واژه‌نامه محلی (${fa(lexicon.length)})</h3>
        <div id="lexList">${lexicon.length ? lexicon.map(l=>`<div class="row between" style="padding:8px 0;border-bottom:1px solid var(--line-soft)"><span class="mono tiny">${esc(l.term)}</span><span>${esc(l.translation)}</span></div>`).join("") : '<div class="tiny">خالی — اولین اصطلاح را اضافه کنید.</div>'}</div>
      </div>
      <div class="card" style="margin-top:12px"><h3>واژه‌نامه تخصصی رشته‌ها</h3><div id="glossList"></div></div>
    </div>`;
  window._trCourses = courses;
  await trLoadCourses();
  if (cid) {
    document.querySelector("#trProg").value = cid.split(":")[0];
    await trLoadCourses();
    document.querySelector("#trCourse").value = cid;
    await trLoadTopics();
    document.querySelector("#trTopic").value = String(ti);
    doTranslateLesson();
  }
  try {
    const g = await api("/api/glossary");
    document.querySelector("#glossList").innerHTML = g.map(x =>
      `<div class="row" style="padding:6px 0;border-bottom:1px solid var(--line-soft);font-size:12.5px">
        <span class="mono tiny" style="min-width:120px">${esc(x.term_en)}</span>
        <span>${esc(x.term_fa)}</span><span class="tiny">${esc(x.term_ar)}</span></div>`).join("");
  } catch (e) {}
}
window.trTab = (i, btn) => {
  document.querySelectorAll("#trTabs button").forEach(b => b.classList.remove("on"));
  btn.classList.add("on");
  ["trLesson","trDoc","trLex"].forEach((id, k) => { const el = document.getElementById(id); if (el) el.style.display = k === i ? "" : "none"; });
};
window.trLoadCourses = async () => {
  const pid = document.querySelector("#trProg").value;
  const cs = await api(`/api/programs/${pid}/courses`);
  window._trCourses = cs;
  document.querySelector("#trCourse").innerHTML = cs.map(c => `<option value="${c.id}">${esc(c.title_fa)}</option>`).join("");
  await trLoadTopics();
};
window.trLoadTopics = async () => {
  const cid = document.querySelector("#trCourse").value;
  const c = (window._trCourses || []).find(x => x.id === cid);
  document.querySelector("#trTopic").innerHTML = (c?.syllabus || []).map((t, i) => `<option value="${i}">${fa(i+1)}. ${esc(t)}</option>`).join("");
};
window.doTranslateLesson = async () => {
  const cid = document.querySelector("#trCourse").value;
  const ti = +document.querySelector("#trTopic").value;
  const target = document.querySelector("#trTarget").value;
  const out = document.querySelector("#trOut");
  out.innerHTML = `<div class="card"><div class="skel" style="width:60%"></div><div class="skel" style="margin-top:10px;width:90%"></div></div>`;
  try {
    const d = await api("/api/translate/lesson", "POST", { course_id: cid, topic_index: ti, target });
    out.innerHTML = renderTranslation(d);
  } catch (e) { out.innerHTML = `<div class="card">${esc(e.message)}</div>`; }
};
window.doTranslateDoc = async () => {
  const text = document.querySelector("#trText").value;
  const target = document.querySelector("#trDocTarget").value;
  const out = document.querySelector("#trDocOut");
  if (!text.trim()) return toast("متن را وارد کنید", true);
  out.innerHTML = `<div class="card"><div class="skel"></div></div>`;
  try { out.innerHTML = renderTranslation(await api("/api/translate/document", "POST", { text, target, title: "" })); }
  catch (e) { out.innerHTML = `<div class="card">${esc(e.message)}</div>`; }
};
window.addLex = async () => {
  const term = document.querySelector("#lxTerm").value.trim();
  const tr = document.querySelector("#lxTr").value.trim();
  if (!term || !tr) return toast("هر دو فیلد لازم است", true);
  try { await api("/api/lexicon", "POST", { term, lang: "en", translation: tr }); toast("اصطلاح اضافه شد"); viewTranslate(new URLSearchParams()); }
  catch (e) { toast(e.message, true); }
};
function renderTranslation(d) {
  const cov = d.terminology_coverage || 0;
  const cls = cov >= 70 ? "ok" : cov >= 40 ? "warn" : "bad";
  const body = (d.blocks || []).map(b => {
    if (b.kind === "heading") return `<div style="font-weight:800;font-size:${20 - b.level * 2}px;margin:16px 0 8px">${esc(b.tr)}</div>`;
    if (b.kind === "list") return `<ul class="clean">${b.items.map(it => `<li>${esc(it.label)} ${esc(it.tr)}</li>`).join("")}</ul>`;
    if (b.kind === "table") return `<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:12.5px;margin:10px 0">${b.tr_rows.map(r => `<tr>${r.map(c => `<td style="border:1px solid var(--line);padding:7px">${esc(c)}</td>`).join("")}</tr>`).join("")}</table></div>`;
    const st = b.stats || {};
    return `<div class="tr-pair">
      <div class="orig">${esc(b.orig || "")}</div>
      <div class="tr">${esc(b.tr || "")}</div>
      ${st.total ? `<div class="stats">پوشش ${fa(st.coverage)}٪</div>` : ""}</div>`;
  }).join("");
  return `<div class="card">
    <div class="row between" style="margin-bottom:10px">
      <span class="badge ${cls}">پوشش اصطلاحات ${fa(cov)}٪</span>
      <span class="badge">${fa(d.block_count || 0)} بلوک</span>
    </div>
    ${body}
    ${d.honest_note ? `<div class="disclaimer" style="margin-top:12px">${esc(d.honest_note)}</div>` : ""}
  </div>`;
}

/* ---------------- Comprehensive semester defence (FR-08) ---------------- */
async function viewDefence() {
  const pid = new URLSearchParams(location.hash.split("?")[1] || "").get("p") || S.programs[0].id;
  const st = await api(`/api/defence/semesters?uid=${UID}&program_id=${pid}`);
  $("#view").innerHTML = `
    <h1>دفاع جامع پایان ترم</h1>
    <div class="sub" style="margin-bottom:12px">آزمون شفاهی از کل دروس یک ترم — آزمونی که فقط با تسلط واقعی قبول می‌شود.</div>
    <div class="tabs">${S.programs.map(p => `<button class="${p.id === pid ? 'on' : ''}" onclick="location.hash='#/defence?p=${p.id}'">${esc(p.title_fa.split(' ')[0])}</button>`).join("")}</div>
    <div class="grid g2">${st.semesters.map(sem => `
      <div class="card">
        <div class="row between" style="margin-bottom:8px">
          <h3 style="margin:0">ترم ${fa(sem.semester)}</h3>
          <span class="badge ${sem.defended ? 'ok' : sem.closeable ? 'acc' : ''}">${sem.defended ? 'دفاع‌شده ✓' : sem.closeable ? 'آماده' : 'ناتمام'}</span>
        </div>
        <div class="bar"><i style="width:${sem.pct}%"></i></div>
        <div class="tiny" style="margin:8px 0">${fa(sem.done)} از ${fa(sem.total)} سرفصل (${fa(sem.pct)}٪)</div>
        <button class="btn block ${sem.closeable ? 'pri' : ''}" ${sem.done === 0 ? 'disabled' : ''}
          onclick="startDefence('${pid}',${sem.semester})">
          ${sem.done === 0 ? 'هنوز مطالعه‌ای ثبت نشده' : 'شروع دفاع'}</button>
      </div>`).join("")}</div>
    <div id="defOut"></div>`;
}
window.startDefence = async (pid, sem) => {
  const d = await api("/api/defence/start", "POST", { uid: UID, program_id: pid, semester: sem });
  window._def = d;
  $("#defOut").innerHTML = `<div class="card" style="margin-top:14px">
    <h3>ترم ${fa(sem)} — ${fa(d.questions.length)} پرسش از ${fa(d.course_count)} درس</h3>
    <div class="sub" style="margin-bottom:10px">هر پرسش را جداگانه پاسخ دهید. استاد ممتحن به استدلال و مثال نمره می‌دهد.</div>
    ${d.questions.map((q, i) => `<div style="margin-bottom:12px">
      <div style="font-size:13px;margin-bottom:5px">${fa(i+1)}) ${esc(q.q)}</div>
      <textarea data-dq="${i}" placeholder="پاسخ با استدلال و مثال…" style="min-height:64px"></textarea></div>`).join("")}
    <button class="btn pri block" onclick="finishDefence()">پایان و نمره‌دهی</button>
    <div id="defRes"></div></div>`;
  location.hash = "#/defence";
};
window.finishDefence = async () => {
  const d = window._def;
  const answers = d.questions.map((_, i) => document.querySelector(`textarea[data-dq="${i}"]`)?.value || "");
  if (answers.every(a => !a.trim())) return toast("حداقل یک پرسش را پاسخ دهید", true);
  const transcript = answers.map((a, i) => "پرسش " + (i+1) + ": " + d.questions[i].q + "\nپاسخ: " + a).join("\n\n");
  const r = await api("/api/defence/finish", "POST", {
    uid: UID, program_id: d.program_id, semester: d.semester,
    transcript, questions: d.questions, answers });
  $("#defRes").innerHTML = `<div class="card ${r.score >= 60 ? 'ok' : ''}" style="margin-top:12px">
    <b style="font-size:17px">نمره دفاع: ${fa(r.score)} از ۱۰۰</b>
    <div class="bar" style="margin:10px 0"><i style="width:${r.score}%"></i></div>
    <ul class="clean">${(r.per_question || []).map((p, i) => `<li><span class="badge ${p.score >= 60 ? 'ok' : 'bad'}">${fa(p.score)}</span> ${esc(p.note)}</li>`).join("")}</ul>
    ${r.feedback.map(f => `<div class="tiny">💬 ${esc(f)}</div>`).join("")}
  </div>`;
};

/* ---------------- Transcript ---------------- */
async function viewReport() {
  const pid = new URLSearchParams(location.hash.split("?")[1] || "").get("p") || S.programs[0].id;
  const [t, dash, timeStats, skills] = await Promise.all([
    api(`/api/transcript?uid=${UID}&program_id=${pid}`),
    api(`/api/dashboard?uid=${UID}`),
    api(`/api/study/time?uid=${UID}&days=14`).catch(() => ({ series: [], today_minutes: 0 })),
    api(`/api/skills?uid=${UID}&program_id=${pid}`).catch(() => [])
  ]);
  const max = Math.max(1, ...timeStats.series.map(x => x.minutes));
  $("#view").innerHTML = `
    <div class="row between"><h1>کارنامه</h1><span class="badge acc">معدل ${fa(t.gpa)}</span></div>
    <div class="tabs" style="margin-top:10px">${S.programs.map(x => `<button class="${x.id === pid ? 'on' : ''}" onclick="location.hash='#/report?p=${x.id}'">${esc(x.title_fa.split(' ')[0])}</button>`).join("")}</div>
    <div class="grid g3">
      <div class="card"><div class="tiny">معدل (از ۴)</div><div style="font-size:24px;font-weight:800">${fa(t.gpa)}</div></div>
      <div class="card"><div class="tiny">واحد قبول‌شده</div><div style="font-size:24px;font-weight:800">${fa(t.credits_earned)}<span class="sub" style="font-size:13px">/${fa(t.credits_total)}</span></div></div>
      <div class="card"><div class="tiny">پوشش سرفصل</div><div style="font-size:24px;font-weight:800">${fa(t.progress_pct)}٪</div></div>
      <div class="card"><div class="tiny">زمان مطالعه امروز</div><div style="font-size:24px;font-weight:800">${fa(timeStats.today_minutes)}<span class="sub" style="font-size:13px"> دقیقه</span></div></div>
      <div class="card"><div class="tiny">مجموع مطالعه</div><div style="font-size:24px;font-weight:800">${fa(timeStats.total_minutes)}<span class="sub" style="font-size:13px"> دقیقه</span></div></div>
      <div class="card"><div class="tiny">نقاط انگیزشی</div><div style="font-size:24px;font-weight:800">${fa(t.points)}</div></div>
    </div>

    <h2>زمان مطالعه — ۱۴ روز اخیر</h2>
    <div class="card">
      ${timeStats.series.length ? `<div style="display:flex;align-items:flex-end;gap:4px;height:96px">
        ${timeStats.series.map(d => `<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:4px">
          <div style="width:100%;height:${Math.max(3, Math.round(d.minutes / max * 80))}px;background:${d.minutes ? 'linear-gradient(180deg,var(--brand),var(--brand-2))' : 'var(--bg-3)'};border-radius:4px 4px 0 0" title="${d.day}: ${d.minutes}"></div>
          <span class="tiny" style="font-size:9px">${fa(d.day.slice(8))}</span></div>`).join("")}
      </div>
      <div class="tiny" style="margin-top:8px">میانگین روزهای فعال: ${fa(timeStats.avg_active_minutes)} دقیقه</div>`
      : `<div class="empty" style="padding:20px"><div class="big">⏱</div>هنوز جلسه‌ای ثبت نشده. در صفحه «امروز» دکمه «شروع جلسه» را بزنید.</div>`}
    </div>

    <h2>نمرات دروس</h2>
    <div class="card">${t.courses.length ? t.courses.map(c => `<div class="row between" style="border-bottom:1px solid var(--line-soft);padding:9px 0;font-size:13px">
      <span><b>${esc(c.code)}</b> ${esc(c.title)}</span>
      <span class="row"><span class="tiny">ترم ${fa(c.semester)}</span><span class="badge ${c.letter === 'A' ? 'ok' : c.letter === 'F' ? 'bad' : ''}">${fa(c.score)} — ${c.letter}</span></span></div>`).join("") : `<div class="sub">هنوز نمره‌ای ثبت نشده. با شرکت در آزمون‌ها کارنامه پر می‌شود.</div>`}</div>

    <h2>مهارت‌های کسب‌شده</h2>
    <div class="card">
      ${skills.length ? `<div class="row" style="gap:6px">${skills.map(sk => `<span class="badge ok">✓ ${esc(sk.name)}</span>`).join("")}</div>`
        : `<div class="sub">مهارت با تکمیل کامل یک درس ثبت می‌شود (${fa(t.courses.length ? 0 : 0)} فعلاً).</div>`}
    </div>

    <h2>پاداش‌ها</h2>
    <div class="card"><ul class="clean" style="font-size:13px">
      <li>تکمیل هر سرفصل: <b>+۱۰</b></li><li>آزمون با نمره ≥ ۶۰: <b>+۱۰</b></li><li>شبیه‌سازی موفق: <b>+۱۵</b></li>
      <li class="sub">پاداش‌ها انگیزشی‌اند و جایگزین نمره علمی نیستند.</li></ul></div>`;
}

/* ---------------- Assignments ---------------- */
async function viewAssignments() {
  const [rows, courses] = await Promise.all([
    api(`/api/assignments?uid=${UID}`),
    api(`/api/programs/${S.programs[0].id}/courses`).catch(() => [])
  ]);
  const all = [];
  for (const p of S.programs) {
    const cs = await api(`/api/programs/${p.id}/courses`).catch(() => []);
    cs.forEach(c => all.push({ ...c, prog: p.id }));
  }
  window._asgCourses = all;
  $("#view").innerHTML = `
    <h1>تکالیف</h1>
    <div class="sub" style="margin-bottom:12px">تکلیف بسازید، نمره ثبت کنید و پیشرفت را ببینید.</div>
    <div class="card" style="margin-bottom:14px">
      <label class="field"><span>درس</span><select id="asgCourse">
        ${all.map(c => `<option value="${c.id}">${esc(c.title_fa)}</option>`).join("")}</select></label>
      <label class="field"><span>عنوان تکلیف</span><input id="asgTitle" placeholder="مثلاً تحلیل یک قرارداد"></label>
      <button class="btn pri block" onclick="addAsg()">افزودن تکلیف</button>
    </div>
    <div id="asgList">${rows.length ? rows.map(a => `
      <div class="card tight" style="margin-bottom:8px">
        <div class="row between"><b style="font-size:13px">${esc(a.title)}</b>
          <span class="badge ${a.status === 'submitted' ? 'ok' : 'warn'}">${a.status === 'submitted' ? 'ثبت‌شده' : 'باز'}</span></div>
        <div class="tiny" style="margin:4px 0">${esc(a.course_id)}${a.due ? ' • موعد: ' + esc(a.due) : ''}</div>
        ${a.status === 'submitted'
          ? `<div class="tiny">نمره: ${fa(a.score)} از ${fa(a.max_score)}</div>`
          : `<div class="row" style="margin-top:6px"><input id="sc${a.id}" type="number" min="0" max="100" value="85" style="width:90px">
             <button class="btn sm ok" onclick="scoreAsg(${a.id})">ثبت نمره</button></div>`}
      </div>`).join("") : `<div class="empty"><div class="big">📋</div>هنوز تکلیفی نساخته‌اید.</div>`}</div>`;
}
window.addAsg = async () => {
  const course_id = document.querySelector("#asgCourse").value;
  const title = document.querySelector("#asgTitle").value.trim();
  if (!title) return toast("عنوان لازم است", true);
  try {
    await api("/api/assignments", "POST", { uid: UID, course_id, title });
    toast("تکلیف اضافه شد");
    viewAssignments();
  } catch (e) { toast(e.message, true); }
};
window.scoreAsg = async (id) => {
  const v = +(document.querySelector(`#sc${id}`).value);
  if (!(v >= 0 && v <= 100)) return toast("نمره باید بین ۰ تا ۱۰۰ باشد", true);
  try {
    await api(`/api/assignments/${id}/submit?uid=${UID}`, "POST", { score: v, max_score: 100 });
    toast("نمره ثبت شد");
    viewAssignments();
  } catch (e) { toast(e.message, true); }
};

/* ---------------- AI (on-device model) ---------------- */
async function viewAI() {
  const m = await api("/api/ai/models");
  const e = m.engine || {};
  const tierLabel = { llama: "مدل زبانی روی دستگاه فعال", curriculum: "حالت بدون مدل (سرفصل)" }[e.tier] || e.tier;
  const installed = e.installed || [];
  $("#view").innerHTML = `
    <h1>هوش مصنوعی محلی</h1>
    <div class="card ${e.ready ? 'ok' : ''}" style="margin-bottom:14px">
      <div class="row between">
        <span class="badge ${e.ready ? 'ok' : 'warn'}">${e.ready ? '✅ مدل فعال' : (e.runner ? 'مدل نصب نشده' : 'بدون موتور مدل')}</span>
        <span class="badge">${e.device === 'android' ? '📱 اندروید' : '💻 رایانه'}</span>
      </div>
      <div class="sub" style="margin-top:8px">
        ${e.ready
          ? `<b>${esc(e.model)}</b> (${fa(e.model_mb)} مگابایت) روی همین دستگاه اجرا می‌شود. هیچ داده‌ای به اینترنت نمی‌رود.`
          : e.runner
            ? `موتور مدل نصب است، اما هیچ فایل مدلی وجود ندارد. یکی از مدل‌های زیر را نصب کنید.`
            : `این نسخه بدون موتور مدل ساخته شده؛ درس‌ها از سرفصل ساخته می‌شوند.`}
      </div>
      <div class="row" style="margin-top:8px;gap:6px">
        <span class="badge ${e.runner ? 'ok' : 'bad'}">${e.runner ? 'موتور llama.cpp' : 'موتور llama.cpp نیست'}</span>
        ${m.ollama_available ? '<span class="badge ok">Ollama</span>' : ''}
      </div>
    </div>

    <h2>نصب مدل</h2>
    <div class="card">
      <div class="sub">ابتدا فایل <span class="mono">.gguf</span> را در گوشی دانلود کنید (از <span class="mono">huggingface.co/Qwen</span>)،
        سپس مسیر آن را اینجا وارد کنید. فایل به حافظه خصوصی برنامه کپی می‌شود و دیگر به اینترنت نیاز نیست.</div>
      <label class="field" style="margin-top:12px"><span>مسیر کامل فایل مدل روی گوشی</span>
        <input id="aiPath" placeholder="/storage/emulated/0/Download/qwen2.5-1.5b-instruct-q4_k_m.gguf"></label>
      <button class="btn pri block" onclick="aiInstall()">نصب مدل</button>
      <div id="aiInstOut" style="margin-top:10px"></div>
      ${installed.length ? `<div style="margin-top:12px"><div class="tiny">مدل‌های نصب‌شده:</div>
        ${installed.map(f => `<div class="row between" style="padding:6px 0;border-bottom:1px solid var(--line-soft);font-size:12px">
          <span class="mono tiny">${esc(f.file)}</span><span class="badge">${fa(f.mb)} MB</span></div>`).join("")}</div>` : ""}
    </div>

  <h2>مدل‌های پیشنهادی</h2>
    <div class="grid g3">${(e.catalog || []).map(c => `<div class="card">
      <div class="row between"><h3 style="margin:0;font-size:13px">${esc(c.label)}</h3>
        ${c.recommended ? '<span class="badge acc">پیشنهادی</span>' : ''}</div>
      <div class="tiny" style="margin-top:8px">دانلود ${fa(c.approx_mb)} MB • رم لازم ${fa(c.ram_mb)} MB</div>
      <div class="tiny">کیفیت: ${esc(c.quality)}</div>
    </div>`).join("")}</div>

    <h2>پرسش از دستیار</h2>
    <div class="card">
      <textarea id="aiQ" placeholder="مثلاً: مفهوم مسئولیت مدنی را با یک مثال توضیح بده" style="min-height:80px"></textarea>
      <button class="btn pri block" style="margin-top:10px" onclick="aiAsk()">پرسیدن</button>
      <div id="aiAns" style="margin-top:12px"></div>
    </div>`;
}
window.aiInstall = async () => {
  const path = document.querySelector("#aiPath").value.trim();
  if (!path) return toast("مسیر فایل را وارد کنید", true);
  try {
    const r = await api("/api/ai/install", "POST", { path });
    document.querySelector("#aiInstOut").innerHTML =
      `<div class="card ok tight">نصب شد: <b>${esc(r.file)}</b> (${fa(r.mb)} MB)</div>`;
    toast("مدل نصب شد");
  } catch (e) { toast(e.message, true); }
};
window.aiAsk = async () => {
  const q = document.querySelector("#aiQ").value.trim();
  if (!q) return;
  const out = document.querySelector("#aiAns");
  out.innerHTML = `<div class="card"><div class="skel" style="width:70%"></div><div class="skel" style="margin-top:8px;width:90%"></div></div>`;
  try {
    const r = await api("/api/ai/chat", "POST", { q });
    out.innerHTML = r.answer
      ? `<div class="card"><div style="font-size:14px;line-height:1.9;white-space:pre-wrap">${esc(r.answer)}</div>
          <div class="tiny" style="margin-top:8px">تولیدشده توسط مدل روی دستگاه</div>
          ${r.warning ? `<div class="disclaimer" style="margin-top:10px">${esc(r.warning)}</div>` : ""}</div>`
      : `<div class="card"><div class="sub">${esc(r.note || "مدل نصب نیست")}</div></div>`;
  } catch (e) { out.innerHTML = `<div class="card">${esc(e.message)}</div>`; }
};

/* ---------------- Settings ---------------- */
async function viewSettings() {
  // Export must NOT run on page load: it snapshots the database and writes a file,
  // and on Android that write can fail, breaking the whole settings page.
  const [bs, aud, cfg] = await Promise.all([
    api("/api/backups").catch(() => []),
    api("/api/audit?n=40").catch(() => []),
    api(`/api/settings?uid=${UID}`)
  ]);
  const ex = window._lastExport || {};
  const st = cfg.settings;
  $("#view").innerHTML = `
    <h1>تنظیمات</h1>
    <h2 style="margin-top:14px">برنامه مطالعه</h2>
    <div class="card">
      <label class="field"><span>زمان مطالعه روزانه: <b id="dmOut">${fa(st.daily_minutes)}</b> دقیقه</span>
        <input type="range" id="inDaily" min="15" max="360" step="15" value="${st.daily_minutes}"
          oninput="document.querySelector('#dmOut').textContent=new Intl.NumberFormat('fa-IR').format(this.value)"></label>
      <label class="field"><span>طول هر جلسه (دقیقه)</span>
        <select id="inSession">${[15,20,25,30,45,60].map(v=>`<option value="${v}" ${v===st.session_minutes?'selected':''}>${fa(v)}</option>`).join("")}</select></label>
      <label class="field"><span>سهم مرور از زمان روز (٪)</span>
        <select id="inReview">${[0,10,20,30,40].map(v=>`<option value="${v}" ${Math.round(st.review_ratio*100)===v?'selected':''}>${fa(v)}٪</option>`).join("")}</select></label>
      <label class="field"><span>اولویت رشته‌ها (اول تا آخر)</span>
        <select id="inOrder">${[...S.programs.map(p=>p.id)].map((pid,i)=>`<option value="${i}">${esc(progName(st.program_order[i]||pid))}</option>`).join("")}</select></label>
      <label class="field"><span>ساعت یادآوری</span><input type="time" id="inRemind" value="${st.reminder_time}"></label>
      <label class="field"><span>روز استراحت</span>
        <select id="inRest">${["دوشنبه","سه‌شنبه","چهارشنبه","پنجشنبه","جمعه","شنبه","یکشنبه"].map((d,i)=>`<option value="${i}" ${i===st.rest_day?'selected':''}>${d}</option>`).join("")}</select></label>
      <label class="opt" style="cursor:pointer"><input type="checkbox" id="inReminders" ${st.reminders_enabled?'checked':''}> فعال بودن یادآوری‌ها</label>
      <button class="btn pri block" style="margin-top:10px" onclick="savePlan()">ذخیره برنامه</button>
      <div id="planOut" style="margin-top:10px"></div>
    </div>
    <h2>پشتیبان و امنیت</h2>
    <div class="grid g2">
      <div class="card"><h3>پشتیبان‌گیری</h3><div class="sub">با هر پشتیبان یک checksum SHA-256 ساخته می‌شود.</div>
        <div class="row" style="margin-top:10px"><button class="btn pri" onclick="doBackup()">ایجاد پشتیبان</button></div>
        <div id="blist" style="margin-top:10px">${bs.length ? bs.map(b => `<div class="row between" style="font-size:12px;padding:6px 0;border-bottom:1px dashed var(--line)"><span class="mono">${esc(b.name)}</span><button class="btn sm" onclick="doRestore('${esc(b.name)}')">بازیابی</button></div>`).join("") : `<div class="sub">پشتیبانی وجود ندارد.</div>`}</div>
      </div>
      <div class="card"><h3>انتقال بین ویندوز و اندروید</h3>
        <div class="sub">فایل انتقال از وضعیت فعلی ساخته می‌شود و همراه checksum به پوشه‌ای خارج از برنامه کپی می‌شود.</div>
        ${ex.file ? `<div class="card tight" style="margin:10px 0"><div class="sub">آخرین فایل انتقال:</div>
          <div class="mono" style="font-size:11px;word-break:break-all">${esc(ex.file)}</div>
          <div class="sub" style="margin-top:4px">checksum: <span class="mono">${esc((ex.sha256 || "").slice(0, 16))}…</span></div></div>` : ""}
        <div class="row"><button class="btn" onclick="doExport()">ساخت فایل انتقال</button></div>
        <div style="margin-top:14px"><label class="sub">وارد کردن فایل انتقال (ساخته‌شده روی دستگاه دیگر):</label>
          <input id="impPath" placeholder="مسیر کامل فایل .db و فایل .sha256 کنار آن" style="margin-top:6px">
          <div class="row" style="margin-top:8px"><button class="btn pri" onclick="doImport()">وارد کردن</button></div>
          <div class="sub" style="margin-top:6px">فایل بدون checksum معتبر پذیرفته نمی‌شود.</div></div>
      </div>
    </div>
    <div class="grid g2" style="margin-top:14px">
      <div class="card"><h3>ایمنی داده</h3><ul class="clean" style="font-size:13px">
        <li>پایگاه SQLite با حالت WAL — مقاوم در بستن ناگهانی (با <span class="mono">kill -9</span> آزمایش شد).</li>
        <li>بازیابی فقط پس از صحت‌سنجی checksum و <span class="mono">integrity_check</span>.</li>
        <li>نمرات و پیشرفت فقط با اعتبارسنجی سمت سرور ثبت می‌شوند.</li></ul></div>
      <div class="card"><h3>وضعیت هوش مصنوعی</h3><div class="sub">موتور محلی درون‌برنامه فعال است؛ کلاس استاد بدون اینترنت کار می‌کند.</div>
        <a class="btn sm" href="#/ai" style="margin-top:8px">جزئیات ←</a></div>
    </div>
    <h2>گزارش رویدادها (audit log)</h2>
    <div class="card mono" style="font-size:11.5px;max-height:340px;overflow:auto">${aud.map(l => `<div>${esc(l)}</div>`).join("") || "<span class='sub'>خالی</span>"}</div>`;
}
window.moveProg = (i, dir) => {
  const sel = document.querySelector("#inOrder");
  const v = [...S.programs.map(p => p.id)];
  const j = i + dir; if (j < 0 || j >= v.length) return;
  [v[i], v[j]] = [v[j], v[i]];
  window._order = v;
  sel.innerHTML = v.map((pid, k) => `<option value="${k}">${esc(progName(pid))}</option>`).join("");
};
window.savePlan = async () => {
  // the order select shows the *current* priority: read it back in display order
  const order = window._order || [...S.programs.map(p => p.id)];
  const settings = {
    daily_minutes: +document.querySelector("#inDaily").value,
    session_minutes: +document.querySelector("#inSession").value,
    review_ratio: +document.querySelector("#inReview").value / 100,
    reminder_time: document.querySelector("#inRemind").value || "19:00",
    rest_day: +document.querySelector("#inRest").value,
    reminders_enabled: document.querySelector("#inReminders").checked,
    program_order: order,
  };
  try {
    const r = await api("/api/settings", "POST", { uid: UID, settings });
    document.querySelector("#planOut").innerHTML =
      `<div class="card ok tight">ذخیره شد — بودجه امروز: <b>${fa(r.budget.total_minutes)}</b> دقیقه${r.budget.rest_day ? ' (روز استراحت)' : ''}</div>`;
    toast("تنظیمات ذخیره شد");
  } catch (e) { toast(e.message, true); }
};
window.doExport = async () => {
  try {
    const r = await api("/api/backup/export");
    window._lastExport = r;
    toast(r.in_place ? "فایل پشتیبان ساخته شد (در همان پوشه پشتیبان)" : "فایل انتقال ساخته شد");
    await viewSettings();
  } catch (e) { toast("خطا: " + e.message, true); }
};
window.doImport = async () => {
  const p = $("#impPath").value.trim();
  if (!p) return toast("مسیر فایل را وارد کنید", true);
  try { await api("/api/backup/import", "POST", { path: p }); toast("انتقال با موفقیت انجام شد"); await viewSettings(); }
  catch (e) { toast("رد شد: " + e.message, true); }
};
window.doBackup = async () => { const b = await api("/api/backup"); toast("پشتیبان ساخته شد"); location.reload(); };
window.doRestore = async (p) => { await api("/api/restore", "POST", { path: p }); toast("بازیابی انجام شد"); location.reload(); };


/* ---------------- Curriculum overview (full degree plan) ---------------- */
async function viewCurriculum() {
  const pid = new URLSearchParams(location.hash.split("?")[1] || "").get("p") || S.programs[0].id;
  const all = await api("/api/curriculum");
  const p = all.find(x => x.id === pid) || all[0];
  $("#view").innerHTML = `
    <div class="row between"><div>
      <h1>${progIcon[p.id]} برنامه آموزشی کامل — ${esc(p.title_fa)}</h1>
      <div class="sub">${esc(p.title_en)} • ${fa(p.semester_count)} ترم • ${fa(p.course_count)} درس • ${fa(p.total_credits)} واحد • ${fa(p.topic_count)} سرفصل</div>
    </div></div>
    <div class="tabs" style="margin-top:12px">${all.map(x => `<button class="${x.id === p.id ? 'on' : ''}" onclick="location.hash='#/curriculum?p=${x.id}'">${esc(x.title_fa)}</button>`).join("")}</div>
    <div class="grid g2">${p.semesters.map(sm => `
      <div class="card">
        <div class="row between"><h3>ترم ${fa(sm.semester)}</h3><span class="badge acc">${fa(sm.credits)} واحد</span></div>
        ${sm.courses.map(c => `<div style="border-top:1px dashed var(--line);padding:9px 0">
          <div class="row between"><b style="font-size:13px">${esc(c.code)} — ${esc(c.title_fa)}</b>
            <span class="badge">${fa(c.credits)} واحد</span></div>
          <div class="sub" style="margin:2px 0 4px">${esc(c.title_en)}</div>
          ${c.prereqs.length ? `<div class="sub">پیش‌نیاز: ${c.prereqs.map(x => esc(x.split(':').pop())).join('، ')}</div>` : ""}
          <details style="margin-top:4px"><summary class="sub" style="cursor:pointer">${fa(c.topics.length)} سرفصل</summary>
            <ol style="margin:6px 0;padding-inline-start:18px;font-size:12.5px;line-height:1.9">${c.topics.map(t => `<li>${esc(t)}</li>`).join("")}</ol></details>
        </div>`).join("")}
      </div>`).join("")}</div>`;
}

/* ---------------- Router ---------------- */
const ROUTES = { assignments: viewAssignments, translate: viewTranslate, defence: viewDefence, curriculum: viewCurriculum, dash: viewDash, study: viewStudy, calendar: viewCalendar, library: viewLibrary, "class": viewClass, exam: viewExam, sim: viewSim, oral: viewOral, report: viewReport, ai: viewAI, settings: viewSettings };
async function route() {
  const h = location.hash.slice(2) || "/";
  const [path, qs] = h.split("?");
  const key = path.replace(/^\//, "") || "dash";
  const groups = { curriculum: "dash", class: "study", translate: "library", sim: "exam",
                   oral: "exam", defence: "report", calendar: "dash", ai: "settings",
                   assignments: "exam" };
  const active = key === "dash" || key === "" ? "dash" : (groups[key] || key);
  $$("#nav a, #tabbar a").forEach(a => a.classList.toggle("on", a.dataset.r === active));
  if (key !== "study") { try { await flushTimer(); } catch (e) {} }
  try {
    await (ROUTES[key] || viewDash)(new URLSearchParams(qs || ""));
  } catch (e) {
    $("#view").innerHTML = `<div class="card"><h3>خطا</h3><div class="sub">${esc(e.message)}</div></div>`;
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
document.addEventListener("visibilitychange", () => { if (document.hidden) flushTimer(); });
window.addEventListener("pagehide", () => { flushTimer(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
boot();
