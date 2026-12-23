<div align="center">
  <img src="assets/certaops-mark.svg" width="108" alt="CertaOps logosu">
  <h1>CertaOps</h1>
  <p><strong>SAP S/4HANA için politika denetimli, salt okunur satınalma analizi</strong></p>
  <p>Operasyon sorularını doğal dille sorun; her SAP çağrısını deterministik kontroller yönetir.</p>
  <p>
    <img alt="Sürüm 0.1.0" src="https://img.shields.io/badge/release-0.1.0-6D5DFB">
    <img alt="Python 3.10–3.13" src="https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?logo=python&logoColor=white">
    <img alt="21 SAP aracı" src="https://img.shields.io/badge/SAP_tools-21-0FAAFF">
    <img alt="MIT Lisansı" src="https://img.shields.io/badge/license-MIT-0B2239">
  </p>
</div>

[English](README.md) | Türkçe

> [!IMPORTANT]
> CertaOps bağımsız bir açık kaynak projedir. SAP SE ile bağlantılı değildir; SAP SE tarafından
> desteklenmez, sertifikalandırılmaz veya onaylanmaz.

## CertaOps nedir

CertaOps, yapay zekâ destekli SAP satınalma analizi için bir Python araç seti ve operatör
konsoludur. Satınalmacı ya da denetçi "bu malzeme neden eksik?" veya "bu fatura nerede takıldı?"
gibi bir soru sorar; dil modeli 21 sınırlı SAP aracı arasından seçim yapar ve cevap SAP
referanslarıyla birlikte döner.

Model bir araç çağrısı önerebilir. Kendine yetki veremez, organizasyon kapsamını genişletemez,
DLP'yi kapatamaz, risk seviyesini düşüremez, bir işlemi onaylayamaz ve denetim kaydını
bastıramaz. Bu kararlar deterministik Python kodunda kalır; aşağıdaki tasarımın büyük kısmı bu
tek kuraldan çıktı.

Bu sürüm bilerek **salt okunurdur**. `SAP_READ_ONLY=true` iken yazma araçları model, HTTP API ve
MCP kataloglarında hiç yer almaz; OData istemcisi de bağımsız olarak `POST`, `PATCH`, `PUT`,
`DELETE` ve `MERGE` isteklerini süreçten çıkmadan reddeder. Modelli çalışma ortamı, iki yazma
kilidi de açıkken SAP API Business Hub sandbox'ında 20 saati aşan kesintisiz salt okunur testi
tamamladı.

### Neleri cevaplar

- malzeme arama ve malzeme bağlamı;
- stok, MRP eksikleri ve tedarikçi karşılaştırmaları;
- satınalma siparişleri, mal kabuller, faturalar ve belge akışı;
- tedarikçi teslimat, kalite ve finansal risk görünümleri;
- bağlantı, yetenek, yetki, denetim ve mutabakat teşhisleri;
- SAP kaynaklı sonuçlardan üretilen yapılandırılmış raporlar.

## Mimari

```mermaid
flowchart LR
    U[Operatör / API istemcisi] --> A[Kimlik doğrulamalı HTTP API]
    U2[MCP istemcisi] --> M[MCP sunucusu: stdio / HTTP]
    A -. isteğe bağlı .-> I[İnceleme: planlayıcı, uzmanlar, doğrulayıcı]
    A --> R[Pack yönlendirici]
    R --> L[Model çalışma ortamı]
    L -. önerir .-> T[Sınırlı araç kaydı]
    M --> T
    I --> T
    T --> P[RBAC / ABAC / risk / onay]
    P --> S[SAP adaptörü]
    S --> O[OData V4 / V2]
    S --> X[S/4HANA simülatörü]
    S --> D[DLP / çıktı politikası]
    D --> E[Denetim / kanıt / telemetri]
```

Bir `/chat` turu tek bir model döngüsüdür: kanal, çağıranı bir `ActorContext`e çözer; kural
tabanlı yönlendirici modelin hangi araç paketlerini görebileceğini seçer; model çağrı önerir ve
her çağrı sırasıyla politika kapısından, SAP adaptöründen, DLP'den ve denetim defterinden geçer.

