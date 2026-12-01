# -*- coding: utf-8 -*-
"""إضافات مستقلة لبوت ✨ سكينة | SAKINA BOT.
لا تستبدل هذا الملف أي وظيفة قديمة؛ يعتمد على bot وSQLite الموجودين في main.py.
"""
import io, math, random, logging, requests
from urllib.parse import quote
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from telebot import types

TZ = ZoneInfo('Africa/Cairo')

DUAS = [
    'اللهم أعنّي على ذكرك وشكرك وحسن عبادتك.',
    'ربنا آتنا في الدنيا حسنة وفي الآخرة حسنة وقنا عذاب النار.',
    'اللهم إني أسألك الهدى والتقى والعفاف والغنى.',
    'يا مقلب القلوب ثبت قلبي على دينك.',
    'اللهم اغفر لي وارحمني واهدني وعافني وارزقني.'
]
HADITHS = [
    ('إنما الأعمال بالنيات، وإنما لكل امرئ ما نوى.', 'صحيح البخاري، حديث 1', 'صحيح'),
    ('من كان يؤمن بالله واليوم الآخر فليقل خيرًا أو ليصمت.', 'صحيح البخاري، حديث 6018؛ صحيح مسلم، حديث 47', 'صحيح'),
    ('لا يؤمن أحدكم حتى يحب لأخيه ما يحب لنفسه.', 'صحيح البخاري، حديث 13؛ صحيح مسلم، حديث 45', 'صحيح'),
    ('الكلمة الطيبة صدقة.', 'صحيح البخاري، حديث 2989؛ صحيح مسلم، حديث 1009', 'صحيح'),
]
QUIZ = [
    ('كم عدد سور القرآن الكريم؟', ['114','110','120','99'], 0),
    ('ما السورة التي تُسمّى أم الكتاب؟', ['البقرة','الفاتحة','الإخلاص','الناس'], 1),
    ('من النبي الذي ابتلعه الحوت؟', ['موسى عليه السلام','يونس عليه السلام','يوسف عليه السلام','نوح عليه السلام'], 1),
    ('كم عدد أركان الإسلام؟', ['4','5','6','7'], 1),
]
CHALLENGES = [('استغفر الله وأتوب إليه',100), ('صلِّ على النبي ﷺ',50), ('سبحان الله وبحمده',100)]


def _today(): return datetime.now(TZ).date().isoformat()
def _db(db_connect, sql, args=(), one=False, all_=False):
    with db_connect() as con:
        cur=con.execute(sql,args)
        if one: return cur.fetchone()
        if all_: return cur.fetchall()
        return cur.lastrowid

