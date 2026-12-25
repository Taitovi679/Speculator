const productRules = {
  "brands": {
    "Kingston":"kingston|кингстон","Samsung":"samsung|самсунг","Crucial":"crucial","WD":"western digital|wd",
    "ADATA":"adata","Reletech":"reletech","Gudga":"gudga","Apacer":"apacer","Netac":"netac",
    "Entadm":"entadm","Somnambulist":"somnambulist","Colorful":"colorful","Walram":"walram","Intel":"intel",
    "Lite-On":"lite[ -]?on","Seagate":"seagate","Lexar":"lexar","Transcend":"transcend","Patriot":"patriot",
    "SanDisk":"sandisk","Apple":"apple","Xiaomi":"xiaomi","ASUS":"asus","Lenovo":"lenovo","Huawei":"huawei",
    "NVIDIA":"nvidia","AMD":"amd","DEXP":"dexp"
  },
  "models": {
    "Kingston":"nv[ -]?[123]|a[ -]?400|kc[ -]?(?:3000|2500|600)|xs[ -]?[12]000|fury renegade",
    "Samsung":"(?:9100|990|980|970|870|860|850)(?:[ -]?(?:pro|qvo|evo(?:[ -]?plus)?))?|galaxy s[0-9]{2}(?: ultra| plus| fe)?",
    "Crucial":"(?:bx|mx)[ -]?500|p[235](?: plus)?|t[57]00",
    "WD":"sn[0-9]{3,4}[a-z]?|sa[0-9]{3}","Gudga":"gs|gv","Reletech":"p[0-9]{3}(?: evo)?",
    "ADATA":"(?:asu|su)[0-9]{3}(?:[a-z]*)?(?:-[0-9a-z]+)?",
    "Apacer":"ap[0-9a-z]{6,}(?:-[0-9a-z]+)?|as[0-9]{3}",
    "Netac":"nt[0-9a-z]{5,}(?:-[0-9a-z]+)*|n[0-9]{3,4}[a-z]?",
    "Entadm":"e[0-9]{3}","Somnambulist":"h[0-9]{3}",
    "Apple":"iphone [0-9]{1,2}(?: pro max| pro| plus| mini)?",
    "Xiaomi":"redmi note [0-9]{1,2}(?: pro plus| pro)?",
    "Intel":"(?:core )?i[3579][ -][0-9]{4,5}[a-z]{0,3}",
    "AMD":"ryzen [3579] [0-9]{4}[a-z0-9]{0,4}|rx [0-9]{4}(?: xtx| xt)?",
    "NVIDIA":"(?:rtx|gtx) [0-9]{4}(?: ti super| ti| super)?"
  },
  "attributes":{
    "variant":"[0-9]{1,5}[ ]?(?:тб|tb|гб|gb)",
    "bus":"nvme|sata(?:[ ]?(?:iii|ii|3|2))?",
    "form":"m[.]?2|2[.,]5",
    "condition":"б/у|бу|новый|новое|новая|новые|new|used|восстановленный|refurbished",
    "kit":"полный комплект|без комплекта|только диск"
  },
  "aliases":{
    "новый":"новый","новые":"новый","новое":"новый","новая":"новый","new":"новый",
    "used":"бу","б/у":"бу","refurbished":"восстановленный","m2":"m.2","2,5":"2.5","2.5″":"2.5",
    "sata3":"sata","sataiii":"sata","sataii":"sata","sata2":"sata","westerndigital":"wd"
  }
};