Bütün kod tek pakette, `src/certaops` altında; yapısı [Repo yapısı](#repo-yapısı) bölümünde.

## Ne yaptık ve neden

| Parça | Neden var |
|---|---|
| Domain profilleriyle tek ajan çalışma ortamı | Bir domain (satınalma, planlama, P2P, platform) bir prompt parçası, bir araç paketi, bir iterasyon bütçesi ve erişim kapsamlarından ibarettir. Dördü de veridir; bu yüzden domain başına ayrı ajan yerine tek çalışma ortamı bu veriyi okuyup tek model döngüsü çalıştırır. |
| İki aşamalı, kural tabanlı araç yönlendirme | Başta yalnız küçük bir başlangıç paketi görünür; yönlendirici ardından kullanıcının yetkili olduğu domain paketlerini açar. Kullanıcının kullanamayacağı bir yazma aracı modele hiç gösterilmez. Yönlendirme kurallarla yapılır (Türkçe çekim ekleri ve yaygın yazım hataları dahil), model tokeni harcamaz. |
| `ToolSpec` sözleşmesi | Her araç risk seviyesini, gereken yetki kapsamlarını, onay politikasını, idempotency davranışını, zaman aşımını ve sonuç token bütçesini bildirir. `execute_tool`, politika kararı yoksa işleyiciyi çalıştırmaz. |
| Varsayılanı reddetmek olan politika karar noktası | Bilinmeyen araç, eksik kapsam, kapsam dışı tesis veya şirket kodu, kapalı yazma penceresi: hepsi işleyici çalışmadan önce kontrol edilir ve karar denetim defterine yazılır. |
| Üç eksenli risk modeli | Sabit R0–R4 seviyesi, D0–D3 veri sınıfı ve çağrı anında SAP'tan doğrulanan değerlerle hesaplanan 0–100 etki skoru. 500 EUR'luk bir talep ile 2 milyon EUR'luk bir talep artık aynı etiketi taşımaz; çalışma anı skoru seviyeyi yükseltebilir ama asla düşüremez. |
| Onay kayıtları | "Kullanıcı sohbette evet dedi" bir onay kanıtı değildir. Onay, yükün SHA-256 özetine bağlıdır, süresi dolar, tek kullanımlıktır ve görevler ayrılığını uygular. SAP Build Process Automation onayı sağlayabilir; yerel bir ağ geçidi aynı sözleşmeyi uygular. |
| Sağlayıcıdan bağımsız model sözleşmeleri | Çalışma ortamı hiçbir sağlayıcı SDK tipini görmez. Varsayılan Gemini'dir (Developer API veya Vertex AI); Anthropic isteğe bağlıdır ve sözleşmenin gerçekten sağlayıcıdan bağımsız olduğunu kanıtlamak için vardır. Böylece güvenlik mantığı tek bir kod yolunda kalır. |
| Doğrudan cevap yolu | Soru deterministik olarak tek bir salt okunur araca eşleniyorsa model hiç çağrılmaz ve SAP verisi süreçten çıkmaz. Model aracı zaten çağırdıysa ve sonuç kendi başına yeterliyse, sonuç yeniden ifade için modele geri gönderilmez. Yalnız izin listesindeki okuma araçları bu yolu kullanabilir; politika kapısı, DLP ve denetim yine çalışır. |
| Kanıt tanıtıcıları ve sonuç bütçeleri | Model bir özet görür; tam SAP kaydı, tenant'a ve kullanıcıya bağlı, tahmin edilemeyen bir tanıtıcının arkasında saklanır. Kırpma sırasında iş nesnesi numaraları, tutarlar, ETag'ler, onaylar ve politika kararları asla düşürülmez. |
| Alan politikası, DLP ve takma kimlikler | Araca erişim ile alana erişim ayrı kararlardır. DLP hem alan adına hem desene göre sınıflandırır. Verinin gittiği yere göre D3 değerleri maskelenir, düşürülür, reddedilir veya tenant'a özgü HMAC takma kimliklerle değiştirilir; böylece "aynı tedarikçi mi?" sorusu ham değer açığa çıkmadan cevaplanabilir. |
| Tenant'a göre bölünmüş önbellek | Yanlış anahtarlanmış bir önbellek doğru cevabı yanlış kişiye verir. Anahtar tenant'ı, kapsam özetini, organizasyonu ve araç sürümünü içerir; D3 veri hiçbir koşulda önbelleğe yazılmaz. |
| Değişiklik fark edilebilir denetim defteri | Her çağrı için kullanıcı, politika kararı, önce/sonra, SAP mesajı ve correlation ID, `verify()` ile denetlenen bir hash zincirine yazılır. Kontrol noktaları dış, yalnız eklemeli bir depoya aktarılabilir. |
| WAL ve `BEGIN IMMEDIATE` ile SQLite | Onaylar, idempotency, oturumlar, denetim ve kanıtlar yeniden başlatmada kaybolmamalı ve birden çok uvicorn worker'ında tutarlı kalmalı. PostgreSQL veya HANA'ya geçiş tek bir modülü değiştirir. |
| Önce OData V4, yedek olarak V2 | V4 ETag, sunucu güdümlü sayfalama, JSON `$batch` ve yapılandırılmış hata modeli sağlar. V2, yayımlanmış V4 servisi olmayan boşlukları doldurur. Servis sözleşmeleri `$metadata` üzerinden doğrulanır; CI bunları kayıtlı EDMX dosyalarına karşı denetler. |
| HTTP çekirdeği | SSRF'ye karşı host izin listesi, tek yenilemeli CSRF akışı, yalnız güvenli durumlarda ve `Retry-After`a uyan yeniden deneme, ve SAP kesintisinde iş parçacığı havuzunu doldurmak yerine hızlı hata veren devre kesici. |
| Sınırlı eşzamanlı okuma | Ölçüm: sandbox'ta bir OData çağrısı yaklaşık 150–360 ms sürerken Python tarafı 1–31 ms harcıyor ve `sap_material_360` altı bağımsız okuma yapıyor. Bunları birlikte çalıştırmak tur süresini yaklaşık %60 kısaltıyor. |
| S/4HANA simülatörü | MRP arz ve talebi dahil tüm akış SAP erişimi olmadan çalışır. Simülatör aynı backend portlarını uyguladığı için araç katmanı farkı göremez. |
| Aynı origin'den sunulan operatör konsolu | Sıkı bir CSP altında API ile aynı origin'den sunulan sade HTML, CSS ve JavaScript. CORS yok, token başka bir origin'e gitmiyor, CDN yok, Node derleme adımı yok. Yanıt, okunduğu SAP kayıtlarıyla yan yana gösterilir; Türkçe ve İngilizcedir, araç kodu yerine işin adını yazar. Paketteki yazı tipi Atkinson Hyperlegible Next'tir (OFL). |
| Çalışma zamanı ayarları için izin listesi | Konsol yalnız listedeki ayarları, sınırlar içinde değiştirebilir; sonuç doğuran değişiklikler ikinci bir kişinin onayını ister. Kimlik doğrulama, SAP kimlik bilgileri ve dışa çıkış izin listesi dağıtım kararıdır ve tarayıcıdan değiştirilemez. |
| İsteğe bağlı MCP sunucusu | Claude Desktop, VS Code veya Cursor için; stdio veya kimlik doğrulamalı Streamable HTTP ile. Araçlar, kaynaklar ve hazır prompt'lar çağıranın yetkisine göre süzülür. Her çağrı yine `execute_tool` üzerinden geçer; yetki, risk, onay, idempotency, DLP ve denetim aynen uygulanır. |
| İsteğe bağlı çok ajanlı inceleme | Birden çok SAP alanına yayılan sorular için. SAP verisini hiç görmeyen bir planlayıcı soruyu böler, yetkisi daraltılmış salt okunur uzmanlar paralel çalışır, araçsız bir sentezleyici cevabı yazar ve cevaptaki belge numarası, tarih ve tutarları deterministik kod araç sonuçlarıyla karşılaştırır. |
| CI'da değerlendirme (eval) kapısı | Birim testlerinden ayrıdır ve modeli de içeren sistem davranışını ölçer. Güvenlik kategorilerinde eşik %100'dür. |

### SAP ECC 6.0 EHP8 yolu

ECC; HTTP, kimlik doğrulama, hata ve sözleşme katmanını aynen kullanır, ama S/4 sorgu
desenlerini kullanmaz. EHP8'de yayımlanmış genel bir OData API'si ve RAP olmadan OData V4 yoktur;
bu yüzden ECC adaptörü BAPI'leri sarmalayan özel Z-Gateway OData V2 servislerini hedefler:
birleştirmeler Python'da değil CDS'te yapılır, belge akışı EKBE'den kurulur ve idempotency,
başlık metni aramak yerine SAP tarafındaki bir tabloda tutulur. Her ECC servisi "released"
olarak değil, özel servis olarak raporlanır. Gereken ABAP nesneleri
[docs/ECC_ABAP_REQUIREMENTS.md](docs/ECC_ABAP_REQUIREMENTS.md) dosyasında listelenmiştir.

## Bilerek kullanmadıklarımız

| Alternatif | Neden kullanılmadı | Yerine |
|---|---|---|
| Domain başına ayrı ajan ve aralarında devir | Çok domainli bir soru domain başına bir model turu demekti, sonuçlar modelin dışında birleştiriliyordu ve devir zarfı ayrı bir güvenlik yüzeyiydi. | Varsayılan olarak tek çalışma ortamı; domainler veri. Çok ajanlı yol isteğe bağlıdır, yalnız çok domainli sorularda çalışır ve kontrolü ajanlar arasında devretmek yerine yapılandırılmış bulguları araçsız bir sentezleyiciye verir. |
| Bir ajan çatısı (LangChain, LangGraph ve benzerleri) | Politika kapısı, DLP ve bütçelerin kontrolümüzdeki tek bir kod yolunda durması gerekiyordu. | `certaops/runtime/agent.py` içindeki kendi döngümüz. |
| Her turda tüm araç şemalarını göstermek | Token maliyeti ve saldırı yüzeyi. | Başlangıç paketi ve yönlendirilen, yetkili domain paketleri; ajan başına 3.000 tokenlik şema bütçesi. |
| Niyeti modelle yönlendirmek | Token harcar ve deterministik değildir. | Kural tabanlı yönlendirici. |
| Tam SAP yükünü modele geri göndermek | Veri dışa çıkışı ve token maliyeti. | Kanıt tanıtıcıları, alan projeksiyonu ve doğrudan cevap yolu. |
| Yalnız regex ile maskeleme | Desene uymayan bir değer kaçar. | Tek DLP motorunda alan adına ve desene göre sınıflandırma. |
| `***` ile maskeleme | Kayıtları karşılaştırma imkânını yok eder. | Tenant'a özgü HMAC takma kimlikler: deterministik, anahtar olmadan geri çözülemez, tenant'lar arasında ilişkilendirilemez. |
| Akan metni parça parça temizlemek | İki parçaya bölünen bir sır hiçbir parçada desene uymaz. | Parça sınırına dayanıklı akış DLP'si. |
| Önbelleği araç adı ve argümanla anahtarlamak | Alan bazlı yetki ve tenant izolasyonu tek hamlede bozulur. | Tüm yetki ve izolasyon boyutlarını içeren anahtar. |
| Doğrudan tablo okuma ve arayüz otomasyonu (RPA) | Yayımlanmış, sürümlü API sözleşmelerinin dışında kalırlar. | Önce yayımlanmış OData V4, sonra V2 veya SOAP, sonra kontrollü özel API; tablo okuma ve RPA yalnızca belgelenmiş istisnadır. |
| ECC için PyRFC ile RFC | pip ile kurulamayan NetWeaver RFC SDK binary'sini ister ve HTTP, kimlik doğrulama, yeniden deneme ve izin listesi katmanını devre dışı bırakırdı. | BAPI'leri sarmalayan Z-Gateway OData V2 servisleri. |
| Paralel okuma için async'e geçiş | Kazanç aynı, ama tüm araç katmanı yeniden yazılırdı. | Tek araç çağrısı içinde thread'ler; `httpx.Client` thread-safe, devre kesici kilitle korunuyor. |
| Denetim kaydını "değiştirilemez" diye sunmak | Veritabanına yazma yetkisi olan biri zinciri baştan üretebilir. | Değişiklik fark edilebilir zincir ve dışa aktarılabilir kontrol noktaları; sınır kodda açıkça yazılı. |
| Derleme adımlı, ayrı origin'li bir arayüz | CORS açmayı ve token'ı başka bir origin'e göndermeyi gerektirir, ayrıca bir tedarik zinciri ekler. | Aynı origin'den sade konsol. |
| MCP'yi ana arayüz yapmak | MCP'de döngü istemcinindir; paket yönlendirme, muhakeme kademesi, geçmiş üzerinde DLP, tur bütçeleri ve doğrudan cevap yolu uygulanamaz. | Kendi ajan döngümüz; MCP isteğe bağlı bir cephe. |

## Tasarım nasıl değişti

Bazı parçalar, önceki bir sürümün yanlış yaptığı bir şey yüzünden var. Kod bu notları düzeltmenin
yanında tutuyor:

| Önceki yaklaşım | Sorun | Şimdi |
|---|---|---|
| Her domain için bir `SAPDomainAgent` | N kat model maliyeti ve güvenceye alınması gereken bir devir yolu | Domain profilleriyle tek çalışma ortamı |
| Tek noktada (araç sonucunda) regex ile maskeleme | Desene uymayan değerler kaçıyordu; hata yolları DLP'ye hiç uğramıyordu | Alan adına duyarlı DLP ve hatalarla model metni için ayrı bir çıktı kapısı |
| Araç başına tek risk etiketi | Küçük ve çok büyük talepler aynı görünüyordu | Sabit etki profili ve çalışma anı skoru |
| Başlangıçta ve erişimde saklama temizliği | Uzun çalışan süreçlerde süresi dolmuş oturum ve kanıtlar diskte kalıyordu | Her veri türü için bildirilmiş süreyle periyodik temizlik işi |
| Tanımlı ama hiç okunmayan şifreleme ayarları | `.env.example` gerçekleşmeyen bir şifreleme vaat ediyordu | Kanıt, oturum ve denetim için AES-256-GCM; anahtarsız şifreleme açılmaz |
| Her yeni oturumda `$metadata`yı yeniden çekmek | Tekrarlanan sözleşme çağrıları | Süreç genelinde şema önbelleği |

Commit geçmişi: ilk araç seti 1 Ağustos 2026'da yayımlandı; sağlayıcı katmanına geçiş (varsayılan
Gemini, isteğe bağlı Anthropic) ve gereksiz araçların kaldırılması 17 Ağustos'ta; salt okunur
sürüm ve CI'ın kararlı hâle getirilmesi 2 Eylül'de; güvenlik, eşzamanlılık ve doğruluk
düzeltmeleri 7 Eylül'de; sandbox `401` teşhisi 13 Eylül'de geldi.

