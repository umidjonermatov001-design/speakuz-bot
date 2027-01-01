"""Inglizcha savol-javob boti (Flask + webhook).
Kerak: pip install flask gunicorn
Muhit o'zgaruvchilari: BOT_TOKEN, WEBHOOK_URL (masalan https://sizning-sayt.onrender.com)
Serverda ishga tushirish: gunicorn -w 1 --threads 4 app:app
"""
import io, subprocess, tempfile, threading, time, json, os, random, re, hashlib, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, request
from PIL import Image, ImageDraw, ImageFont
random.seed(1)

TOKEN = os.environ["BOT_TOKEN"].strip()
WEBHOOK_URL = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
SECRET = hashlib.sha256(TOKEN.encode()).hexdigest()  # begona so'rovlarni rad etish uchun
app = Flask(__name__)
lock = threading.RLock()  # faqat umumiy xabarnomalar uchun
user_locks = {}  # har bir o'quvchining o'z qulfi: biri boshqasini kuttirmaydi
duel_lock, video_slot = threading.RLock(), threading.Semaphore(1)
pool = ThreadPoolExecutor(max_workers=16)

def user_lock(user):
    return user_locks.setdefault(user, threading.RLock())
CHANNEL = "speakingUz7"
API = f"https://api.telegram.org/bot{TOKEN}/"

# (savol, to'g'ri javoblar). O'zingiz ham savol qo'shishingiz mumkin.
LEVELS = {
    "Beginner": "My name ___ Sardor.=is;___ are you from?=Where;I ___ got a brother.=have;She is ___ engineer.=an;These ___ my books.=are;___ is this? - It’s a pen.=What;He ___ like milk.=doesn’t;How old ___ your sister?=is;This is Ali. ___ car is red.=His;I get up ___ seven o’clock.=at;___ you speak English?=Can;There ___ a cat in the box.=is",
    "Elementary": "She ___ TV every evening.=watches;We ___ at home yesterday.=were;I ___ to Bukhara last year.=went;Listen! The baby ___.=is crying;There aren’t ___ chairs here.=any;This box is ___ than that one.=heavier;___ you ever seen snow?=Have;He can’t ___ a bike.=ride;I’m going ___ my aunt.=to visit;How ___ money have you got?=much;She didn’t ___ to school.=come;The shop opens ___ Mondays.=on",
}
BANKS = {}
for name, text in LEVELS.items():
    pairs = [x.split("=") for x in text.split(";")]
    vocab = False
    BANKS[name] = [(q + " — inglizchada?" if vocab else q, [a]) for q, a in pairs]

WRONG = {}
for name, text in {
    "Beginner": "am,are,be;What,Who,When;has,am,is;a,the,some;is,am,be;Who,Where,How;don’t,isn’t,not;are,have,has;He,Her,Him;in,on,of;Are,Is,Am;are,have,am",
    "Elementary": "watch,watching,is watch;was,are,been;go,goed,gone;cries,cry,crying;some,much,a;more heavy,heavyer,heaviest;Did,Do,Are;to ride,riding,rides;visit,visiting,visited;many,lot,few;came,comes,coming;in,at,by",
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
BANKS["Beginner 📝 Grammar"] = BANKS.pop("Beginner")
BANKS["Elementary 📝 Grammar"] = BANKS.pop("Elementary")
INTERMEDIATE = """I ___ here since 2020.|have lived|live,am living,lived
If it ___ tomorrow, we will stay in.|rains|will rain,rained,would rain
If I ___ rich, I would travel.|were|am,will be,have been
The window ___ yesterday.|was broken|broke,is broken,has broken
She said she ___ busy.|was|be,will,has
I enjoy ___ new people.|meeting|to meet,meet,met
He is the man ___ helped me.|who|which,whose,whom
You ___ smoke in hospital.|mustn't|don't have to,needn't,might
By the time we arrived, the film ___.|had started|has started,starts,was start
I'm not used to ___ early.|getting up|get up,got up,gets up
She asked me where I ___.|lived|do live,living,am live
We decided ___ a taxi.|to take|taking,take,took"""
BANKS["Intermediate 📝 Grammar"] = []
for line in INTERMEDIATE.split("\n"):
    question, answer, wrong = line.split("|")
    BANKS["Intermediate 📝 Grammar"].append((question, [answer]))
    WRONG[question] = wrong.split(",")
T5 = "Many students think that learning a language means memorising long lists of words. However, research and experience show that short, regular practice works better. Ten minutes every day is usually more useful than two hours once a week. It also helps to use new words in your own sentences."
for question, answer, wrong, why in [
    ("What works better, according to the text?", "Short daily practice", ["One long weekly lesson", "Only memorising lists", "Studying at night"], "short, regular practice: qisqa va muntazam mashq."),
    ("What helps with new words?", "Using them in your own sentences", ["Writing long lists", "Forgetting old words", "Reading them once"], "use new words in your own sentences: o'z gaplaringizda ishlating."),
    ("Which word means 'learning by heart'?", "memorising", ["practice", "research", "regular"], "memorise = yod olmoq.")]:
    full = f"📖 {T5}\n\n{question}"
    BANKS["📖 Reading"].append((full, [answer]))
    WRONG[full] = wrong
    EXPLAIN[full] = why
reading = BANKS.pop("📖 Reading")
BANKS["Beginner 📖 Reading"], BANKS["Elementary 📖 Reading"] = reading[:4], reading[4:8]
BANKS["Intermediate 📖 Reading"] = reading[8:]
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
W_TEXT["Beginner"] += """
Bu mening onam.|This is my mother|This is my mum
Menda ikkita kitob bor.|I have two books|I have got two books
Mushuk stol tagida.|The cat is under the table
Biz maktabdamiz.|We are at school"""
W_TEXT["Elementary"] += """
Men kecha kasal edim.|I was ill yesterday|I was sick yesterday|Yesterday I was ill|Yesterday I was sick
Ular hozir futbol o'ynashyapti.|They are playing football now|They are playing football
Siz choy ichasizmi?|Do you drink tea
Yozda dengizga boramiz.|We will go to the sea in summer|We are going to go to the sea in summer|In summer we will go to the sea"""
W_TEXT["Intermediate"] = """Men bu yerda besh yildan beri yashayman.|I have lived here for five years|I have been living here for five years
Agar vaqtim bo'lsa edi, senga yordam berardim.|If I had time, I would help you|I would help you if I had time
Ko'prik o'tgan yili qurilgan.|The bridge was built last year|Last year the bridge was built
U menga charchaganini aytdi.|He told me he was tired|He told me that he was tired|She told me she was tired|She told me that she was tired
Men erta turishga o'rganib qolganman.|I am used to getting up early
Yomg'irga qaramay, biz sayrga chiqdik.|Despite the rain, we went for a walk|In spite of the rain, we went for a walk"""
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
    "Beginner": "olma=apple;kitob=book;uy=house;mushuk=cat;suv=water;non=bread;maktab=school;do‘st=friend;quyosh=sun;daraxt=tree;eshik=door;sut=milk;baliq=fish;qush=bird;gul=flower;deraza=window;ko‘prik=bridge;qoshiq=spoon;yostiq=pillow;kapalak=butterfly;chumoli=ant;tirsak=elbow;yelka=shoulder;bulut=cloud;chaqmoq=lightning;kamalak=rainbow;sincap=squirrel;pichoq=knife;sochiq=towel;tomorqa=garden;ot=horse;sigir=cow;kalit=key;soat=clock;oy=moon;yulduz=star;qor=snow;yomg‘ir=rain",
    "Elementary": "ob-havo=weather;sayohat=journey;kutubxona=library;qo‘shni=neighbour;xavfli=dangerous;foydali=useful;oshxona=kitchen;shifoxona=hospital;qarz olmoq=borrow;unutmoq=forget;tanlamoq=choose;erta=early;qimmat=expensive;bo‘sh=empty;mashhur=famous;muvaffaqiyat=success;tajriba=experience;atrof-muhit=environment;havoli shar=balloon;aeroport=airport;chipta=ticket;tog‘=mountain;daryo=river;rivojlantirmoq=develop;yaxshilamoq=improve;qaror=decision;imkoniyat=opportunity;mas’uliyat=responsibility;ishonchli=reliable;saxiy=generous;qat’iyatli=determined;zarur=necessary;maslahat=advice;erishmoq=achieve;oldini olmoq=prevent",
}
V_TEXT["Intermediate"] = "dalil=evidence;tadqiqot=research;ta’sir=influence;muammo=issue;yechim=solution;jamiyat=society;iqtisodiyot=economy;ifloslanish=pollution;kamaytirmoq=reduce;oshirmoq=increase;taqqoslamoq=compare;ishontirmoq=persuade;istamaygina=reluctantly;sinchkov=meticulous;mo‘l=plentiful;kamyob=scarce"
V_TEXT["Beginner"] += ";non=bread;sut=milk;tuxum=egg;baliq=fish;go‘sht=meat;choy=tea;qoshiq=spoon;stul=chair;deraza=window;eshik=door;qo‘l=hand;oyoq=foot;ko‘z=eye;quloq=ear;burun=nose;og‘iz=mouth;qizil=red;yashil=green;sariq=yellow;oq=white;qora=black;katta=big;kichik=small;issiq=hot;sovuq=cold"
V_TEXT["Elementary"] += ";xarita=map;sayohat=journey;ob-havo=weather;sog‘liq=health;shifoxona=hospital;kasallik=illness;sovg‘a=present;bayram=holiday;qo‘shiq=song;rasm=picture;xat=letter;javob=answer;savol=question;qimmat=expensive;arzon=cheap;xavfli=dangerous;foydali=useful;mashhur=famous;bo‘sh=empty;og‘ir=heavy"
V_TEXT["Intermediate"] += ";tajriba=experience;yutuq=achievement;imkoniyat=opportunity;mas’uliyat=responsibility;muhit=environment;afzallik=advantage;kamchilik=drawback;maqsad=purpose;ishonchli=reliable;samarali=efficient;saxiy=generous;qaysar=stubborn;yaxshilamoq=improve;rivojlantirmoq=develop;oldini olmoq=prevent;tavsiya qilmoq=recommend"
for name, text in V_TEXT.items():
    BANKS[name + " 📚 Vocabulary"] = [("📚 " + uz + " — inglizchada?", [en]) for uz, en in (x.split("=") for x in text.split(";"))]

