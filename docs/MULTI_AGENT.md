# Cok alanli inceleme (istege bagli multi-agent)

## Neden tek runtime varsayilan

Alan basina ayri agent, ayni soru icin birden fazla model turu (maliyet) ve
agent'lar arasi veri aktarimi (ek guvenlik yuzeyi) demektir. Sohbet yolu
(`/chat`, CLI) bu yuzden tek `SAPAgentRuntime` ile calisir ve bu katmandan
etkilenmez.

## Ne zaman kullanilir

Soru birden fazla SAP alanina yayiliyorsa (ornegin siparis durumu **ve**
fatura blokaji) ve alanlarin ayri baglamlarda, paralel incelenmesi isteniyorsa.
Yalniz acikca istendiginde calisir:

- API: `POST /investigate` govdesi `{"message": "..."}`
- CLI: `/investigate <soru>`

Kural tabanli router tek alan bulursa model plani ve sentez yapilmaz; tek
runtime yanitlar (`mode=single`). Iki yolda da inceleme **salt okunur** ve
**durumsuzdur** (oturum yok).

## Akis

```mermaid
flowchart TD
    Q[Soru] --> R{route: kac alan?}
    R -- "0-1" --> S[Tek runtime, daraltilmis actor]
    R -- "2+" --> P[Planner: yalniz DLP'li soru + alan katalogu]
    P --> V{Plan gecerli mi?}
    V -- hayir --> D[Kural tabanli plan]
    V -- evet --> W
    D --> W[Uzmanlar, paralel<br/>ayri runtime / backend / mesaj / saglayici]
    W --> T[execute_tool: policy, DLP, audit]
    T --> Y[Sentez: aracsiz tek cagri]
    Y --> K{Kanit dogrulayici}
    S --> K
    K -- "desteksiz (yalniz multi)" --> O[En fazla bir onarim sentezi] --> K
    K --> X[InvestigationResult]
```

## Guven sinirlari

| Sinir | Kural |
|---|---|
| Yetki | Actor'un kapsamlari `platform.read`, `sap.read`, `sap.simulate`, `sap.data.confidential` ile **kesisir**, roller bosaltilir. Yazma, onay, rapor, audit okuma ve D3 gecmez. Tenant ve organizasyon kapsami aynen kalir. |
| Tool | `procurement_write` ve `reporting` hicbir alanda yoktur. `sap_reconcile_execution` yerel idempotency kaydini degistirebildigi icin incelemede kapatilir. |
| Planner | SAP verisi gormez. Planı kod dogrular: bilinen ve actor'e acik alan, tekrar yok, en fazla N gorev, gorev basina 500 karakter. |
| Sentez | Arac listesi bostur; bulgular "guvenilmez veri" kuraliyla JSON blogu olarak verilir (DLP `handoff` hedefi). Donen function call'lar yok sayilir. |
| Istemci | Model metinleri `sanitize_for_client`'tan gecer. |
| Audit | `investigation.started/planned/specialist/verified/completed`. Soru ve SAP icerigi yazilmaz. Uzman kayitlarinin correlation ID'si `<investigation_id>.<alan>` olur. |

Uzman audit kayitlarinda `roles` bos gorunur (kapsamlar daraltildigi icin);
tam actor `investigation.*` kayitlarindadir.

## Kanit dogrulayici

Modelsiz ve deterministiktir. Yanittaki belge no, malzeme kodu, tarih ve
sayilar **basarili** tool sonuclarinin JSON degerleriyle karsilastirilir
(TR/EN sayi ve tarih bicimleri normalize edilir). Yalniz soruda gecen degerler
`from_question` olarak ayrilir, kanit sayilmaz. Desteksiz ifade metinde
`[dogrulanmadi]` ile isaretlenir ve `needs_review=true` olur. Hic tool sonucu
yoksa yanit kanitli sayilmaz.

## Butce ve ayarlar

```bash
AGENT_MULTI_AGENT_ENABLED=false            # kapaliyken /investigate 404
AGENT_MULTI_AGENT_MAX_SPECIALISTS=3        # 1-5
AGENT_MULTI_AGENT_TOKEN_BUDGET=60000       # 1000-500000, girdi + cikti
AGENT_MULTI_AGENT_TIMEOUT_S=120            # 1-600, duvar saati
AGENT_MULTI_AGENT_SPECIALIST_ITERATIONS=5  # 1-12
```

- Sinir disi deger uyari uretir ve sinira kirpilir.
- Uzmanlar token butcesinin %75'ini ve surenin %80'ini kullanabilir; kalani
  senteze ayrilir. Planner surenin %25'iyle sinirlidir.
- Butce dolunca yeni is baslatilmaz; eksikler yanitta `[Kismi sonuc: ...]` ile
  belirtilir. Bir uzmanin hatasi digerlerini dusurmez.
- Actor basina ayni anda tek inceleme calisir (ikincisi 409).

## Bilinen sinirlar

- Dogrulayici bir **varlik** kontroludur: deger sonuclarda geciyor mu? Yanlis
  nesneyle eslestirmeyi, yanlis yorumu veya sayi/kod icermeyen uydurmayi
  yakalamaz. SAP verisine gomulu bir deger de "kanit" sayilir.
- Modelin hesapladigi toplam/fark, "30 bin" gibi yazimlar ve kucuk harfli
  kodlar yanlis isaretlenebilir ya da atlanabilir. Birimsiz 10'dan kucuk tam
  sayilar ve yillar kontrol edilmez.
- Token siniri cagri **oncesinde** bakilir; devam eden paralel cagrilar butceyi
  asabilir.
- Python thread'i zorla durdurulamaz. Zaman asimina ugrayan uzman, suren
  saglayici veya tool cagrisi donene kadar arka planda kalir; sonrasinda yeni
  cagri yapamaz ve kaynaklarini kendisi kapatir. Bu thread'ler icin surec
  geneli bir ust sinir yoktur. CLI cikisi bunlari bekler.
- Anthropic adaptoru `timeout_s` degerini her deneme icin ayri uygular; SDK
  yeniden denerse arka plandaki cagrinin toplam suresi bunun katina cikabilir.
- Zaman asimina ugrayan uzmanin yaptigi tool cagrilari yanitta listelenmez;
  audit'te correlation ID ile bulunur.
- 409 siniri surec icidir (coklu worker'da worker basina).
- Rate limit bir incelemeyi tek istek sayar; maliyeti token butcesi sinirlar.
- Streaming yoktur.
