"""Inglizcha savol-javob boti (Flask + webhook).
Kerak: pip install flask gunicorn
Muhit o'zgaruvchilari: BOT_TOKEN, WEBHOOK_URL (masalan https://sizning-sayt.onrender.com)
Serverda ishga tushirish: gunicorn -w 1 --threads 4 app:app
"""
import threading, json, os, random, re, hashlib, urllib.parse, urllib.request
from flask import Flask, request

TOKEN = os.environ["BOT_TOKEN"].strip()
WEBHOOK_URL = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
SECRET = hashlib.sha256(TOKEN.encode()).hexdigest()  # begona so'rovlarni rad etish uchun
app = Flask(__name__)
lock = threading.RLock()
CHANNEL = "speakingUz7"
API = f"https://api.telegram.org/bot{TOKEN}/"

# (savol, to'g'ri javoblar). O'zingiz ham savol qo'shishingiz mumkin.
LEVELS = {
    "Beginner": "My name ___ Sardor.=is;___ are you from?=Where;I ___ got a brother.=have;She is ___ engineer.=an;These ___ my books.=are;___ is this? - It’s a pen.=What;He ___ like milk.=doesn’t;How old ___ your sister?=is;This is Ali. ___ car is red.=His;I get up ___ seven o’clock.=at;___ you speak English?=Can;There ___ a cat in the box.=is",
    "Elementary": "She ___ TV every evening.=watches;We ___ at home yesterday.=were;I ___ to Bukhara last year.=went;Listen! The baby ___.=is crying;There aren’t ___ chairs here.=any;This box is ___ than that one.=heavier;___ you ever seen snow?=Have;He can’t ___ a bike.=ride;I’m going ___ my aunt.=to visit;How ___ money have you got?=much;She didn’t ___ to school.=come;The shop opens ___ Mondays.=on",
    "3-sinf": "I ___ a pupil.=am;It ___ a big dog.=is;I have got two ___.=cats;This is ___ apple.=an;Look at ___ birds over there.=those;My mum’s mum is my ___.=grandmother;The day after Friday is ___.=Saturday;___ many pens are there?=How;The ball is ___ the chair. (ostida)=under;She ___ got blue eyes.=has;Five plus seven is ___.=twelve;___ you like bananas?=Do",
    "4-sinf": "My father ___ in a hospital.=works;We ___ football on Sundays.=play;She ___ reading now.=is;I ___ like onions.=don’t;___ does he live?=Where;January is the ___ month.=first;Plural: mouse=mice;Opposite: clean=dirty;You read books in a ___.=library;There are thirty days in ___.=April;Can you help ___? (bizga)=us;He is ___ than me.=younger",
    "5-sinf": "She usually ___ up at 7.=gets;Look! The boys ___ football.=are playing;___ your mother work here?=Does;There aren’t ___ eggs.=any;I ___ at home yesterday.=was;This bag is ___. (men)=mine;She can ___ very fast.=run;My birthday is ___ May.=in;Past form: take=took;Plural: tooth=teeth;He is taller ___ me.=than;___ book is this? (kimning)=Whose",
    "6-sinf": "I ___ him last week.=met;She ___ TV when I called.=was watching;We ___ visit Bukhara next month.=are going to;Today is ___ day of my life.=the happiest;You ___ smoke here.=mustn’t;There is ___ sugar, only a spoonful.=a little;Past form: teach=taught;He speaks English ___.=well;I have never ___ a camel.=ridden;She is as tall ___ her mum.=as;___ did you stay there? (qancha vaqt)=How long;Give it to ___.=them",
    "7-sinf": "I ___ my homework yet.=haven’t finished;While I ___, the phone rang.=was cooking;If you heat ice, it ___.=melts;This song ___ by millions every day.=is heard;You ___ see a dentist. (maslahat)=should;I’m looking forward to ___ you.=seeing;She has lived here ___ three years.=for;He asked me ___ I liked tea.=if;Past participle: choose=chosen;Neither of them ___ ready.=is;It’s ___ cold to swim.=too;I’d like ___ water, please.=some",
    "8-sinf": "If I ___ you, I would apologise.=were;By 2020, they ___ the bridge.=had built;The letter ___ tomorrow.=will be sent;He told me ___ late.=not to be;I’m used to ___ early.=getting up;She’s the girl ___ father is a judge.=whose;You ___ have told me! Now it’s too late.=should;We had ___ good time that we stayed.=such a;I wish I ___ more free time.=had;He’s been running, ___ he?=hasn’t;Despite ___ tired, she went on.=being;Phrasal verb: give up=stop trying",
    "9-sinf": "If she had left earlier, she ___ the train.=would have caught;This time tomorrow I ___ to Istanbul.=will be flying;He suggested ___ a taxi.=taking;I’d rather ___ at home.=stay;The house needs ___.=painting;Hardly anyone came, ___?=did they;She denied ___ there.=having been;No matter ___ hard I try, I fail.=how;I had my car ___ yesterday.=repaired;Unless you ___, you’ll be late.=hurry;Synonym: reluctant=unwilling;He’s capable ___ winning.=of",
    "10-sinf": "By next June, I ___ here for ten years.=will have worked;Had she known, she ___ come.=would have;It’s essential that he ___ on time.=be;Not until midnight ___ home.=did he get;The more you practise, ___ you become.=the better;She must ___ all night, she looks tired.=have been working;I regret ___ you that the flight is cancelled.=to inform;He is thought ___ the country.=to have left;___ having no money, he was happy.=In spite of;Phrasal verb: put up with=tolerate;Antonym: scarce=plentiful;Were it not ___ your help, I’d fail.=for",
    "11-sinf": "Scarcely had we started ___ it rained.=when;Little ___ that he was being watched.=did he know;Should you ___ any help, call me.=need;But for the traffic, we ___ on time.=would have been;He talks as though he ___ the boss.=were;Under no circumstances ___ the door.=should you open;___ be that as it may, we must act.=That;Synonym: meticulous=thorough;Synonym: ubiquitous=widespread;Antonym: benevolent=cruel;Idiom: once in a blue moon=very rarely;She was on the verge ___ crying.=of",
}
BANKS = {}
for name, text in LEVELS.items():
    pairs = [x.split("=") for x in text.split(";")]
    vocab = False
    BANKS[name] = [(q + " — inglizchada?" if vocab else q, [a]) for q, a in pairs]