# Workbook: so'zlardan gap tuzish
K_TEXT = {
    "Beginner": "I am a student;This is my house;She has a cat;We like apples;He is my brother;My bag is new;The dog is big;I can swim;They are at school;It is very cold",
    "Elementary": "She goes to school every day;I was at home yesterday;They are playing in the garden;We will visit Bukhara tomorrow;He has never seen the sea;My sister can speak English well;There are two books on the table;I would like a cup of tea;This house is bigger than ours;What did you do last weekend",
}
K_TEXT["Beginner"] += ";My father is a driver;I have two sisters;The book is on the desk"
K_TEXT["Elementary"] += ";We did not watch television last night;Can you help me with my homework"
K_TEXT["Intermediate"] = "I have been learning English for three years;The letter will be sent tomorrow;If I were you I would study harder;She asked me where I lived;The more you read the more you learn;He is the boy whose father is a doctor"
for name, text in K_TEXT.items():
    BANKS[name + " 📒 Workbook"] = []
    for sentence in text.split(";"):
        words = sentence.split()
        while " ".join(words) == sentence:
            random.shuffle(words)
        question = "📒 So'zlarni to'g'ri tartibda yozing:\n\n" + " / ".join(words)
        BANKS[name + " 📒 Workbook"].append((question, [sentence]))
        WRITING.add(question)

# Describe: rasm (emoji) | kalit so'zlar | namuna javob
D_TEXT = {
"Beginner": """🏠🌳🐶☀️|house,tree,dog,sun,sunny|There is a house and a big tree. A dog is playing in the sun.
👧📖🪑|girl,book,chair,read,reading,sit,sitting|A girl is sitting on a chair. She is reading a book.
🍎🍌🥛🍞|apple,banana,milk,bread,table,food|There is an apple, a banana, some milk and bread.
👦⚽🌳|boy,ball,football,play,playing,park,tree|A boy is playing football in the park.""",
"Elementary": """👨‍👩‍👧🏖🌊|family,beach,sea,swim,sand,holiday|A family is on holiday. They are having a good time by the sea.
👩‍🍳🍲🔥|woman,cook,cooking,soup,kitchen,food|A woman is cooking soup in the kitchen.
🌧☂️🚶‍♂️|rain,raining,umbrella,man,walk,walking,street|It is raining. A man is walking with an umbrella.
🏫👨‍🏫✏️|school,teacher,class,lesson,pupils,write|A teacher is giving a lesson at school.""",
"Intermediate": """🏙🚗🚗🏭💨|city,car,traffic,factory,smoke,pollution,air|This is a busy city. The traffic and factories are polluting the air.
👩‍💻☕🌙|woman,work,working,computer,laptop,coffee,night,late|A woman is working late at night. She is drinking coffee to stay awake.
🏔🎒🥾🌅|mountain,hike,hiking,backpack,sunrise,view,climb|Someone has climbed a mountain to enjoy the view at sunrise.
🏥👨‍⚕️🤒|hospital,doctor,patient,ill,sick,temperature,help|A doctor is examining a patient who has a high temperature.""",
}
DESCRIBE = {}
for name, text in D_TEXT.items():
    BANKS[name + " 🖼 Describe"] = []
    for line in text.split("\n"):
        picture, words, sample = line.split("|")
        question = f"🖼 Describe this picture (at least 25 words):\n\n{picture}"
        BANKS[name + " 🖼 Describe"].append((question, [sample]))
        DESCRIBE[question] = set(words.split(","))
        WRITING.add(question)

group = {}

def call(method, **data):
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(API + method, body, timeout=60) as r:
        return json.load(r)["result"]

def clean(text):
    text = text.lower().replace("’", "'").replace("‘", "'")
    for old, new in (("can't", "can not"), ("cannot", "can not"), ("won't", "will not"), ("n't", " not"),
                     ("'m", " am"), ("'re", " are"), ("'ve", " have"), ("'ll", " will")):
        text = text.replace(old, new)
    text = re.sub(r"\b(he|she|it)'s (?=got|been|never|done|finished)", r"\1 has ", text)
    text = re.sub(r"\b(he|she|it|that|what|there)'s\b", r"\1 is", text)
    text = " ".join(re.sub(r"[^\w ]", "", text).split())
    for old, new in (("mom", "mum"), ("neighbor", "neighbour"), ("tv", "television")):
        text = re.sub(rf"\b{old}\b", new, text)
    return text

# 2) va 6) ballar: Upstash Redis bo'lsa doimiy saqlanadi, bo'lmasa xotirada
DB_URL = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip()
DB_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
memory, player = {}, {}

def db(*command):
    if not DB_URL:
        return None
    try:
        req = urllib.request.Request(DB_URL, json.dumps(command).encode(), {"Authorization": "Bearer " + DB_TOKEN})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)["result"]
    except Exception as e:
        print("Baza xatosi:", type(e).__name__)
        return None

warned = {}

def may_warn(user):
    # har bir odamga 24 soatda ko'pi bilan bitta xabar
    if DB_URL:
        return db("SET", f"speakuz:warned:{user}", 1, "NX", "EX", 86400) == "OK"
    if time.time() - warned.get(user, 0) < 86400:
        return False
    warned[user] = time.time()
    return True

def notify_passed(user, name, total, amount=1):
    if total < 2:
        return
    if DB_URL:
        passed = [int(x) for x in (db("ZRANGEBYSCORE", "speakuz:score", max(1, total - amount), total - 1) or [])]
    else:
        passed = [u for u, n in memory.items() if max(1, total - amount) <= n < total]
    text = f"🔥 {name} sizdan o'tib ketyapti! Unda endi {total} ball.\n\nO'rningizni qaytarib oling: /start bosing 💪"
    chats = [u for u in passed[:20] if u != user and may_warn(u)]

    def send():
        for chat in chats:
            try:
                call("sendMessage", chat_id=chat, text=text)
            except Exception:
                pass  # botni bloklagan foydalanuvchi

    if chats:
        threading.Thread(target=send, daemon=True).start()

