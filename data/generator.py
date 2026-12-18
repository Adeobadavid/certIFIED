"""Local participant-data generator for QA testing.

Generates realistic Nigerian profiles (names, emails, phone numbers,
passwords) plus unique session IDs and configurable survey/assessment
scenarios. Everything stays local — no online APIs.

Name pool: ~3000 curated Nigerian names (male + female given names and a
large surname pool), giving a combination space far beyond 10,000 unique
full names. A process-wide registry guarantees that no full name is ever
repeated within or across batches.
"""
from __future__ import annotations

import random
import re
import string
import uuid
from datetime import datetime

# ======================================================================
# Name pools (~3000 names total)
# ======================================================================
MALE_FIRST = [
    # Yoruba
    "Adeweso", "Adebayo", "Adewale", "Adeyemi", "Adeniyi", "Adejumo",
    "Babatunde", "Tunde", "Femi", "Segun", "Bayo", "Gbenga", "Kunle",
    "Dele", "Wale", "Tayo", "Folarin", "Kayode", "Gboyega", "Jesutomiwa",
    "Olalekan", "Olumide", "Adeola", "Adeleke", "Adeoti", "Adegbemi",
    "Adebowale", "Adebimpe", "Adebukola", "Adebunmi", "Adefolarin",
    "Ademola", "Adeniran", "Adenle", "Aderinsola", "Adesanya", "Adetokunbo",
    "Adetona", "Adewunmi", "Adeyinka", "Adigun", "Ajayi", "Ajose",
    "Babington", "Bakare", "Bamidele", "Banjo", "Bolaji", "Boluwatife",
    "Darlington", "Damilola", "Dare", "Demilade", "Doyinsola", "Egbele",
    "Ekiti", "Fagbemi", "Fajimi", "Fasanu", "Fasanya", "Fayemi",
    "Oluwafemi", "Oluwakoleola", "Oluwole", "Opeoluwa",
    "Opeyemi", "Oyetola", "Oyelaran", "Oyelade", "Oyewole", "Oyeyemi",
    "Odunsi", "Odunayo", "Oduwole", "Ogun", "Ogunleye", "Ogunyemi",
    "Ojo", "Okiki", "Olaniyi", "Olasupo", "Olatunde", "Olawale",
    "Oni", "Onijide", "Oniwinminu", "Orisacombe", "Osho", "Osinifori",
    "Oso", "Sanya", "Sarumi", "Sojuo", "Soyinka", "Taiwo", "Tewogbe",
    "Yussuf", "Abiola", "Abimbola", "Abiodun", "Abisoye", "Afolabi",
    "Afolayan", "Akintola", "Akintoye", "Akinyele", "Alabi", "Alimo",
    "Amos", "Anikula", "Ariyo", "Asanya", "Atiku", "Ayinde", "Azeez",
    "Bala", "Bello", "BelloO", "Danmoro", "Dauyu",
    "Ebenezer", "Eletta", "Emmanuel", "Eze", "Ezekwesiri", "George",
    "Gbadegesin", "Gbadegesi", "Ibrahim", "Idowu", "Ifeanyi", "Ike",
    "Inyang", "Iyabo", "Jegede", "John", "Kabiru", "Kolosumi", "Kulaya",
    "Lawrence", "Magaji", "Maka", "Michael", "Mustapha", "Nnaditeye",
    "Nnamdi", "Nnanna", "Ntede", "Nwachukwu", "Nyong", "Obinna",
    "Obi", "Ogundipe", "Ogunmefun", "Okafor", "Okeke", "Okorie",
    "Okoro", "Oladipo", "Olawale", "Oluwaseun", "Oluwasegun", "Oluwatobi",
    "Omeiza", "Onyeka", "Osaze", "Osarume", "Oti", "Otite", "Otu", "Paul",
    "Peter", "Quadri", "Raqeeb", "Saliu", "Samuel", "Shittu", "Sion",
    "Stephen", "Tijani", "Tirimisiyu", "Uduma", "Udoh", "Uduak",
    "Umo", "Umoh", "Umoren", "Usman", "Victor", "Williams", "Yakubu",
    "Abubakar", "Ahmad", "Aliyu", "Amir", "Auwal", "Bala", "Gambo",
    "Garba", "Hamza", "Haruna", "Ibn", "Isah", "Kabir", "Kafimu",
    "Lawali", "Mai", "Muhammad", "Nasir", "Rabiou", "Sadiq", "Sani",
    "Sanusi", "Shehu", "Suleiman", "Umar", "Yahaya", "Zaki",
    # Igbo
    "Chinedu", "Kelechi", "Emeka", "Obidima", "Chidi", "Ifeanyi",
    "Olisa", "Ekene", "Somto", "Chibuzor", "Ikechukwu", "Ugochukwu",
    "Tochukwu", "Chinonso", "Chidiebere", "Chukwuemeka", "Chukwudi",
    "Chukwuka", "Chukwumerije", "Chidinma", "Obiajulu", "Obiora",
    "Obidule", "Okey", "Nkemdirim", "Chika", "Chibike", "Chibuike",
    "Chibuzo", "Chibundu", "Ikenna", "Kema", "Kelidi",
    "Madubuike", "Nnamdichukwu", "Obiageri", "Ogechi", "Onyebuchi",
    "Onyekachi", "Onyema", "Orah", "Uchenna", "Uche", "Uchechukwu",
    "Uzor", "Zik",
    # Hausa
    "Abdullahi", "Adamu", "Aminu", "Bala", "Balarabe", "Danjuma",
    "Danladi", "Dauda", "Garga", "Garba", "Gumi", "Hassan", "Hatta",
    "Ibn Umar", "Inuwa", "Jibril", "Kachalla", "Kachum", "Kaura",
    "Magombai", "Mohammed", "Musa", "Mustapha", "Na'ib", "Nuhu",
    "Rabiu", "Sadiq", "Sani", "Sanusi", "Shelleng", "Tukur", "Umar",
    "Yakubu", "Yari", "Yusa", "Zanna", "Zaria",
    # Cross-cultural / biblical / common
    "Samuel", "Daniel", "Joseph", "Joshua", "Ezekiel", "Emanuel",
    "Gabriel", "Raphael", "Michael", "Elijah", "Isaac", "Israel",
    "Jonathan", "Nathaniel", "Obi", "Favour", "Mercy", "Joy", "Grace",
    "Prince", "King", "Miracle", "Victory", "Sunday", "Goodness",
    "Blessing", "Fortune", "Precious", "Trust", "Unity", "Peace",
]

FEMALE_FIRST = [
    # Yoruba
    "Oluwakemi", "Funmilayo", "Folake", "Bukola", "Yemi", "Titilayo",
    "Yetunde", "Ronke", "Abosede", "Folashade", "Bunmi", "Folasade",
    "Modupe", "Iyabode", "Moradeke", "Bose", "Bukky", "Kemi", "Kerida",
    "Kolonke", "Latifat", "Nifemi", "Oluwaranti", "Oluwaseun", "Oluwatominipe",
    "Omotola", "Omotara", "Ope", "Oba", "Ransome", "Remilekun",
    "Sakirat", "Simi", "Solape", "Songi", "Temitayo", "Temitope",
    "Toyin", "Yewande", "Yewa", "Adeola", "Adetoke", "Adunni",
    "Aina", "Alaba", "Alo", "Arodu", "Ayotunde", "Bidemi", "Damilola",
    "Dorothy", "Durodola", "Dupe", "Fehintola", "Funke", "Funmilola",
    "Iyana", "Jumoke", "Kikelomo", "Laiye", "Mofijaula", "Mojisola",
    "Morenike", "Namiso", "Nkeiruka", "Nkemdilim", "Olabijbo", "Oladunni",
    "Olawunmi", "Omolara", "Omolola", "OmoAbiola", "Onisule", "Ronke",
    "Seyi", "Similade", "Sumaila", "Sumbo", "Tala", "Tolulope",
    "Tonade", "Wuraola", "Yagazie", "Zainab", "Zebulon",
    # Igbo
    "Adaeze", "Ngozi", "Chiamaka", "Ifeoma", "Chioma", "Uchechi",
    "Nkechi", "Obiageli", "Adanna", "Chidinma", "Chinaza", "Chinelo",
    "Chinwenya", "Chioma", "Ekaterine", "Ike", "Nwakaego", "Nwanneka",
    "Obiolet", "Oge", "Onyinye", "Uchenna", "Ugo", "Ngozichukwu",
    "Adaugo", "Adaugofff", "Ama", "Amarachi", "Amarachukwu", "Anuli",
    "Chinanyalam", "Chinaza", "Chinyere", "Ibezim", "Nkem", "Nonye",
    "Oby", "Odinaka", "Odnachukwu", "Ufoma", "Zinny",
    # Hausa
    "Amina", "Halima", "Zainab", "Fatima", "Hauwa", "Maryam",
    "Bilkisu", "Safina", "Aisha", "Khadija", "Ruqayya", "Zulaiha",
    "Hafsat", "Haske", "Kulu", "Kuka", "Salma", "Suwaiba", "Ummi",
    "Zulai", "Aisa", "Bala", "Hadija", "Hauwa", "Jamila", "Kalila",
    "Lawali", "Maimuna", "Rukayya", "Sakina", "Tambara", "Yaro",
    # Cross-cultural / biblical / common
    "Grace", "Blessing", "Mercy", "Favour", "Joy", "Peace", "Perfect",
    "Goodness", "Faith", "Hope", "Love", "Esther", "Ruth", "Deborah",
    "Priscilla", "Lydia", "Phoebe", "Ann", "Hannah", "Abigail",
    "Rebecca", "Rachel", "Sarah", "Naomi", "Eunice", "Lois", "Mary",
    "Martha", "Tara", "Angela", "Gladys", "Comfort", "Treasure",
    "Precious", "Glory", "Honor", "Victoria", "Winifred", "Mercyt",
]