WRONG = {}
for name, text in {
    "5-sinf": "get,getting,got;play,plays,is playing;Do,Is,Are;some,much,a;were,am,be;my,me,I;runs,to run,running;on,at,to;taked,taken,takes;tooths,teeths,toothes;then,that,as;Who,Which,Whom",
    "6-sinf": "meet,have met,was meet;watched,is watching,watches;going to,will to,are go to;happier,most happy,the most happiest;don’t have to,needn’t,haven’t;a few,many,few;teached,thought,teach;good,goodly,best;rode,ride,riding;than,like,so;How much,How often,How far;they,their,theirs",
    "7-sinf": "didn’t finish,don’t finish,am not finishing;cooked,am cooking,have cooked;would melt,melted,melting;hears,is hearing,heard;would,may,are;see,saw,be seeing;since,during,from;that,what,do;chose,choosed,choosen;be,am,been;enough,very much,so much;any,a,many",
    "8-sinf": "am,would be,have been;have built,has built,were build;will send,is send,will sent;to not being,don’t be,not be;get up,got up,gets up;who,whom,which;must,can,would to;so a,so,such;have,will have,am having;isn’t,doesn’t,wasn’t;be,she was,of being;start again,hand out,wake up",
    "9-sinf": "would catch,will catch,had caught;will fly,am fly,will flying;to take,take,took;to stay,staying,stayed;to paint,paint,painted it;didn’t they,did he,didn’t he;to be,to have been,be;what,so,very;repair,repairing,to repair;don’t hurry,will hurry,hurried;eager,cheerful,careless;to,for,in",
    "10-sinf": "will work,am working,have worked;will have,would,had;will be,would be,being;he got,he did get,got he;better,the best,more good;be working,had worked,work;informing,inform,to informing;that he left,to leaving,have left;Although,Despite of,However;postpone,invent,cancel;rare,tiny,costly;of,to,by",
    "11-sinf": "than,then,that;he knew,he did know,knew he;needed,will need,needing;will be,had been,were;is being,will be,be;you should open,you open,should open you;It,This,What;hasty,lazy,rude;unique,ancient,hidden;kind,generous,calm;every night,at once,very often;to,for,at",
    "Beginner": "am,are,be;What,Who,When;has,am,is;a,the,some;is,am,be;Who,Where,How;don’t,isn’t,not;are,have,has;He,Her,Him;in,on,of;Are,Is,Am;are,have,am",
    "Elementary": "watch,watching,is watch;was,are,been;go,goed,gone;cries,cry,crying;some,much,a;more heavy,heavyer,heaviest;Did,Do,Are;to ride,riding,rides;visit,visiting,visited;many,lot,few;came,comes,coming;in,at,by",
    "3-sinf": "is,are,be;are,am,be;cat,cates,a cat;a,two,some;this,that,it;aunt,sister,daughter;Sunday,Thursday,Monday;What,Who,Why;on,in,behind;have,is,are;eleven,thirteen,twenty;Are,Is,Does",
    "4-sinf": "work,working,is work;plays,playing,are play;are,does,has;doesn’t,am not,not;Who,What,Which;one,once,firstly;mouses,mousies,mices;tidy,new,wet;bakery,pharmacy,stadium;May,July,March;we,our,ours;young,youngest,more young",
}.items():
    for (question, _), options in zip(BANKS[name], text.split(";")):
        WRONG[question] = options.split(",")