# Bir martalik yangi yil konkursi: 30-dekabr 10:00 gacha (Toshkent vaqti)
weekly, everyone, announced = {}, set(), set()
NEW_YEAR = 1798624800  # konkurs tugashi: 2026-12-30 10:00 (Toshkent)

def local_time():
    return time.time() + 5 * 3600

def week_top(week, count):
    if DB_URL:
        rows = db("ZREVRANGE", f"speakuz:week:{week}", 0, count - 1, "WITHSCORES") or []
        return [(db("HGET", "speakuz:names", rows[i]) or "O'quvchi", int(float(rows[i + 1]))) for i in range(0, len(rows), 2)]
    scores = sorted(weekly.get(week, {}).items(), key=lambda x: -x[1])[:count]
    return [(player[u], n) for u, n in scores]

def winners(top):
    return "\n".join(f"{MEDALS[i] if i < 3 else str(i + 1) + '.'} — {n}: {p} ball" for i, (n, p) in enumerate(top))

def contest():
    top = week_top(0, 10)
    if local_time() >= NEW_YEAR:
        return "🎯 Konkurs yakunlangan.\n\n" + (winners(top[:3]) if top else "Natijalar yo'q.")
    days = int((NEW_YEAR - local_time()) // 86400)
    left = f"{days} kun qoldi" if days else "bugun oxirgi kun"
    body = winners(top) if top else "Hali hech kim ball yig'madi. Birinchi bo'ling!"
    return f"🎯 Konkurs\n⏳ G'oliblar 30-dekabr 10:00 da aniqlanadi ({left})\n\n{body}"

CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
    "a b v g d e yo j z i y k l m n o p r s t u f x ts ch sh sh ' i  e yu ya o' q g' h".split(" ")))

def latin(name):
    # sertifikat shrifti uchun: kirillni lotinga o'giramiz, emoji va boshqa belgilarni olib tashlaymiz
    out = "".join((CYR[c.lower()].capitalize() if c.isupper() else CYR[c]) if c.lower() in CYR else c for c in name)
    for mark in "‘’ʻʼ":
        out = out.replace(mark, "'")
    return "".join(c for c in out if c < "\u0250").strip()[:28] or "G'olib"

def certificate(name, place, points):
    # 1-o'rin oltin, 2-o'rin kumush, 3-o'rin bronza
    main, light = {1: ("#c9981a", "#ffe9a3"), 2: ("#8b95a5", "#e6ebf2"), 3: ("#a9662f", "#f2cfae")}[place]
    navy = "#14205c"
    img = Image.new("RGB", (1600, 1130), "#fffdf7")
    d = ImageDraw.Draw(img)

    def write(x, y, text, size, color, bold=0):
        d.text((x, y), text, font=ImageFont.load_default(size), fill=color, anchor="mm",
               stroke_width=bold, stroke_fill=color)

    d.rectangle((0, 0, 1599, 1129), outline=navy, width=38)
    d.rectangle((56, 56, 1544, 1074), outline=main, width=10)
    d.rectangle((76, 76, 1524, 1054), outline=main, width=2)
    for x, y, dx, dy in ((38, 38, 1, 1), (1562, 38, -1, 1), (38, 1092, 1, -1), (1562, 1092, -1, -1)):
        d.polygon([(x, y), (x + 210 * dx, y), (x, y + 210 * dy)], fill=navy)
        d.polygon([(x, y), (x + 140 * dx, y), (x, y + 140 * dy)], fill=main)
    write(800, 180, "SERTIFIKAT", 128, navy, 2)
    write(800, 280, "SpeakUz ingliz tili konkursi", 44, "#555a70")
    write(800, 385, "Ushbu sertifikat bilan taqdirlanadi:", 34, "#777777")
    shown = latin(name)
    size = 108
    while size > 50 and d.textlength(shown, font=ImageFont.load_default(size)) > 1200:
        size -= 6
    write(800, 495, shown, size, navy, 1)
    d.line((420, 575, 1180, 575), fill=main, width=4)
    write(800, 635, f"Konkursda {place}-o'rin  |  {points} ball", 52, "#333333")
    # medal va lentalar
    d.polygon([(725, 800), (795, 800), (760, 990), (728, 950), (685, 970)], fill=navy)
    d.polygon([(805, 800), (875, 800), (915, 970), (872, 950), (840, 990)], fill=navy)
    d.ellipse((695, 695, 905, 905), fill=main)
    d.ellipse((715, 715, 885, 885), fill=light, outline="#ffffff", width=4)
    write(800, 798, str(place), 110, navy, 3)
    write(355, 850, "Tabriklaymiz!", 52, main, 1)
    write(355, 915, "Bilimingiz ziyoda bo'lsin", 32, "#555a70")
    write(1245, 850, "30-dekabr, 2026", 44, navy)
    write(1245, 915, "@speakingUz7", 34, "#555a70")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()