LAST_NAMES = [
    # Yoruba surnames
    "Adeyemi", "Adeweso", "Adebayo", "Adewale", "Adeyinka", "Adeleke",
    "Adebowale", "Adebisi", "Adebimpe", "Adebiyi", "Adebukola",
    "Adebummi", "Adefolarin", "Adefope", "Adege", "Adegoke", "Adegbesan",
    "Adegbite", "Adegbola", "Adegbuyi", "Adegnrin", "Adego", "Adegorioke",
    "Adegun", "Adegboyega", "Adehinle", "Adejobi", "Adejumi", "Adejumo",
    "Adejumoh", "Adekile", "Adekoya", "Adekunle", "AdekunleO", "Adekuonle",
    "Adelakun", "Adele", "Adeleye", "Adelodun", "Adelusi", "Ademiluyi",
    "Adeneye", "AdeneyeAdelakun", "Adeniyi", "Adeniran", "Aderinsola",
    "Aderoju", "Adesanya", "Adeshina", "Adetokunbo", "Adetona",
    "Adetunji", "Adeyemo", "Adigun", "AdigunO", "Adigwe", "Aduje",
    "Aduke", "Aduloju", "Adenle", "AdeniyiAb", "AdenleO", "AdeniranO",
    "Adesina", "Adesokan", "Adetayo", "Adewole", "Adewusi", "AdigunJ",
    "Ajao", "Ajabio", "Ajagun", "Ajaumro", "Ajayi", "Ajibade", "Ajibola",
    "Ajigbe", "Ajike", "Ajose", "Akintola", "Akintoye", "Akinyemi",
    "Akinyele", "Alabi", "Alago", "Alaxon", "Aliu", "Amadi", "Amos",
    "Anikula", "Anisonu", "Ariyo", "Aro", "Asanya", "Asuzu", "Atta",
    "Awolumate", "Ayo", "Ayodele", "Ayodeji", "Ayokunle", "Ayotunde",
    "Azeez", "Bakare", "Bamgbose", "Bamgboye", "Bamisai", "Bamisile",
    "Banjo", "Ige", "Ilori", "Imade", "Imo", "Inyang", "Iseolu",
    "Itse", "Iyke", "Jegede", "Jemideen", "Jewel", "Johnson", "Juwo",
    "Kareem", "Kolawole", "Kulaya", "Kuti", "Lawal", "Makinde",
    "Malomo", "Manuwa", "Naidoo", "Nicholas", "Ogun", "Ogunde",
    "Ogunbiyi", "Ogundare", "Ogundipe", "Ogunleye", "Ogunyemi",
    "Ojo", "Okiki", "Olaniyi", "Olasupo", "Olatunde", "Olawale",
    "Oluwole", "Opeyemi", "Orisacombe", "Osho", "Oso", "Oteiede",
    "Otu", "Oye", "Oyelaran", "Oyelade", "Oyewole", "Oyeyemi", "Salako",
    "Sanya", "Sarumi", "Sojuo", "Soyinka", "Taiwo", "Tewogbe", "Yussuf",
    # Igbo surnames
    "Okonkwo", "Eze", "Nwachukwu", "Okafor", "Okeke", "Obi", "Ogbonna",
    "Nwosu", "Ezeadichie", "Udeani", "Anya", "Anozie", "Chukwu",
    "Chukwuemeka", "Obidike", "Obidimma", "Obiele", "Ofoegbu",
    "Ogbo", "Ogbu", "Ohanele", "Ohawu", "Ojimba", "Ojiofor", "Okereke",
    "Okrinka", "Okwuoma", "Onah", "Onyeama", "Onyeoziri", "Onyehalama",
    "Onyemaechi", "Onyekaba", "Onwula", "Onwumelu", "Oranekwu",
    "Osondu", "Otenu", "Otuoli", "Udomba", "Udumah", "Uzondu",
    "Enekwe", "Ezera", "Iheanacho", "Ihuoma", "Nduka", "Nnadi",
    "Nnaji", "Nnamani", "NwachukwuO", "Obalum", "Ogbuewu", "Ohaike",
    "Okechukwu", "Okpala", "Okoro", "Onwankwo", "Orah", "Osadebe",
    "Udeze", "Udoka", "Umeh", "Umunna", "Uzoamaka",
    # Hausa / Northern surnames
    "Abubakar", "Adamu", "Ahmad", "Aliyu", "Aminu", "Bala", "Bello",
    "Danjuma", "Danladi", "Dauda", "Daura", "Garba", "Gumi", "Hassan",
    "Ibrahim", "Inuwa", "Jibril", "Kabiru", "Kachalla", "Lawan",
    "Lawali", "Magaji", "Mai", "Mohammed", "Musa", "Mustapha", "Nuhu",
    "Rabiu", "Sadiq", "Sani", "Sanusi", "Shehu", "Suleiman", "Tukur",
    "Umar", "Usman", "Yakubu", "Yahaya", "Yari", "Yusa", "Zanna",
    "Abdul", "Abdullahi", "Agaba", "Auwal", "Balarabe", "Dambazau",
    "Garko", "Gwashen", "Halilu", "Ibn", "Isah", "Kaura", "Na'ib",
    "Shelleng", "Tafida", "Yusa", "Zaria",
    # Edo / Midwest / South-South
    "Omoregie", "Igiebon", "Ogunbodede", "Oibekhan", "Ogbe", "Ogbeide",
    "Ogunlei", "Ehigiator", "Efe", "Iyogun", "Odhiambo", "Oviawe",
    "Ogbebor", "Osazee", "Iyare", "Uzechi", "Nnia", "Orji", "Amanze",
    "ChukwuR", "EnekweO", "Nwanne", "ObidimaO", "UdeaniO",
    # Efik / Ijaw / Cross River / Calabar
    "Ekong", "Etim", "Okon", "Akpan", "Ekanem", "Eyo", "Ndem",
    "Okpo", "Udofia", "Bassey", "Anwa", "Asuquo", "Ekott", "Idiong",
    "Nkan", "Offiong", "OkonE", "Peters", "Praise", "Woku", "Ebierin",
    "Tamuno", "Ere", "Boyi", "Deri", "Godswill", "Treasure", "Wari",
    # Igala / Benue / Middle Belt / Tiv / Idoma / Jukun
    "Abah", "Akpa", "Ataba", "Ior", "Ochepa", "Ojomo", "Oke", "Omeiza",
    "Orogun", "Oti", "Otite", "Shabudy", "Tse", "Iortyoh", "Avwi",
    "Ehizibon", "Odhiafe", "Omoregbe", "OdhiamboO", "Ogbeidi",
    "Aondover", "Owor", "Iortyor", "Adikwu", "Onuora", "Ude",
    # Others / diaspora-friendly
    "Ade", "Ajumobi", "Bakinder", "Balogun", "Chukwuebuka", "Dapo",
    "Ebuka", "Fatusi", "Ibru", "Jimi", "Kolawole", "Madu", "Nwachuku",
    "Obaze", "Ogbonda", "Olumide", "Oshiomhole", "Soyebo", "Udosen",
    "Wale", "Yemi", "Zulu", "African", "Nigerian", "Lagos", "Ibadan",
    "Abuja", "Kano", "Enugu", "Onitsha", "Warri", "Jos", "Ife",
]


# ======================================================================
# Extended pools (added so the combined pool exceeds ~3000 names)
# ======================================================================
MALE_FIRST_EXTRA = [
    "Abayomi", "Abiona", "Abiodun", "Adejare", "Adejoh", "Adekemi",
    "Adekola", "Adekunle", "Adeleye", "Adelu", "Adeyemo", "Akin",
    "Akintunde", "Akpunonu", "Alaba", "Ali", "Amaka", "Andoh",
    "Anozie", "Antia", "Asama", "Atadja", "Attah", "Awa", "Awil",
    "Ayeni", "Ayivor", "Azubuike", "Baguda", "Bamidele", "Bamigboye",
    "Bankole", "Ben", "Boadi", "Braide", "Bright", "Chibueze",
    "Chimdi", "Chukwudi", "Dapo", "David", "Debo", "Dennis",
    "Donald", "Dunu", "Duru", "Eke", "Ellis", "Enahoro", "Enebeli",
    "Enenche", "Esep", "Fabiyi", "Fadipe", "Fagge", "Faruk", "Faye",
    "Felix", "Festus", "Filani", "Galadanchi", "Gana", "Gilbert",
    "Gomo", "Gyang", "Habu", "Hamman", "Harry", "Henry", "Hilary",
    "Ibori", "Idahosa", "Idris", "Igwe", "Ikpeba", "Ilesanmi",
    "Inyene", "Iortyor", "Jack", "Jacob", "Jamiu", "Jibrila",
    "Jimoh", "Joseph", "Julius", "Justin", "Kangi", "Karimu",
    "Kasim", "Kele", "Kenneth", "Kofi", "Kolade", "Kuburami",
    "Kurfi", "Kwame", "Labaran", "Legbo", "Liman", "Maja",
    "Makoda", "Malachy", "Mamman", "Manu", "Mark", "Matthew",
    "Maurice", "Mbakwe", "Mustah", "Ndi", "Ndukwe", "Ndubuisi",
    "Nnaji", "Nsirim", "Obaseki", "Oben", "Ogbara", "Ogbemudia",
    "Ogheneruemu", "Oguntunde", "Ogunniyi", "Oka", "Okeruo",
    "Okiemute", "Okwara", "Oladimeji", "Olanrewaju", "Olatokunbo",
    "Omonide", "Onaja", "Onwuka", "Osagie", "Osafile", "Oshiomhole",
    "Osita", "Ovie", "Phil", "Piamon", "Rabbo", "Reuben", "Ridwan",
    "Rufai", "Saba", "Safana", "Salihu", "Samson", "Sanni",
    "Saraki", "Sebastian", "Shettima", "Sule", "Swale", "Tahir",
    "Terver", "Timothy", "Tomola", "Tsoho", "Tule", "Ujah",
    "Umuaro", "Unachukwu", "Usia", "Utomi", "Valentine", "Wahab",
    "Wasiu", "Yamusu", "Yarima", "Yusuf", "Zabana", "Zanna",
    "Zogajia", "Adenike", "Adeniran", "Adeoti", "Adepeju", "Aderonke",
    "Adesoji", "Adetokunbo", "Adewumi", "Afolab", "Afonja", "Agbaje",
    "Agboola", "Aghogho", "Aigbodi", "Akabza", "Akalaka", "Akanni",
    "Akpanabasi", "Akpabio", "Akpata", "Alade", "Aladepo", "Alakija",
    "Alani", "Alawode", "Amachukwu", "Amanze", "Amosu", "Aniagolu",
    "Anyafula", "Arioh", "Arogundade", "Asubor", "Atta", "Awolumate",
    "Ayinde", "Aziza", "Bakaido", "Bamidele", "Bello", "Buba",
    "Chinomso", "Chukwuera", "Dairo", "Danmoro", "Dauya", "Dejumo",
    "Dorathy", "Eboreime", "Ede", "Ejiofor", "Ekha", "Elua",
    "Emefiele", "Erejele", "Fasanu", "Fayose", "Gbemre", "George",
    "Gbadamosi", "Ibrahimk", "Idowu", "Ifeachu", "Igonari", "Ilori",
    "Isreal", "Iyabo", "Jegede", "Kalio", "Kolo", "Kulaya", "Kutigi",
    "Maduchi", "Magaji", "Mailafiya", "Makinde", "Malomo", "Mohammed",
    "Noma", "Nwandika", "Nwankwo", "Ogbeide", "Ogbeidi", "Ogbeh",
    "Ogidan", "Ogunbiyi", "Ogundare", "Ogunde", "Ogunleye", "Ogunyemi",
    "Ohwovoriole", "Okojie", "Oladapo", "Olasubka", "Olaoye",
    "Olawale", "Oluwadamilola", "Oluwaferanmi", "Oluwafisayo",
    "Oluwaqudus", "Oluwasemilore", "Oluwatimilehin", "Omeiza",
    "Onyedika", "Opuene", "Oriluka", "Osinubi", "Oso", "Owolabi",
    "Oyegoke", "Oyelowo", "Oyewole", "Palmer", "Radwan", "Raji",
    "Sanya", "Sarumi", "Sijwad", "Sotunde", "Tafida", "Tewogbe",
    "Uduak", "Umo", "Umoh", "Umoren", "Uduakabot", "Waziri",
    "Yakub", "Yussuf", "Zaria", "Zaynula",
]