# Reading: (matn, savol, javob, [xato variantlar], o'zbekcha tushuntirish)
T1 = "Ali is ten years old. He lives in Samarkand with his parents and his little sister Zarina. Every morning he gets up at seven, washes his face and eats bread with butter. Then he walks to school with his sister. The school is not far from their house. Ali likes maths, but his favourite lesson is English. After school he does his homework and plays football with his friends."
T2 = "Madina has a small white cat. Its name is Momo. Madina got it from her aunt last spring. Momo likes milk and fish, but it does not like water. In the morning it runs around the garden and watches the birds. In the afternoon it sleeps on the sofa. When Madina comes home from school, Momo waits for her at the door. Madina says Momo is her best friend."
T3 = "Yesterday was Sunday. The weather was warm and sunny, so Jasur visited his grandmother. She lives in a village near the mountains. Jasur helped her water the flowers and pick apples in the garden. Later they made plov together. Jasur cut the carrots and his grandmother cooked the rice. The plov was delicious, and then they drank tea under a big tree. Jasur went home in the evening, tired but very happy."
T4 = "Nilufar is sixteen and she wants to be a doctor. Her mother is a nurse at the city hospital. On Saturdays Nilufar helps her mother there. She brings water to old people and talks to them. In the evenings she reads books about the human body and studies biology and chemistry. It is not easy, but she never gives up. She hopes to study medicine at university in two years."
READING = [
    (T1, "Why can Ali probably walk to school?", "It is near his home", ["He has no bike", "His sister likes buses", "He gets up late"], "The school is not far from their house: maktab uydan uzoq emas."),
    (T1, "Which sentence is TRUE?", "Ali likes English more than maths", ["Ali likes maths the most", "Ali plays football before school", "Ali lives with his grandparents"], "his favourite lesson is English: matematikani yoqtiradi, lekin eng sevimlisi ingliz tili."),
    (T2, "What can we say about Momo?", "It was a present from a relative", ["Madina bought it in a shop", "It enjoys swimming", "It was born this winter"], "got it from her aunt: mushukni xolasi (ammasi) bergan, ya'ni qarindoshi."),
    (T2, "What does Momo do when Madina returns from school?", "It waits at the door", ["It sleeps on the sofa", "It watches the birds", "It drinks milk"], "Momo waits for her at the door: eshik oldida kutadi."),
    (T3, "Why was it a good day to visit the village?", "The weather was nice", ["It was a school day", "There was a wedding", "It was raining"], "warm and sunny, so Jasur visited: havo iliq va quyoshli edi. so = shuning uchun."),
    (T3, "What was Jasur's job when they made plov?", "Cutting the carrots", ["Cooking the rice", "Picking apples", "Making tea"], "Jasur cut the carrots, buvisi esa guruchni pishirdi."),
    (T4, "What does 'she never gives up' mean?", "She keeps trying", ["She never helps anyone", "She stops when it is hard", "She gives no presents"], "give up = taslim bo'lmoq. never gives up: hech qachon taslim bo'lmaydi."),
    (T4, "How old will Nilufar probably be when she starts university?", "Eighteen", ["Sixteen", "Seventeen", "Twenty"], "U 16 yoshda va 2 yildan keyin o'qishga kirmoqchi: 16 + 2 = 18."),
]
EXPLAIN = {}
BANKS["📖 Reading"] = []
for text, question, answer, wrong, why in READING:
    full = f"📖 {text}\n\n{question}"
    BANKS["📖 Reading"].append((full, [answer]))
    WRONG[full] = wrong
    EXPLAIN[full] = why