def send_file(chat, data, caption, method="sendPhoto", field="photo", filename="sertifikat.png", kind="image/png"):
    mark = "speakuz-boundary-7f3a"
    body = b""
    for key, value in (("chat_id", chat), ("caption", caption)):
        body += f'--{mark}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
    body += (f'--{mark}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
             f"Content-Type: {kind}\r\n\r\n").encode() + data + f"\r\n--{mark}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", body,
                                 {"Content-Type": f"multipart/form-data; boundary={mark}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("result") or {}

def winner_ids():
    if DB_URL:
        rows = db("ZREVRANGE", "speakuz:week:0", 0, 2) or []
        return [int(x) for x in rows]
    return [u for u, _ in sorted(weekly.get(0, {}).items(), key=lambda x: -x[1])[:3]]

WISHES = {
    1: "🥇 {name}, siz g'olibsiz! 1-o'rin bilan tabriklaymiz! 🏆 Mehnatingiz o'z mevasini berdi. "
       "Yangi yilda IELTS kabi katta cho'qqilarni zabt etishingizni tilaymiz! 🎄",
    2: "🥈 {name}, ajoyib natija! 2-o'rin bilan tabriklaymiz! 👏 Cho'qqiga bir qadam qoldi. "
       "Yangi yilda birinchilikni qo'lga kiritishingizni tilaymiz! 🎄",
    3: "🥉 {name}, barakalla! 3-o'rin bilan tabriklaymiz! 🎉 Kuchli uchlikka kirdingiz. "
       "Yangi yilda bilimingiz yanada o'sib, yuqori o'rinlarga chiqishingizni tilaymiz! 🎄",
}

def send_certificate(user):
    ids = winner_ids()
    if local_time() < NEW_YEAR or user not in ids:
        return False
    place = ids.index(user) + 1
    name, points = week_top(0, 3)[place - 1]
    name = name.split(" (@")[0]
    try:
        send_file(user, certificate(name, place, points), WISHES[place].format(name=name))
        return True
    except Exception as e:
        print("Sertifikat xatosi:", type(e).__name__)
        return False

# tabrik ikki marta: 31-dekabr 07:00 da va yarim tunda 00:00 da (Toshkent)
GREET_TIMES = (1798700400, 1798761600)
greeted = set()

def greeting_card(name, frame=0):
    img = Image.new("RGB", (1080, 1350), "#10285c")
    d = ImageDraw.Draw(img)
    rnd = random.Random(7)
    for _ in range(170):
        x, y, r = rnd.randint(0, 1080), rnd.randint(0, 1350), rnd.randint(3, 8)
        y = (y + frame * 45) % 1350
        d.ellipse((x - r, y - r, x + r, y + r), fill="#ffffff")

    def write(y, text, size, color):
        while size > 30 and d.textlength(text, font=ImageFont.load_default(size)) > 960:
            size -= 4
        d.text((540, y), text, font=ImageFont.load_default(size), fill=color, anchor="mm",
               stroke_width=2 if size > 60 else 0, stroke_fill=color)

    write(120, "YANGI YILINGIZ", 100, "#ffffff")
    write(240, "MUBORAK!", 130, "#ffd23f")
    d.rounded_rectangle((70, 370, 1010, 560), 40, fill="#ffffff")
    write(465, latin(name), 110, "#c2185b")
    write(630, "SpeakUz bot sizni tabriklaydi!", 52, "#ffffff")
    # archa
    for top, half in ((760, 100), (850, 130), (950, 160)):
        d.polygon([(850, top), (850 - half, top + 170), (850 + half, top + 170)], fill="#1f9d55")
    d.rectangle((828, 1120, 872, 1180), fill="#8d5a2b")
    for x, y, c in ((850, 860, "#ff5d8f"), (800, 970, "#ffd23f"), (900, 1010, "#3ddcff"), (840, 1080, "#ff5d8f")):
        d.ellipse((x - 17, y - 17, x + 17, y + 17), fill=c)
    # qo'l silkitayotgan bola
    wave = (0, 25, 45, 25, 0, -20)[frame % 6]  # qo'l silkitish
    d.line((380, 1060, 470 + wave, 920), fill="#e53950", width=48)
    d.ellipse((445 + wave, 885, 500 + wave, 940), fill="#f6c7a0")
    d.line((250, 1060, 180, 1150), fill="#e53950", width=48)
    d.rounded_rectangle((240, 1010, 390, 1210), 55, fill="#e53950")
    d.rectangle((258, 1190, 298, 1285), fill="#2b3a67")
    d.rectangle((332, 1190, 372, 1285), fill="#2b3a67")
    d.ellipse((220, 830, 410, 1020), fill="#f6c7a0")
    d.polygon([(225, 880), (405, 880), (350, 750)], fill="#e53950")
    d.ellipse((328, 728, 372, 772), fill="#ffffff")
    d.rounded_rectangle((212, 862, 418, 892), 15, fill="#ffffff")
    for x in (275, 350):
        d.ellipse((x - 11, 922, x + 11, 946), fill="#222222")
    d.arc((268, 935, 362, 990), 20, 160, fill="#a8324a", width=9)
    # bolaning gapi
    d.polygon([(520, 800), (600, 790), (440, 870)], fill="#ffffff")
    d.rounded_rectangle((440, 690, 700, 800), 45, fill="#ffffff")
    d.text((570, 725), "Happy New", font=ImageFont.load_default(38), fill="#10285c", anchor="mm")
    d.text((570, 767), "Year!", font=ImageFont.load_default(38), fill="#10285c", anchor="mm")
    write(1315, "@speakingUz7", 34, "#ffffff")
    return img

VIDEO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tabrik.mp4")
video_id = {}

def voice_video(name):
    # ismi aytilgan o'zbekcha ovozli video (ovoz: edge-tts, video: ffmpeg)
    import edge_tts
    import imageio_ffmpeg
    speech = (f"Yangi yilingiz muborak, {latin(name)}! Speak Uz boti sizni tabriklaydi. "
              "Yangi yilda sizga omad, sog'liq va yangi bilimlar tilaymiz!")
    with tempfile.TemporaryDirectory() as folder:
        audio, video = os.path.join(folder, "ovoz.mp3"), os.path.join(folder, "tabrik.mp4")
        edge_tts.Communicate(speech, "uz-UZ-MadinaNeural").save_sync(audio)
        for i in range(6):
            greeting_card(name, i).resize((720, 900)).save(os.path.join(folder, f"f{i}.png"))
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-stream_loop", "-1",
                        "-framerate", "6", "-i", os.path.join(folder, "f%d.png"), "-i", audio, "-shortest",
                        "-c:v", "libx264", "-preset", "ultrafast", "-r", "12", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", video], check=True, timeout=120)
        with open(video, "rb") as f:
            return f.read()

def send_greeting(chat, name):
    # tabrik.mp4 bo'lsa o'sha video, bo'lmasa ismi yozilgan harakatli tabrik
    caption = f"🎄 Happy New Year, {name}! SpeakUz bot sizni yangi yil bilan tabriklaydi! 2027-yil omad, sog'liq va yangi bilimlar olib kelsin! 🎉"
    try:
        with video_slot:
            data = voice_video(name)
        send_file(chat, data, caption, "sendVideo", "video", "tabrik.mp4", "video/mp4")
        return
    except Exception as e:
        print("Ovozli video xatosi:", type(e).__name__)  # zaxira variant yuboriladi
    try:
        if "id" in video_id:
            call("sendVideo", chat_id=chat, video=video_id["id"], caption=caption)
        elif os.path.exists(VIDEO_FILE):
            with open(VIDEO_FILE, "rb") as f:
                result = send_file(chat, f.read(), caption, "sendVideo", "video", "tabrik.mp4", "video/mp4")
            if result.get("video"):
                video_id["id"] = result["video"]["file_id"]
        else:
            frames = [greeting_card(name, i).resize((540, 675)) for i in range(6)]
            out = io.BytesIO()
            frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=180, loop=0)
            send_file(chat, out.getvalue(), caption, "sendAnimation", "animation", "tabrik.gif", "image/gif")
    except Exception as e:
        print("Tabrik xatosi:", type(e).__name__)

def new_year_greetings():
    now = local_time()
    due = [t for t in GREET_TIMES if t <= now < t + 6 * 3600]
    if not due or due[-1] in greeted:
        return
    greeted.add(due[-1])
    if DB_URL and db("SET", f"speakuz:greeted:{due[-1]}", 1, "NX") != "OK":
        return
    chats = {int(x) for x in (db("SMEMBERS", "speakuz:users") or [])} | everyone

    def send():
        for chat in chats:
            name = (db("HGET", "speakuz:names", chat) or player.get(chat, "Aziz o'quvchi")).split(" (@")[0]
            if due[-1] == GREET_TIMES[0]:  # ertalab faqat matnli xabar
                try:
                    call("sendMessage", chat_id=chat, text=f"🎄 {name}, yangi yilingiz kirib kelyapti! Bugun yarim tunda sizga sovg'amiz bor 🎁")
                except Exception:
                    pass
            else:
                send_greeting(chat, name)
            time.sleep(0.1)

    threading.Thread(target=send, daemon=True).start()

def finish_contest():
    if local_time() < NEW_YEAR or 0 in announced:
        return
    announced.add(0)
    top = week_top(0, 3)
    if not top or (DB_URL and db("SET", "speakuz:announced:0", 1, "NX") != "OK"):
        return
    chats = {int(x) for x in (db("SMEMBERS", "speakuz:users") or [])} | everyone
    text = f"🎉 Konkurs yakunlandi!\n\n{winners(top)}\n\nG'oliblarni tabriklaymiz! 👏 Yangi yilingiz muborak! 🎄"

    champions = winner_ids()

    def send():
        for winner in champions:
            send_certificate(winner)
        for chat in chats:
            try:
                call("sendMessage", chat_id=chat, text=text)
            except Exception:
                pass  # botni bloklagan foydalanuvchi
            time.sleep(0.05)

    threading.Thread(target=send, daemon=True).start()

def add_point(user, name, amount=1):
    if local_time() < NEW_YEAR:
        points = weekly.setdefault(0, {})
        points[user] = points.get(user, 0) + amount
        db("ZINCRBY", "speakuz:week:0", amount, user)
    memory[user] = memory.get(user, 0) + amount
    player[user] = name
    saved = db("ZINCRBY", "speakuz:score", amount, user)
    db("HSET", "speakuz:names", user, name)
    total = int(float(saved)) if saved else memory[user]
    notify_passed(user, name, total, amount)
    return total

MEDALS = ["🥇 1-o'rin", "🥈 2-o'rin", "🥉 3-o'rin"]

def medal(user):
    # to'g'ri javobdan keyin: o'quvchi kuchli uchlikda bo'lsa, o'rnini aytamiz
    place = db("ZREVRANK", "speakuz:score", user)
    if place is None:
        order = sorted(memory, key=lambda u: -memory[u])
        place = order.index(user) if user in order else 99
    return f"\n{MEDALS[place]}! Barakalla! 🎉" if place < 3 else ""