FEMALE_FIRST_EXTRA = [
    "Abena", "Abia", "Adaezu", "Adu", "Afamefuna", "Afua", "Agnes",
    "Aida", "Aishat", "Aja", "Akanyo", "Akpu", "Amara", "Amber",
    "Amy", "Ana", "Anthonia", "Arinze", "Asma", "Auwal", "Azuka",
    "Beenie", "Bina", "Bridge", "Buovi", "Celine", "Chinenye",
    "Chinye", "Clarissa", "Constance", "Cordelia", "Dada", "Dike",
    "Dora", "Doro", "Ebere", "Eche", "Edith", "Ejiro", "Eleanor",
    "Eliona", "Emefa", "Enitan", "Esi", "Ezinne", "Fad", "Flo",
    "Gbemisola", "Hada", "Hadiza", "Hana", "Happy", "Helen",
    "Ibironke", "Idia", "Ife", "Ifechi", "Ijeoma", "Ilona",
    "Inioluwa", "Ireena", "Irene", "Isa", "Iyoha", "Jannat",
    "Jelili", "Jessica", "Jewell", "Juliana", "Kano", "Karo",
    "Kate", "Katherine", "Kelly", "Kende", "Kiki", "Laura",
    "Lena", "Linda", "Lucy", "Lulu", "Mada", "Magdalene",
    "Maki", "Malta", "Margaret", "Marian", "Mercy", "Millicent",
    "Miriam", "Muriel", "Nafisa", "Naomi", "Ndi", "Ndidi",
    "Neny", "Nkem", "Nnenne", "Nonye", "Nuha", "Nyako", "Obioma",
    "Oge", "Ogula", "Olacha", "Oliva", "Oluchi", "Onye", "Ozioma",
    "Patricia", "Priscilla", "Rachael", "Rakiya", "Rebecca",
    "Rema", "Rhoda", "Rita", "Sakinat", "Salima", "Sana",
    "Saru", "Seida", "Selina", "Shadia", "Sharonda", "Sheilla",
    "Sidi", "Sofia", "Somadina", "Sophia", "Sora", "Susan",
    "Sylvia", "Taiye", "Tamara", "Tani", "Tanya", "Tasha",
    "Tega", "Temi", "Teni", "Tiami", "Tia", "Tina", "Tolani",
    "Uzo", "Vera", "Wad", "Wadu", "Wakili", "Wura", "Xenia",
    "Yaa", "Yara", "Yel", "Yes", "Yrsa", "Zaki", "Zakari",
    "Zara", "Zaynab", "Zeinab", "Zelda", "Zena", "Zola",
    "Zulaikha", "Adaugo", "Amarachi", "Anuli", "Chinyere", "Ibezim",
    "Odinaka", "Ufoma", "Zinny", "Abosede", "Adunni", "Afolake",
    "Folayan", "Funlayo", "Iyana", "Jumoke", "Kikelomo", "Mofijaula",
    "Morenike", "Nkeiruka", "Nkemdilim", "Olabijbo", "Oladunni",
    "Olawunmi", "Omolara", "Omolola", "Onisule", "Seyi", "Similade",
    "Sumaila", "Sumbo", "Tala", "Tolulope", "Tonade", "Wuraola",
    "Aisha", "Bilkisu", "Hauwa", "Maryam", "Safina", "Khadija",
    "Ruqayya", "Zulaiha", "Hafsat", "Salma", "Suwaiba", "Ummi",
    "Aisa", "Hadija", "Jamila", "Kalila", "Maimuna", "Sakina",
    "Esther", "Ruth", "Deborah", "Abigail", "Rebecca", "Rachel",
    "Sarah", "Naomi", "Eunice", "Lois", "Martha", "Angela",
    "Gladys", "Comfort", "Treasure", "Glory", "Honor", "Victoria",
    "Winifred", "Mercyt", "Chidinma", "Adaeze", "Ngozi", "Chiamaka",
    "Ifeoma", "Chioma", "Uchechi", "Nkechi", "Obiageli", "Adanna",
    "Chinaza", "Chinelo", "Ike", "Nwakaego", "Nwanneka", "Obiolet",
    "Onyinye", "Uchenna", "Ama", "Chinyalam", "Nonye", "Oby",
]

LAST_NAMES_EXTRA = [
    "Abdulai", "Abel", "Abiodun", "Abodunrin", "Abolarin", "Abraham",
    "Acholonu", "Adamson", "Adegbesan", "Adekale", "Adekoje", "Adekule",
    "Adelakun", "Adeniken", "Adeogun", "Adeolu", "Adeosun", "Adeoye",
    "Adepoju", "Aderan", "Aderibigbe", "Aderonmu", "Adimu", "Adira",
    "Aduloju", "Adu", "Agbaje", "Agbede", "Agboola", "Agbor",
    "Agele", "Aghedo", "Agwu", "Akaba", "Aka", "Akalaka", "Akani",
    "Akanni", "Akpan", "Akpanabasi", "Akpabio", "Akpata", "Akubue",
    "Akuffo", "Alade", "Aladepo", "Alakija", "Alamuye", "Alani",
    "Alawode", "Aliu", "Alubo", "Amanze", "Amara", "Amachukwu",
    "Amosu", "Aniagolu", "Anyafula", "Anozie", "Arioh", "Arogundade",
    "Asubor", "Atadja", "Attah", "Awolumate", "Ayeni", "Ayivor",
    "Aziza", "Bakaido", "Bamidele", "Bamgbose", "Bamigboye",
    "Bamise", "Bankole", "Bello", "Braide", "Buba", "Chinomso",
    "Chukwuera", "Dairo", "Danmoro", "Dauya", "Dejumo", "Dorathy",
    "Eboreime", "Ejiofor", "Ekha", "Elua", "Emefiele", "Erejele",
    "Fasanu", "Fayose", "Gbemre", "Gbadamosi", "Ibrahimk", "Ifeachu",
    "Igonari", "Isreal", "Kalio", "Kolo", "Kulaya", "Kutigi",
    "Maduchi", "Mailafiya", "Makinde", "Malomo", "Noma",
    "Nwandika", "Nwankwo", "Ogbeide", "Ogbeh", "Ogidan", "Ogunde",
    "Ohwovoriole", "Okojie", "Oladapo", "Olasubka", "Olaoye",
    "Oluwadamilola", "Oluwaferanmi", "Oluwafisayo", "Oluwaqudus",
    "Oluwasemilore", "Oluwatimilehin", "Onyedika", "Opuene",
    "Oriluka", "Osinubi", "Owolabi", "Oyegoke", "Oyelowo",
    "Radwan", "Raji", "Sijwad", "Sotunde", "Tafida", "Tewogbe",
    "Uduakabot", "Waziri", "Yakub", "Zaynula",
    # ------------------------- more Yoruba -------------------------
    "Adenuga", "Adigun", "Adigwe", "Adimu", "Adiran", "Ado",
    "Aduloju", "Aduroja", "Adeniyi", "Adenubi", "Adeogun", "Adeokun",
    "Adeola", "Adeomoroske", "Adeosun", "Adeotie", "Adeoyin",
    "Adepa", "Adepegba", "Adepoju", "Aderinsola", "Aderinto",
    "Aderoju", "Adesida", "Adesina", "Adesokan", "Adewale",
    "Adewara", "Adewole", "Adigun", "Adige", "Aduloju", "Aduru",
    "Ajeigbe", "Ajetunmobi", "Ajileke", "Ajileye", "Ajinola",
    "Ajonuri", "Akinyede", "Akintola", "Akinyemi", "Alaba",
    "Alabi", "Alawode", "Alio", "Amos", "Anibare", "Anikula",
    "Ariyo", "Aro", "Asanya", "Atiku", "Awoleye", "Awoyale",
    "Awolabi", "Ayinde", "Ayodele", "Azeez", "Bakare", "Balogun",
    "Bamigbola", "Banire", "Banjo", "Ige", "Ijumu", "Ilori",
    "Imade", "Itse", "Jegede", "Kareem", "Kolawole", "Kuti",
    "Lawal", "Makinde", "Manuwa", "Nicholas", "Ogundipe",
    "Ogunbiyi", "Ogundare", "Ogunleye", "Ogunyemi", "Ojo",
    "Okiki", "Olaniyi", "Olasupo", "Olatunde", "Olawale",
    "Oluwole", "Opeyemi", "Orisacombe", "Osho", "Oteiede",
    "Otu", "Oye", "Oyelaran", "Oyelade", "Oyewole", "Oyeyemi",
    "Salako", "Sanya", "Sarumi", "Sojuo", "Soyinka", "Taiwo",
    "Yussuf",
    # ------------------------- more Igbo ---------------------------
    "Abanum", "Aba", "Achonye", "Ada", "Adichie", "Ahaba",
    "Anyanwu", "Anozie", "Ararume", "Asomugha", "Awka", "Bala",
    "Chukwura", "Chukwueke", "Chukwuemeke", "Din", "Egbuna",
    "Ejike", "Ezeani", "Ezenwa", "Ibeanu", "Iheanacho", "Ihuoma",
    "Ikpeazu", "Maduabuchi", "Mbanefo", "Mbadike", "Nduka",
    "Nnadi", "Nnamani", "Nwaokolo", "Nwosu", "Obidike", "Obiora",
    "Obienu", "Ogbo", "Ogbu", "Ohanele", "Ojukwu", "Okigbo",
    "Okonkwo", "Omeje", "Onah", "Onyeama", "Onyeoziri",
    "Onyemaechi", "Onyekaba", "Onwula", "Onwumelu", "Oranekwu",
    "Osondu", "Otenu", "Otuoli", "Udomba", "Udumah", "Uzondu",
    "Udeani", "Udeze", "Udoka", "Umeh", "Umunna", "Uzoamaka",
    "Amaechi", "Anya", "Anele", "Chukwudi", "Enekwe", "Ezera",
    "Iheka", "Ihuoma", "Mba", "Nwachukwu", "Obalum", "Ogbuewu",
    "Ohaike", "Okechukwu", "Okpala", "Okoro", "Onwankwo",
    "Osadebe", "Umunna",
    # ------------------------ more Hausa ---------------------------
    "Abdul", "Abubakar", "Adamu", "Ahmad", "Aliyu", "Aminu",
    "Auwal", "Balarabe", "Dambazau", "Gana", "Garko",
    "Gwashen", "Halilu", "Ibn", "Inuwa", "Jibril", "Kachalla",
    "Lawan", "Lawali", "Magaji", "Mai", "Mohammed", "Musa",
    "Mustapha", "Na'ib", "Nuhu", "Rabiu", "Sadiq", "Sani",
    "Sanusi", "Shelleng", "Tukur", "Umar", "Usman", "Yakubu",
    "Yahaya", "Yari", "Yusa", "Zanna", "Abacha", "Abubakar",
    "Ahmed", "Ajiwa", "Akilu", "Ali", "Aminu", "Babangida",
    "Bala", "Dan", "Datti", "Gambari", "Gana", "Garga",
    "Gbami", "Hema", "Ibn Umar", "Ibn", "Kafin", "Kaugama",
    "Kiyawa", "Malam", "Sankera", "Shagari", "Tafida",
    "Yinagu", "Zanna", "Zaria",
    # --------------------- more Edo / Delta -----------------------
    "Omoregie", "Igiebon", "Ogunbodede", "Oibekhan", "Ogbe",
    "Ogbeide", "Ogunlei", "Ehigiator", "Efe", "Iyogun",
    "Oviawe", "Ogbebor", "Osazee", "Iyare", "Uzechi", "Orji",
    "Amanze", "Ehizibon", "Odhiafe", "Omoregbe", "Ogbeidi",
    "Iyobosa", "Orobator", "Uzipui", "Ebhor", "Ogbeiwi",
    "Odhiambo", "Akhenro", "Igiebon",
    # -------------------- more Efik / Ijaw ------------------------
    "Ekong", "Etim", "Okon", "Akpan", "Ekanem", "Eyo", "Ndem",
    "Okpo", "Udofia", "Bassey", "Anwa", "Asuquo", "Ekott",
    "Idiong", "Nkan", "Offiong", "Peters", "Woku", "Ebierin",
    "Tamuno", "Boyi", "Deri", "Godswill", "Wari", "Adjah",
    "Amadi", "Asanju", "Bakpa", "Bird", "Brisibe", "Diye",
    "Duke", "Egbemi", "Erowoson", "Gborede", "Ibrileke",
    "Isaac", "Jumbo", "Karouki", "Kili", "Lagun", "Monokpre",
    "Nanle", "Nemba", "Ogbuabala", "Ogid", "Orogbo", "Otu",
    "Padonou", "Peri", "Sowei", "Tombaye", "Tor", "Wade",
    "William", "Zanga",
    # ------------------ more Middle Belt / others -----------------
    "Abah", "Akpa", "Ataba", "Ior", "Ochepa", "Ojomo", "Oke",
    "Omeiza", "Orogun", "Oti", "Otite", "Shabudy", "Tse",
    "Iortyoh", "Avwi", "Aondover", "Owor", "Iortyor", "Adikwu",
    "Onuora", "Ude", "Agba", "Ajani", "Akwa", "Anda", "Ange",
    "Baba", "Baba", "Bwala", "Dadaji", "Dorina", "Dugbe",
    "Ede", "Ede", "Efiong", "Egbe", "Ejafo", "Iyamu", "Jatau",
    "Kolo", "Kutigi", "Labaran", "Makera", "Ngeri", "Ngiwa",
    "Nkwanda", "Ocha", "Ogala", "Ogbonda", "Ogbonda", "Ojomo",
    "Okah", "Okoli", "Omeizu", "Onoja", "Orakpor", "Oshomola",
    "Owosa", "Shebudu", "Tsanke", "Ukaegbu", "Umaru", "Uti",
    "Yadudu", "Zangina",
    # --------------------- diaspora / misc ------------------------
    "Ade", "Ajumobi", "Bakinder", "Chukwuebuka", "Dapo", "Ebuka",
    "Fatusi", "Ibru", "Jimi", "Kolawole", "Madu", "Obaze",
    "Ogbonda", "Oshiomhole", "Soyebo", "Udosen", "Yemi", "Zulu",
    "African", "Nigerian", "Lagos", "Ibadan", "Abuja", "Kano",
    "Enugu", "Onitsha", "Warri", "Jos", "Ife", "Abeokuta",
    "Owo", "Ilesha", "Ikere", "Efon", "Okeho",
]


