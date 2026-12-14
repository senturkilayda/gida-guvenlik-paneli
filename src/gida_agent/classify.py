"""Kural tabanlı tehlike / tağşiş kategorisi ataması.

LLM yerine kural kullanmanın nedeni: sonuç tekrarlanabilir, denetlenebilir ve
maliyetsiz. Eşleşmeyen kayıtlar "Diğer" olur; kurallar zamanla genişletilir.
Sıra önemlidir: ilk eşleşen kural kazanır.
"""
from __future__ import annotations

import re

from .geo import tr_lower

RULES: list[tuple[str, list[str]]] = [
    ("İlaç etken maddesi", ["ilaç etken", "sildenafil", "tadalafil", "sibutramin", "fluoxetine",
                            "dinitrophenol", "undeclared drug", "pharmacolog", "yohimbin"]),
    ("Farklı tür et", ["kanatlı", "tek tırnak", "domuz", "mekanik ayrılmış", "at eti", "eşek eti",
                       "horse meat", "pork", "poultry dna", "vertebrate", "ruminant dna"]),
    ("Sakatat", ["sakatat", "taşlık", "baş eti", "offal", "brain tissue"]),
    ("Yabancı yağ", ["bitkisel yağ", "süt yağı harici", "tohum yağ", "yabancı yağ", "palm yağ",
                     "hayvansal yağ", "düşük kaliteli zeytinyağı", "rafine zeytinyağı"]),
    ("Ucuz ikame (bileşen)", ["ay çekirdeği", "yer fıstığı", "bezelye", "kabak çekirdeği",
                              "boyalı fıstık", "soya tespit", "domates tespit", "inek sütü tespit",
                              "jelatin tespit", "manda sütü tespit", "keçi sütü tespit"]),
    ("Beyana aykırı içerik", ["tespit edilmemesi", "beyan edilen", "misleading composition",
                              "misleading", "incorrect composition"]),
    ("Veteriner ilaç kalıntısı", ["levamisole", "semicarbazide", "nitrofuran", "chloramphenicol",
                                  "antibiotic", "antibiyotik", "enrofloxacin", "sulfonamide",
                                  "tetracycline", "malachite green", "leucomalachite", "crystal violet",
                                  "fipronil in egg", "ivermectin"]),
    ("Doğal bitki toksini", ["pyrrolizidine", "pirolizyd", "pirolizydyn", "glycoalkaloid", "solanine",
                             "hydrocyanic", "glycyrrhizin", "opium alkaloid", "morphine", "erucic",
                             "coumarin", "kumarin", "nicotine"]),
    ("Mikotoksin", ["ocratox", "aflatoks", "aflatox", "okratoks", "ochratox", "mikotoks", "mycotox",
                    "patulin", "deoxynivalenol", "zearalenon", "ergot", "fumonis", "alternaria toxin",
                    "tropane alkaloid", "atropine", "scopolamine", "ergot alkaloid"]),
    ("Mikrobiyolojik / parazit", ["salmonella", "listeria", "e. coli", "escherichia", "stec", "norovirus",
                        "hepatitis", "clostridium", "bacillus cereus", "staphylococc", "küf", "mould",
                        "mold", "aerobic mesophilic", "enterobacter", "cronobacter", "campylobacter",
                        "anisakis", "parasit", "vibrio", "yersinia", "histamine", "histamin",
                        "shigella", "pseudomonas", "e.coli", "cereulide", "bacteria", "microbiolog", "mikrobiyoloj"]),
    ("Pestisit kalıntısı", ["pestisit", "pesticide", "chlorpyri", "klorpirifos", "ethylene oxide",
                            "etilen oksit", "imidacloprid", "acetamiprid", "acetampirid", "oxamyl",
                            "flutriafol", "clothianidin", "thiamethoxam", "anthraquinone", "carbendazim",
                            "dimethoate", "omethoate", "fipronil", "tebuconazole", "chlorfenapyr",
                            "methomyl", "profenofos", "bifenazate", "chlorpropham", "cyazofamid", "chlormequat", "buprofezin", "tricyclazole", "formetanate",
                            "glyphosate", "lambda-cyhalothrin", "cyhalothrin", "carbofuran", "prochloraz",
                            "residue", "kalıntı"]),
    ("Kirletici (metal / proses)", ["lead", "kurşun", "mercury", "cıva", "cadmium", "kadmiyum",
                                "arsenic", "arsenik", "dioxin", "polycyclic", "phthalate", "3-mcpd",
                                "cyanide", "siyanür", "glycidyl", "glycidol", "moah", "mosh",
                                "mineral oil", "acrylamide", "uranium", "iron", "nickel", "aluminium",
                                "chromium", "migration", "benzo(a)pyre", "pah", "perchlorate",
                                "chlorate", "nitrate", "pfas", "pfos", "pfoa", "ambrosia", "ragweed", "rust", "melamine", "formaldehyde", "radioactiv"]),
    ("Şeker / nişasta katkısı", ["nişasta", "glukoz", "glikoz", "früktoz", "fruktoz", "şurup",
                                 "c4 şeker", "invert şeker", "sakkaroz", "şeker ilave"]),
    ("Yetkisiz bileşen / novel food", ["novel food", "unauthorised novel", "unauthorized novel",
                                       "cbd", "cannabidiol", "thc", "tongkat", "juglans", "kratom", "dhea", "vitamin", "zinc",
                                       "pankreatyn", "zakazany", "niedozwolony", "melatonin", "melatonin", "ashwagandha",
                                       "gamma-aminobutyric", "johimb", "yohimb", "unsafe ingredient", "forbidden",
                                       "unauthorised substance", "not authorised"]),
    ("Yasaklı boya / katkı", ["boya", "sudan", "renklendirici", "tartrazin", "yasaklı katkı",
                              "colour", "color", "sulfite", "sulphite", "sulphur dioxide",
                              "unauthorised", "unauthorized", "natamisin", "natamycin", "alkol tespit",
                              "e 5", "e5", "e171", "titanium dioxide", "additive", "sweetener", "benzoic", "sorbic"]),
    ("Alerjen / etiket", ["allergen", "alerjen", "undeclared", "not declared", "does not declare",
                          "but not wheat", "etiket", "label", "mislabel", "gluten", "milk protein",
                          "peanut", "sesame", "mustard", "celery", "traces of"]),
    ("Yabancı madde", ["foreign bod", "foreign object", "foreign element", "foreign matter",
                       "yabancı madde", "glass", "cam parça", "metal piece", "metal fragment",
                       "plastic piece", "plastic fragment", "straight pin", "needle", "stone",
                       "choking", "bone fragment", "insect", "rodent", "foreign material", "ciało obce",
                       "corpo estraneo", "cuerpo extraño", "fremdkörper"]),
    ("Belge / sınır kontrolü", ["certificat", "border control", "veterinary control", "veterinairy",
                                "illegal", "illegally", "without health certificate", "skipped",
                                "unapproved establishment", "traceability", "documents", "documentation",
                                "certified analytical", "identity check", "non-authorized third countr"]),
    ("Duyusal / bozulma", ["sensory", "spoil", "decompos", "rotten", "bozulmuş", "temperature",
                           "cold chain", "off-odour", "off odour", "organoleptic", "organolept"]),
    ("Bileşim / standart dışı", ["yağ oranı", "eritme tuzu", "protein oranı", "nem oranı",
                                 "kuru madde", "asitlik", "yoğunluk", "composition"]),
    ("Tağşiş (genel)", ["adulterat", "tağşiş", "taklit", "fraud", "substitut"]),
]
_COMPILED = [(cat, re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in kws) + ")")) for cat, kws in RULES]


# Kurallarda adı geçmeyen pestisitleri etken madde ekinden yakalar (örn. azoxystrobin, bifenthrin)
_PESTICIDE_SUFFIX = re.compile(r"\b[a-z-]{3,}(?:conazole|strobin|thrin|thrine|fos|phos|uron|carb|mectin|"
                               r"clopr[iy]d|thiazide|zamid|fenil|fenone|metryn|chlor)\b")


def categorize(issue: str | None, product: str | None = None) -> str:
    raw = f"{issue or ''} {product or ''}"
    # Türkçe ve İngilizce küçük harf birlikte: 'Imidacloprid' Türkçe kuralla 'ımidacloprid' olur
    text = tr_lower(raw) + " | " + raw.lower()
    for cat, rx in _COMPILED:
        if rx.search(text):
            return cat
    if _PESTICIDE_SUFFIX.search(raw.lower()):
        return "Pestisit kalıntısı"
    return "Diğer"