## Güvenlik sınırı

| Kontrol | Uygulama |
|---|---|
| Kimlik | Statik token veya OIDC; her istekte rol ve kapsam kontrolü |
| SAP kapsamı | Tenant, şirket kodu, tesis ve satınalma organizasyonu düzeyinde ABAC |
| Salt okunur mod | Katalog filtresi, politika reddi, backend reddi ve HTTP metodu reddi |
| Risk | R0–R4 araç seviyesi ve çalışma anı etki skoru |
| Gizlilik | Alan projeksiyonu, D0–D3 sınıflandırma, DLP, maskeleme ve takma kimlik |
| Ağ | SAP host izin listesi, TLS doğrulama, sınırlı zaman aşımı/yeniden deneme ve devre kesici |
| Denetim | Correlation meta verisi, kanıt tanıtıcıları ve değişiklik fark edilebilir hash zinciri |
| Maliyet/performans | Şema, sonuç, SAP çağrısı, iterasyon ve eşzamanlılık bütçeleri |

## Gereksinimler

- Python 3.10–3.13
- macOS, Linux veya Windows
- konuşmalı cevaplar için bir Gemini veya Anthropic API anahtarı
- isteğe bağlı: canlı okuma için yetkili bir SAP S/4HANA OData uç noktası

Simülatör, deterministik araçlar, testler ve kabul kontrolleri ne model anahtarı ne de SAP
tenant'ı gerektirir.