MALE_FIRST_THIRD = [
    "Abang", "Abasi", "Aboba", "Aboyade", "Adamson", "Adeagbo", "Adebo",
    "Adedamola", "Adedoyin", "Adegbemi", "Adejare", "Adejoh", "Adekunmi",
    "Adelakun", "Adenekan", "Adeyanju", "Adewuyi", "Adijat", "Afiz",
    "Aigbedion", "Akinfenwa", "Akinloye", "Akpan", "Akpabio", "Akuru",
    "Aladejare", "Amadike", "Ani", "Antigha", "Anyanwu", "Ariba",
    "Asama", "Atadja", "Attah", "Awaikun", "Awolaja", "Ayanda",
    "Ayotomiwa", "Bamigboyi", "Bodede", "Bolanle", "Boniface", "Braimoh",
    "Bukar", "Chukwuebuka", "Dagogo", "Danjid", "Durojaye", "Edeko",
    "Ejemapong", "Elemide", "Elugba", "Ezeani", "Fagborun", "Familoni",
    "Farouk", "Folajimi", "Galadima", "Gbande", "Goni", "Hamisu",
    "Ibori", "Idama", "Igboeli", "Igi", "Igonari", "Iyamu", "Jacobs",
    "Jatau", "Juli", "Kafin", "Kaura", "Kenneth", "Kolade", "Kubaza",
    "Kurfi", "Kwaja", "Labaran", "Liman", "Maduki", "Mahmud", "Mamza",
    "Manjang", "Mathias", "Mbakwe", "Mustig", "Ndi", "Ndukwe",
    "Ndubuisi", "Nsirim", "Nwankwo", "Ogbeifun", "Ogbemi",
    "Oghenefegor", "Oguntola", "Okorie", "Oladimeji", "Olanipekun",
    "Olatunji", "Onaja", "Onu", "Onwuka", "Osagie", "Osafile",
    "Osinubi", "Ovie", "Rabbo", "Reuben", "Ridwan", "Saba", "Safana",
    "Sebastian", "Swale", "Uduakabot", "Waziri", "Yamusu", "Zabana",
    "Zaynula", "Adenuga", "Adetunji", "Ajayi", "Akande", "Alawode",
    "Amadi", "Anozie", "Antia", "Ariyo", "Asanya", "Awolumate",
    "Ayeni", "Azeez", "Bakare", "Bamgbose", "Banjo", "Ige", "Ilori",
    "Jegede", "Kuti", "Makinde", "Malomo", "Ogun", "Ojo", "Okiki",
    "Salako", "Sanya", "Sarumi", "Sojuo", "Soyinka", "Taiwo",
    "Tewogbe", "Yussuf", "Abiona", "Adelu", "Akin", "Akintunde",
    "Akpunonu", "Alaba", "Andoh", "Awil", "Ayivor", "Baguda", "Ben",
    "Boadi", "Braide", "Bright", "Chimdi", "Dapo", "Debo", "Dennis",
    "Donald", "Dunu", "Duru", "Eke", "Ellis", "Enahoro", "Enebeli",
    "Enenche", "Esep", "Fabiyi", "Fadipe", "Fagge", "Faruk", "Faye",
    "Felix", "Festus", "Filani", "Galadanchi", "Gana", "Gilbert",
    "Gomo", "Gyang", "Habu", "Hamman", "Harry", "Henry", "Hilary",
    "Iyabo", "Jack", "Jacob", "Jamiu", "Jibrila", "Jimoh", "Joseph",
    "Julius", "Justin", "Kangi", "Karimu", "Kasim", "Kele", "Kofi",
    "Kuburami", "Kwame", "Maja", "Makoda", "Malachy", "Mamman",
    "Manu", "Mark", "Matthew", "Maurice", "Michael", "Mustah",
    "Nnaji", "Obaseki", "Oben", "Ogbara", "Ogbemudia",
    "Ogheneruemu", "Oguntunde", "Ogunniyi", "Oka", "Okeruo",
    "Okiemute", "Okwara", "Omonide", "Phil", "Piamon", "Rufai",
    "Sadiq", "Salihu", "Samson", "Sanni", "Sanusi", "Shettima",
    "Shittu", "Sule", "Sunday", "Tahir", "Terver", "Timothy",
    "Tomola", "Tsoho", "Tule", "Ujah", "Umoh", "Utomi", "Valentine",
    "Wahab", "Wasiu", "Yakubu", "Yarima", "Yusuf", "Zanna", "Zogaja",
]

FEMALE_FIRST_THIRD = [
    "Afra", "Agu", "Ajuri", "Akara", "Alina", "Amaechina", "Anam",
    "Andi", "Anele", "Arua", "Asha", "Asuli", "Atabo", "Awa",
    "Bilkeisu", "Chidiebere", "Chinedum", "Duru", "Ebele",
    "Elochukwu", "Ezi", "Ifechukwu", "Ije", "Juventa", "Kalu",
    "Karishima", "Kechi", "Kema", "Loreta", "Mmana", "Nwaba",
    "Obieke", "Onyekaozulu", "Oziachi", "Pelinoma", "Somto",
    "Uchey", "Onyeaka", "Zulaika", "Adaugo", "Amarachi", "Anuli",
    "Chinyere", "Ibezim", "Odinaka", "Ufoma", "Zinny", "Abosede",
    "Adunni", "Afolake", "Folayan", "Funlayo", "Iyana", "Jumoke",
    "Kikelomo", "Mofijaula", "Morenike", "Nkeiruka", "Nkemdilim",
    "Olabijbo", "Oladunni", "Olawunmi", "Omolara", "Omolola",
    "Onisule", "Seyi", "Similade", "Sumaila", "Sumbo", "Tala",
    "Tolulope", "Tonade", "Wuraola", "Aisha", "Bilkisu", "Hauwa",
    "Maryam", "Safina", "Khadija", "Ruqayya", "Zulaiha", "Hafsat",
    "Salma", "Suwaiba", "Ummi", "Aisa", "Hadija", "Jamila",
    "Kalila", "Maimuna", "Sakina", "Esther", "Ruth", "Deborah",
    "Abigail", "Rebecca", "Rachel", "Sarah", "Naomi", "Eunice",
    "Lois", "Martha", "Angela", "Gladys", "Comfort", "Treasure",
    "Glory", "Honor", "Victoria", "Winifred", "Mercyt", "Chidinma",
    "Adaeze", "Ngozi", "Chiamaka", "Ifeoma", "Chioma", "Uchechi",
    "Nkechi", "Obiageli", "Adanna", "Chinaza", "Chinelo", "Ike",
    "Nwakaego", "Nwanneka", "Obiolet", "Onyinye", "Uchenna", "Ama",
    "Chinyalam", "Nonye", "Oby",
]