def rating():
    rows = db("ZREVRANGE", "speakuz:score", 0, 9, "WITHSCORES")
    if rows:
        top = [(db("HGET", "speakuz:names", rows[i]) or "O'quvchi", int(float(rows[i + 1]))) for i in range(0, len(rows), 2)]
    else:
        top = [(player[u], n) for u, n in sorted(memory.items(), key=lambda x: -x[1])[:10]]
    if not top:
        return "🏆 Reytingda hali hech kim yo'q. Birinchi bo'ling!"
    return "🏆 Eng yaxshi 10 talik:\n\n" + "\n".join(f"{MEDALS[i] if i < 3 else str(i + 1) + '-o\'rin'} — {n}: {p} ball" for i, (n, p) in enumerate(top))

current = {}
rooms, where, names = {}, {}, {}

def leave(key):
    code = where.pop(key, None)
    if code:
        rooms.get(code, set()).discard(key)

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
    keyboard = {"keyboard": [["Beginner", "Elementary"], ["Intermediate", "🏆 Reyting"], ["🎲 Omadli savol", "⚔️ Duel"]], "resize_keyboard": True}
    call("sendMessage", chat_id=chat, text="❄️ " + text, reply_markup=json.dumps(keyboard))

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
        with user_lock(user):
            if not waiting():
                return
            call("sendMessage", chat_id=chat, text="🔴🔴 DIQQAT! 10 soniya qoldi! ⏳")

    def finish():
        with user_lock(user):
            if not waiting():
                return
            current.pop(key, None)
            keyboard = {"keyboard": [["▶️ Davom etish"], ["🏠 Home"]], "resize_keyboard": True}
            call("sendMessage", chat_id=chat, text=f"⏰ Vaqt tugadi! To'g'ri javob: {question[1][0]}", reply_markup=json.dumps(keyboard))

    for seconds, action in ((20, warn), (30, finish)):
        t = threading.Timer(seconds, action)
        t.daemon = True
        t.start()

# Pexels rasmlari: 30 mavzu x 80 tagacha rasm (2000 dan ortiq)
PEXELS_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
TOPICS = {t.split(":")[0]: t.split(":")[1].split() for t in (
    "family:family mother father child people;dog:dog animal puppy;cat:cat animal pet;horse:horse animal field;"
    "bird:bird animal tree sky;school:school teacher student class pupil;library:library book read shelf;cooking:cook kitchen food chef;"
    "breakfast:breakfast food table eat drink;market:market shop fruit vegetable buy;football:football ball play boy player;"
    "swimming:swim water pool sea;cycling:bike bicycle ride road;running:run sport road runner;beach:beach sea sand sun;"
    "mountain:mountain sky snow hill;forest:forest tree green path;river:river water tree bridge;rain:rain umbrella street wet;"
    "winter:snow winter cold tree;city:city building street car;train:train station travel rail;airport:airport plane travel bag;"
    "doctor:doctor hospital patient nurse;office:office work computer desk;farmer:farm farmer field work;garden:garden flower plant tree;"
    "birthday:birthday cake party candle;music:music guitar play sing;picnic:picnic park food grass").split(";")}
photo_cache = {}

def send_photo_task(chat, key):
    topic = random.choice(list(TOPICS))
    try:
        if topic not in photo_cache:
            url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode({"query": topic, "per_page": 80})
            req = urllib.request.Request(url, headers={"Authorization": PEXELS_KEY, "User-Agent": "speakuz-bot"})
            with urllib.request.urlopen(req, timeout=15) as r:
                photo_cache[topic] = json.load(r)["photos"]
        seen = seen_questions(key)
        photo = random.choice([x for x in photo_cache[topic] if f"photo:{x['id']}" not in seen])
        mark(key, f"photo:{photo['id']}")
        question = f"photo:{photo['id']}"
        sample = photo.get("alt") or topic
        DESCRIBE[question] = set(TOPICS[topic]) | {topic} | {w for w in clean(sample).split() if len(w) > 3}
        WRITING.add(question)
        home = {"keyboard": [["🏠 Home"]], "resize_keyboard": True}
        call("sendPhoto", chat_id=chat, photo=photo["src"]["large"], reply_markup=json.dumps(home),
             caption=f"🖼 Describe this picture. (at least 25 words)\n\nFoto: {photo['photographer']} / Pexels\nhttps://www.pexels.com")
        current[key] = (question, [sample])
        return True
    except Exception as e:
        print("Rasm xatosi:", type(e).__name__)
        return False

# ---- qo'shimcha savollar: ro'yxatlardan avtomatik tuziladi ----
def add_question(bank, question, answer, wrong):
    BANKS[bank].append((question, [answer]))
    WRONG[question] = wrong

# 1) lug'at teskari yo'nalishda: inglizcha -> o'zbekcha
for _level in ("Beginner", "Elementary", "Intermediate"):
    _bank = _level + " 📚 Vocabulary"
    _pairs = [(x[0].split("📚 ", 1)[1].split(" — ")[0], x[1][0]) for x in BANKS[_bank]]
    _uz = sorted({u for u, _ in _pairs})
    for u, en in _pairs:
        add_question(_bank, f"📚 “{en}” — o'zbekchada nima?", u, random.sample([w for w in _uz if w != u], 3))

# 2) grammatika: noto'g'ri fe'llar (fe'l:o'tgan zamon:III shakl)
VERBS = {
"Beginner": "go:went:gone see:saw:seen eat:ate:eaten drink:drank:drunk come:came:come take:took:taken give:gave:given write:wrote:written sleep:slept:slept run:ran:run swim:swam:swum sing:sang:sung buy:bought:bought make:made:made read:read:read get:got:got sit:sat:sat have:had:had do:did:done say:said:said",
"Elementary": "bring:brought:brought think:thought:thought teach:taught:taught catch:caught:caught find:found:found leave:left:left meet:met:met pay:paid:paid send:sent:sent spend:spent:spent build:built:built keep:kept:kept feel:felt:felt tell:told:told sell:sold:sold stand:stood:stood win:won:won lose:lost:lost speak:spoke:spoken break:broke:broken",
"Intermediate": "choose:chose:chosen drive:drove:driven fall:fell:fallen forget:forgot:forgotten fly:flew:flown grow:grew:grown hide:hid:hidden know:knew:known ride:rode:ridden rise:rose:risen shake:shook:shaken steal:stole:stolen throw:threw:thrown wear:wore:worn begin:began:begun draw:drew:drawn freeze:froze:frozen bite:bit:bitten ring:rang:rung blow:blew:blown",
}
for _level, _text in VERBS.items():
    _list = [v.split(":") for v in _text.split()]
    for base, past, third in _list:
        others = random.sample([v for v in _list if v[0] != base], 3)
        add_question(_level + " 📝 Grammar", f"📝 “{base}” fe'lining o'tgan zamoni qaysi?", past, [v[1] for v in others])
        others = random.sample([v for v in _list if v[0] != base], 3)
        add_question(_level + " 📝 Grammar", f"📝 “{base}”: I have ___ .  (III shakl)", third, [v[2] for v in others])

# 3) grammatika: qarama-qarshi so'zlar
OPPOSITES = {
"Beginner": "big:small hot:cold new:old good:bad happy:sad fast:slow long:short up:down open:closed clean:dirty day:night black:white full:empty young:old tall:short rich:poor",
"Elementary": "cheap:expensive easy:difficult early:late heavy:light strong:weak loud:quiet safe:dangerous near:far wet:dry wide:narrow buy:sell push:pull remember:forget arrive:leave win:lose begin:finish",
"Intermediate": "generous:mean ancient:modern increase:decrease accept:refuse success:failure permanent:temporary shallow:deep victory:defeat arrival:departure brave:cowardly polite:rude humble:arrogant scarce:abundant expand:shrink borrow:lend reward:punishment",
}
for _level, _text in OPPOSITES.items():
    _list = [v.split(":") for v in _text.split()]
    for word, opposite in _list:
        wrong = [v[1] for v in random.sample(_list, 8) if v[1] not in (opposite, word) and v[0] != word]
        add_question(_level + " 📝 Grammar", f"📝 “{word}” so'zining qarama-qarshisi?", opposite, list(dict.fromkeys(wrong))[:3])