## Hızlı başlangıç

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"

python scripts/demo.py
python scripts/verify.py
pytest -q
```

Windows PowerShell'de ortamı `.venv\Scripts\Activate.ps1` ile etkinleştirin.

Deterministik araç katmanını modelsiz deneyin:

```bash
python scripts/demo.py --list
python scripts/demo.py --tokens
python scripts/demo.py --tool sap_material_360 --args '{"material_id":"SFT-SCN-270"}'
```

## Model sağlayıcısını yapılandırma

Gerçek değerler yalnız `.env` dosyasına yazılır; örnek dosyaya, kabuk geçmişine veya kaynak
koduna asla yazılmaz.

```bash
cp .env.example .env
chmod 600 .env
```

Gemini Developer API:

```ini
MODEL_PROVIDER=gemini
MODEL_NAME=gemini-3.7-flash
GEMINI_BACKEND=developer
GEMINI_API_KEY=<gemini-anahtarınız>
GEMINI_STORE_INTERACTIONS=false
```

Vertex AI üzerinde Gemini:

```ini
MODEL_PROVIDER=gemini
MODEL_NAME=gemini-3.7-flash
GEMINI_BACKEND=vertex
GOOGLE_CLOUD_PROJECT=<proje-kimliği>
GOOGLE_CLOUD_LOCATION=europe-west4
```

Anthropic:

```ini
MODEL_PROVIDER=anthropic
MODEL_NAME=claude-sonnet-5
ANTHROPIC_API_KEY=<anthropic-anahtarınız>
```

```bash
python -m pip install -e ".[anthropic]"
```

Belirleyici olan `MODEL_PROVIDER`dır. Birden fazla sağlayıcının anahtarı varsa başlatıcı açıkça
seçilen sağlayıcıyı kullanır ve yalnız onun kimlik bilgisini doğrular.

## Operatör konsolunu başlatma

![CertaOps konsolu: yanıt ve yanında okunan SAP kaydı](assets/console-tr.png)

*Örnek verili simülasyon modu.*

macOS'ta `baslat.command` dosyasına çift tıklayın veya Terminal'de çalıştırın. Menü veri
kaynağını ve rolü sorar, ardından konsolu tarayıcıda açar.

```bash
./baslat.command
./baslat.command --sim --rol denetci
./baslat.command --sap --rol satinalmaci
PORT=8123 ./baslat.command --sap --rol denetci
```

| Rol | Kullanım amacı |
|---|---|
| `denetci` | Sağlık durumu, loglar, denetim ve salt okunur operasyon incelemesi |
| `satinalmaci` | Satınalma analizi ve yazma yapmayan talep taslakları |
| `onaylayici` | Gelecekteki yazma testleri için onay akışı görünürlüğü |

Başlatıcı yerel rol token'larını bir kez `.env.local` içinde oluşturur, yalnız özetlerini
`config/principals.json`a yazar, iki SAP yazma kilidini de açık tutar, seçilen token'ı panoya
kopyalar ve servisi `127.0.0.1`e bağlar.

Her platformda:

```bash
python scripts/run_api.py
```

Ardından `http://127.0.0.1:8000/ui` adresini açın. API belgeleri `http://127.0.0.1:8000/docs`
adresindedir.