LAST_NAMES_THIRD = [
    # --------------------- more Yoruba ------------------------------
    "Adenubi", "Adeomoroske", "Adeotie", "Adepa", "Adepegba",
    "Aderinto", "Adesida", "Adesokan", "Adewara", "Adewuyi",
    "Ajeigbe", "Ajetunmobi", "Ajileke", "Ajileye", "Ajinola",
    "Ajonuri", "Akinyede", "Alao", "Alio", "Amori", "Anibare",
    "Aribisala", "Awotedi", "Badmus", "Bamigbola", "Banire",
    "Bedau", "Ewitomi", "Famutin", "Gbaji", "Ijaduola", "Ijanusi",
    "Ijumu", "Iyanda", "Jegbenu", "Jemide", "Kalejaiye", "Kelani",
    "Kujore", "Ladele", "Ladejo", "Lagunju", "Lawuyi", "Odufade",
    "Ogedengbe", "Oginni", "Ogunsanya", "Ogunse", "Ogunyale",
    "Ojutalayo", "Olanipekun", "Olanian", "Olanibi", "Olanlokun",
    "Olateju", "Olatoye", "Olatunbosun", "Olayiwola", "Olujimi",
    "Oluwafemi", "Olusanya", "Olusola", "Olusoji", "Omidire",
    "Onigbinde", "Oniside", "Opeola", "Oyeleke", "Oyeyipo",
    "Odunlami", "Odunmbaku", "Ogungbe", "Ogungbesan", "Ogunbiade",
    "Ogunremi", "Ogunro", "Ogunseye", "Oguntoye", "Ogunsuyi",
    "Ogunwale", "Ogunwusi", "Ojurungbe", "Okedeji", "Oko-John",
    "Oladejo", "Owolabi", "Popo", "Rafimimi", "Sagay", "Salami",
    "Salawu", "Sheteju", "Shonubi", "Sijuwade", "Sokan", "Sopuru",
    "Soyannwo", "Tajudeen", "Talabi", "Tangbi", "Teniola",
    "Tufiat", "Wailes", "Wale", "Yakub", "Zarumi",
    # ---------------------- more Igbo -------------------------------
    "Achilaba", "Adadigbo", "Agima", "Ajabuike", "Akabueze",
    "Akani", "Akoma", "Amalu", "Ando", "Aniagba", "Anidi",
    "Anosike", "Arondiz", "Asomugha", "Aworuoa", "Azunna",
    "Chukwuani", "Chukwudum", "Echerie", "Edegula", "Egwu",
    "Eje", "Ekekwe", "Elenwo", "Emordi", "Ezedi", "Ezeiru",
    "Ezendi", "Iheanacho", "Ihuoma", "Ikpeba", "Isreal", "Iwu",
    "Mbanefo", "Mbegbu", "Ndemefu", "Nkauru", "Nnoli", "Nwafor",
    "Nwaubani", "Nwauwa", "Nwokedi", "Obianyo", "Obidike",
    "Obiekwe", "Obih", "Obioha", "Ogbuagu", "Ogbor",
    "Ogbuchukwu", "Ogbudu", "Oguenduo", "Ogugua", "Ojukwu",
    "Okere", "Okigwe", "Okpoku", "Okposi", "Onyebuchi",
    "Onyeagba", "Onyeji", "Onyia", "Oraneku", "Osinachi",
    "Oty", "Ubanadu", "Uduaku", "Udomboso", "Amaechi", "Anya",
    "Anele", "Enekwe", "Ezera", "Iheka", "Mba", "Obalum",
    "Ogbuewu", "Ohaike", "Okechukwu", "Okpala", "Okoro",
    "Onwankwo", "Osadebe", "Umunna",
    # ---------------------- more Hausa ------------------------------
    "Abacha", "Afif", "Agu", "Ajaka", "Ajigi", "Amine", "Baguda",
    "Barkindo", "Bukar", "Buratai", "DanAni", "Danfadiya", "Datti",
    "Dogara", "Gambo", "Gana", "Garga", "Geidam", "Gwebu",
    "Hema", "Ibrar", "Jabbo", "Kaugama", "Kiyawa", "Maidanchi",
    "Maihamma", "Malam", "Martins", "Ma'aji", "Ma'arufa", "Magu",
    "Mamat", "Mara", "Masha", "Mbashie", "Na'ib", "Namadi",
    "Sankera", "Shagari", "Tsafe", "Wambai", "Zubairu",
    # -------------------- more Edo / Delta -------------------------
    "Akhenro", "Amadasun", "Aruwa", "Ibiwoye", "Imonikhe",
    "Iguedo", "Khairi", "Mbakara", "Odiase", "Ogbeiwi",
    "Ogidigben", "Ohwofasa", "Ojobor", "Omoregie", "Oruvbi",
    "Osarumen", "Oviawe", "Ukeshu", "Udumua",
    # --------------------- more Efik / Ijaw ------------------------
    "Akpan", "Akwa", "Etim", "Eyo", "Idong", "Okpo", "Okon",
    "Umoh", "Udofia", "Effiong", "Edet", "Adjah", "Asanju",
    "Bakpa", "Bird", "Brisibe", "Diye", "Duke", "Egbemi",
    "Erowoson", "Gborede", "Ibrileke", "Jumbo", "Karouki",
    "Kili", "Lagun", "Monokpre", "Nanle", "Nemba", "Ogbuabala",
    "Ogid", "Orogbo", "Padonou", "Peri", "Sowei", "Tombaye",
    "Tor", "Wade", "Zanga",
    # ------------------ more Middle Belt / others ------------------
    "Abah", "Akpa", "Ataba", "Ior", "Ochepa", "Ojomo", "Oke",
    "Orogun", "Shabudy", "Tse", "Iortyoh", "Avwi", "Owor",
    "Aondover", "Adikwu", "Onuora", "Ude", "Agba", "Ajani",
    "Akwa", "Anda", "Ange", "Bwala", "Daboh", "Dugbe", "Gyang",
    "Iorbur", "Iortyom", "Jatau", "Kaji", "Kutigi", "Labaran",
    "Ndam", "Ngiwa", "Ngola", "Ojiabo", "Omeizu", "Onoja",
    "Oshomola", "Owosa", "Shebudu", "Tsanke", "Ukaegbu", "Uti",
    "Yadudu", "Zangina", "Achamfuo", "Akwu", "Ayaya", "Ogala",
    "Okah", "Okoli", "Omeizu", "Orakpor",
]


MALE_FIRST_FOURTH = [
    # Oluwa-* compounds (classic Yoruba given names)
    "Oluwasegun", "Oluwademilade", "Oluwatobi", "Oluwatomilola",
    "Oluwaseun", "Oluwaseyi", "Oluwafikayomi", "Oluwadarasimi",
    "Oluwanifemi", "Oluwafolakemi", "Oluwajomiloju", "Oluwamayowa",
    "Oluwapelumi", "Oluwafisayomi", "Oluwatimilehin", "Oluwasegun",
    # ADE-* compounds
    "Adebayo", "Adewale", "Adeyemi", "Adedotun", "Adedamola",
    "Adedoyin", "Adeoluwa", "Adeniyi", "Adeleke", "Adesola",
    "Adedapo", "Adebowale", "Adegoke", "Ademilade", "Ademola",
    "Adenle", "Adeotie", "Adeoye", "Adeniran", "Adeleke",
    # Chukwu-* / Igbo compounds
    "Chukwuemeka", "Chukwuudi", "Chukwuka", "Chukwuemerije",
    "Chukwuebuka", "Chukwuza", "Chukwuma", "Chukwukadima",
    "Chukwukpalu", "Chukwuobi",
    # Additional fresh male names
    "Abatan", "Aboyi", "Adagun", "Adaji", "Adelowo", "Adesanmi",
    "Adimolua", "Adiran", "Ajege", "Akintela", "Alaran", "Alawese",
    "Aletu", "Amooro", "Aniagwu", "Arowosaiya", "Asubi", "Atanda",
    "Awoyemi", "Babawale", "Badiru", "Bagbe", "Bakarigeen",
    "Bamikole", "Danmola", "Daramola", "Dasylva", "Ewe", "Eweje",
    "Fadare", "Fagbesan", "Falade", "Fasanya", "Fawole", "Gbada",
    "Gbanade", "Ijaiya", "Ilesanmi", "Iyabade", "Jaiyeola",
    "Jekayo", "Kalufu", "Kanmodupe", "Moji", "Mosenmolua",
    "Odufuwa", "Ojora", "Ojutiku", "Olajide", "Olujobi",
    "Oluokun", "Onajide", "Onanuga", "Onasanya", "Opeolu",
    "Osinowo", "Owoade", "Owoeye", "Oyebade", "Oyebanji",
    "Oyebode", "Oyebola", "Abachukwu", "Adah", "Ajaegbu",
    "Akasie", "Akuma", "Amaji", "Andi", "Arum", "Asiko",
    "Awagu", "Edu", "Ibe", "Igboani", "Isi", "Nwa", "Nwagbo",
    "Odaneta", "Odenigbo", "Odunewu", "Ogwa", "Ohia", "Ojio",
    "Onwosu", "Oranu", "Ozuru", "Udemezui", "Ugonna", "Abba",
    "Arewa", "Daking", "Damballa", "Dandume", "Dawaki",
    "Dorowa", "Dugu", "Ganduje", "Gani", "Gauka", "Gaya",
    "Gogo", "Gyarriba", "Kadri", "Kalil", "Kanciyanna",
    "Kankanami", "Karaye", "Kasar", "Magama", "Malama",
    "Mangal", "Nabardari", "Rimi", "Sallau", "Tafawa", "Yan",
    "Yanbindi", "Yaradua", "Anosike", "Chukwuani", "Chukwudum",
    "Echerie", "Edegula", "Egwu", "Ekekwe", "Elenwo", "Emordi",
    "Ezedi", "Ezeiru", "Ezendi", "Iheka", "Udemezui", "Ugonna",
    "Bala", "Ibrahim", "Lawal", "Abiodun", "Olabode", "Olasunkanmi",
    "Adeolu", "Adelowo", "Akindele", "Akinsoye", "Ajao", "Ajibade",
    "Ajisafe", "Akinyemi", "Alawode", "Aremu", "Asalu", "Atunda",
    "Ayoade", "Adeleke", "Babafemi", "Bakredo", "Oduyeye",
    "Ogungbemi", "Ogunremi", "Ojo", "Ojutiku", "Oladipo",
    "Olawuyi", "Oluwasanmi", "Onawole", "Onikoyi", "Onipede",
    "Orimolade", "Osotimehin", "Oyelude", "Salau", "Sojwo",
]