# Har bir guruhda Grammar va Reading
grades = [n for n in list(BANKS) if n.endswith("-sinf")]
BANKS["Beginner 📝 Grammar"] = BANKS.pop("Beginner") + [q for n in grades[:2] for q in BANKS.pop(n)]
BANKS["Elementary 📝 Grammar"] = BANKS.pop("Elementary") + [q for n in grades[2:] for q in BANKS.pop(n)]
reading = BANKS.pop("📖 Reading")
BANKS["Beginner 📖 Reading"], BANKS["Elementary 📖 Reading"] = reading[:4], reading[4:]
# Writing: o'zbekcha gap | qabul qilinadigan inglizcha javoblar
W_TEXT = {
"Beginner": """Men o'quvchiman.|I am a pupil|I am a student|I'm a pupil|I'm a student
Bu mening kitobim.|This is my book|It is my book
Mening mushugim bor.|I have a cat|I have got a cat
U (qiz bola) mening opam.|She is my sister|She's my sister
Men olmani yaxshi ko'raman.|I like apples|I love apples
Bizning uyimiz katta.|Our house is big|Our house is large
Men o'n yoshdaman.|I am ten|I am ten years old|I'm ten|I'm ten years old
Bu olma qizil.|This apple is red
Onam shifokor.|My mother is a doctor|My mum is a doctor
Men suv ichaman.|I drink water
U (o'g'il bola) mening do'stim.|He is my friend|He's my friend
Biz baxtlimiz.|We are happy|We're happy
Stol ustida ruchka bor.|There is a pen on the table
Men sutni yoqtirmayman.|I don't like milk|I do not like milk
Ismingiz nima?|What is your name|What's your name""",
"Elementary": """Men har kuni maktabga boraman.|I go to school every day|Every day I go to school
U (o'g'il bola) hozir kitob o'qiyapti.|He is reading a book now|He's reading a book now|He is reading a book|He's reading a book
Kecha biz futbol o'ynadik.|We played football yesterday|Yesterday we played football
Men ertaga buvimnikiga boraman.|I will visit my grandmother tomorrow|I am going to visit my grandmother tomorrow|Tomorrow I will visit my grandmother
Siz suza olasizmi?|Can you swim
Men hech qachon Londonda bo'lmaganman.|I have never been to London|I've never been to London
U (qiz bola) kecha maktabga kelmadi.|She didn't come to school yesterday|She did not come to school yesterday|Yesterday she didn't come to school
Men kitob o'qishni yaxshi ko'raman.|I like reading books|I love reading books|I like to read books
Toshkent Samarqanddan kattaroq.|Tashkent is bigger than Samarkand|Tashkent is larger than Samarkand
Siz nima qilyapsiz?|What are you doing
Men uy vazifamni qilib bo'ldim.|I have done my homework|I've done my homework|I have finished my homework|I've finished my homework
Agar yomg'ir yog'sa, biz uyda qolamiz.|If it rains, we will stay at home|If it rains, we'll stay at home|We will stay at home if it rains
Bu eshikni ochib bera olasizmi?|Can you open this door|Could you open this door
Men kecha soat to'qqizda uxladim.|I went to bed at nine yesterday|I went to bed at nine o'clock yesterday|Yesterday I went to bed at nine
U (o'g'il bola) har doim erta turadi.|He always gets up early""",
}
WRITING = set()
for name, text in W_TEXT.items():
    BANKS[name + " ✍️ Writing"] = []
    for line in text.split("\n"):
        uz, *answers = line.split("|")
        question = "✍️ Inglizcha yozing: " + uz
        BANKS[name + " ✍️ Writing"].append((question, answers))
        WRITING.add(question)