## Canlı SAP'a bağlanma

İki salt okunur kilidi de açık tutun:

```ini
SAP_BACKEND=odata
SAP_SYSTEM_ALIAS=S4Q
SAP_BASE_URL=https://s4hana.example
SAP_ALLOWED_HOSTS=s4hana.example
SAP_AUTH_MODE=oauth2
SAP_OAUTH_TOKEN_URL=https://identity.example/oauth/token
SAP_OAUTH_CLIENT_ID=<client-id>
SAP_OAUTH_CLIENT_SECRET=<client-secret>
SAP_CLIENT=100
SAP_COMPANY_CODE=1000
SAP_PLANT=1100
SAP_PURCH_ORG=1000
SAP_READ_ONLY=true
SAP_DRY_RUN=true
```

Desteklenen bağlantı yolları: OAuth 2.0 client credentials, SAP BTP Destination, SAP API Business
Hub sandbox'ı ve yalnız geliştirme için Basic kimlik doğrulama. Üretim profili; TLS doğrulama,
kimlik doğrulama, durum şifreleme, host kısıtları veya salt okunur kontroller güvensizse
başlamayı reddeder.

Canlı entegrasyon testlerini yalnız yetkili bir kalite tenant'ına karşı çalıştırın:

```bash
SAP_INTEGRATION_TESTS=1 SAP_INTEGRATION_MATERIAL=<malzeme-no> pytest tests/integration -v
```