FEMALE_FIRST_FOURTH = [
    # Oluwa-* / ADE-* female compounds
    "Oluwakemi", "Oluwaseun", "Oluwatamilore", "Oluwadamilola",
    "Oluwademilade", "Oluwapelumi", "Oluwadarasimi", "Oluwanifemi",
    "Oluwafolakemi", "Oluwajomiloju", "Oluwamukelade",
    "Adebisi", "Adebimpe", "Adetokunbo", "Adunni", "Adetoke",
    "Adekemi", "Adenike", "Aderonke", "Adesoji", "Adetutu",
    "Adewumi", "Adebukola", "Adefolake", "Adefunke", "Adenrele",
    "Adetola", "Adetoun", "Adeyemo", "Adeniran", "Adeniyi",
    # Chukwu-* / Igbo female compounds
    "Chukwumerije", "Chidinma", "Chinonye", "Chinaza", "Chinelo",
    "Chinenye", "Chinyere", "Chika", "Chidinma", "Chioma",
    "Chiamaka", "Chinwendu", "Chidubem", "Chiaman", "Chidinma",
    # Additional fresh female names
    "Adaeche", "Agha", "Ajata", "Akalu", "Akamma", "Akwu",
    "Alaka", "Amaranna", "Amayi", "Anyanwa", "Aruaku", "Ashibi",
    "Dandume", "Dangogo", "Ebun", "Echere", "Eden", "Ekwu",
    "Eziaku", "Ganyu", "Ifeji", "Kachella", "Kebiri", "Kwara",
    "Larabara", "Lillie", "Mahmuda", "Marta", "Nana", "Nenyi",
    "Nneka", "Nwanne", "Ogonna", "Ojima", "Ona", "Onaachi",
    "Onyema", "Patience", "Perpetua", "Rahama", "Rakia",
    "Sabbas", "Salama", "Sarauni", "Sara", "Titus", "Udume",
    "Uka", "Wadatta", "Yakura", "Zakiyya", "Zarah", "Abia",
    "Chidi", "Duru", "Ebele", "Elochukwu", "Ezi", "Ifechukwu",
    "Ije", "Juventa", "Kalu", "Karishima", "Kechi", "Loreta",
    "Mmana", "Nwaba", "Obieke", "Onyekaozulu", "Oziachi",
    "Pelinoma", "Somto", "Uchey", "Onyeaka", "Zulaika", "Afra",
    "Ajuri", "Akara", "Alina", "Amaechina", "Anam", "Andi",
    "Anele", "Arua", "Asha", "Asuli", "Atabo", "Bilkeisu",
    "Chinedum", "Amaechi", "Anele", "Ene", "Ijeoma", "Nonye",
    "Ammara", "Akanchukwu", "Chikamso", "Chidinma", "Ikechukwu",
    "Nkemdirim", "Obiamaka", "Ogechukwu", "Onyinyechi", "Ugochi",
    "Adaezuka", "Amaechi", "Ifeanyi", "Obiora", "Uchechukwu",
    "Adanna", "Ngozi", "Chiamaka", "Ifeoma", "Chioma", "Uchechi",
    "Nkechi", "Obiageli", "Adaeze", "Chinaza", "Chinelo",
    "Nwakaego", "Nwanneka", "Obiolet", "Onyinye", "Uchenna",
    "Ama", "Chinyalam", "Oby",
]

LAST_NAMES_FOURTH = [
    # Yoruba
    "Abegunde", "Abimbola", "AdalayO", "Adeyanju", "Agbebi",
    "Akinbiyi", "Akinyela", "Amodu", "Arowolo", "Asani",
    "Atigbu", "Ayilara", "Babaleye", "Babarinrin", "Bolarinwa",
    "Ebora", "Egunjobi", "Fadayomi", "Fagbeyiro", "Ibru",
    "Imhonlap", "Jatibon", "Kolapo", "Lalakoja", "Odejimi",
    "Odumosu", "Oduyeye", "Ogungbemi", "Ogunremi", "Ojutiku",
    "Oladipo", "Olawuyi", "Oluwasanmi", "Onawole", "Onikoyi",
    "Onipede", "Orimolade", "Osotimehin", "Oyelude", "Salau",
    "Sojwo", "Abatan", "Adebu", "Adelowo", "Ajege", "Akintela",
    "Alaran", "Alawese", "Amooro", "Arowosaiya", "Asubi",
    "Atanda", "Awoyemi", "Babawale", "Badiru", "Bagbe",
    "Bakarigeen", "Bamikole", "Danmola", "Daramola", "Dasylva",
    "Ewe", "Eweje", "Fadare", "Fagbesan", "Falade", "Fasanya",
    "Fawole", "Gbada", "Gbanade", "Ijaiya", "Ilesanmi",
    "Iyabade", "Jaiyeola", "Jekayo", "Kalufu", "Kanmodupe",
    "Moji", "Mosenmolua", "Odufuwa", "Ojora", "Olajide",
    "Olujobi", "Oluokun", "Onajide", "Onanuga", "Onasanya",
    "Opeolu", "Osinowo", "Owoade", "Owoeye", "Oyebade",
    "Oyebanji", "Oyebode", "Oyebola",
    # Igbo
    "Abachukwu", "Adah", "Ajaegbu", "Akasie", "Akuma", "Amaji",
    "Andi", "Arum", "Asiko", "Awagu", "Edu", "Ibe", "Igboani",
    "Isi", "Nwa", "Nwagbo", "Odaneta", "Odenigbo", "Odunewu",
    "Ogwa", "Ohia", "Ojio", "Onwosu", "Oranu", "Ozuru",
    "Udemezui", "Ugonna",
    # Hausa / Northern
    "Abba", "Arewa", "Daking", "Damballa", "Dandume", "Dawaki",
    "Dorowa", "Dugu", "Ganduje", "Gani", "Gauka", "Gaya",
    "Gogo", "Gyarriba", "Kadri", "Kalil", "Kanciyanna",
    "Kankanami", "Karaye", "Kasar", "Magama", "Malama",
    "Mangal", "Nabardari", "Rimi", "Sallau", "Tafawa", "Yan",
    "Yanbindi", "Yaradua", "Zaki",
    # Middle Belt / others
    "Anosike", "Chukwuani", "Chukwudum", "Echerie", "Edegula",
    "Egwu", "Ekekwe", "Elenwo", "Emordi", "Ezedi", "Ezeiru",
    "Ezendi", "Iheka",
]


MALE_FIRST_FIFTH = [
    "Adebola", "Adegbola", "Adelaran", "Adeoye", "Adeyanju",
    "Akinwale", "Akinwande", "Aloyisin", "Amoo", "Anibara",
    "Awotedu", "Babaluwa", "Badmos", "Bakareem", "Bamigbade",
    "Banwo", "Ijadu", "Jagun", "Jekayode", "Koleola", "Ladipo",
    "Lalude", "Mojo", "Mosenleola", "Oduya", "Ogunde",
    "Ogungbayi", "Ogunlayi", "Oguntuyi", "Ojutaiye", "Omidokun",
    "Onasanya", "Opeoluwa", "Osikema", "Owolana", "Oyebanjo",
    "Salaam", "Sojinu", "Soyemi", "Taiye", "Achilles", "Adrian",
    "Alvin", "Ambrose", "Arnold", "Barinyama", "Bertram",
    "Cassius", "Cyril", "Desmond", "Douglas", "Duncan", "Elliot",
    "Emmett", "Ernest", "Gideon", "Gracious", "Hayes",
    "Hercules", "Hilarion", "Hubert", "Ignatius", "Irwin",
    "Jarius", "Jesse", "Kingsley", "Lance", "Lancelot", "Lucky",
    "Malcolm", "Marcellus", "Maxwell", "Merciful", "Natan",
    "Nathan", "Nathanael", "Niger", "Oliver", "Orlando",
    "Paschal", "Percival", "Quinlan", "Ralph", "Roland",
    "Rosalio", "Selasi", "Selwyn", "Terence", "Thaddeus",
    "Troy", "Vernon", "Wesley", "Zabdiel", "Abagana",
    "Ahabuchi", "Akalian", "Anene", "Anyafua", "Araka",
    "Asika", "Awozia", "Eziokwu", "Ifeagwu", "Ikenga",
    "Isiagu", "Nwaizu", "Nwankpa", "Ogene", "Ohana", "Ojike",
    "Onye", "Udendui", "Udum", "Abalaba", "Bagel", "Kachalla",
    "Lallam", "Mala'ika", "Rukaya", "Salifu", "Tafija",
    "Yalla", "Doga", "Fadila", "Akinrinmade", "Ako", "Atakpo",
]

FEMALE_FIRST_FIFTH = [
    "Afonja", "Arola", "Awodun", "Baba", "Balogun", "Bolaji",
    "Bolantoko", "Bukonla", "Ekiti", "Fadaka", "Fagbami",
    "Fasakin", "Fasasi", "Gbola", "Jagun", "Jelili", "Karun",
    "Koso", "Laiye", "Lalekan", "Ogunda", "Ogunyale", "Ojutaiye",
    "Oke", "Oluocha", "Onasanya", "Opeoluwa", "Osikema",
    "Owolana", "Oyebanjo", "Salaam", "Sojinu", "Soyemi",
    "Taiye", "Bilkinu", "Doga", "Fadila", "Lallam", "Mala'ika",
    "Rukaya", "Salifu", "Tafija", "Yalla", "Zanna", "Amaka",
    "Anyanwu", "Amarachi", "Adaugo", "Anuli", "Chinyere",
    "Ibezim", "Odinaka", "Ufoma", "Zinny", "Amaechi", "Anele",
    "Ene", "Ijeoma", "Nonye", "Abayomi", "Adeneye", "Adeyanju",
    "Ajeumi", "Akinrinmade", "Ako", "Atakpo", "Bakareem",
    "Banwo", "Dasylva", "Ekiti", "Fasasi", "Gbola", "Ijadu",
    "Jagun", "Jekayode", "Kareem", "Koleola", "Ladipo",
    "Lalude", "Mojo", "Ogunde", "Ogungbayi", "Ogunlayi",
    "Oguntuyi", "Ojutaiye", "Omidokun", "Opeoluwa", "Osikema",
    "Owolana", "Oyebanjo", "Salaam", "Sojinu", "Soyemi",
]

LAST_NAMES_FIFTH = [
    "Abayomi", "Adefuwah", "Adeneye", "Adeyanju", "Ajeumi",
    "Akinrinmade", "Ako", "Atakpo", "Ayoade", "Bakareem",
    "Banwo", "Ekiti", "Fasasi", "Gbola", "Ijadu", "Jagun",
    "Jekayode", "Kareem", "Koleola", "Ladipo", "Lalude",
    "Mojo", "Ogunde", "Ogungbayi", "Ogunlayi", "Oguntuyi",
    "Ojutaiye", "Omidokun", "Onasanya", "Opeoluwa", "Osikema",
    "Owolana", "Oyebanjo", "Salaam", "Sojinu", "Soyemi",
    "Taiye", "Abagana", "Ahabuchi", "Akalian", "Anene",
    "Anyafua", "Araka", "Asika", "Awozia", "Eziokwu",
    "Ifeagwu", "Ikenga", "Isiagu", "Nwaizu", "Nwankpa",
    "Ogene", "Ohana", "Ojike", "Onye", "Udendui", "Udum",
    "Abalaba", "Bagel", "Doga", "Fadila", "Kachalla",
    "Lallam", "Mala'ika", "Rukaya", "Salifu", "Tafija",
    "Yalla", "Zanna", "Adelaran", "Akinwale", "Akinwande",
    "Aloyisin", "Amoo", "Anibara", "Awotedu", "Babaluwa",
    "Badmos", "Bamigbade", "Ijadu", "Oduya", "Achilles",
    "Adrian", "Alvin", "Ambrose", "Arnold", "Barinyama",
    "Bertram", "Cassius", "Cyril", "Desmond", "Douglas",
    "Duncan", "Elliot", "Emmett", "Ernest", "Gideon",
    "Gracious", "Hayes", "Hercules", "Hilarion", "Hubert",
    "Ignatius", "Irwin", "Jarius", "Jesse", "Kingsley",
    "Lance", "Lancelot", "Lucky", "Malcolm", "Marcellus",
    "Maxwell", "Merciful", "Natan", "Nathanael", "Niger",
    "Oliver", "Orlando", "Paschal", "Percival", "Quinlan",
    "Ralph", "Roland", "Rosalio", "Selasi", "Selwyn",
    "Terence", "Thaddeus", "Troy", "Vernon", "Wesley",
    "Zabdiel", "Afonja", "Arola", "Awodun", "Bolaji",
    "Bolantoko", "Bukonla", "Fadaka", "Fagbami", "Fasakin",
    "Jelili", "Karun", "Koso", "Laiye", "Lalekan", "Ogunda",
    "Oke", "Oluocha", "Bilkinu", "Amaka", "Anyanwu",
]