# 4) workbook: writing bo'limidagi gaplardan so'z tartibi mashqlari
for _level in ("Beginner", "Elementary", "Intermediate"):
    for _line in W_TEXT[_level].strip().split("\n"):
        _sentence = _line.split("|")[1].rstrip("?.!")
        _words = _sentence.split()
        if len(_words) < 3:
            continue
        while " ".join(_words) == _sentence:
            random.shuffle(_words)
        _q = "📒 So'zlarni to'g'ri tartibda yozing:\n\n" + " / ".join(_words)
        BANKS[_level + " 📒 Workbook"].append((_q, [_sentence]))
        WRITING.add(_q)

# ---- shablonli savollar: Grammar va Workbook 300 tadan, Reading 200 tadan ----
import itertools
rnd = random.Random(7)  # har safar bir xil savollar chiqadi
BOYS, GIRLS = "Ali Sardor Bekzod Jasur Timur Aziz Daniel Tom".split(), "Madina Nilufar Sevara Dilnoza Malika Kamola Emma Lucy".split()
PEOPLE = [(n, "he", "his") for n in BOYS] + [(n, "she", "her") for n in GIRLS]
CITIES = "Tashkent Samarkand Bukhara Khiva Andijan Namangan London Paris Tokyo Istanbul".split()
FOODS = "plov soup pizza fish salad noodles bread rice".split()
HOBBIES = [("plays football", "played football"), ("reads books", "read books"), ("draws pictures", "drew pictures"),
           ("swims in the pool", "swam in the pool"), ("cooks dinner", "cooked dinner"), ("rides a bike", "rode a bike"),
           ("watches films", "watched films"), ("plays chess", "played chess")]
TIMES = ["six o'clock", "half past six", "seven o'clock", "half past seven", "eight o'clock"]
JOBS = "teacher doctor engineer pilot farmer driver nurse programmer".split()

def others(items, right, count=3):
    return rnd.sample([x for x in items if x != right], count)

def reading_set(level):
    name, he, his = rnd.choice(PEOPLE)
    city, food, job, up = rnd.choice(CITIES), rnd.choice(FOODS), rnd.choice(JOBS), rnd.choice(TIMES)
    hobby = rnd.choice(HOBBIES)
    he_, his_, age = he.capitalize(), his.capitalize(), rnd.randint(9, 17)
    names = [n for n, _, _ in PEOPLE]
    if level == "Beginner":
        text = f"My friend {name} is {age}. {he_} lives in {city}. {he_} gets up at {up}. After school {he} {hobby[0]}. {his_} favourite food is {food}."
        qs = [(f"Where does {name} live?", city, CITIES), (f"What time does {he} get up?", up, TIMES),
              (f"What is {his} favourite food?", food, FOODS), (f"What does {he} do after school?", hobby[0], [h[0] for h in HOBBIES]),
              (f"How old is {name}?", str(age), [str(x) for x in range(9, 18)])]
    elif level == "Elementary":
        day = rnd.choice(["Saturday", "Sunday", "Monday", "Friday"])
        friend = rnd.choice(others(names, name, 5))
        text = f"Last {day} {name} visited {city} with {friend}. They arrived at {up}. First they ate {food} in a small cafe. Then {name} {hobby[1]}. In the evening {he} told {his} family, who work as {job}s, about the trip."
        qs = [(f"Which city did {name} visit?", city, CITIES), (f"Who did {name} go with?", friend, names),
              ("What did they eat?", food, FOODS), ("When did they arrive?", up, TIMES),
              (f"What did {name} do after the cafe?", hobby[1], [h[1] for h in HOBBIES])]
    else:
        years = rnd.randint(2, 9)
        why = rnd.choice(["wants to help people", "enjoys solving problems", "likes meeting new people", "dreams of travelling", "is proud of the family tradition"])
        text = f"{name} has worked as a {job} in {city} for {years} years. Although the job is sometimes tiring, {he} would not change it because {he} {why}. To relax, {he} usually {hobby[0]}, and {he} is saving money to open a small {food} cafe one day."
        qs = [(f"What is {name}'s job?", job, JOBS), (f"How long has {he} worked there?", f"{years} years", [f"{x} years" for x in range(2, 10)]),
              (f"Why would {he} not change the job?", why, ["wants to help people", "enjoys solving problems", "likes meeting new people", "dreams of travelling", "is proud of the family tradition"]),
              (f"How does {he} relax?", hobby[0], [h[0] for h in HOBBIES]), (f"What kind of cafe does {he} want to open?", food, FOODS)]
    return [(f"📖 {text}\n\n{q}", a, others(pool, a)) for q, a, pool in qs]

def fill(bank, items, target):
    have = {x[0] for x in BANKS[bank]}
    rnd.shuffle(items)
    for question, answer, wrong in items:
        if len(have) >= target:
            break
        if question not in have:
            have.add(question)
            add_question(bank, question, answer, wrong)

for _level in ("Beginner", "Elementary", "Intermediate"):
    fill(_level + " 📖 Reading", [q for _ in range(60) for q in reading_set(_level)], 200)

# fe'l:he shakli:o'tgan zamon:III shakl:ing:to'ldiruvchi
ACTIONS = [v.split(":") for v in ("play:plays:played:played:playing:football;read:reads:read:read:reading:a book;write:writes:wrote:written:writing:a letter;"
    "eat:eats:ate:eaten:eating:an apple;drink:drinks:drank:drunk:drinking:green tea;clean:cleans:cleaned:cleaned:cleaning:the room;"
    "open:opens:opened:opened:opening:the window;buy:buys:bought:bought:buying:fresh bread;make:makes:made:made:making:a cake;"
    "see:sees:saw:seen:seeing:that film;take:takes:took:taken:taking:a photo;draw:draws:drew:drawn:drawing:a house;"
    "wash:washes:washed:washed:washing:the car;sing:sings:sang:sung:singing:a song").split(";")]

def grammar(level):
    items = []
    for (name, he, his), (base, s_form, past, third, ing, thing) in itertools.product(PEOPLE, ACTIONS):
        if level == "Beginner":
            items.append((f"📝 {name} ___ {thing} every day.", s_form, [base, ing, "to " + base]))
            items.append((f"📝 Look! {name} is ___ {thing} now.", ing, [base, s_form, "to " + base]))
        elif level == "Elementary":
            items.append((f"📝 {name} ___ {thing} yesterday.", past, [base, s_form, ing]))
            items.append((f"📝 {name} is going to ___ {thing} tomorrow.", base, [s_form, ing, "to " + base]))
        else:
            items.append((f"📝 {name} has already ___ {thing}.", third, [base, s_form, ing]))
            items.append((f"📝 If {name} ___ {thing} today, {he} will tell us.", s_form, ["will " + base, ing, "would " + base]))
    # fe'lning I/II/III shakli bir xil bo'lsa, bir xil variant chiqmasin
    return [(q, a, list(dict.fromkeys(w for w in wrong if w != a))) for q, a, wrong in items]

def sentences(level):
    out = []
    for (name, _, _), (base, s_form, past, third, _, thing) in itertools.product(PEOPLE, ACTIONS):
        out.append({"Beginner": f"{name} {s_form} {thing} every day",
                    "Elementary": f"{name} {past} {thing} last week",
                    "Intermediate": f"{name} has never {third} {thing} before"}[level])
    for (name, _, _), (base, s_form, past, third, _, thing) in itertools.product(PEOPLE, ACTIONS):
        out.append({"Beginner": f"{name} can {base} {thing} very well",
                    "Elementary": f"{name} will {base} {thing} next week",
                    "Intermediate": f"{name} should have {third} {thing} earlier"}[level])
    return out

for _level in ("Beginner", "Elementary", "Intermediate"):
    fill(_level + " 📝 Grammar", grammar(_level), 300)
    _bank = _level + " 📒 Workbook"
    _list = sentences(_level)
    rnd.shuffle(_list)
    for _sentence in _list:
        if len(BANKS[_bank]) >= 300:
            break
        _words = _sentence.split()
        while " ".join(_words) == _sentence:
            rnd.shuffle(_words)
        _q = "📒 So'zlarni to'g'ri tartibda yozing:\n\n" + " / ".join(_words)
        BANKS[_bank].append((_q, [_sentence]))
        WRITING.add(_q)
random.seed()