def init_extra(db_connect):
    with db_connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS collective_khatma(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT,created_by INTEGER,status TEXT DEFAULT 'open',created_at TEXT);
        CREATE TABLE IF NOT EXISTS collective_parts(khatma_id INTEGER,part_no INTEGER,user_id INTEGER,username TEXT,booked_at TEXT,PRIMARY KEY(khatma_id,part_no));
        CREATE TABLE IF NOT EXISTS extra_challenge_progress(user_id INTEGER,day TEXT,challenge_id INTEGER,count INTEGER DEFAULT 0,PRIMARY KEY(user_id,day,challenge_id));
        CREATE TABLE IF NOT EXISTS extra_points(user_id INTEGER PRIMARY KEY,name TEXT DEFAULT '',username TEXT DEFAULT '',points INTEGER DEFAULT 0,quiz_count INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS extra_dua_favs(user_id INTEGER,dua TEXT,PRIMARY KEY(user_id,dua));
        CREATE TABLE IF NOT EXISTS extra_prayer_log(user_id INTEGER,day TEXT,prayer TEXT,done INTEGER DEFAULT 1,PRIMARY KEY(user_id,day,prayer));
        CREATE TABLE IF NOT EXISTS extra_settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS extra_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,action TEXT,created_at TEXT);
        ''')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_collective_one_part_per_user ON collective_parts(khatma_id,user_id)')

def _kb(rows, home=True):
    kb=types.InlineKeyboardMarkup(row_width=2)
    for row in rows:
        if isinstance(row, tuple): kb.row(*[types.InlineKeyboardButton(a,callback_data=b) for a,b in row])
        else: kb.add(types.InlineKeyboardButton(row[0],callback_data=row[1]))
    if home: kb.add(types.InlineKeyboardButton('🏠 الرئيسية',callback_data='home'))
    return kb

def menu_text():
    return ('🌙 **مركز سكينة الإضافي**\nاختر الخدمة التي تريدها:')

def menu_kb():
    return _kb([
      (('📖 ختمة جماعية','sx:khatma'),('🏆 تحدي الذكر','sx:challenge')),
      (('🗓 التقويم الهجري','sx:hijri'),('🤲 دعاء اليوم','sx:dua')),
      (('🎧 إذاعة القرآن','sx:radio'),('🎮 المسابقة الإسلامية','sx:quiz')),
      (('🥇 لوحة الشرف','sx:leaders'),('📊 إحصائياتي','sx:stats')),
      (('🖼️ مشاركة ذكر كصورة','sx:image'),('📚 مكتبة الحديث','sx:hadith')),
      (('🕌 المساجد القريبة','sx:mosques'),('🧭 اتجاه القبلة','sx:qibla')),
      (('🕌 متابعة الصلاة','sx:prayers'),)
    ])

def _qibla(lat,lon):
    kaaba_lat,kaaba_lon=math.radians(21.4225),math.radians(39.8262)
    p,l=math.radians(lat),math.radians(lon)
    y=math.sin(kaaba_lon-l)
    x=math.cos(p)*math.tan(kaaba_lat)-math.sin(p)*math.cos(kaaba_lon-l)
    return (math.degrees(math.atan2(y,x))+360)%360

def register_extra(bot, db_connect, is_admin, owner_id):
    init_extra(db_connect)

    @bot.message_handler(commands=['sakina'])
    def extra_command(m):
        bot.send_message(m.chat.id,menu_text(),parse_mode='Markdown',reply_markup=menu_kb())

    @bot.message_handler(commands=['hadithsearch'])
    def hadith_search_command(m):
        term=' '.join((m.text or '').split()[1:]).strip()
        if not term:
            bot.reply_to(m,'استخدم الأمر هكذا: /hadithsearch النية')
            return
        matches=[h for h in HADITHS if term in h[0] or term in h[1]]
        if not matches: bot.reply_to(m,'لم أعثر على تطابق في الأحاديث المتاحة داخل المكتبة الحالية.')
        else:
            for h in matches[:4]: bot.send_message(m.chat.id,f'📚 {h[0]}\n\nالمصدر: {h[1]}\nالدرجة: {h[2]}')

    @bot.message_handler(commands=['sakina_admin'])
    def extra_admin_command(m):
        if not is_admin(m.from_user.id): return
        kb=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton('➕ إنشاء ختمة جماعية',callback_data='sx:khatma_create'),types.InlineKeyboardButton('📊 إحصائيات الإضافات',callback_data='sx:adminstats'))
        bot.reply_to(m,'🛠 إدارة إضافات سكينة',reply_markup=kb)

    def extra_location(m):
        pending = _LOCATION_PENDING.pop(m.from_user.id, None) if m.location else None
        if not pending: return
        lat,lon=m.location.latitude,m.location.longitude
        # لا نخزن الموقع؛ نستخدمه في الطلب الحالي فقط.
        if pending == 'mosques':
          try:
            query=f'[out:json][timeout:12];(node[amenity=place_of_worship][religion=muslim](around:5000,{lat},{lon});way[amenity=place_of_worship][religion=muslim](around:5000,{lat},{lon}););out center 12;'
            data=requests.post('https://overpass-api.de/api/interpreter',data=query,timeout=18).json()
            found=[]
            for el in data.get('elements',[])[:8]:
                name=el.get('tags',{}).get('name') or el.get('tags',{}).get('name:ar')
                if not name: continue
                y=el.get('lat',el.get('center',{}).get('lat')); x=el.get('lon',el.get('center',{}).get('lon'))
                if y is not None and x is not None:
                    d=6371*2*math.asin(math.sqrt(math.sin(math.radians(y-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(y))*math.sin(math.radians(x-lon)/2)**2))
                    found.append((d,name))
            found.sort()
            if found:
                body='🕌 مساجد قريبة (بيانات OpenStreetMap):\n'+'\n'.join(f'• {n} — {d:.2f} كم' for d,n in found[:8])
            else: body='لم نعثر على مساجد مسجلة في نطاق 5 كم. جرّب لاحقًا.'
            bot.send_message(m.chat.id,body)
          except Exception:
            logging.exception('mosque lookup failed'); bot.send_message(m.chat.id,'تعذر تحميل المساجد القريبة حاليًا.')

    def callback(call):
        data=call.data or ''; uid=call.from_user.id; chat=call.message.chat.id; mid=call.message.message_id
        def edit(text,kb=None,markdown=None): bot.edit_message_text(text,chat,mid,reply_markup=kb,parse_mode=markdown)
        if data=='sx:menu': edit(menu_text(),menu_kb(),'Markdown'); return True
        if data=='sx:khatma':
            active=_db(db_connect,"SELECT * FROM collective_khatma WHERE status='open' ORDER BY id DESC LIMIT 1",one=True)
            if not active:
                text='لا توجد ختمة مفتوحة حاليًا. يمكن للمدير إنشاء ختمة جديدة من /sakina_admin.'
                edit(text,_kb([[('➕ إنشاء ختمة','sx:khatma_create')]])); return True
            parts=_db(db_connect,'SELECT part_no,user_id,username FROM collective_parts WHERE khatma_id=? ORDER BY part_no',(active['id'],),all_=True)
            booked={r['part_no']:r for r in parts}; rows=[]
            for i in range(1,31):
                if i in booked: rows.append((f'🔒 الجزء {i} — {booked[i]["username"] or "محجوز"}',f'sx:part_info:{i}'))
                else: rows.append((f'🟢 حجز الجزء {i}',f'sx:book:{i}'))
            done=len(booked); rows += [[('❌ إلغاء حجزي','sx:unbook'),('🔄 تحديث','sx:khatma')]]
            edit(f'📖 الختمة الجماعية #{active["id"]}\nالتقدم: {done}/30 جزءًا ({done*100//30}%)\nاختر جزءًا متاحًا:',_kb(rows)); return True
        if data=='sx:khatma_create':
            if not is_admin(uid): bot.answer_callback_query(call.id,'إنشاء الختمة متاح للأدمن فقط.',show_alert=True); return True
            with db_connect() as db:
                db.execute("UPDATE collective_khatma SET status='closed' WHERE status='open'")
                db.execute("INSERT INTO collective_khatma(title,created_by,status,created_at) VALUES(?,?,?,?)",('ختمة جماعية',uid,'open',datetime.now(TZ).isoformat()))
            bot.answer_callback_query(call.id,'تم إنشاء ختمة جديدة'); edit('تم إنشاء الختمة الجماعية.',''.join([]) if False else _kb([[('عرض الختمة','sx:khatma')]])); return True
        if data.startswith('sx:book:'):
            part=int(data.rsplit(':',1)[1]); active=_db(db_connect,"SELECT id FROM collective_khatma WHERE status='open' ORDER BY id DESC LIMIT 1",one=True)
            if not active: bot.answer_callback_query(call.id,'لا توجد ختمة مفتوحة'); return True
            name=(call.from_user.first_name or '')[:60]
            try:
                with db_connect() as db: db.execute('INSERT INTO collective_parts(khatma_id,part_no,user_id,username,booked_at) VALUES(?,?,?,?,?)',(active['id'],part,uid,name,datetime.now(TZ).isoformat()))
                bot.answer_callback_query(call.id,f'تم حجز الجزء {part} لك ✅')
            except Exception: bot.answer_callback_query(call.id,'هذا الجزء محجوز بالفعل أو لديك حجز سابق.',show_alert=True)
            if active:
                total=_db(db_connect,'SELECT COUNT(*) n FROM collective_parts WHERE khatma_id=?',(active['id'],),one=True)['n']
                if total==30:
                    with db_connect() as db: db.execute("UPDATE collective_khatma SET status='completed' WHERE id=?",(active['id'],))
                    users=_db(db_connect,'SELECT DISTINCT user_id FROM collective_parts WHERE khatma_id=?',(active['id'],),all_=True)
                    for member in users:
                        try: bot.send_message(member['user_id'],'🎉 اكتملت الختمة الجماعية! تقبل الله منكم جميعًا.')
                        except Exception: pass
            edit('تم تحديث حالة الحجز.',_kb([[('عرض الأجزاء','sx:khatma')]])); return True
        if data.startswith('sx:part_info:'):
            bot.answer_callback_query(call.id,'الجزء محجوز بالفعل.',show_alert=True); return True
        if data=='sx:unbook':
            active=_db(db_connect,"SELECT id FROM collective_khatma WHERE status='open' ORDER BY id DESC LIMIT 1",one=True)
            if active:
                with db_connect() as db: db.execute('DELETE FROM collective_parts WHERE khatma_id=? AND user_id=?',(active['id'],uid))
            bot.answer_callback_query(call.id,'تم إلغاء حجزك إن وُجد.'); edit('تم تحديث حجزك.',_kb([[('عرض الأجزاء','sx:khatma')]])); return True
        if data=='sx:challenge':
            day=_today(); rows=[]
            for i,(title,target) in enumerate(CHALLENGES):
                row=_db(db_connect,'SELECT count FROM extra_challenge_progress WHERE user_id=? AND day=? AND challenge_id=?',(uid,day,i),one=True)
                count=row['count'] if row else 0
                rows.append((f'{title}: {count}/{target}',f'sx:inc:{i}'))
            edit('🏆 تحدي الذكر اليومي\nاضغط على التحدي لزيادة تقدمك. تتجدد الأهداف يوميًا.',_kb(rows)); return True
        if data.startswith('sx:inc:'):
            i=int(data.rsplit(':',1)[1]); day=_today(); title,target=CHALLENGES[i]
            with db_connect() as db:
                db.execute('INSERT OR IGNORE INTO extra_challenge_progress(user_id,day,challenge_id,count) VALUES(?,?,?,0)',(uid,day,i))
                db.execute('UPDATE extra_challenge_progress SET count=MIN(count+1,?) WHERE user_id=? AND day=? AND challenge_id=?',(target,uid,day,i))
            bot.answer_callback_query(call.id,'زاد تقدمك، تقبل الله 🌿'); edit('تم تسجيل التقدم في تحدي الذكر.',_kb([[('تحديث التحديات','sx:challenge')]])); return True
        if data=='sx:hijri':
            try:
                j=requests.get('https://api.aladhan.com/v1/gToH?date='+datetime.now(TZ).strftime('%d-%m-%Y'),timeout=12).json()['data']['hijri']
                text=f'🗓 التاريخ الهجري: {j["day"]} {j["month"]["ar"]} {j["year"]} هـ\nالميلادي: {datetime.now(TZ).strftime("%d-%m-%Y")}\n\nالمناسبات القادمة تعتمد على تقويم الجهة المحلية وقد تختلف الرؤية.'
            except Exception: text='تعذر جلب التاريخ الهجري الآن. حاول مرة أخرى لاحقًا.'
            edit(text,menu_kb()); return True
        if data=='sx:dua':
            dua=DUAS[date.today().toordinal()%len(DUAS)]
            share='https://t.me/share/url?url='+quote('https://t.me/')+'&text='+quote(dua+'\n\n✨ سكينة | SAKINA BOT')
            kb=types.InlineKeyboardMarkup(row_width=2)
            kb.row(types.InlineKeyboardButton('❤️ حفظ بالمفضلة',callback_data='sx:duafav'),types.InlineKeyboardButton('📤 مشاركة',url=share))
            kb.add(types.InlineKeyboardButton('📋 طريقة النسخ',callback_data='sx:duacopy'))
            kb.add(types.InlineKeyboardButton('🏠 الرئيسية',callback_data='home'))
            edit('🤲 دعاء اليوم\n\n'+dua,kb); return True
        if data in ('sx:duafav','sx:duacopy'):
            dua=DUAS[date.today().toordinal()%len(DUAS)]
            if data=='sx:duafav':
                with db_connect() as db: db.execute('INSERT OR IGNORE INTO extra_dua_favs VALUES(?,?)',(uid,dua))
                bot.answer_callback_query(call.id,'تم حفظ الدعاء ❤️')
            else:
                bot.answer_callback_query(call.id,'ميزة النسخ: اضغط مطولًا على نص الدعاء لنسخه.',show_alert=True)
            return True
        if data=='sx:radio':
            try:
                payload=requests.get('https://mp3quran.net/api/v3/radios?language=ar',timeout=15).json()
                radios=payload.get('radios',[])[:12]
                rows=[]
                for r in radios:
                    url=r.get('url'); name=r.get('name') or 'إذاعة قرآن'
                    if url and str(url).startswith('https://'):
                        rows.append((name[:55], 'sx:radio_play:'+str(radios.index(r))))
                _RADIOS[uid]=radios
                edit('🎧 اختر إذاعة من المحطات التي أعادتها خدمة MP3Quran:',_kb(rows or [[('تعذر تحميل المحطات','sx:radio')]]))
            except Exception: edit('تعذر تحميل قائمة الإذاعات حاليًا. حاول لاحقًا.',menu_kb())
            return True
        if data.startswith('sx:radio_play:'):
            try:
                r=_RADIOS[uid][int(data.rsplit(':',1)[1])]; url=r.get('url')
                if not url or not url.startswith('https://'): raise ValueError('invalid audio URL')
                bot.send_audio(chat,url,caption='🎧 '+(r.get('name') or 'إذاعة القرآن الكريم'))
                bot.answer_callback_query(call.id,'تم إرسال البث الصوتي')
            except Exception: bot.answer_callback_query(call.id,'تعذر تشغيل هذه الإذاعة حاليًا.',show_alert=True)
            return True
        if data=='sx:quiz':
            idx=random.randrange(len(QUIZ)); q,opts,correct=QUIZ[idx]
            _QUIZ_ACTIVE[uid]=(idx,correct)
            rows=[(o,f'sx:answer:{i}') for i,o in enumerate(opts)]
            edit('🎮 '+q,_kb(rows)); return True
        if data.startswith('sx:answer:'):
            chosen=int(data.rsplit(':',1)[1]); item=_QUIZ_ACTIVE.get(uid)
            if not item: bot.answer_callback_query(call.id,'ابدأ سؤالًا جديدًا.'); return True
            idx,correct=item; _QUIZ_ACTIVE.pop(uid,None); q,opts,_=QUIZ[idx]; ok=chosen==correct
            with db_connect() as db:
                db.execute('INSERT OR IGNORE INTO extra_points(user_id,name,username) VALUES(?,?,?)',(uid,call.from_user.first_name or '',call.from_user.username or ''))
                db.execute('UPDATE extra_points SET points=points+?,quiz_count=quiz_count+1,name=?,username=? WHERE user_id=?',(10 if ok else 0,call.from_user.first_name or '',call.from_user.username or '',uid))
            edit(('✅ إجابة صحيحة! +10 نقاط' if ok else f'❌ الإجابة الصحيحة: {opts[correct]}'),_kb([[('سؤال جديد','sx:quiz')]])); return True
        if data=='sx:leaders':
            rows=_db(db_connect,'SELECT name,username,points FROM extra_points ORDER BY points DESC,user_id ASC LIMIT 10',all_=True)
            body='🥇 لوحة الشرف\n\n'+'\n'.join(f'{i}. {r["name"] or r["username"] or "مستخدم"} — {r["points"]} نقطة' for i,r in enumerate(rows,1)) if rows else 'لا توجد نتائج بعد.'
            edit(body,menu_kb()); return True
        if data=='sx:adminstats':
            if not is_admin(uid): bot.answer_callback_query(call.id,'للأدمن فقط',show_alert=True); return True
            users=_db(db_connect,'SELECT COUNT(DISTINCT user_id) n FROM extra_points',one=True)['n']
            parts=_db(db_connect,'SELECT COUNT(*) n FROM collective_parts',one=True)['n']
            marks=_db(db_connect,'SELECT COALESCE(SUM(count),0) n FROM extra_challenge_progress',one=True)['n']
            edit(f'📊 إحصائيات الإضافات\nمستخدمو المسابقات: {users}\nحجوزات أجزاء الختمات: {parts}\nتسجيلات الذكر: {marks}',_kb([[('إدارة الختمة','sx:khatma')]])); return True
        if data=='sx:stats':
            pts=_db(db_connect,'SELECT points,quiz_count FROM extra_points WHERE user_id=?',(uid,),one=True)
            totals=_db(db_connect,'SELECT COALESCE(SUM(count),0) n FROM extra_challenge_progress WHERE user_id=?',(uid,),one=True)
            done=_db(db_connect,'SELECT COUNT(*) n FROM extra_prayer_log WHERE user_id=? AND done=1',(uid,),one=True)
            edit(f'📊 إحصائياتك\nنقاط المسابقة: {pts["points"] if pts else 0}\nالمسابقات المجابة: {pts["quiz_count"] if pts else 0}\nتقدم الذكر المسجل: {totals["n"]}\nالصلوات المتابعة: {done["n"]}',menu_kb()); return True
        if data=='sx:hadith':
            h=HADITHS[date.today().toordinal()%len(HADITHS)]
            edit(f'📚 حديث اليوم\n\n{h[0]}\n\n📖 المصدر: {h[1]}\nالدرجة: {h[2]}',_kb([[('حديث آخر','sx:hadith')]])); return True
        if data=='sx:mosques':
            _LOCATION_PENDING[uid]='mosques'
            kb=types.ReplyKeyboardMarkup(resize_keyboard=True,one_time_keyboard=True); kb.add(types.KeyboardButton('📍 مشاركة موقعي للمساجد والقبلة',request_location=True))
            bot.send_message(chat,f'أرسل موقعك اختياريًا للبحث عن المساجد القريبة وحساب القبلة. لن نخزن موقعك.',reply_markup=kb); bot.answer_callback_query(call.id); return True
        if data=='sx:qibla':
            _LOCATION_PENDING[uid]='qibla'
            kb=types.ReplyKeyboardMarkup(resize_keyboard=True,one_time_keyboard=True); kb.add(types.KeyboardButton('📍 مشاركة موقعي لحساب القبلة',request_location=True))
            bot.send_message(chat,'أرسل موقعك اختياريًا لحساب اتجاه القبلة. لن نخزن موقعك.',reply_markup=kb); bot.answer_callback_query(call.id); return True
        if data=='sx:prayers':
            rows=[((p+' ✅' if _db(db_connect,'SELECT 1 FROM extra_prayer_log WHERE user_id=? AND day=? AND prayer=? AND done=1',(uid,_today(),p),one=True) else p+' ⬜'),f'sx:pray:{p}') for p in ['الفجر','الظهر','العصر','المغرب','العشاء']]
            edit('🕌 متابعة الصلوات لليوم\nاضغط على الصلاة لتسجيلها أو إلغاء تسجيلها.',_kb(rows)); return True
        if data.startswith('sx:pray:'):
            p=data.split(':',2)[2]; old=_db(db_connect,'SELECT done FROM extra_prayer_log WHERE user_id=? AND day=? AND prayer=?',(uid,_today(),p),one=True); val=0 if old and old['done'] else 1
            with db_connect() as db: db.execute('INSERT INTO extra_prayer_log(user_id,day,prayer,done) VALUES(?,?,?,?) ON CONFLICT(user_id,day,prayer) DO UPDATE SET done=excluded.done',(uid,_today(),p,val))
            bot.answer_callback_query(call.id,'تم تحديث المتابعة'); edit('تم تحديث سجل الصلاة.',_kb([[('عرض جدول اليوم','sx:prayers')]])); return True
        if data=='sx:image':
            try:
                from PIL import Image, ImageDraw, ImageFont
                im=Image.new('RGB',(1080,1080),(24,39,35)); draw=ImageDraw.Draw(im)
                try: font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',48)
                except Exception: font=ImageFont.load_default()
                text=DUAS[date.today().toordinal()%len(DUAS)]
                try:
                    import arabic_reshaper
                    from bidi.algorithm import get_display
                    text=get_display(arabic_reshaper.reshape(text))
                except Exception: pass
                draw.rounded_rectangle((55,55,1025,1025),radius=35,outline=(207,177,105),width=5)
                draw.text((540,450),text,font=font,fill=(250,240,215),anchor='mm',align='center')
                draw.text((540,900),'✨ سكينة | SAKINA BOT',font=font,fill=(207,177,105),anchor='mm')
                bio=io.BytesIO(); bio.name='sakina_dua.png'; im.save(bio,format='PNG'); bio.seek(0); bot.send_photo(chat,bio,caption='🤲 دعاء اليوم')
            except Exception: logging.exception('dua image generation failed'); bot.send_message(chat,'تعذر إنشاء الصورة. تأكد من تثبيت مكتبات Pillow وarabic-reshaper وpython-bidi.')
            bot.answer_callback_query(call.id); return True
        return False

    # تخزين مؤقت لقوائم الإذاعة والأسئلة لكل مستخدم في الذاكرة فقط.
    return callback, extra_location

_RADIOS={}; _QUIZ_ACTIVE={}; _LOCATION_PENDING={}