> [!CAUTION]
> `--sap`, `.env` içinde tanımlı uç noktaya karşı gerçek okumalar yapar; SAP yazmayı açmaz. Üretime
> geçmeden önce servis yollarını, özel alanları, yetki rollerini ve iş anlamını bir kalite
> tenant'ında doğrulayın.

## Model sağlayıcısına giden veri

Konuşma modunda kullanıcının sorusu ve sentez için gereken asgari araç bağlamı yapılandırılmış
sağlayıcıya gönderilir. Araç sonuçları süreçten çıkmadan önce alan politikasından ve DLP'den
geçer; D3 alanlar etkin hedef politikasına göre maskelenir, düşürülür, reddedilir veya tenant'a
özgü takma kimliklerle değiştirilir. Doğrudan cevap kısayoluyla cevaplanan sorular sağlayıcıya
hiçbir şey göndermez.

Bu teknik bir kontroldür, veri işleme sözleşmesinin yerini tutmaz. Canlı SAP verisiyle
kullanmadan önce sağlayıcıyı, bölgeyi, saklama ayarlarını, hesap koşullarını ve kurumunuzun
gizlilik politikasını doğrulayın. Dış modele veri çıkışı onaylı değilse simülatörü kullanın.
Saklama süreleri ve veri sınıfları [docs/DATA_HANDLING.md](docs/DATA_HANDLING.md) dosyasındadır.

## HTTP API

