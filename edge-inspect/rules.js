const productRules = {
  "brands": {
    "Kingston": "kingston|кингстон",
    "Samsung": "samsung|самсунг",
    "Crucial": "crucial",
    "WD": "western digital|wd",
    "ADATA": "adata",
    "Reletech": "reletech",
    "Gudga": "gudga",
    "Apacer": "apacer",
    "Netac": "netac",
    "Entadm": "entadm",
    "Somnambulist": "somnambulist",
    "Colorful": "colorful",
    "Walram": "walram",
    "Intel": "intel",
    "Lite-On": "lite[ -]?on",
    "Seagate": "seagate",
    "Lexar": "lexar",
    "Transcend": "transcend",
    "Patriot": "patriot",
    "SanDisk": "sandisk",
    "Apple": "apple",
    "Xiaomi": "xiaomi",
    "ASUS": "asus",
    "Lenovo": "lenovo",
    "Huawei": "huawei",
    "NVIDIA": "nvidia",
    "AMD": "amd",
    "DEXP": "dexp",
    "HJDK": "hjdk",
    "TeamGroup": "teamgroup|team group",
    "SiliconPower": "silicon power",
    "Kioxia": "kioxia",
    "Gigabyte": "gigabyte",
    "Corsair": "corsair",
    "MSI": "msi",
    "Goodram": "goodram",
    "Hiksemi": "hiksemi",
    "Makita": "makita|макита",
    "Tenda": "tenda",
    "Dreame": "dreame",
    "Electrolux": "electrolux"
  },
  "models": {
    "Kingston": "nv[ -]?[123]|a[ -]?400|kc[ -]?(?:3000|2500|600)|xs[ -]?[12]000|fury renegade",
    "Samsung": "(?:9100|990|980|970|870|860|850)(?:[ -]?(?:pro|qvo|evo(?:[ -]?plus)?))?|galaxy[ -]?[sa][0-9]{2}(?:[ -]?(?:ultra|plus|fe))?|t[579](?: shield| touch)?|pm(?:981|991|9a1)[a-z]?",
    "Crucial": "(?:bx|mx)[ -]?500|p[235](?: plus)?|t[57]00",
    "WD": "sn[0-9]{3,4}[a-z]?|sa[0-9]{3}|green|blue|red",
    "Gudga": "gs|gv",
    "Reletech": "p[0-9]{3}(?: evo)?",
    "ADATA": "(?:asu|su)[0-9]{3}(?:[a-z]*)?(?:-[0-9a-z]+)?",
    "Apacer": "ap[0-9a-z]{6,}(?:-[0-9a-z]+)?|as[0-9]{3}|panther(?: as[0-9]{3})?",
    "Netac": "nt[0-9a-z]{5,}(?:-[0-9a-z]+)*|n[0-9]{3,4}[a-z]?",
    "Entadm": "e[0-9]{3}",
    "Somnambulist": "h[0-9]{3}",
    "Apple": "iphone[ -]?[0-9]{1,2}(?:[ -]?(?:pro[ -]?max|pro|plus|mini|e))?",
    "Xiaomi": "redmi note [0-9]{1,2}(?: pro plus| pro)?",
    "Intel": "(?:core )?i[3579][ -]?[0-9]{4,5}[a-z]{0,3}",
    "AMD": "ryzen [3579] [0-9]{4}[a-z0-9]{0,4}|rx [0-9]{4}(?: xtx| xt)?",
    "NVIDIA": "(?:rtx|gtx)[ -]?[0-9]{4}(?:[ -]?(?:ti[ -]?super|ti|super))?",
    "HJDK": "hsnm2[a-z0-9]{6,}",
    "TeamGroup": "gx2|cx2|mp(?:33|34|44)(?:l| pro)?",
    "SiliconPower": "a55|ace a55|ud90|xs70",
    "Kioxia": "exceria(?: plus)?(?: g[23]| pro)?",
    "Corsair": "mp[567]00(?: pro(?: xt)?| elite| core xt)?",
    "Goodram": "cx400(?: gen[. ]?2)?|iridium pro",
    "Hiksemi": "future(?: lite)?|wave(?: pro)?",
    "Lexar": "nm[0-9]{3}(?: pro)?|ns100|nq100",
    "Patriot": "p(?:210|220|300|310|400|410)(?: lite)?|burst(?: elite)?",
    "Transcend": "ssd[0-9]{3}[a-z]?",
    "Seagate": "firecuda (?:510|520|530|540)(?:r)?|barracuda (?:120|q5)",
    "SanDisk": "ssd plus|ultra 3d|extreme(?: pro)? portable v2",
    "MSI": "spatium m[0-9]{3}(?: pro)?",
    "Gigabyte": "aorus gen[45] [0-9]{4}e?",
    "Makita": "ga[0-9]{4}[a-z0-9]{0,5}",
    "Tenda": "sm[0-9]{3}[a-z]?",
    "Electrolux": "ei[sht][0-9]{5}[a-z]*",
    "Dreame": "f[0-9]{1,2}(?: pro| plus| ultra)?"
  },
  "attributes": {
    "variant": "[0-9]{1,5}[ ]?(?:тб|tb|гб|gb)",
    "bus": "nvme|sata(?:[ ]?(?:iii|ii|3|2))?",
    "form": "m[.]?2|2[.,]5",
    "condition": "б/у|бу|новый|новое|новая|новые|new|used|восстановленный|refurbished",
    "kit": "полный комплект|без комплекта|только диск|только накопитель|oem|box"
  },
  "aliases": {
    "новый": "новый",
    "новые": "новый",
    "новое": "новый",
    "новая": "новый",
    "new": "новый",
    "used": "бу",
    "б/у": "бу",
    "refurbished": "восстановленный",
    "m2": "m.2",
    "2,5": "2.5",
    "2.5″": "2.5",
    "sata3": "sata",
    "sataiii": "sata",
    "sataii": "sata",
    "sata2": "sata",
    "westerndigital": "wd",
    "acea55": "a55",
    "пантер": "panther",
    "тольконакопитель": "толькодиск",
    "1000gb": "1tb",
    "2000gb": "2tb",
    "4000gb": "4tb"
  },
  "infer": {
    "Apple": "iphone[ -]?[0-9]{1,2}(?:[ -]?(?:pro[ -]?max|pro|plus|mini|e))?",
    "Samsung": "galaxy[ -]?[sa][0-9]{2}(?:[ -]?(?:ultra|plus|fe))?",
    "AMD": "ryzen [3579] [0-9]{4}[a-z0-9]{0,4}|rx [0-9]{4}(?: xtx| xt)?",
    "Intel": "(?:core )?i[3579][ -]?[0-9]{4,5}[a-z]{0,3}",
    "NVIDIA": "(?:rtx|gtx)[ -]?[0-9]{4}(?:[ -]?(?:ti[ -]?super|ti|super))?",
    "Xiaomi": "redmi note [0-9]{1,2}(?: pro plus| pro)?"
  },
  "parts": {
    "snv3s500g": [
      "Kingston",
      "NV3",
      "500gb"
    ],
    "snv3s1000g": [
      "Kingston",
      "NV3",
      "1tb"
    ],
    "snv3s2000g": [
      "Kingston",
      "NV3",
      "2tb"
    ],
    "snv3s4000g": [
      "Kingston",
      "NV3",
      "4tb"
    ],
    "snv2s250g": [
      "Kingston",
      "NV2",
      "250gb"
    ],
    "snv2s500g": [
      "Kingston",
      "NV2",
      "500gb"
    ],
    "snv2s1000g": [
      "Kingston",
      "NV2",
      "1tb"
    ],
    "snv2s2000g": [
      "Kingston",
      "NV2",
      "2tb"
    ],
    "sa400s37120g": [
      "Kingston",
      "A400",
      "120gb"
    ],
    "sa400s37240g": [
      "Kingston",
      "A400",
      "240gb"
    ],
    "sa400s37480g": [
      "Kingston",
      "A400",
      "480gb"
    ],
    "sa400s37960g": [
      "Kingston",
      "A400",
      "960gb"
    ],
    "ct240bx500ssd1": [
      "Crucial",
      "BX500",
      "240gb"
    ],
    "ct480bx500ssd1": [
      "Crucial",
      "BX500",
      "480gb"
    ],
    "ct1000bx500ssd1": [
      "Crucial",
      "BX500",
      "1tb"
    ],
    "ct2000bx500ssd1": [
      "Crucial",
      "BX500",
      "2tb"
    ],
    "ct250mx500ssd1": [
      "Crucial",
      "MX500",
      "250gb"
    ],
    "ct500mx500ssd1": [
      "Crucial",
      "MX500",
      "500gb"
    ],
    "ct1000mx500ssd1": [
      "Crucial",
      "MX500",
      "1tb"
    ],
    "ct2000mx500ssd1": [
      "Crucial",
      "MX500",
      "2tb"
    ],
    "ga5030rx9": [
      "Makita",
      "GA5030RX9",
      "125мм"
    ],
    "ga9070x1": [
      "Makita",
      "GA9070X1",
      "230мм"
    ]
  },
  "exclude": "чехол|адаптер|переходник|радиатор для|муляж|реплика|подделка|аналог |не новый|как новый|без диска|только коробка|для (?:iphone|айфон|samsung|ssd|galaxy)|[0-9]+[ ]?[xх×][ ]?[0-9]+[ ]?(?:tb|тб|gb|гб)|щ[её]тк[иа] для|запасные части|для (?:makita|макита|dreame|электролюкс|electrolux|tenda)|запчасти|ротор |якорь |редуктор ",
  "dimensions": {
    "Makita": "[0-9]{2,3} ?(?:мм|mm)",
    "Tenda": "[0-9]{1,2} ?порт(?:а|ов)?",
    "Dreame": "[0-9]{1,2} ?[0-9]{3} ?(?:па|pa)",
    "Electrolux": "[0-9]{2} ?(?:см|cm)"
  }
};