MALE_FIRST_SIXTH = [
    "Akinlade", "Akinsete", "Akiode", "Akombi", "Akunyili",
    "Aladedun", "Bamgbola", "Ayoka", "Daudu", "Adego",
    "Adegorioke", "Adelusi", "Ademiluyi", "Adeshina", "Adetunji",
    "Adeyemo", "Adewara", "Adewole", "Adewusi", "Adige", "Aduru",
    "Makanjuola", "Onwudiwe", "Osuagwu", "Adams", "Bashir",
    "Dan", "Daura", "Adebola", "Adebimpe", "Adenike", "Aderonke",
    "Adesoji", "Adetutu", "Adewumi", "Adeyanju", "Adebowale",
    "Adegoke", "Ademilade", "Ademola", "Adenle", "Adeotie",
    "Adeoye", "Adeniran", "Adeniyi", "Adeleke", "Adelaran",
    "Akinwale", "Akinwande", "Aloyisin", "Amoo", "Anibara",
    "Awotedu", "Babaluwa", "Badmos", "Bakareem", "Bamigbade",
    "Banwo", "Ijadu", "Jagun", "Jekayode", "Koleola", "Ladipo",
    "Lalude", "Mojo", "Mosenleola", "Oduya", "Ogunde",
    "Ogungbayi", "Ogunlayi", "Oguntuyi", "Ojutaiye", "Omidokun",
    "Onasanya", "Opeoluwa", "Osikema", "Owolana", "Oyebanjo",
    "Salaam", "Sojinu", "Soyemi", "Taiye", "Akinlade", "Akinsete",
    "Akiode", "Akombi", "Akunyili", "Aladedun", "Bamgbola",
    "Ayoka", "Daudu", "Adams", "Bashir", "Dan", "Daura",
    "Makanjuola", "Onwudiwe", "Osuagwu",
]

FEMALE_FIRST_SIXTH = [
    "Adaezuka", "Amarachukwu", "Ifeanyichukwu", "Obiamaka",
    "Ogechukwu", "Onyinyechi", "Ugochi", "Adaezuka", "Chikamso",
    "Chidi", "Chidinma", "Duru", "Ebele", "Elochukwu", "Ezi",
    "Ifechukwu", "Ije", "Juventa", "Kalu", "Karishima", "Kechi",
    "Loreta", "Mmana", "Nwaba", "Obieke", "Onyekaozulu",
    "Oziachi", "Pelinoma", "Somto", "Uchey", "Onyeaka",
    "Zulaika", "Afra", "Ajuri", "Akara", "Alina", "Amaechina",
    "Anam", "Andi", "Anele", "Arua", "Asha", "Asuli", "Atabo",
    "Bilkeisu", "Chinedum", "Adaeche", "Agha", "Ajata", "Akalu",
    "Akamma", "Akwu", "Alaka", "Amaranna", "Amayi", "Anyanwa",
    "Aruaku", "Ashibi", "Dandume", "Dangogo", "Ebun", "Echere",
    "Eden", "Ekwu", "Eziaku", "Ganyu", "Ifeji", "Kachella",
    "Kebiri", "Kwara", "Larabara", "Lillie", "Mahmuda", "Marta",
    "Nana", "Nenyi", "Nneka", "Nwanne", "Ogonna", "Ojima",
    "Ona", "Onaachi", "Onyema", "Patience", "Perpetua", "Rahama",
    "Rakia", "Sabbas", "Salama", "Sarauni", "Sara", "Titus",
    "Udume", "Uka", "Wadatta", "Yakura", "Zakiyya", "Zarah",
    "Afonja", "Arola", "Awodun", "Balogun", "Bolaji", "Bolantoko",
    "Bukonla", "Ekiti", "Fadaka", "Fagbami", "Fasakin", "Fasasi",
    "Gbola", "Jagun", "Jelili", "Karun", "Koso", "Laiye",
    "Lalekan", "Ogunda", "Ogunyale", "Ojutaiye", "Oke",
    "Oluocha", "Salaam", "Sojinu", "Soyemi", "Taiye", "Bilkinu",
    "Doga", "Fadila", "Lallam", "Mala'ika", "Rukaya", "Salifu",
    "Tafija", "Yalla", "Zanna",
]

LAST_NAMES_SIXTH = [
    "Adego", "Adegorioke", "Adelusi", "Ademiluyi", "Adeshina",
    "Adetunji", "Adeyemo", "Adewara", "Adewole", "Adewusi",
    "Adige", "Aduru", "Akinlade", "Akinsete", "Akiode", "Akombi",
    "Akunyili", "Aladedun", "Bamgbola", "Ayoka", "Daudu",
    "Makanjuola", "Onwudiwe", "Osuagwu", "Adams", "Bashir",
    "Dan", "Daura", "Akinnade", "Adaezuka", "Amarachukwu",
    "Ifeanyichukwu", "Obiamaka", "Ogechukwu", "Onyinyechi",
    "Ugochi", "Chikamso", "Amaechina", "Onyekaozulu",
    "Oziachi", "Pelinoma", "Kachella", "Mahmuda", "Rahama",
    "Zakiyya", "Afonja", "Arola", "Awodun", "Bolantoko",
    "Bukonla", "Fadaka", "Fagbami", "Fasakin", "Jelili",
    "Karun", "Koso", "Laiye", "Lalekan", "Ogunda", "Oluocha",
    "Bilkinu", "Doga", "Fadila", "Lallam", "Mala'ika", "Rukaya",
    "Salifu", "Tafija", "Yalla", "Adelakun", "Adeniken",
    "Adeogun", "Adeolu", "Adeosun", "Adeoye", "Adepa",
    "Adepegba", "Adepoju", "Aderinsola", "Aderinto", "Aderoju",
    "Adesanya", "Adesida", "Adeyanju", "Adewale", "Adigun",
    "Adigwe", "Aduloju", "Ajeigbe", "Ajetunmobi", "Ajileke",
    "Ajileye", "Ajinola", "Ajonuri", "Akinyede", "Alao", "Alio",
    "Amori", "Anibare", "Aribisala", "Awotedi", "Badmus",
    "Bamigbola", "Banire", "Bedau", "Ewitomi", "Famutin",
    "Gbaji", "Ijaduola", "Ijanusi", "Iyanda", "Jegbenu",
    "Jemide", "Kalejaiye", "Kelani", "Kujore", "Ladele",
    "Ladejo", "Lagunju", "Lawuyi", "Odufade", "Ogedengbe",
    "Oginni", "Ogunsanya", "Ogunse", "Ogunyale", "Ojutalayo",
    "Olanian", "Olanibi", "Olanlokun", "Olateju", "Olatoye",
    "Olatunbosun", "Olayiwola", "Olujimi", "Oluwafemi",
    "Olusanya", "Olusola", "Olusoji", "Omidire", "Onigbinde",
    "Oniside", "Opeola", "Oyeleke", "Oyeyipo", "Odunlami",
    "Odunmbaku", "Ogungbe", "Ogungbesan", "Ogunbiade",
    "Ogunremi", "Ogunro", "Ogunseye", "Oguntoye", "Ogunsuyi",
    "Ogunwale", "Ogunwusi", "Ojurungbe", "Okedeji",
    "Oko-John", "Oladejo", "Owolabi", "Popo", "Rafimimi",
    "Sagay", "Salami", "Salawu", "Sheteju", "Shonubi",
    "Sijuwade", "Sokan", "Sopuru", "Soyannwo", "Tajudeen",
    "Talabi", "Tangbi", "Teniola", "Tufiat", "Wailes",
    "Yakub", "Zarumi",
]


def _pool() -> tuple[list[str], list[str], list[str]]:
    """Deduplicated pools (case-sensitive, order preserved)."""
    def uniq(seq):
        seen, out = set(), []
        for name in seq:
            if name not in seen:
                seen.add(name)
                out.append(name)
        return out
    return (uniq(MALE_FIRST + MALE_FIRST_EXTRA + MALE_FIRST_THIRD
                 + MALE_FIRST_FOURTH + MALE_FIRST_FIFTH
                 + MALE_FIRST_SIXTH),
            uniq(FEMALE_FIRST + FEMALE_FIRST_EXTRA + FEMALE_FIRST_THIRD
                 + FEMALE_FIRST_FOURTH + FEMALE_FIRST_FIFTH
                 + FEMALE_FIRST_SIXTH),
            uniq(LAST_NAMES + LAST_NAMES_EXTRA + LAST_NAMES_THIRD
                 + LAST_NAMES_FOURTH + LAST_NAMES_FIFTH
                 + LAST_NAMES_SIXTH))


MALE_FIRST, FEMALE_FIRST, LAST_NAMES = _pool()

# Process-wide registry of used full names — guarantees no repeats ever.
_USED_FULL_NAMES: set[str] = set()

EMAIL_DOMAINS = [
    "yahoo.com", "gmail.com", "outlook.com", "hotmail.com", "mail.ng",
    "ymail.com", "live.com", "aol.com", "icloud.com", "zoho.com",
]

# A valid local part: letters/digits joined by . _ - (no spaces, no
# apostrophes - names like "Ibn Umar" or "Mala'ika" used to leak both).
EMAIL_RE = re.compile(r"^[a-z0-9]+([._-][a-z0-9]+)*@[a-z0-9.-]+$")


def email_is_valid(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip().lower()))


def _slug(part: str) -> str:
    """Lowercase alphanumerics only: spaces/apostrophes disappear."""
    return re.sub(r"[^a-z0-9]", "", (part or "").lower())


def _email_local(first: str, last: str, style: int) -> str:
    """Name-derived local part. Six styles so not every address is
    literally first.last - they all stay recognisable as the name."""
    f, l = _slug(first), _slug(last)
    if not f and not l:
        return "participant"
    if not l:
        l = f
        f = _slug(first)[:1] or "p"
    if style == 0:
        return f"{f}.{l}"
    if style == 1:
        return f"{f}{l}"
    if style == 2:
        return f"{f[:1]}.{l}"
    if style == 3:
        return f"{f}-{l}"
    if style == 4:
        return f"{l}.{f}"
    return f"{f}.{l}{random.Random(f + l).randint(1, 99)}"