# har bir bo'limdan takror savollarni olib tashlaymiz
for _name in BANKS:
    BANKS[_name] = list({x[0]: x for x in BANKS[_name]}.values())

# Omadli savol: kuniga bir marta, 20 ball
LUCKY = "🎲 Omadli savol"
# Qiziqarli savollar: variantlar bir-biridan keskin farq qiladi
LUCKY_TEXT = """Which animal sleeps standing up?|A horse|A fish,A snake,A frog
What has keys but can't open doors?|A piano|A car,A castle,A banana
You see it at night, but not in your bag. What is it?|The moon|A pencil,A sandwich,A shoe
"It's raining cats and dogs" means...|It's raining heavily|I love pets,The zoo is open,My dog is wet
"A piece of cake" means...|Very easy|Very hungry,A birthday,Very expensive
What gets wetter the more it dries?|A towel|The sun,A chair,A phone
Which is the fastest land animal?|A cheetah|A turtle,An elephant,A penguin
"Break a leg!" means...|Good luck|Go to hospital,Stop running,Sit down
Where do you buy medicine?|At a pharmacy|At a library,At a stadium,At a farm
What do bees make?|Honey|Bread,Paper,Glass
What has hands but can't clap?|A clock|A baby,A teacher,A monkey
"I'm feeling blue" means...|I am sad|I am painting,I am swimming,I am a sailor
Who flies a plane?|A pilot|A baker,A dentist,A farmer
Which month can have 29 days only in some years?|February|July,October,December
"Once in a blue moon" means...|Very rarely|Every night,At midnight,In winter"""
BANKS[LUCKY] = []
for _line in LUCKY_TEXT.split("\n"):
    _q, _a, _w = _line.split("|")
    _q = "🎲 " + _q
    BANKS[LUCKY].append((_q, [_a]))
    WRONG[_q] = _w.split(",")

# Duel: ikki o'quvchiga bir xil 5 ta savol
DUEL = "⚔️ Duel"
DUEL_TEXT = """What has a face and two hands but no arms?|A clock|A doll,A robot,A tree
Which bird cannot fly?|A penguin|An eagle,A pigeon,A parrot
"Hold your horses" means...|Wait a moment|Buy a farm,Run faster,Feed the animals
What do you use when it rains?|An umbrella|A fridge,A pillow,A ruler
Which planet is called the Red Planet?|Mars|Venus,Jupiter,The Moon
"Spill the beans" means...|Tell a secret|Cook dinner,Clean the floor,Plant a garden
Where can you see many books?|In a library|In a bakery,In a garage,In a pool
What has a neck but no head?|A bottle|A giraffe,A spoon,A carpet
"Under the weather" means...|Feeling ill|Standing in rain,Very happy,Flying a kite
Which animal says "meow"?|A cat|A cow,A duck,A lion
Who works in a kitchen?|A chef|A judge,A sailor,A painter
"Hit the books" means...|Study hard|Get angry,Sell books,Go to sleep
What goes up but never comes down?|Your age|A ball,A lift,A bird
What is frozen water?|Ice|Sand,Smoke,Oil
"It costs an arm and a leg" means...|Very expensive|Very painful,Very small,Very old
What has many teeth but never eats?|A comb|A shark,A crocodile,A baby
Which season comes after winter?|Spring|Autumn,Summer,Monday
"Couch potato" means...|A lazy person|A vegetable soup,A new sofa,A farmer
What can you catch but not throw?|A cold|A ball,A stone,A shoe
Which fruit is yellow and curved?|A banana|A grape,A cherry,A coconut"""
DUELS = []
for _line in DUEL_TEXT.split("\n"):
    _q, _a, _w = _line.split("|")
    DUELS.append((_q, _a, _w.split(",")))
store = {}

def kv_get(k):
    value = db("GET", k) if DB_URL else store.get(k)
    return json.loads(value) if value else None

def kv_set(k, value):
    if DB_URL:
        db("SET", k, json.dumps(value), "EX", 86400)
    else:
        store[k] = json.dumps(value)

def duel_ask(chat, user, duel, code):
    p = duel["players"][str(user)]
    question, answer, wrong = DUELS[duel["q"][p["n"]]]
    options = wrong + [answer]
    random.shuffle(options)
    p["options"] = options
    kv_set("speakuz:duel:" + code, duel)
    keyboard = {"keyboard": [options[:2], options[2:], ["🏠 Home"]], "resize_keyboard": True}
    call("sendMessage", chat_id=chat, text=f"⚔️ {p['n'] + 1}/5\n\n{question}", reply_markup=json.dumps(keyboard))

def duel_join(chat, user, name, code):
    with duel_lock:
        _duel_join(chat, user, name, code)

def _duel_join(chat, user, name, code):
    duel = kv_get("speakuz:duel:" + code)
    if not duel:
        choose_level(chat, "Bu duel topilmadi yoki muddati tugagan.")
        return
    players = duel["players"]
    if str(user) not in players:
        if len(players) >= 2:
            choose_level(chat, "Bu duelda allaqachon ikki kishi bor.")
            return
        players[str(user)] = {"name": name, "n": 0, "ok": 0, "start": time.time(), "time": 0}
    if players[str(user)]["n"] >= 5:
        choose_level(chat, "Siz bu duelni tugatgansiz.")
        return
    kv_set(f"speakuz:playing:{user}", code)
    duel_ask(chat, user, duel, code)

def duel_start(chat, user, name):
    code = os.urandom(5).hex()
    kv_set("speakuz:duel:" + code, {"q": random.sample(range(len(DUELS)), 5), "players": {}})
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/getMe", b"", timeout=15) as r:
        bot = json.load(r)["result"]["username"]
    call("sendMessage", chat_id=chat, text=f"⚔️ Duel! Quyidagi havolani do'stingizga yuboring:\n\nhttps://t.me/{bot}?start=duel_{code}")
    duel_join(chat, user, name, code)

def duel_finish(duel):
    (a, x), (b, y) = duel["players"].items()
    rank = lambda p: (p["ok"], -p["time"])
    win = None if rank(x) == rank(y) else (a, x) if rank(x) > rank(y) else (b, y)
    lines = f"⚔️ Duel natijasi\n\n{x['name']}: {x['ok']}/5 ({int(x['time'])} s)\n{y['name']}: {y['ok']}/5 ({int(y['time'])} s)\n\n"
    lines += f"🏆 G'olib: {win[1]['name']}!" if win else "🤝 Durang!"
    if win:
        day = f"speakuz:duelwins:{win[0]}:{int(local_time() // 86400)}"
        wins = (kv_get(day) or 0) + 1
        kv_set(day, wins)
        if wins <= 3:
            add_point(int(win[0]), win[1]["name"], 10)
            lines += " +10 ball"
    for player_id in (a, b):
        try:
            choose_level(int(player_id), lines)
        except Exception:
            pass

def duel_answer(chat, user, text):
    with duel_lock:
        return _duel_answer(chat, user, text)

def _duel_answer(chat, user, text):
    code = kv_get(f"speakuz:playing:{user}")
    if not code:
        return False
    duel = kv_get("speakuz:duel:" + code)
    p = duel and duel["players"].get(str(user))
    if not p or text not in p.get("options", []):
        kv_set(f"speakuz:playing:{user}", "")  # boshqa tugma bosildi: dueldan chiqildi
        return False
    right = text == DUELS[duel["q"][p["n"]]][1]
    p["ok"] += right
    p["n"] += 1
    call("sendMessage", chat_id=chat, text="✅ To'g'ri!" if right else "❌ Noto'g'ri.")
    if p["n"] < 5:
        duel_ask(chat, user, duel, code)
        return True
    p["time"] = time.time() - p["start"]
    kv_set("speakuz:duel:" + code, duel)
    kv_set(f"speakuz:playing:{user}", "")
    if len(duel["players"]) == 2 and all(q["n"] >= 5 for q in duel["players"].values()):
        duel_finish(duel)
    else:
        choose_level(chat, f"Siz tugatdingiz: {p['ok']}/5. Do'stingiz tugatgach, natija keladi ⏳")
    return True

lucky_used = {}