# Vocabulary: o'zbekcha=inglizcha
V_TEXT = {
    "Beginner": "olma=apple;kitob=book;uy=house;mushuk=cat;suv=water;non=bread;maktab=school;do‘st=friend;quyosh=sun;daraxt=tree;eshik=door;sut=milk;baliq=fish;qush=bird;gul=flower;deraza=window;ko‘prik=bridge;qoshiq=spoon;yostiq=pillow;kapalak=butterfly;chumoli=ant;tirsak=elbow;yelka=shoulder;bulut=cloud;chaqmoq=lightning;kamalak=rainbow;sincap=squirrel;pichoq=knife;sochiq=towel;tomorqa=garden",
    "Elementary": "ob-havo=weather;sayohat=journey;kutubxona=library;qo‘shni=neighbour;xavfli=dangerous;foydali=useful;oshxona=kitchen;shifoxona=hospital;qarz olmoq=borrow;unutmoq=forget;tanlamoq=choose;erta=early;qimmat=expensive;bo‘sh=empty;mashhur=famous;muvaffaqiyat=success;tajriba=experience;atrof-muhit=environment;rivojlantirmoq=develop;yaxshilamoq=improve;qaror=decision;imkoniyat=opportunity;mas’uliyat=responsibility;ishonchli=reliable;saxiy=generous;qat’iyatli=determined;zarur=necessary;maslahat=advice;erishmoq=achieve;oldini olmoq=prevent",
}
for name, text in V_TEXT.items():
    BANKS[name + " 📚 Vocabulary"] = [("📚 " + uz + " — inglizchada?", [en]) for uz, en in (x.split("=") for x in text.split(";"))]

# Workbook: so'zlardan gap tuzish
K_TEXT = {
    "Beginner": "I am a student;This is my house;She has a cat;We like apples;He is my brother;My bag is new;The dog is big;I can swim;They are at school;It is very cold",
    "Elementary": "She goes to school every day;I was at home yesterday;They are playing in the garden;We will visit Bukhara tomorrow;He has never seen the sea;My sister can speak English well;There are two books on the table;I would like a cup of tea;This house is bigger than ours;What did you do last weekend",
}
for name, text in K_TEXT.items():
    BANKS[name + " 📒 Workbook"] = []
    for sentence in text.split(";"):
        words = sentence.split()
        while " ".join(words) == sentence:
            random.shuffle(words)
        question = "📒 So'zlarni to'g'ri tartibda yozing:\n\n" + " / ".join(words)
        BANKS[name + " 📒 Workbook"].append((question, [sentence]))
        WRITING.add(question)

group = {}

def call(method, **data):
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(API + method, body, timeout=60) as r:
        return json.load(r)["result"]

def clean(text):
    text = text.lower().replace("it's", "it is")
    return " ".join(re.sub(r"[^\w ]", "", text).split())

current, score = {}, {}
rooms, where, names = {}, {}, {}