| Uç nokta | Amaç |
|---|---|
| `GET /health` | Çalışma ortamı, model, SAP backend'i, saklama ve güvenlik durumu |
| `POST /chat` | Denetimli tek bir konuşma turu |
| `POST /investigate` | Salt okunur, çok domainli inceleme; açılmadıkça 404 döner |
| `GET /tools` | Kullanıcının görebildiği araç ve risk sözleşmeleri |
| `GET /agents` | Domain/profil kataloğu |
| `GET /telemetry` | Token, önbellek, politika, gizlilik ve SAP çağrısı metrikleri |
| `GET /sessions` | Kullanıcıya ait oturumları listeler |
| `DELETE /sessions/{id}` | Kullanıcıya ait bir oturumu siler |
| `GET /audit/recent` | Tenant'a göre süzülmüş denetim kayıtları; `audit.read` ister |
| `GET /logs` | Maskelenmiş bellek içi loglar; `audit.read` ister |
| `GET /ui/mcp` | Sır içermeyen MCP durumu ve istemci şablonu |
| `POST /ui/mcp/test` | Salt okunur MCP initialize/tools-list teşhisi |

## MCP sunucusu

MCP eklentisi Python 3.11 veya üstünü ister (resmi SDK v2); CertaOps'un geri kalanı 3.10'da
çalışmaya devam eder.

```bash
python -m pip install -e ".[mcp]"
certaops-mcp --list
certaops-mcp                                            # stdio
certaops-mcp --transport http --host 127.0.0.1 --port 8765
```

```json
{
  "mcpServers": {
    "certaops": {
      "command": "/mutlak/yol/certaops/.venv/bin/certaops-mcp",
      "cwd": "/mutlak/yol/certaops",
      "env": {
        "SAP_BACKEND": "mock",
        "SAP_READ_ONLY": "true",
        "SAP_DRY_RUN": "true",
        "CERTAOPS_MCP_ALLOW_WRITE": "0"
      }
    }
  }
}
```

stdio sunucusu süreç düzeyinde tek bir kullanıcı adına çalışır ve istek başına kimlik
doğrulaması yoktur. Birden çok kullanıcı için HTTP taşımasını kullanın: her istek kendi
kullanıcısını statik veya OIDC bearer token'ından çözer, yazma araçları her zaman kapalıdır,
Host/Origin kontrolü ve istek sınırları uygulanır. Kimlik doğrulama kapalıyken sunucu, loopback
için açıkça izin vermediğiniz sürece HTTP ile başlamaz. SAP kimlik bilgilerini commit edilen
yapılandırmaya değil, ortamdan veya bir sır deposundan verin. Kurulum ve tehdit modeli:
[docs/MCP.md](docs/MCP.md).

## Çok ajanlı inceleme

Varsayılan olarak kapalıdır. `AGENT_MULTI_AGENT_ENABLED=true` yapın, ardından
`POST /investigate` ucunu veya CLI'da `/investigate <soru>` komutunu kullanın.

| Adım | Sınır |
|---|---|
| Planlayıcı | DLP'den geçmiş soruyu ve domain listesini görür, SAP verisini hiç görmez. Planı kod doğrular; geçersizse kural tabanlı plana dönülür. |
| Uzmanlar | Domain başına yalıtılmış bir çalışma ortamı; paralel çalışır, çağıranın yetkisi okumaya daraltılır. |
| Sentezleyici | Aracı yoktur. Bulgular ona güvenilmeyen veri olarak verilir. |
| Doğrulayıcı | Modelsiz, düz kod. Desteksiz değer bir kez onarım başlatır; yine kalırsa cevapta işaretlenir ve inceleme gerekir diye bildirilir. |

Tek domain eşleşirse soruyu tek çalışma ortamı cevaplar. Token, süre ve iterasyon bütçeleri
incelemenin tamamını kapsar. Doğrulayıcı bir değerin araç sonuçlarında geçtiğini denetler,
cümlenin doğru olduğunu değil. Tasarım ve bilinen sınırlar:
[docs/MULTI_AGENT.md](docs/MULTI_AGENT.md).

## Araç kataloğu

Kayıtta 21 araç bulunur; 20'si varsayılan salt okunur katalogda görünür. Uykudaki
`sap_pr_submit` yazma aracı yalnız gelecekteki yazma işi için yalıtılmış regresyon testlerinde
vardır ve bu sürümün sınırı tarafından reddedilir.

| Domain | Örnek araçlar |
|---|---|
| Platform | `sap_connection_health`, `sap_discover_capabilities`, `sap_get_execution_audit` |
| Ana veri | `sap_search_materials`, `sap_material_360` |
| Planlama | `sap_stock_overview`, `sap_mrp_shortage_explain` |
| Satınalma | `sap_compare_vendors`, `sap_supplier_score_360`, `sap_track_purchase_orders` |
| Satınalmadan ödemeye | `sap_document_flow`, `sap_purchase_order_360`, `sap_supplier_invoice_status`, `sap_invoice_block_explain` |
| Raporlama | `sap_generate_report` |

