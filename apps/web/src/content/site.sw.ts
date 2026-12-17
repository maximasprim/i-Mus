import type { PageContent, PageKey, Section } from "@/content/site";

const s = (heading: string, body: string, bullets: string[] = []): Section => ({ heading, body, bullets });
const LEGAL = "Maandishi ya muda. Yabadilishe na maneno yaliyopitiwa na wakili kabla ya kuzindua. Yahariri kupitia Platform admin, Website content (ukurasa wa Kiswahili).";

// Kiswahili cha ukurasa wa umma. Kinaonyeshwa hadi msimamizi wa jukwaa auhariri ukurasa (unahifadhiwa kama "sw_<ukurasa>").
export const DEFAULTS_SW: Record<PageKey, PageContent> = {
  home: {
    title: "Anzisha, endesha na kuza duka lako la mtandaoni mahali pamoja",
    intro: "Fungua duka, pokea malipo ya M-Pesa, simamia bidhaa na oda, na upate msaada wa AI unaotumia data yako mwenyewe tu. Anza bila malipo; ongeza kifurushi biashara inapokua.",
    cta: { label: "Fungua duka lako", href: "/register" },
    sections: [
      s("Uza ndani ya dakika chache", "Weka bidhaa zenye picha na aina mbalimbali, weka ada za usafirishaji kwa kaunti, chagua mwonekano, na uchapishe anwani yako ya wavuti.", ["Bidhaa, aina na picha", "Maeneo ya usafirishaji na kodi za punguzo", "Duka lako kwenye jinalako.platform au kikoa chako mwenyewe"]),
      s("Pokea malipo kwa njia wateja wanayotumia", "Mteja analipa kwa ombi la M-Pesa kwenye simu yake. Kila malipo yanaandikwa kwenye leja isiyofutwa, na marejesho yanaandikwa dhidi ya malipo ya awali.", ["M-Pesa STK Push", "Malipo yanayoshikiliwa kwa ukaguzi pale kiasi hakilingani", "Marejesho yenye kumbukumbu ya ukaguzi"]),
      s("Jua la kufanya baadaye", "Ripoti za mauzo, makadirio ya mahitaji na mapendekezo ya kuagiza upya hutoka kwenye oda zako mwenyewe, pamoja na njia iliyotumika na mipaka yake.", ["Ripoti za mauzo na bidhaa zinazouzika zaidi", "Makadirio yenye viwango vya kweli", "Orodha za bidhaa zinazoisha na za kuagiza"]),
      s("AI inayojua mipaka yake", "Rasimu za maelezo ya bidhaa, matangazo, msaidizi wa wanunuzi na msaidizi wa huduma kwa wateja. AI haigusi pesa, oda wala data ya wateja, na kila badiliko inalopendekeza linasubiri uthibitisho wako.", ["Imezimwa hadi uiwashe", "Kiwango cha kila mwezi kulingana na kifurushi", "Maswali na majibu hayahifadhiwi"]),
    ],
  },
  features: {
    title: "Kila kitu ambacho duka linalokua linahitaji",
    intro: "Mfumo mmoja wa katalogi, hisa, oda, malipo, wateja na ripoti.",
    cta: { label: "Anza bila malipo", href: "/register" },
    sections: [
      s("Katalogi", "Kategoria, sifa maalum, aina za bidhaa kama ukubwa na rangi, picha, na kuleta na kutoa bidhaa kwa faili la CSV.", ["Leta hadi bidhaa 5,000 kwa faili (faili zaidi ya 500 huhifadhiwa nyuma ya pazia)", "Kagua faili kabla ya chochote kuhifadhiwa"]),
      s("Hisa na ununuzi", "Hisa hushikiliwa oda inapowekwa na hutolewa kwenye rafu bidhaa inapotumwa. Rekodi wasambazaji na oda za ununuzi.", ["Hakuna kuuza kitu cha mwisho mara mbili", "Rudisha bidhaa rafuni marejesho kamili yanapofanywa"]),
      s("Oda na malipo", "Mtiririko wazi wa oda kutoka malipo hadi uwasilishaji, ukiwa na malipo ya M-Pesa, upatanisho wa maombi yasiyojibiwa, na marejesho.", ["Kiungo cha kufuatilia oda kwa wateja", "Leja iliyotengwa na oda"]),
      s("Wateja na punguzo", "Orodha ya wateja kutokana na oda, kodi za punguzo zenye mipaka na tarehe, na ukaguzi wa hatari unaoashiria, bila kuzuia, shughuli zisizo za kawaida.", ["Punguzo la asilimia na kiasi maalum", "Alama za hatari hupitiwa na mtu"]),
      s("Ripoti", "Mauzo, bidhaa zinazouzika zaidi, makadirio ya mahitaji na mapendekezo ya kuagiza upya. Pakua faili za CSV kwa mhasibu wako.", ["Takwimu zinatoka kwenye rekodi zako, hazikadiriwi na AI"]),
      s("Duka lako la mtandaoni", "Chagua mwonekano, tangaza punguzo, ongeza sehemu ya msaada na uwashe msaidizi wa wanunuzi ukiwa tayari.", ["Kurasa zinazofaa simu", "Kikoa chako mwenyewe kwenye vifurushi vya kulipia"]),
    ],
  },
  solutions: {
    title: "Imeundwa kwa jinsi unavyouza",
    intro: "Zana zilezile zinafaa aina tofauti za biashara. Hizi ni mifano ya jinsi maduka yanavyozitumia.",
    cta: { label: "Fungua duka lako", href: "/register" },
    sections: [
      s("Mashamba na mazao mapya", "Uza kwa kilo au kwa kreti, weka hisa sahihi, na pokea oda za kuchukua dukani au za kusafirishwa kwa kaunti zinazolipwa kwa M-Pesa."),
      s("Mavazi na viatu", "Aina za ukubwa na rangi, kila moja na hisa yake, na picha zinazovutia wanunuzi."),
      s("Vifaa vya elektroniki na ujenzi", "SKU, oda za ununuzi kwa wasambazaji na orodha za bidhaa zinazoisha ili bidhaa maarufu zisikose."),
      s("Urembo na bidhaa za nyumbani", "Vifurushi kwa kodi ya punguzo, orodha za wateja wanaorudi na rasimu za matangazo ya WhatsApp na SMS."),
      s("Bidhaa za kuagizwa na huduma", "Bidhaa zinaweza kuruka ufuatiliaji wa hisa kabisa, hivyo unaweza kupokea oda za vitu unavyotengeneza kwa ombi."),
    ],
  },
  ai: {
    title: "AI inayosaidia na inayojua mipaka yake",
    intro: "Rasimu na majibu yenye manufaa kutoka kwenye data ya duka lako. Wewe ndiye unayeamua kila jambo.",
    cta: { label: "Tazama bei", href: "/pricing" },
    sections: [
      s("Msaidizi wa maelezo ya bidhaa", "Hutayarisha kichwa, maelezo, maneno ya utafutaji na vitambulisho kwa Kiingereza au Kiswahili. Unahariri na kuhifadhi; hakuna kinachochapishwa kwa niaba yako."),
      s("Msaada wa picha", "Hukagua ukubwa na ubora wa picha, huonyesha nakala rudufu, huondoa taarifa za mahali zilipopigwa, na hupendekeza maelezo kwa watumiaji wa visomaji vya skrini."),
      s("Msaidizi wa biashara (copilot)", "Uliza kuhusu mauzo, hisa na orodha zako kwa maneno ya kawaida. Husoma ripoti zisizobadilika, kwa hiyo takwimu hutoka kwenye data yako. Anaweza kupendekeza badiliko la hisa au kuficha bidhaa, na hafanyi lolote hadi uthibitishe."),
      s("Wasaidizi wa wanunuzi na huduma kwa wateja", "Huwasaidia wanunuzi kupata bidhaa na kujibu maswali kutoka kwenye makala za msaada ulizoidhinisha. Jambo nyeti, kama malipo, marejesho au malalamiko, huenda kwa mtu."),
      s("Rasimu za matangazo", "Mawazo ya kampeni, rasimu za SMS, WhatsApp na barua pepe zinazoweza kutaja punguzo ulizounda kweli tu."),
      s("Jinsi tunavyodumisha usalama", "AI imezimwa hadi uiwashe. Kila kifurushi kina kiwango cha kila mwezi na kumbukumbu ya matumizi. Maswali na majibu hayahifadhiwi. Maandishi yako husafishwa namba za simu na namba zinazofanana na za kadi kabla ya kutumwa. AI haihamishi pesa, haibadilishi oda wala haihariri wateja.", ["Inahitaji mtoa huduma wa AI aunganishwe na jukwaa", "Majibu bado yanaweza kuwa na makosa: kagua kabla ya kuchapisha"]),
    ],
  },
  marketplace: {
    title: "Endesha soko lenye wauzaji huru",
    intro: "Kwenye kifurushi cha Scale, ruhusu biashara nyingine ziombe kuuza kwenye duka lako.",
    cta: { label: "Zungumza nasi", href: "/contact" },
    sections: [
      s("Kinachofanya kazi leo", "Wauzaji huomba mtandaoni, wewe unaidhinisha au kusimamisha, unaweka kiwango cha kamisheni cha kila muuzaji na kuwapa bidhaa. Bidhaa za muuzaji aliyesimamishwa hupotea dukani mara moja.", ["Maombi ya wauzaji na idhini", "Kiwango cha kamisheni kwa kila muuzaji", "Kurasa za wauzaji kwenye duka lako"]),
      s("Taarifa, malipo na uaminifu", "Kila muuzaji hupata taarifa ya mauzo, marejesho, kamisheni yako na unachomdai. Unarekodi malipo ya kipindi kilichoisha na kumlipa muuzaji mwenyewe, au, timu ya jukwaa ikiwasha kwa duka lako, kumtumia kwa M-Pesa baada ya kuandika kiasi kuthibitisha. Wanunuzi wanaweza kuripoti tatizo, muuzaji anajibu, na wewe unaamua. Unaweza kuhitaji wauzaji wahakikiwe kabla bidhaa zao hazijaonekana.", ["Taarifa za wauzaji na rekodi za malipo (pia PDF)", "Malipo ya M-Pesa ya moja kwa moja ni hiari, yamezimwa awali", "Ripoti za wanunuzi na jibu la muuzaji na uamuzi wako", "Hati za utambulisho na za biashara za muuzaji"]),
      s("Bado ni hivi", "Mnunuzi hulipa mara moja, kwa duka lako. Kila muuzaji huona na kushughulikia sehemu yake ya oda, na jukwaa halishikilii pesa za wauzaji wako. Kuwalipa wauzaji kuna taratibu zinazodhibitiwa: wasiliana na mtoa huduma wako wa malipo na mshauri.", []),
    ],
  },
  integrations: {
    title: "Inaunganishwa na unachotumia tayari",
    intro: "Kinachofanya kazi leo, na kilichopangwa.",
    sections: [
      s("Vinavyofanya kazi leo", "", ["Malipo ya M-Pesa kupitia Safaricom Daraja (STK Push)", "Barua pepe kupitia Resend au mtoa huduma wako wa SMTP", "Misimbo ya ujumbe mfupi kupitia Africa's Talking", "Kikoa chako mwenyewe", "Kuleta na kutoa bidhaa na ripoti kwa CSV"]),
      s("Vilivyopangwa", "Hivi ni mipango, si ahadi ya tarehe.", ["Wasafirishaji na washirika wa uwasilishaji", "Usafirishaji wa data kwa wahasibu", "Kuagiza kupitia WhatsApp"]),
    ],
  },
  security: {
    title: "Usalama na faragha",
    intro: "Jinsi data ya duka lako inavyolindwa, na tunachosema wazi bado hakijakamilika.",
    sections: [
      s("Kilichojengwa", "", ["Data ya kila duka imetenganishwa: kila swali la data limefungwa kwenye duka lako, na usalama wa safu za hifadhidata ni tabaka la pili linaloendelea kuthibitishwa", "Majukumu ya wafanyakazi yenye ruhusa maalum, na kumbukumbu ya vitendo muhimu", "Vipindi vya kuingia vinavyoisha nenosiri likibadilishwa, na orodha ya vifaa ulivyoingia ambavyo unaweza kuvitoa", "Kuingia kwa hatua mbili kwa programu ya uthibitisho, kunakolazimishwa kwa wafanyakazi wetu", "Simu za malipo huthibitishwa kwa siri za kila duka", "Namba za simu za wateja hazionyeshwi kwa huduma za AI"]),
      s("Kisichokamilika bado", "Jukwaa hili ni jipya. Halijakaguliwa na mkaguzi huru wa usalama na halina cheti chochote cha usalama. Usidhani ulinzi zaidi ya ulioorodheshwa kwenye ukurasa huu.", ["Ukaguzi huru wa usalama: umepangwa", "Kuingia kwa hatua mbili kwa kila mmiliki wa duka ni hiari, hakulazimishwi"]),
      s("Data yako", "Data ya duka lako ni mali yako. Soma Sera ya Faragha kuona jinsi inavyoshughulikiwa."),
    ],
  },
  about: {
    title: "Kuhusu sisi",
    intro: "Waambie wageni wewe ni nani, kwa nini ulijenga huduma hii, na nani yuko nyuma yake.",
    sections: [s("Hadithi yetu", "Ukurasa huu bado hauna maandishi. Msimamizi wa jukwaa anaweza kuyaandika kupitia Website content.")],
  },
  help: {
    title: "Kituo cha msaada na maswali ya mara kwa mara",
    intro: "Majibu ya haraka. Kwa jambo lingine, wasiliana nasi.",
    cta: { label: "Wasiliana nasi", href: "/contact" },
    sections: [
      s("Nitalipwaje?", "Wateja hulipa kwa ombi la M-Pesa. Duka lako linahitaji akaunti ya malipo iliyowekwa na jukwaa."),
      s("Je, kuna kifurushi cha bure?", "Ndiyo. Tazama ukurasa wa Bei kwa vifurushi na mipaka ya sasa."),
      s("Naweza kutumia kikoa changu?", "Ndiyo, kwenye vifurushi vya kulipia."),
      s("Je, AI inaona taarifa za wateja wangu?", "Hapana. Namba za simu na taarifa zinazofanana huondolewa kabla maandishi hayajafika kwenye huduma za AI."),
      s("Nini kinatokea nikifuta usajili?", "Duka lako halitaweza tena kuongeza bidhaa wala kutumia huduma mpya za kifurushi; wasiliana nasi ili kupata data yako."),
    ],
  },
  contact: { title: "Zungumza nasi", intro: "Tuambie kuhusu biashara yako na unachohitaji. Tunajibu kwa barua pepe.", sections: [] },
  terms: { title: "Masharti ya huduma", intro: LEGAL, notice: LEGAL, sections: [] },
  privacy: { title: "Sera ya faragha", intro: LEGAL, notice: LEGAL, sections: [] },
  cookies: {
    title: "Vidakuzi na ushughulikiaji wa data", intro: LEGAL, notice: LEGAL,
    sections: [s("Vidakuzi ambavyo tovuti hii huweka", "Kidakuzi cha kuingia unapoingia, kidakuzi cha kikapu kwenye kurasa za duka, na kidakuzi cha lugha ukichagua lugha. Tovuti hii haiweki vidakuzi vya matangazo wala vya uchambuzi.")],
  },
};