def leave(key):
    code = where.pop(key, None)
    if code:
        rooms[code].discard(key)

def enter(key, code):
    leave(key)
    where[key] = code
    rooms.setdefault(code, set()).add(key)
    people = "\n".join("👤 " + names[k] for k in rooms[code])
    for chat, _ in list(rooms[code]):
        try:
            others = ", ".join(names[k] for k in rooms[code] if k[0] != chat)
            status = f"✅ Siz {others} bilan ulandingiz!" if others else "⏳ Sherigingizni kuting..."
            call("sendMessage", chat_id=chat, text=f"{status}\n\n🚪 Xona {code} ({len(rooms[code])} kishi):\n{people}")
        except Exception:
            pass

custom, level, done = {}, {}, {}

def choose_level(chat, text="🛠 Muammo bo'lsa: @ermatovv_701\n\nBo'limni tanlang:"):
    keyboard = {"keyboard": [["Beginner", "Elementary"]], "resize_keyboard": True}
    call("sendMessage", chat_id=chat, text=text, reply_markup=json.dumps(keyboard))

def subscribed(user):
    if not CHANNEL:
        return True
    try:
        member = call("getChatMember", chat_id="@" + CHANNEL, user_id=user)
        return member["status"] in ("creator", "administrator", "member")
    except Exception:
        print("Obunani tekshirib bo'lmadi: botni kanalga admin qiling.")
        return False

def load_file(chat, key, doc):
    if key not in where:
        call("sendMessage", chat_id=chat, text="Avval /start bosib, xona kodini kiriting.")
        return
    if not doc.get("file_name", "").lower().endswith(".txt") or doc.get("file_size", 0) > 100000:
        call("sendMessage", chat_id=chat, text="Faqat kichik .txt fayl yuboring.")
        return
    path = call("getFile", file_id=doc["file_id"])["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TOKEN}/{path}", timeout=60) as f:
        lines = f.read().decode("utf-8-sig", "replace").splitlines()
    pairs = [[x.strip() for x in line.split("=", 1)] for line in lines if "=" in line]
    quiz = [(q[:300], [a[:60]]) for q, a in pairs if q and a]
    if len({a[0] for _, a in quiz}) < 2:
        call("sendMessage", chat_id=chat, text="Har qatorga shunday yozing: savol = javob (kamida 2 ta).")
        return
    custom[where[key]] = quiz
    call("sendMessage", chat_id=chat, text=f"✅ {len(quiz)} ta savol yuklandi.")
    ask(*key)

serial = {}

def start_timer(chat, user):
    key = (chat, user)
    mine = serial[key] = serial.get(key, 0) + 1
    question = current[key]

    def waiting():
        return serial.get(key) == mine and current.get(key) is question

    def warn():
        with lock:
            if not waiting():
                return
            call("sendMessage", chat_id=chat, text="🔴🔴 DIQQAT! 10 soniya qoldi! ⏳")

    def finish():
        with lock:
            if not waiting():
                return
            current.pop(key, None)
            keyboard = {"keyboard": [["▶️ Davom etish"], ["🏠 Home"]], "resize_keyboard": True}
            call("sendMessage", chat_id=chat, text=f"⏰ Vaqt tugadi! To'g'ri javob: {question[1][0]}", reply_markup=json.dumps(keyboard))

    for seconds, action in ((20, warn), (30, finish)):
        t = threading.Timer(seconds, action)
        t.daemon = True
        t.start()