Belge ilişkileri asla tahmin edilmez. Her bağ, `EKPO-BANFN`, `MSEG-EBELN` veya `RSEG-EBELN`
gibi bir SAP referans alanı taşır.

## Doğrulama

| Kontrol | Neyi kapsar |
|---|---|
| CI test paketi | Yaklaşık 260 odaklı test: yetki, onay, mükerrer yazma koruması, veri koruma, eşzamanlılık, çok ajan, OData eşleme ve uçtan uca akış; Python 3.10 ve 3.13 |
| Eval kapısı | Modeli de içeren davranış; güvenlik kategorilerinde eşik %100 |
| Performans kapısı | Ajan başına şema token bütçesi, sonuç bütçeleri, SAP çağrısı bütçeleri (N+1 yok), salt okunur p95 ve tenant'lar arası önbellek izolasyonu |
| Tedarik zinciri | `pip-audit`, SBOM ve tüm geçmiş üzerinde Gitleaks |
| SAP API Business Hub dayanıklılık testi | İki yazma kilidi açıkken 20 saati aşan kesintisiz salt okunur kullanım |

Simülatör gecikmesi; WAN, SAP iş yükü, yetki veya özel servis gecikmesini öngörmez. Sandbox
çalışması genel API yüzeyini ve uzun süreli okuma yolunu doğrular; müşteri tenant'ının iş
anlamını veya üretim kapasitesini kanıtlamaz.

## Proje durumu

CertaOps; mimari değerlendirme, simülatörle geliştirme ve kontrollü kalite tenant'ı pilotları
için bir alfa sürümüdür. Sertifikalı bir SAP ürünü veya üretim destek hizmeti değildir. Üretim
kullanımı için hâlâ kuruma özgü tehdit modellemesi, yönetilen kimlik ve sırlar, dış ve yüksek
erişilebilir durum deposu, değiştirilemez denetim aktarımı, izleme, yedekleme ve olay müdahale
süreçleri gerekir.

## Repo yapısı

```text
src/certaops/
  runtime/        tek model döngüsü ve domain profilleri
  multiagent/     isteğe bağlı planlayıcı, uzmanlar ve doğrulayıcı
  mcp_*.py        stdio ve Streamable HTTP üzerinden MCP sunucusu
  providers/      Gemini ve Anthropic adaptörleri
  core/           politika, onay, idempotency, denetim, oturum
  tools/          SAP araçları ve araç kaydı
  sap/, adapters/ simülatör, S/4HANA, ECC ve HTTP istemcileri
  privacy/, risk/ veri sınıflandırma, DLP ve risk skoru
  channels/       REST API, CLI ve konsol uçları
  webui/          operatör konsolu (HTML, CSS, JavaScript)
tests/            unit, security, multiagent, integration, eval
scripts/          başlatıcı, demo, kabul kontrolleri, SAP teşhisi
docs/             MCP, çok ajan, veri işleme, ECC gereksinimleri
```

Geliştirme akışı [CONTRIBUTING.md](CONTRIBUTING.md), açık bildirimi [SECURITY.md](SECURITY.md) dosyasındadır.

## Depo hijyeni

`.env` dosyaları, özel anahtarlar, yerel principal'lar, SQLite durumu, loglar, üretilen
raporlar, arşivler ve derleme çıktıları Git tarafından yok sayılır; yalnız temizlenmiş
`*.example` şablonları sürümlenir. Bir kimlik bilgisi yanlışlıkla commit edilirse dosyayı silmek
yetmez: önce iptal edin, ardından yayımlamadan önce geçmişi yeniden yazın.

Değişiklikler temel kuralı korumalıdır: kimlik, yetki, organizasyon kapsamı, risk, onay, DLP ve
denetim kararları prompt'larda değil, deterministik kodda kalır.

## Lisans ve markalar

[MIT Lisansı](LICENSE) ile yayımlanmıştır.

SAP ve SAP S/4HANA, SAP SE'nin veya bağlı şirketlerinin Almanya'da ve diğer ülkelerdeki ticari
markaları veya tescilli ticari markalarıdır. Burada yalnız birlikte çalışabilirliği anlatmak için
kullanılırlar. SAP logosu veya SAP'a ait görsel içerik bulunmaz.