def make_email(first: str, last: str, domain: str,
               used: set[str] | None = None,
               style: int | None = None) -> str:
    """Name-derived address in one of six styles.

    The style comes from a hash of the name, so the pool always shows a
    MIX (first.last, firstlast, o.last, first-last, last.first,
    first.lastNN) while every address still reads as the participant's
    name - and re-picking the same name always yields the same style.
    """
    used = used if used is not None else set()
    if style is None:
        style = random.Random(f"{first}|{last}").randint(0, 5)
    local = _email_local(first, last, style)
    candidate = f"{local}@{domain}"
    if candidate in used:
        for n in range(1, 100):
            candidate = f"{local}{n}@{domain}"
            if candidate not in used:
                break
        else:
            candidate = (f"{_slug(first)}.{_slug(last)}."
                         f"{uuid.uuid4().hex[:6]}@{domain}")
    return candidate


def repair_invalid_emails(db) -> int:
    """Rebuild every invalid local part from the participant's name.

    Style rotates by row id, so repaired emails keep the same mix of
    styles the generator produces (not all first.last).
    """
    rows = db.query("SELECT id, full_name, email FROM participants")
    used = {r["email"] for r in rows if r["email"]}
    fixed = 0
    for r in rows:
        if email_is_valid(r["email"]):
            continue
        parts = (r["full_name"] or "").split()
        first = parts[0] if parts else ""
        last = " ".join(parts[1:]) if len(parts) > 1 else (parts[-1] if parts else "")
        domain = (r["email"] or "@gmail.com").split("@")[-1] or "gmail.com"
        new = make_email(first, last, domain, used)
        db.execute("UPDATE participants SET email = ? WHERE id = ?",
                   (new, r["id"]))
        used.add(new)
        fixed += 1
    return fixed
# Nigerian mobile prefixes (10-digit local format: 0803-456-7890)
PHONE_PREFIXES = [
    "0803", "0806", "0810", "0813", "0703", "0705", "0802", "0805",
    "0811", "0812", "0814", "0815", "0807", "0808", "0903", "0902",
    "0913", "0916", "0809", "0804", "0701", "0704", "0846", "0906",
]

# Schools used when a participant answers the student/school survey fields.
SCHOOL_NAMES = [
    "University of Ibadan", "University of Lagos", "Ahmadu Bello University",
    "University of Nigeria, Nsukka", "Obafemi Awolowo University",
    "University of Benin", "University of Ilorin", "University of Ilorin",
    "University of Port Harcourt", "University of Jos", "University of Kaduna",
    "University of Maiduguri", "University of Uyo", "University of Calabar",
    "University of Agriculture, Abeokuta", "Federal University, Oye-Ekiti",
    "Federal University, Lokoja", "Federal University, Gorko",
    "Federal University, Birnin Kebbi", "Federal University, Otuoke",
    "Federal University, Dewa", "Federal University, Ndafisun",
    "National Open University of Nigeria", "Covenant University",
    "Pan-Atlantic University", "Babcock University", "Redeemer's University",
    "Afe Babalola University", "Lead City University", "Lagos State University",
    "Ogun State University", "Kwara State University", "Ekiti State University",
    "Oyo State University", "Kano University of Science & Technology",
    "Abia State University", "Enugu State University", "Rivers State University",
    "Bayelsa State University", "Federal Polytechnic, Ilaro",
    "Yaba College of Technology", "Kano State Polytechnic",
    "The Polytechnic, Ibadan", "Federal Polytechnic, Oko",
    "Auchi Polytechnic", "Hassan Usman Katsina Polytechnic",
    "Government Girls College, Lagos", "Command Secondary School, Jaji",
    "Queen's College, Lagos", "Government College, Umuahia",
]
# Clean any placeholder entries
SCHOOL_NAMES = [s for s in SCHOOL_NAMES if s and "?" not in s]

# Only about 35% of generated profiles should answer with a school;
# the rest keep student_status = No and school_name = N/A.
SCHOOL_RESPONSE_RATE = 0.35


def seed_used_names(full_names: list[str]) -> None:
    """Seed the no-repeat registry (e.g. from existing DB participants)."""
    _USED_FULL_NAMES.update(n for n in full_names if n)

# ----------------------------------------------------------------------
# Survey / assessment scenarios
# ----------------------------------------------------------------------
SCENARIOS = {
    "default": {
        "label": "Default QA scenario (Option B throughout)",
        "survey": {
            "how_did_you_hear_about_us": "Adebayo John",
            "age_range": "22-35",
            "student_status": "No",
            "school_name": "N/A",
        },
        "assessment_option": "B",
    },
    "student_yes": {
        "label": "Student = Yes, school filled in",
        "survey": {
            "how_did_you_hear_about_us": "Adebayo John",
            "age_range": "22-35",
            "student_status": "Yes",
            "school_name": "University of Ibadan",
        },
        "assessment_option": "B",
    },
    "scenario_a": {
        "label": "All assessments answered with Option A",
        "survey": {
            "how_did_you_hear_about_us": "Adebayo John",
            "age_range": "22-35",
            "student_status": "No",
            "school_name": "N/A",
        },
        "assessment_option": "A",
    },
    "scenario_c": {
        "label": "All assessments answered with Option C",
        "survey": {
            "how_did_you_hear_about_us": "Adebayo John",
            "age_range": "22-35",
            "student_status": "No",
            "school_name": "N/A",
        },
        "assessment_option": "C",
    },
    "varied": {
        "label": "Assessment options cycle A/B/C/D to test branching",
        "survey": {
            "how_did_you_hear_about_us": "Adebayo John",
            "age_range": "22-35",
            "student_status": "No",
            "school_name": "N/A",
        },
        "assessment_option": "cycle",
    },
}


def pool_stats() -> dict:
    """Sizes of the name pools and the combination capacity."""
    return {
        "male_first": len(MALE_FIRST),
        "female_first": len(FEMALE_FIRST),
        "last_names": len(LAST_NAMES),
        "total_names": len(MALE_FIRST) + len(FEMALE_FIRST) + len(LAST_NAMES),
        "schools": len(SCHOOL_NAMES),
        "school_response_rate": SCHOOL_RESPONSE_RATE,
        "unique_full_name_capacity":
            (len(MALE_FIRST) + len(FEMALE_FIRST)) * len(LAST_NAMES),
        "used_full_names": len(_USED_FULL_NAMES),
    }


def reset_used_names() -> None:
    """Clear the no-repeat registry (useful between test runs)."""
    _USED_FULL_NAMES.clear()


def _password(rng: random.Random) -> str:
    """A readable but strong test password, e.g. 'Lagos#4Kp9'."""
    letters = string.ascii_uppercase + string.ascii_lowercase
    digits = string.digits
    return (
        "".join(rng.choice(letters) for _ in range(5))
        + "#"
        + "".join(rng.choice(digits) for _ in range(3))
        + rng.choice(string.ascii_lowercase)
    )


def _pick_unique_name(rng: random.Random) -> tuple[str, str, bool]:
    """Pick (first, last, is_female) with no repeated full name.

    Retries until an unused combination is found. With ~1M+ combinations
    this terminates immediately for 10k profiles.
    """
    female = rng.random() < 0.45
    first_pool = FEMALE_FIRST if female else MALE_FIRST
    for _ in range(500):
        first = rng.choice(first_pool)
        last = rng.choice(LAST_NAMES)
        full = f"{first} {last}"
        if full not in _USED_FULL_NAMES:
            return first, last, female
    # Extremely unlikely fallback: scan for any free combination.
    for first in first_pool:
        for last in LAST_NAMES:
            full = f"{first} {last}"
            if full not in _USED_FULL_NAMES:
                return first, last, female
    return first, last, female  # pool exhausted — allow repeat


def generate_profile(scenario: str = "default",
                     seed: int | None = None,
                     used_emails: set[str] | None = None,
                     register_name: bool = True,
                     school_rate: float | None = None) -> dict:
    """Generate one realistic Nigerian participant profile.

    `register_name=True` (default) marks the full name as used so it is
    never repeated by this process again. ~35% of profiles (configurable
    via `school_rate`) answer the student/school survey with a real school;
    the rest keep student_status = No and school_name = N/A.
    """
    rng = random.Random(seed) if seed is not None else random.Random()
    first, last, female = _pick_unique_name(rng)
    full_name = f"{first} {last}"
    if register_name:
        _USED_FULL_NAMES.add(full_name)

    used = used_emails if used_emails is not None else set()
    domain = rng.choice(EMAIL_DOMAINS)
    # name-derived, style-rotated: not every address is first.last,
    # but every one still reads as the participant's name
    email = make_email(first, last, domain, used)
    used.add(email)

    prefix = rng.choice(PHONE_PREFIXES)
    suffix = "".join(str(rng.randint(0, 9)) for _ in range(7))
    phone = f"{prefix}-{suffix[:3]}-{suffix[3:]}"          # 0803-456-7890

    scenario_cfg = SCENARIOS.get(scenario, SCENARIOS["default"])
    survey = dict(scenario_cfg["survey"])
    # School-answer option: only ~35% of participants go for school.
    rate = SCHOOL_RESPONSE_RATE if school_rate is None else school_rate
    if survey.get("student_status", "No") == "No" and rng.random() < rate:
        survey["student_status"] = "Yes"
        survey["school_name"] = rng.choice(SCHOOL_NAMES)

    return {
        "first_name": first,
        "last_name": last,
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "password": _password(rng),
        "scenario": scenario,
        "scenario_label": scenario_cfg["label"],
        "survey": survey,
        "assessment_option": scenario_cfg["assessment_option"],
        "is_female": female,
    }


def generate_session_id(batch_id: str, sequence: int) -> str:
    """Unique, human-readable session identifier."""
    return f"{batch_id}-S{sequence:03d}-{uuid.uuid4().hex[:6].upper()}"


def new_batch_id(prefix: str = "BATCH") -> str:
    return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S%f')}"


def generate_batch(count: int, batch_id: str | None = None,
                   scenario: str = "default",
                   scenarios: list[str] | None = None) -> list[dict]:
    """Generate `count` profiles; rotate scenarios when a list is given.

    Every full name in the batch is unique, and unique against every
    profile generated before it in this process.
    """
    batch_id = batch_id or new_batch_id()
    used: set[str] = set()
    profiles = []
    for i in range(1, count + 1):
        scen = scenario
        if scenarios:
            scen = scenarios[(i - 1) % len(scenarios)]
        p = generate_profile(scenario=scen, used_emails=used)
        p["session_id"] = generate_session_id(batch_id, i)
        p["batch_id"] = batch_id
        p["sequence"] = i
        profiles.append(p)
    return profiles


if __name__ == "__main__":
    import json
    print(json.dumps(pool_stats(), indent=2))
    for p in generate_batch(5, scenarios=["default", "varied", "student_yes"]):
        print(json.dumps({k: p[k] for k in
                          ("session_id", "full_name", "email", "phone",
                           "password", "scenario", "assessment_option")},
                         indent=2))