def take_lucky(user):
    # bugungi imkoniyatni oladi; bugun olingan bo'lsa False
    day = int(local_time() // 86400)
    if DB_URL:
        return db("SET", f"speakuz:lucky:{user}:{day}", 1, "NX", "EX", 172800) == "OK"
    if lucky_used.get(user) == day:
        return False
    lucky_used[user] = day
    return True

def seen_questions(key):
    # berilgan savollar bazada saqlanadi, qayta deploy bo'lsa ham qaytmaydi
    if key not in done:
        done[key] = set(db("SMEMBERS", f"speakuz:done:{key[1]}") or [])
    return done[key]

def mark(key, item):
    seen_questions(key).add(item)
    db("SADD", f"speakuz:done:{key[1]}", item)

def fingerprint(question):
    return hashlib.sha256(question.encode()).hexdigest()[:16]

def ask(chat, user):
    key = (chat, user)
    bank = custom.get(where.get(key)) or BANKS.get(level.get(key))
    if not bank:
        choose_level(chat)
        return
    if PEXELS_KEY and level.get(key, "").endswith("Describe") and send_photo_task(chat, key):
        return
    if level.get(key) == LUCKY:
        if all(fingerprint(x[0]) in seen_questions(key) for x in bank):
            level.pop(key, None)
            choose_level(chat, "🎲 Omadli savollar tugadi, tez orada yangilari qo'shiladi!")
            return
        if not take_lucky(user):
            level.pop(key, None)
            choose_level(chat, "🎲 Bugungi omadli savolni oldingiz. Ertaga yana keling!")
            return
    seen = seen_questions(key)
    left = [x for x in bank if fingerprint(x[0]) not in seen]
    if not left:
        current.pop(key, None)
        level.pop(key, None)
        choose_level(chat, "🏁 Bu bo'limdagi hamma savolni yechdingiz! Tez orada yangilari qo'shiladi. Boshqa bo'limni tanlang:")
        return
    current[key] = q = random.choice(left)
    mark(key, fingerprint(q[0]))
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

def label(user, sender):
    return sender.get("first_name", "Foydalanuvchi")

def worth(key):
    # Omadli savol: 20 ball, Reading va Workbook: 5 ball, qolgan bo'limlar: 1 ball
    if level.get(key) == LUCKY:
        return 20
    return 5 if level.get(key, "").endswith(("📖 Reading", "📒 Workbook")) else 1

snow_id = {}

def send_snow(chat):
    # /start bosilganda qor yog'adigan animatsiya; bir marta yasalib, keyin qayta ishlatiladi
    try:
        if "id" in snow_id:
            call("sendAnimation", chat_id=chat, animation=snow_id["id"])
            return
        dots = random.Random(3)
        flakes = [(dots.randrange(480), dots.randrange(270), dots.randint(2, 6)) for _ in range(90)]
        frames = []
        for i in range(12):
            img = Image.new("RGB", (480, 270), "#10285c")
            d = ImageDraw.Draw(img)
            for x, y, r in flakes:
                y = (y + i * 270 // 12) % 270
                d.ellipse((x - r, y - r, x + r, y + r), fill="#ffffff")
            d.text((240, 135), "SpeakUz", font=ImageFont.load_default(72), fill="#ffd23f", anchor="mm")
            frames.append(img)
        out = io.BytesIO()
        frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=120, loop=0)
        result = send_file(chat, out.getvalue(), "❄️ ☃️ 🎄", "sendAnimation", "animation", "qor.gif", "image/gif")
        if result.get("animation"):
            snow_id["id"] = result["animation"]["file_id"]
    except Exception as e:
        print("Qor xatosi:", type(e).__name__)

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
    where.setdefault(key, f"yakka-{user}")
    finish_contest()
    new_year_greetings()
    if user not in everyone:
        everyone.add(user)
        db("SADD", "speakuz:users", user)
        player[user] = name
        db("HSET", "speakuz:names", user, name)
    if "document" in m:
        load_file(chat, key, m["document"])
        return
    if duel_answer(chat, user, text):
        return
    if text.startswith("/start duel_") or text == DUEL:
        current.pop(key, None)
        level.pop(key, None)
        if text == DUEL:
            duel_start(chat, user, name)
        else:
            duel_join(chat, user, name, text.split("duel_", 1)[1][:20])
        return
    if text.startswith("/start"):
        send_snow(chat)
        leave(key)
        current.pop(key, None)
        level.pop(key, None)
        where[key] = f"yakka-{user}"
        choose_level(chat)
    elif text in ("/daraja", "🏠 Home"):
        where[key] = f"yakka-{user}"
        current.pop(key, None)
        level.pop(key, None)
        choose_level(chat)
    elif text == "▶️ Davom etish":
        ask(chat, user)
    elif text == "/tabrik":
        send_greeting(chat, name)
    elif text == LUCKY:
        current.pop(key, None)
        level[key] = LUCKY
        ask(chat, user)
    elif text == "🏆 Reyting":
        call("sendMessage", chat_id=chat, text=rating())
    elif text in ("Beginner", "Elementary", "Intermediate"):
        group[key] = text
        current.pop(key, None)
        keyboard = {"keyboard": [["📝 Grammar", "📖 Reading", "✍️ Writing"], ["📚 Vocabulary", "📒 Workbook", "🖼 Describe"], ["🏠 Home"]], "resize_keyboard": True}
        call("sendMessage", chat_id=chat, text=f"{text}: bo'limni tanlang", reply_markup=json.dumps(keyboard))
    elif key in group and text in ("📝 Grammar", "📖 Reading", "✍️ Writing", "📚 Vocabulary", "📒 Workbook", "🖼 Describe"):
        level[key] = group[key] + " " + text
        ask(chat, user)
    elif key in current and not text.startswith("/"):
        answers = current[key][1]
        if current[key][0] in DESCRIBE:
            words = clean(text).split()
            found = {w for w in words if w in DESCRIBE[current[key][0]] or w.rstrip("s") in DESCRIBE[current[key][0]]}
            if len(words) < 25 or len(found) < 2:
                call("sendMessage", chat_id=chat, text="✏️ To'liqroq yozing: kamida 25 ta so'z va rasmdagi 2 ta narsa yoki harakat.")
                return
            reply = f"✅ Yaxshi! Ball: {add_point(user, label(user, m["from"]), worth(key))}\n\nNamuna: {answers[0]}\n\nℹ️ Grammatika tekshirilmaydi, namuna bilan solishtiring."
        elif clean(text) in [clean(a) for a in answers]:
            reply = f"✅ To'g'ri! Ball: {add_point(user, label(user, m["from"]), worth(key))}"
        else:
            reply = f"❌ Noto'g'ri. To'g'ri javob: {answers[0]}"
        if current[key][0] in EXPLAIN:
            reply += "\n\n💡 " + EXPLAIN[current[key][0]]
        if reply.startswith("✅"):
            reply += medal(user)
        try:
            effect = {"message_effect_id": "5046509860389126442"} if reply.startswith("✅") else {}
            call("sendMessage", chat_id=chat, text=reply, **effect)
        except Exception:
            call("sendMessage", chat_id=chat, text=reply)
        ask(chat, user)
    else:
        choose_level(chat, "Bo'limni tanlang:")


def process(update):
    try:
        sender = (update.get("message") or {}).get("from") or {}
        with user_lock(sender.get("id")):
            handle(update)
    except Exception as e:
        print("Xato:", type(e).__name__, e, flush=True)


@app.get("/")
def home():
    # UptimeRobot har 5 daqiqada shu yerga kiradi, konkurs shunda o'z vaqtida yakunlanadi
    with lock:
        finish_contest()
        new_year_greetings()
    return "Bot ishlayapti"


@app.post("/webhook")
def webhook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
        return "", 403
    pool.submit(process, request.get_json())  # Telegramga darhol javob qaytaramiz
    return "ok"


if WEBHOOK_URL:
    call("setWebhook", url=WEBHOOK_URL + "/webhook", secret_token=SECRET)
    print("Webhook o'rnatildi. Obuna kanali: @" + CHANNEL)
else:
    print("WEBHOOK_URL berilmagan: Telegram xabarlari kelmaydi.")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