def ask(chat, user):
    key = (chat, user)
    bank = custom.get(where.get(key)) or BANKS.get(level.get(key))
    if not bank:
        choose_level(chat)
        return
    left = [x for x in bank if x[0] not in done.setdefault(key, set())]
    if not left:
        current.pop(key, None)
        done[key] -= {x[0] for x in bank}
        level.pop(key, None)
        choose_level(chat, "🏁 Bu savollar tugadi! Boshqa bo'limni tanlang:")
        return
    current[key] = q = random.choice(left)
    done[key].add(q[0])
    wrong = (not custom.get(where.get(key)) and WRONG.get(q[0])) or list({a[0] for _, a in bank} - {q[1][0]})
    options = random.sample(wrong, min(3, len(wrong))) + [q[1][0]]
    random.shuffle(options)
    keyboard = {"keyboard": [options[:2], options[2:], ["🏠 Home"]], "resize_keyboard": True}
    if q[0] in WRITING:
        home = {"keyboard": [["🏠 Home"]], "resize_keyboard": True}
        call("sendMessage", chat_id=chat, text=q[0], reply_markup=json.dumps(home))
        return
    call("sendMessage", chat_id=chat, text="❓ " + q[0] + "\n\n⏱ 30 soniya", reply_markup=json.dumps(keyboard))
    start_timer(chat, user)

def handle(u):
    m = u.get("message", {})
    if ("text" not in m and "document" not in m) or "from" not in m:
        return
    chat, user, text = m["chat"]["id"], m["from"]["id"], m.get("text", "")
    key = (chat, user)
    if m["chat"].get("type") != "private":
        return
    name = m["from"].get("first_name", "Foydalanuvchi")
    names[key] = name
    if not subscribed(user):
        button = {"inline_keyboard": [[{"text": "📢 Kanalga a'zo bo'lish", "url": "https://t.me/" + CHANNEL}]]}
        call("sendMessage", chat_id=chat, text="Botdan foydalanish uchun kanalga a'zo bo'ling, keyin /start bosing.", reply_markup=json.dumps(button))
        return
    if "document" in m:
        load_file(chat, key, m["document"])
        return
    if text.startswith("/start"):
        leave(key)
        current.pop(key, None)
        level.pop(key, None)
        score[key] = 0
        where[key] = f"yakka-{user}"
        choose_level(chat)
    elif text in ("/daraja", "🏠 Home"):
        where[key] = f"yakka-{user}"
        current.pop(key, None)
        level.pop(key, None)
        choose_level(chat)
    elif text == "▶️ Davom etish":
        ask(chat, user)
    elif key in where and text in ("Beginner", "Elementary"):
        group[key] = text
        current.pop(key, None)
        keyboard = {"keyboard": [["📝 Grammar", "📖 Reading", "✍️ Writing"], ["📚 Vocabulary", "📒 Workbook"], ["🏠 Home"]], "resize_keyboard": True}
        call("sendMessage", chat_id=chat, text=f"{text}: bo'limni tanlang", reply_markup=json.dumps(keyboard))
    elif key in group and text in ("📝 Grammar", "📖 Reading", "✍️ Writing", "📚 Vocabulary", "📒 Workbook"):
        level[key] = group[key] + " " + text
        ask(chat, user)
    elif key in current and not text.startswith("/"):
        answers = current[key][1]
        if clean(text) in [clean(a) for a in answers]:
            score[key] = score.get(key, 0) + 1
            reply = f"✅ To'g'ri! Ball: {score[key]}"
        else:
            reply = f"❌ Noto'g'ri. To'g'ri javob: {answers[0]}"
        if current[key][0] in EXPLAIN:
            reply += "\n\n💡 " + EXPLAIN[current[key][0]]
        try:
            effect = {"message_effect_id": "5046509860389126442"} if reply.startswith("✅") else {}
            call("sendMessage", chat_id=chat, text=reply, **effect)
        except Exception:
            call("sendMessage", chat_id=chat, text=reply)
        ask(chat, user)


@app.get("/")
def home():
    return "Bot ishlayapti"


@app.post("/webhook")
def webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
        return "", 403
    try:
        with lock:
            handle(request.get_json())
    except Exception as e:
        print("Xato:", type(e).__name__)
    return "ok"


if WEBHOOK_URL:
    call("setWebhook", url=WEBHOOK_URL + "/webhook", secret_token=SECRET)
    print("Webhook o'rnatildi. Obuna kanali: @" + CHANNEL)
else:
    print("WEBHOOK_URL berilmagan: Telegram xabarlari kelmaydi.")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
