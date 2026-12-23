/* ==========================================================================
   CertaOps arayüzü

   Üç kural:

   1) innerHTML YOK. SAP alanlarından gelen her metin createTextNode ile
      girer. CSP satır içi scripti zaten engellerdi; tek savunmaya güvenilmez.

   2) Dış bağımlılık YOK. `connect-src 'self'` altında bir operatör ekranı
      üçüncü tarafa istek atamaz.

   3) Hiçbir değer "olduğu gibi" basılmaz. Her alan tipine göre çizilir —
      bölüm 3'teki sınıflandırma tabloya, ızgaraya ve ölçülere kadar her
      yerde aynı kararı verir. `[object Object]` üretebilecek tek bir yol
      bırakılmadı.
   ========================================================================== */
'use strict';

/* ==========================================================================
   1. SÖZLÜK
   ========================================================================== */
var I18N = {
  tr: {
    'gate.sub': 'Yanıtlar okunan kayıtla birlikte gelir. Başlamak için erişim anahtarınızı girin.',
    'gate.token': 'Erişim anahtarı', 'gate.go': 'Giriş yap',
    'gate.note': 'Anahtar yalnızca bu sekmede tutulur ve sekme kapanınca silinir. Anahtarınız yoksa sistem yöneticinizden isteyin.',
    'gate.bad': 'Anahtar geçersiz veya süresi dolmuş. Sistem yöneticinizden yeni anahtar isteyin.',
    'gate.scope': 'Bu anahtarın arayüzü kullanma yetkisi yok. Sistem yöneticinize başvurun.',
    'gate.wait': 'Çok fazla deneme yapıldı. Bir dakika bekleyip yeniden deneyin.',
    'gate.down': 'Servise ulaşılamıyor. Bağlantınızı kontrol edip yeniden deneyin.',

    'mode.wait': 'Bağlanıyor', 'mode.sim': 'Simülasyon.', 'mode.live': 'Canlı SAP.',

    'nav.ledger': 'Asistan', 'nav.tools': 'Neler yapabilir', 'nav.health': 'Sistem durumu',
    'nav.telemetry': 'Kullanım', 'nav.audit': 'Denetim kaydı', 'nav.logs': 'Sistem günlüğü',
    'nav.mcp': 'MCP bağlantısı',

    'ui.lang': 'Dil', 'ui.out': 'Çıkış yap', 'ui.reload': 'Yenile',
    'ui.copy': 'Kopyala', 'ui.close': 'Kapat', 'ui.toEnd': 'Son yanıta in',
    'ui.copied': 'Panoya kopyalandı', 'ui.copyFail': 'Kopyalanamadı',
    'ui.loading': 'Yükleniyor', 'ui.failed': 'Yüklenemedi',
    'ui.forbidden': 'Bu görünüm için yetkiniz yok.',
    'ui.yes': 'evet', 'ui.no': 'hayır', 'ui.unset': 'değerlendirilmedi',
    'ui.more': 'daha', 'ui.rows': 'satır', 'ui.cols': 'sütun', 'ui.full': 'Tam kayıt',
    'ui.raw': 'Ham veri',
    'nav.settings': 'Ayarlar',
    'cfg.apply': 'Uygula',
    'cfg.saved': 'Kaydedildi',
    'cfg.restart': 'yeniden başlatınca geçerli olur',
    'cfg.overridden': 'değiştirilmiş',
    'cfg.consequential': 'ikinci onay gerekir',
    'cfg.consequentialNote': 'Gerçek SAP\u2019a yazma kapısını ya da bir koruma katmanını etkiler; ikinci bir kimliğin onayını ister.',
    'cfg.envPinned': 'sunucuda sabitlenmiş',
    'cfg.envPinnedNote': 'Bu ayar kabuk/container ortam değişkeniyle verilmiş. Dış ortam her zaman arayüzü yener; değiştirmek için deployment tanımını düzenleyin.',
    'cfg.noScope': 'yetki yok',
    'cfg.noScopeNote': 'Değiştirmek platform.config kapsamı gerektiriyor.',
    'cfg.readOnly': 'Salt okunur',
    'cfg.readOnlyNote': 'Ayarları görebilirsiniz ama değiştirmek için {scope} kapsamı gerekiyor.',
    'cfg.posture': 'Yapılandırma duruşu',
    'cfg.compliant': 'üretim engeli yok',
    'cfg.blockersPresent': 'açık üretim engeli var',
    'cfg.pending': 'Onay bekleyen değişiklikler',
    'cfg.requestedBy': 'öneren',
    'cfg.approve': 'Onayla',
    'cfg.cancel': 'Geri çek',
    'cfg.sec.sap': 'SAP çalışma kipi',
    'cfg.sec.onay': 'Onay ve risk',
    'cfg.sec.veri': 'Veri koruması',
    'cfg.sec.gozlem': 'Gözlem ve basım',
    'cfg.never': 'Buradan değiştirilemeyenler',
    'cfg.never1': 'Kimlik doğrulama kipi, principal dosyası ve OIDC ayarları \u2014 bir arayüz kendi kapısını açamaz.',
    'cfg.never2': 'SAP kimlik bilgileri, OAuth sırları ve model API anahtarları \u2014 sır yazan bir uç, sır sızdıran bir uçtur.',
    'cfg.never3': 'Egress allowlist ve TLS doğrulaması \u2014 nereye bağlanıldığı deployment kararı.',
    'cfg.never4': 'Log ve önizleme maskeleme anahtarları \u2014 koruma uzaktan kapatılamaz.',
    'ui.clipped': '{n} karakter gizlendi',
    'ui.bigJson': 'Kayıt büyük olduğu için renklendirme kapatıldı.', 'ui.days': 'gün', 'ui.none': 'kayıt yok',

    'intro.h': 'SAP\'ta neyi öğrenmek istiyorsunuz?', 'intro.p': 'Sorunuzu kendi cümlenizle yazın. Yanıtın yanında hangi kaydın okunduğunu görür, kaydı açıp kontrol edebilirsiniz.',
    'entry.ph': 'Sorunuzu yazın', 'entry.run': 'Sor',
    'entry.hint': 'Enter gönderir, Shift+Enter yeni satır açar.', 'post.cached': 'önbellek',

    'g.POL': 'Yetki', 'g.CCH': 'Önbellek', 'g.EXE': 'SAP işlemi', 'g.DLP': 'Veri koruma', 'g.BUD': 'Boyut', 'g.AUD': 'Denetim kaydı',
    'g.stopPol': 'Yetki adımında durdu; SAP\'a gidilmedi.',
    'g.stopDlp': 'Veri koruma adımında durdu.',
    'g.stopExe': 'SAP işlemi sırasında durdu.',
    'g.notStarted': 'İşlem hiç başlamadı.',
    'g.hit': 'Önbellekten geldi; SAP\'a yeniden gidilmedi.',
    'g.trim': 'Sonuç büyük olduğu için kısaltıldı; tam kayıt saklandı.',
    'g.pass': 'Bütün adımlardan geçti.',

    'v.ok': 'Okundu', 'v.deny': 'İzin verilmedi', 'v.dataDeny': 'Veri koruması engelledi',
    'v.timeout': 'Zaman aşımı', 'v.saturated': 'Sistem yoğun', 'v.unsupported': 'Bu sistemde yok',
    'v.param': 'Eksik veya hatalı bilgi', 'v.sap': 'SAP reddetti', 'v.err': 'Hata',
    'v.sign': 'Onay bekliyor', 'v.sim': 'Simüle edildi', 'v.written': 'SAP\'a yazıldı',
    'v.reconciled': 'SAP\'ta doğrulandı', 'v.empty': 'Kayıt bulunamadı', 'v.review': 'Kontrol gerekiyor',

    't.deny': 'Bu işleme izin verilmedi',
    't.dataDeny': 'İstenen alanlar veri politikası gereği döndürülemez',
    't.timeout': 'İşlem süresini aştı',
    't.timeoutWrite': 'Bu bir yazma işlemiydi. Zaman aşımı kaydın oluşmadığı anlamına gelmez: yeniden göndermeyin, önce belgenin SAP\'ta oluşup oluşmadığını kontrol edin.',
    't.saturated': 'Sistem yoğun; işlem başlatılmadı',
    't.unsupported': 'Bağlı SAP sistemi bu yeteneği sunmuyor',
    't.param': 'Bilgi eksik veya hatalı',
    't.sap': 'SAP işlemi reddetti',
    't.sign': 'Yazma için insan onayı gerekiyor',
    't.sim': 'Kontroller ve onay tamam; SAP\'a yazma simüle edildi',
    't.written': 'SAP\'a yazıldı ve okuma ile doğrulandı',
    't.empty': 'Eşleşen kayıt bulunamadı',
    't.review': 'Bir kişinin kontrol etmesi gerekiyor',
    't.reviewA': 'Yanıt SAP kayıtlarıyla desteklenemedi. Malzeme, sipariş veya fatura numarası ekleyip yeniden sorun.',
    't.reviewX': 'Sonucu kesinleşmeyen bir işlem var. SAP\'ta gerçekleşip gerçekleşmediğini doğrulamadan tekrarlamayın.',
    't.denials': 'işleme izin verilmedi',
    't.directX': 'Bu metin doğrudan SAP kaydından üretildi; kayıt yapay zekâ modeline gönderilmedi.',
    't.failed': 'Yanıt alınamadı',
    't.noStruct': 'Sonuç tablo olarak çözülemedi; ham metin gösteriliyor.',

    's.input': 'Sorgulanan bilgi', 's.result': 'Sonuç', 's.fix': 'Ne yapmalı',
    's.scopes': 'Eksik yetkiler', 's.findings': 'Bulgular', 's.next': 'Sonraki adımlar',
    's.warn': 'Uyarılar', 's.notes': 'Notlar', 's.evidence': 'Kaynak',
    's.schema': 'Beklenen şema', 's.approval': 'Onay', 's.diff': 'Değişiklik',
    's.artifacts': 'Üretilen dosyalar', 's.messages': 'Mesajlar',
    's.stages': 'Zincir', 's.gaps': 'Veri boşlukları', 's.assume': 'Varsayımlar',
    's.insights': 'Değerlendirme', 's.alerts': 'Uyarılar', 's.summary': 'Özet',

    'e.source': 'Kaynak', 'e.read': 'Okunma', 'e.age': 'Önbellekte', 'e.rows': 'kayıt',
    'e.etag': 'etag', 'e.detail': 'Ayrıntı', 'e.est': 'Tahmin', 'e.trim': 'Kısaltıldı',
    'e.estX': 'gerçek SAP verisi değil',
    'e.trimX': 'tam kayıt saklandı',

    'tools.find': 'İş veya kod ara', 'tools.all': 'Tümü', 'tools.visible': 'iş sizin yetkinize açık',
    'tools.scopes': 'Gereken yetki', 'tools.impact': 'Etki', 'tools.budget': 'Sınırlar',
    'tools.cache': 'önbellek', 'tools.approval': 'onay gerekir', 'tools.none': 'Bu aramaya uyan iş yok.',
    'tools.timeout': 'Zaman aşımı',

    'health.note': 'Servis, model, SAP bağlantısı ve güvenlik ayarları.',
    'health.ready': 'Üretime hazır', 'health.blockers': 'Üretim engelleri',
    'health.chain': 'Denetim zinciri', 'health.valid': 'geçerli', 'health.broken': 'bozuk',
    'health.disabled': 'Kapalı tool\'lar',

    'tel.note': 'Servis başladığından beri biriken sayaçlar.',
    'audit.note': 'Kim, ne zaman, hangi işlemi yaptı. Kayıtlar birbirine zincirlenir; sonradan değiştirilen kayıt zinciri bozar.', 'audit.count': 'Kayıt sayısı',
    'logs.level': 'Seviye', 'logs.follow': '5 saniyede bir yenile',
    'logs.masked': 'Kişisel bilgiler gizleniyor', 'logs.unmasked': 'Kişisel bilgiler gizlenmiyor',

    'mcp.note': 'CertaOps\'u Claude Desktop, VS Code veya Cursor gibi uygulamalardan kullanmak için bağlantı bilgileri.',
    'mcp.test': 'Bağlantıyı test et', 'mcp.testing': 'Test ediliyor',
    'mcp.copy': 'İstemci ayarını kopyala',
    'mcp.ready': 'MCP sunucusu hazır', 'mcp.missing': 'MCP paketi kurulu değil',
    'mcp.channel': 'Bu ekrandan bağımsızdır',
    'mcp.channelNote': 'Bu arayüz HTTP API ile çalışır. MCP, dış uygulamalar için ayrı bir bağlantıdır. Aşağıdaki ayar yerel (stdio) kullanım içindir; çok kullanıcılı HTTP kurulumu docs/MCP.md dosyasındadır.',
    'mcp.safe': 'Yalnızca okuma açık', 'mcp.write': 'Yazma araçları dışarıya açık',
    'mcp.safeNote': 'Bağlantı testi SAP\'a istek göndermez.',
    'mcp.identity': 'MCP kimliği', 'mcp.sap': 'SAP hedefi', 'mcp.security': 'Güvenlik',
    'mcp.tools': 'Dışarı açılan araçlar', 'mcp.config': 'İstemci yapılandırması',
    'mcp.notes': 'Sınırlar', 'mcp.probe': 'Son bağlantı testi',
    'mcp.probeOk': 'Bağlantı çalışıyor',
    'mcp.noSecrets': 'Bu yapılandırma parola, API anahtarı veya OAuth sırrı içermez.',

    'gate.h': 'SAP kayıtlarınıza sorun',
    'gate.show': 'Göster',
    'gate.hide': 'Gizle',
    'mode.simX': 'Gördüğünüz kayıtlar örnek veridir; gerçek SAP sisteminize bağlı değilsiniz.',
    'mode.lockX': 'Yalnızca okuma ve taslak açık; SAP\'a kayıt yazılmaz.',
    'mode.openX': 'Onaylanan talepler SAP\'a yazılır.',
    'nav.g.watch': 'İzleme',
    'nav.g.manage': 'Yönetim',
    'ui.menu': 'Menü',
    'ui.back': 'Geri',
    'ui.stop': 'Durdur',
    'ui.theme.auto': 'Tema: sistem',
    'ui.theme.light': 'Tema: açık',
    'ui.theme.dark': 'Tema: koyu',
    'ui.tech': 'Teknik ayrıntılar',
    'ui.stopped': 'Durduruldu. Sunucuda başlamış bir işlem sürüyor olabilir.',
    'cfg.lead': 'Buradaki değişiklikler denetim kaydına işlenir. Riskli olanlar ikinci bir kişinin onayını bekler.',
    'entry.label': 'Sorunuz',
    'entry.deep': 'Kapsamlı inceleme',
    'entry.deepHint': 'Birden çok alanı ayrı uzmanlarla okur ve rakamları kayıtlarla karşılaştırır. Birkaç dakika sürebilir.',
    'work.chat': 'SAP kayıtları okunuyor',
    'work.deep': 'Uzmanlar SAP kayıtlarını inceliyor',
    'v.done': 'Tamamlandı',
    'src.none': 'Bu yanıt için SAP kaydı okunmadı.',
    'src.rows': 'kayıt',
    'inv.unv': 'doğrulanmadı',
    'inv.check': 'Rakam kontrolü',
    'inv.checkS': '{n} ifadeden {k} tanesi kayıtta bulundu',
    'inv.checkNone': 'Kontrol edilecek rakam veya belge yok',
    'inv.note': 'Yanıttaki belge numarası, tarih ve tutarlar okunan kayıtlarda aranır. Bulunması cümlenin doğru yorumlandığını kanıtlamaz.',
    'inv.sup': 'Kayıtta bulunanlar',
    'inv.uns': 'Kayıtta bulunamayanlar',
    'inv.fromQ': 'Yalnızca sorunuzda geçenler',
    'inv.reviewX': 'Yanıtta kayıtlarla doğrulanamayan veya eksik kalan bölümler var. Kullanmadan önce kaynakları kontrol edin.',
    'inv.tools': 'Okunan kaynaklar',
    'inv.task': 'Görev',
    'inv.busy': 'Devam eden bir incelemeniz var. Bitmesini bekleyip yeniden deneyin.',
    'm.time': 'Süre',
    'm.model': 'Model',
    'm.tokens': 'Token (giriş / çıkış)',
    'm.calls': 'Model çağrısı',
    'm.id': 'İzleme numarası',
    'm.areas': 'Alanlar',
    's.gates': 'Geçtiği kontroller',
    'tools.note': 'Asistanın sizin yetkinizle kullanabildiği işler. Yazma işleri ayrıca onay ister.',
    'tools.area': 'Alan',
    'tools.code': 'Araç kodu',
    'tools.class': 'Veri sınıfı',
    'health.runtime': 'Çalışma ortamı',
    'tel.limits': 'Sınırlar',
    'logs.note': 'Teknik sorun incelemesi için sunucu kayıtları.'
  },

  en: {
    'gate.sub': 'Every answer comes with the record it was read from. Enter your access key to start.',
    'gate.token': 'Access key', 'gate.go': 'Sign in',
    'gate.note': 'The key stays in this tab and is cleared when the tab closes. If you do not have one, ask your system administrator.',
    'gate.bad': 'The key is invalid or has expired. Ask your system administrator for a new one.',
    'gate.scope': 'This key is not allowed to use the interface. Contact your system administrator.',
    'gate.wait': 'Too many attempts. Wait a minute and try again.',
    'gate.down': 'The service cannot be reached. Check your connection and try again.',

    'mode.wait': 'Connecting', 'mode.sim': 'Simulation.', 'mode.live': 'Live SAP.',

    'nav.ledger': 'Assistant', 'nav.tools': 'What it can do', 'nav.health': 'System status',
    'nav.telemetry': 'Usage', 'nav.audit': 'Audit trail', 'nav.logs': 'System log',
    'nav.mcp': 'MCP connection',

    'ui.lang': 'Language', 'ui.out': 'Sign out', 'ui.reload': 'Reload',
    'ui.copy': 'Copy', 'ui.close': 'Close', 'ui.toEnd': 'Go to latest answer',
    'ui.copied': 'Copied to clipboard', 'ui.copyFail': 'Copy failed',
    'ui.loading': 'Loading', 'ui.failed': 'Failed to load',
    'ui.forbidden': 'You are not authorized for this view.',
    'ui.yes': 'yes', 'ui.no': 'no', 'ui.unset': 'not evaluated',
    'ui.more': 'more', 'ui.rows': 'rows', 'ui.cols': 'cols', 'ui.full': 'Full record',
    'ui.raw': 'Raw data',
    'nav.settings': 'Settings',
    'cfg.apply': 'Apply',
    'cfg.saved': 'Saved',
    'cfg.restart': 'takes effect after restart',
    'cfg.overridden': 'overridden',
    'cfg.consequential': 'needs a second approval',
    'cfg.consequentialNote': 'Affects the real SAP write gate or a protection layer; requires a second identity to approve.',
    'cfg.envPinned': 'fixed on the server',
    'cfg.envPinnedNote': 'This setting comes from a shell/container environment variable. The environment always beats the UI; change the deployment definition instead.',
    'cfg.noScope': 'no permission',
    'cfg.noScopeNote': 'Changing this requires the platform.config scope.',
    'cfg.readOnly': 'Read-only',
    'cfg.readOnlyNote': 'You can view settings, but changing them requires the {scope} scope.',
    'cfg.posture': 'Configuration posture',
    'cfg.compliant': 'no production blockers',
    'cfg.blockersPresent': 'open production blockers',
    'cfg.pending': 'Changes awaiting approval',
    'cfg.requestedBy': 'requested by',
    'cfg.approve': 'Approve',
    'cfg.cancel': 'Withdraw',
    'cfg.sec.sap': 'SAP operating mode',
    'cfg.sec.onay': 'Approval and risk',
    'cfg.sec.veri': 'Data protection',
    'cfg.sec.gozlem': 'Observability and paging',
    'cfg.never': 'What cannot be changed here',
    'cfg.never1': 'Authentication mode, principals file and OIDC settings \u2014 an interface cannot open its own gate.',
    'cfg.never2': 'SAP credentials, OAuth secrets and model API keys \u2014 an endpoint that writes secrets is an endpoint that leaks them.',
    'cfg.never3': 'Egress allowlist and TLS verification \u2014 where the agent connects is a deployment decision.',
    'cfg.never4': 'Log and preview masking switches \u2014 protection cannot be turned off remotely.',
    'ui.clipped': '{n} characters hidden',
    'ui.bigJson': 'Syntax colouring is off because this record is large.', 'ui.days': 'd', 'ui.none': 'no entries',

    'intro.h': 'What do you want to know from SAP?', 'intro.p': 'Ask in your own words. Next to the answer you see which record was read, and you can open it to check.',
    'entry.ph': 'Type your question', 'entry.run': 'Ask',
    'entry.hint': 'Enter sends, Shift+Enter adds a line.', 'post.cached': 'cached',

    'g.POL': 'Permission', 'g.CCH': 'Cache', 'g.EXE': 'SAP operation', 'g.DLP': 'Data protection', 'g.BUD': 'Size', 'g.AUD': 'Audit trail',
    'g.stopPol': 'Stopped at the permission check; SAP was not contacted.',
    'g.stopDlp': 'Stopped at the data protection check.',
    'g.stopExe': 'Stopped during the SAP operation.',
    'g.notStarted': 'The operation never started.',
    'g.hit': 'Served from cache; SAP was not contacted again.',
    'g.trim': 'The result was large and was shortened; the full record is stored.',
    'g.pass': 'Passed every check.',

    'v.ok': 'Read', 'v.deny': 'Not permitted', 'v.dataDeny': 'Blocked by data protection',
    'v.timeout': 'Timed out', 'v.saturated': 'System busy', 'v.unsupported': 'Not available here',
    'v.param': 'Missing or invalid input', 'v.sap': 'Rejected by SAP', 'v.err': 'Error',
    'v.sign': 'Awaiting approval', 'v.sim': 'Simulated', 'v.written': 'Written to SAP',
    'v.reconciled': 'Confirmed in SAP', 'v.empty': 'No record found', 'v.review': 'Needs checking',

    't.deny': 'This operation was not permitted',
    't.dataDeny': 'The requested fields cannot be returned under the data policy',
    't.timeout': 'The operation took too long',
    't.timeoutWrite': 'This was a write operation. A timeout does not mean the record was not created: do not resubmit, first check whether the document exists in SAP.',
    't.saturated': 'The system is busy; the operation was not started',
    't.unsupported': 'The connected SAP system does not offer this capability',
    't.param': 'Input is missing or invalid',
    't.sap': 'SAP rejected the operation',
    't.sign': 'Human approval is required before writing',
    't.sim': 'Checks and approval passed; the SAP write was simulated',
    't.written': 'Written to SAP and verified by read-back',
    't.empty': 'No matching records found',
    't.review': 'A person needs to check this',
    't.reviewA': 'The answer could not be backed by SAP records. Add a material, order or invoice number and ask again.',
    't.reviewX': 'One operation has an uncertain outcome. Do not repeat it before confirming whether it happened in SAP.',
    't.denials': 'operations were not permitted',
    't.directX': 'This text was produced directly from the SAP record; the record was not sent to the AI model.',
    't.failed': 'No answer received',
    't.noStruct': 'The result could not be shown as a table; raw text is shown.',

    's.input': 'Queried input', 's.result': 'Result', 's.fix': 'What to do',
    's.scopes': 'Missing permissions', 's.findings': 'Findings', 's.next': 'Next steps',
    's.warn': 'Warnings', 's.notes': 'Notes', 's.evidence': 'Source',
    's.schema': 'Expected schema', 's.approval': 'Approval', 's.diff': 'Change',
    's.artifacts': 'Generated files', 's.messages': 'Messages',
    's.stages': 'Chain', 's.gaps': 'Data gaps', 's.assume': 'Assumptions',
    's.insights': 'Assessment', 's.alerts': 'Alerts', 's.summary': 'Summary',

    'e.source': 'Source', 'e.read': 'Read', 'e.age': 'In cache', 'e.rows': 'records',
    'e.etag': 'etag', 'e.detail': 'Detail', 'e.est': 'Estimate', 'e.trim': 'Shortened',
    'e.estX': 'not real SAP data',
    'e.trimX': 'full record stored',

    'tools.find': 'Search by task or code', 'tools.all': 'All', 'tools.visible': 'tasks are open to you',
    'tools.scopes': 'Required permission', 'tools.impact': 'Effect', 'tools.budget': 'Limits',
    'tools.cache': 'cache', 'tools.approval': 'needs approval', 'tools.none': 'Nothing matches this search.',
    'tools.timeout': 'Timeout',

    'health.note': 'Service, model, SAP connection and security settings.',
    'health.ready': 'Production ready', 'health.blockers': 'Production blockers',
    'health.chain': 'Audit chain', 'health.valid': 'valid', 'health.broken': 'broken',
    'health.disabled': 'Disabled tools',

    'tel.note': 'Counters since the service started.',
    'audit.note': 'Who did what, and when. Records are chained; changing one later breaks the chain.', 'audit.count': 'Records',
    'logs.level': 'Level', 'logs.follow': 'Refresh every 5 seconds',
    'logs.masked': 'Personal data is hidden', 'logs.unmasked': 'Personal data is not hidden',

    'mcp.note': 'Connection details for using CertaOps from Claude Desktop, VS Code or Cursor.',
    'mcp.test': 'Test connection', 'mcp.testing': 'Testing',
    'mcp.copy': 'Copy client config',
    'mcp.ready': 'MCP server is ready', 'mcp.missing': 'MCP package is not installed',
    'mcp.channel': 'Separate from this screen',
    'mcp.channelNote': 'This interface uses the HTTP API. MCP is a separate connection for external applications. The setting below is for local (stdio) use; multi-user HTTP setup is described in docs/MCP.md.',
    'mcp.safe': 'Read-only', 'mcp.write': 'Write tools are exposed',
    'mcp.safeNote': 'The connection test sends no request to SAP.',
    'mcp.identity': 'MCP identity', 'mcp.sap': 'SAP target', 'mcp.security': 'Security',
    'mcp.tools': 'Exposed tools', 'mcp.config': 'Client configuration',
    'mcp.notes': 'Boundaries', 'mcp.probe': 'Latest connection test',
    'mcp.probeOk': 'The connection works',
    'mcp.noSecrets': 'This configuration contains no password, API key or OAuth secret.',

    'gate.h': 'Ask your SAP records',
    'gate.show': 'Show',
    'gate.hide': 'Hide',
    'mode.simX': 'The records you see are sample data; you are not connected to your real SAP system.',
    'mode.lockX': 'Only reading and drafts are open; nothing is written to SAP.',
    'mode.openX': 'Approved requests are written to SAP.',
    'nav.g.watch': 'Monitoring',
    'nav.g.manage': 'Administration',
    'ui.menu': 'Menu',
    'ui.back': 'Back',
    'ui.stop': 'Stop',
    'ui.theme.auto': 'Theme: system',
    'ui.theme.light': 'Theme: light',
    'ui.theme.dark': 'Theme: dark',
    'ui.tech': 'Technical details',
    'ui.stopped': 'Stopped. An operation that already started on the server may still be running.',
    'cfg.lead': 'Changes made here are written to the audit trail. Risky ones wait for a second person to approve.',
    'entry.label': 'Your question',
    'entry.deep': 'In-depth investigation',
    'entry.deepHint': 'Separate specialists read several areas and check figures against the records. This can take a few minutes.',
    'work.chat': 'Reading SAP records',
    'work.deep': 'Specialists are examining SAP records',
    'v.done': 'Done',
    'src.none': 'No SAP record was read for this answer.',
    'src.rows': 'records',
    'inv.unv': 'unverified',
    'inv.check': 'Figure check',
    'inv.checkS': '{k} of {n} statements found in the records',
    'inv.checkNone': 'No figures or documents to check',
    'inv.note': 'Document numbers, dates and amounts in the answer are looked up in the records that were read. Finding a value does not prove the sentence interprets it correctly.',
    'inv.sup': 'Found in the records',
    'inv.uns': 'Not found in the records',
    'inv.fromQ': 'Only present in your question',
    'inv.reviewX': 'Parts of this answer are incomplete or could not be confirmed against the records. Check the sources before using it.',
    'inv.tools': 'Sources read',
    'inv.task': 'Task',
    'inv.busy': 'You already have an investigation running. Wait for it to finish and try again.',
    'm.time': 'Duration',
    'm.model': 'Model',
    'm.tokens': 'Tokens (in / out)',
    'm.calls': 'Model calls',
    'm.id': 'Tracking number',
    'm.areas': 'Areas',
    's.gates': 'Checks it went through',
    'tools.note': 'What the assistant can do with your permissions. Write operations also need approval.',
    'tools.area': 'Area',
    'tools.code': 'Tool code',
    'tools.class': 'Data class',
    'health.runtime': 'Runtime',
    'tel.limits': 'Limits',
    'logs.note': 'Server records for investigating technical problems.'
  }
};

var LANG = 'tr';
function t(k) {
  var d = I18N[LANG] || I18N.tr;
  return d[k] !== undefined ? d[k] : (I18N.tr[k] !== undefined ? I18N.tr[k] : k);
}

/* Alan adı sözlüğü — bilinmeyen anahtar okunur hale getirilir, uydurulmaz. */
var FIELD = {
  tr: {
    next_step: 'Sonraki adım', approval_instruction: 'Onay talimatı',
    materials: 'Malzemeler', shortages: 'Eksikler', orders: 'Siparişler',
    candidates: 'Adaylar', insights: 'Değerlendirme', assumptions: 'Varsayımlar',
    wbs_elements: 'WBS kalemleri', chain: 'Belge zinciri', stages: 'Aşamalar',
    items: 'Kalemler', sources: 'Tedarik kaynakları', open_orders: 'Açık siparişler',
    service_manifest: 'Servis listesi', probe: 'Sonda sonucu', by_project: 'Projeye göre',
    timeline: 'Zaman çizelgesi', steps: 'Adımlar', invoices: 'Faturalar',
    results: 'Sonuçlar', entries: 'Kayıtlar', by_tool: 'Tool bazında',
    by_outcome: 'Sonuca göre', verification: 'Doğrulama', retention_policy: 'Saklama politikası',
    best_tco_vendor: 'En iyi TCO tedarikçisi', best_tco_vendor_name: 'En iyi TCO tedarikçi adı',
    savings_vs_worst: 'En kötüye göre kazanç', delay_cost_per_day: 'Günlük gecikme maliyeti',
    matched: 'Eşleşti', checked_fields: 'Kontrol edilen alanlar', tolerance: 'Tolerans',
    task_id: 'Görev', assigned_to: 'Atanan', due: 'Termin',
    contract_ok: 'Kontrat uygun', fields_checked: 'Kontrol edilen alan', missing: 'Eksik',
    started_at: 'Başlangıç', completed_at: 'Bitiş', host: 'Sunucu', auth: 'Kimlik doğrulama',
    principal_propagation: 'Principal propagation', sap_attribution: 'SAP atıfı',
    calls: 'Çağrı', errors: 'Hata', p95_ms: 'p95 (ms)', cache_hits: 'Önbellek isabeti',
    sap_calls: 'SAP çağrısı', dlp_findings: 'DLP bulgusu', tool_invocations: 'Tool çağrısı',
    policy_denials: 'Policy reddi', turns: 'Tur', input_tokens: 'Girdi token',
    output_tokens: 'Çıktı token', abandoned_tool_threads: 'Asılı tool thread',
    material_id: 'Malzeme', vendor_id: 'Tedarikçi', vendor_name: 'Tedarikçi adı',
    po_id: 'Sipariş', requisition_id: 'Talep', invoice_id: 'Fatura',
    document_id: 'Belge', draft_id: 'Taslak', wbs_element: 'WBS',
    description: 'Açıklama', plant: 'Tesis', currency: 'Para birimi',
    quantity: 'Miktar', unit: 'Birim', status: 'Durum', risk: 'Risk',
    unrestricted: 'Serbest stok', reserved: 'Rezerve', unreserved: 'Rezervesiz',
    quality_inspection: 'Kalite kontrol', blocked: 'Bloke', on_order: 'Siparişte',
    safety_stock: 'Emniyet stoğu', below_safety_stock: 'Emniyet altında',
    shortfall: 'Eksik', required: 'Gereken', delivered: 'Teslim', open_qty: 'Açık miktar',
    net_price: 'Birim fiyat', unit_price: 'Birim fiyat', price: 'Fiyat',
    base_cost: 'Temel maliyet', total_cost_of_ownership: 'Toplam sahip olma maliyeti',
    logistics_and_duty: 'Lojistik + gümrük', quality_cost: 'Kalite maliyeti',
    delay_risk_cost: 'Gecikme riski', financing_benefit: 'Finansman kazancı',
    total_value: 'Toplam tutar', open_value: 'Açık tutar', net_value: 'Net tutar',
    total_open_value: 'Toplam açık tutar', delayed_open_value: 'Geciken tutar',
    approval_threshold: 'Onay eşiği', item_count: 'Kalem', order_count: 'Sipariş',
    lead_time_days: 'Tedarik süresi', best_lead_time_days: 'En iyi tedarik süresi',
    planned_delivery_days: 'Planlı teslim', delay_days: 'Gecikme', overdue_days: 'Vadesi geçen',
    late_by_days: 'Geç kalma', horizon_days: 'Ufuk',
    requested_delivery: 'Talep edilen teslim', confirmed_delivery: 'Teyitli teslim',
    earliest_available: 'En erken', required_date: 'İhtiyaç tarihi', eta: 'Tahmini varış',
    as_of: 'Tarih', checked_on: 'Kontrol tarihi', read_at: 'Okuma zamanı',
    risk_flags: 'Risk işaretleri', warnings: 'Uyarılar', certifications: 'Sertifikalar',
    feasible: 'Uygulanabilir', meets_required_date: 'Termin tutuyor',
    on_time_delivery_pct: 'Zamanında teslim', quality_ppm: 'Kalite (ppm)',
    vendor_score: 'Tedarikçi skoru', tco_vs_price_delta_pct: 'TCO / fiyat farkı',
    incoterms: 'Teslim şekli', payment_terms: 'Ödeme koşulu', min_order_qty: 'Min. sipariş',
    completion_pct: 'Tamamlanma', plan: 'Plan', actual: 'Fiili', commitment: 'Taahhüt',
    remaining_budget: 'Kalan bütçe', eac: 'EAC', etc: 'ETC', cpi: 'CPI',
    forecast_variance: 'Tahmin sapması', forecast_variance_pct: 'Tahmin sapması',
    total_plan: 'Toplam plan', total_actual: 'Toplam fiili', total_commitment: 'Toplam taahhüt',
    total_eac: 'Toplam EAC', delayed_share_pct: 'Geciken pay',
    shortage_count: 'Eksik sayısı', blocked_count: 'Bloke sayısı', overdue_count: 'Geciken',
    invoice_count: 'Fatura sayısı', wbs_count: 'WBS sayısı', result_count: 'Sonuç',
    source_count: 'Kaynak sayısı', open_order_count: 'Açık sipariş',
    single_source: 'Tek kaynak', used_in_projects: 'Kullanıldığı projeler',
    material_group: 'Malzeme grubu', procurement_type: 'Tedarik tipi',
    mrp_controller: 'MRP sorumlusu', abc: 'ABC sınıfı', weight_kg: 'Ağırlık (kg)',
    price_source: 'Fiyat kaynağı', base_unit: 'Temel birim',
    written_to_sap: 'SAP\'a yazıldı', write_status: 'Yazma durumu', verified: 'Doğrulandı',
    idempotency_key: 'Idempotency anahtarı', approval_id: 'Onay kimliği',
    payload_sha256: 'Payload SHA-256', denial_code: 'Red kodu', sap_code: 'SAP kodu',
    risk_tier: 'Risk basamağı', timeout_s: 'Süre sınırı (sn)', retryable: 'Tekrar denenebilir',
    submittable: 'Gönderilebilir', requires_human_approval: 'İnsan onayı gerekli',
    business_object_id: 'İş nesnesi', safe_to_retry: 'Tekrar güvenli',
    conclusion: 'Sonuç', pending_count: 'Bekleyen', chain_complete: 'Zincir tam',
    resolved_type: 'Çözülen tip', workflow_found: 'İş akışı bulundu',
    total_steps: 'Toplam adım', completed_steps: 'Tamamlanan', pending_steps: 'Bekleyen',
    final_decision: 'Nihai karar', has_shortage: 'Eksik var',
    supply_total: 'Toplam arz', demand_total: 'Toplam talep', net_position: 'Net pozisyon',
    shortage_date: 'İlk eksik tarihi', max_shortage_qty: 'En büyük eksik',
    critical_item: 'Kritik kalem', critical_path_item: 'Kritik yol kalemi',
    backend: 'Backend', system_alias: 'Sistem', source_api: 'Kaynak servis',
    source_system: 'Kaynak sistem', version: 'Sürüm', alias: 'Alias', odata: 'OData servisi',
    purpose: 'Amaç', linked_by: 'Bağ alanı', predecessor: 'Önceki belge', item_no: 'Kalem no',
    stage: 'Aşama', type: 'Tip', date: 'Tarih', amount: 'Tutar', country: 'Ülke',
    class_name: 'Sınıf', characteristics: 'Karakteristikler', note: 'Not',
    po_count: 'Sipariş sayısı', delayed_value: 'Geciken tutar', open_order_count2: '',
    mrp_element: 'MRP öğesi', gap: 'Fark', available_qty: 'Mevcut', required_qty: 'Gereken',
    processor_name: 'İşleyen', requested_by: 'Talep eden', payment_block: 'Ödeme blokesi',
    block_count: 'Bloke sayısı', block_reasons: 'Bloke nedenleri', method_note: 'Yöntem notu',
    basis: 'Dayanak', not_found: 'Bulunamayan', recommendation: 'Öneri',
    interpretation: 'Yorum', suggestion: 'Öneri', hint: 'İpucu', caution: 'Dikkat',
    contract_gaps: 'Kontrat farkları', unsupported_capabilities: 'Desteklenmeyen yetenekler',
    backend_capabilities: 'Backend yetenekleri', preferred_order: 'Tercih sırası',
    service_manifest: 'Servis listesi', detail_hint: 'Detay ipucu', probe: 'Sonda',
    connection: 'Bağlantı', received_status: 'Alınan durum', sap_record: 'SAP kaydı',
    created_files: 'Üretilen dosyalar', source_references: 'Kaynak referansları',
    requested_count: 'İstenen kayıt',
    evaluated_count: 'Değerlendirilen kayıt',
    material_ids: 'Malzemeler',
    mode: 'Çalışma şekli',
    app_env: 'Ortam',
    auth_mode: 'Kimlik doğrulama',
    session_backend: 'Oturum deposu',
    approval_gateway: 'Onay yöntemi',
    dry_run: 'Deneme modu (yazmaz)',
    registered_tools: 'Araç sayısı',
    domains: 'Alan sayısı',
    architecture: 'Mimari',
    runtime_scope: 'Çalışma kapsamı',
    runtime_count: 'Çalışma ortamı sayısı',
    subject: 'Kullanıcı',
    roles: 'Roller',
    read_only: 'Yalnızca okuma',
    mcp_write_flag: 'Yazma ayarı',
    write_tools_exposed: 'Yazma araçları açık',
    secrets_in_response: 'Yanıtta sır var',
    probe_forces_read_only: 'Test yalnızca okur',
    recorded_at: 'Kayıt zamanı',
    event: 'Olay',
    outcome: 'Sonuç',
    actor: 'Kullanıcı',
    detail: 'Ayrıntı',
    channel: 'Kanal',
    seq: 'Sıra',
    entry_hash: 'Kayıt özeti',
    prev_hash: 'Önceki kaydın özeti',
    execution_id: 'İşlem numarası',
    correlation_id: 'İzleme numarası',
    overdue_supply: 'Tarihi geçmiş arz',
  },
  en: {
    next_step: 'Next step', approval_instruction: 'Approval instruction',
    materials: 'Materials', shortages: 'Shortages', orders: 'Orders',
    candidates: 'Candidates', insights: 'Assessment', assumptions: 'Assumptions',
    wbs_elements: 'WBS elements', chain: 'Document chain', stages: 'Stages',
    items: 'Items', sources: 'Supply sources', open_orders: 'Open orders',
    service_manifest: 'Service manifest', probe: 'Probe result', by_project: 'By project',
    timeline: 'Timeline', steps: 'Steps', invoices: 'Invoices',
    results: 'Results', entries: 'Entries', by_tool: 'By tool',
    by_outcome: 'By outcome', verification: 'Verification', retention_policy: 'Retention policy',
    best_tco_vendor: 'Best TCO vendor', best_tco_vendor_name: 'Best TCO vendor name',
    savings_vs_worst: 'Savings vs worst', delay_cost_per_day: 'Delay cost per day',
    matched: 'Matched', checked_fields: 'Checked fields', tolerance: 'Tolerance',
    task_id: 'Task', assigned_to: 'Assigned to', due: 'Due',
    contract_ok: 'Contract ok', fields_checked: 'Fields checked', missing: 'Missing',
    started_at: 'Started', completed_at: 'Completed', host: 'Host', auth: 'Auth',
    principal_propagation: 'Principal propagation', sap_attribution: 'SAP attribution',
    calls: 'Calls', errors: 'Errors', p95_ms: 'p95 (ms)', cache_hits: 'Cache hits',
    sap_calls: 'SAP calls', dlp_findings: 'DLP findings', tool_invocations: 'Tool calls',
    policy_denials: 'Policy denials', turns: 'Turns', input_tokens: 'Input tokens',
    output_tokens: 'Output tokens', abandoned_tool_threads: 'Abandoned tool threads',
    material_id: 'Material', vendor_id: 'Vendor', vendor_name: 'Vendor name',
    po_id: 'Purchase order', requisition_id: 'Requisition', invoice_id: 'Invoice',
    document_id: 'Document', draft_id: 'Draft', wbs_element: 'WBS',
    description: 'Description', plant: 'Plant', currency: 'Currency',
    quantity: 'Quantity', unit: 'Unit', status: 'Status', risk: 'Risk',
    unrestricted: 'Unrestricted', reserved: 'Reserved', unreserved: 'Unreserved',
    quality_inspection: 'Quality inspection', blocked: 'Blocked', on_order: 'On order',
    safety_stock: 'Safety stock', below_safety_stock: 'Below safety stock',
    shortfall: 'Shortfall', required: 'Required', delivered: 'Delivered', open_qty: 'Open qty',
    net_price: 'Unit price', unit_price: 'Unit price', price: 'Price',
    base_cost: 'Base cost', total_cost_of_ownership: 'Total cost of ownership',
    logistics_and_duty: 'Logistics + duty', quality_cost: 'Quality cost',
    delay_risk_cost: 'Delay risk cost', financing_benefit: 'Financing benefit',
    total_value: 'Total value', open_value: 'Open value', net_value: 'Net value',
    total_open_value: 'Total open value', delayed_open_value: 'Delayed value',
    approval_threshold: 'Approval threshold', item_count: 'Items', order_count: 'Orders',
    lead_time_days: 'Lead time', best_lead_time_days: 'Best lead time',
    planned_delivery_days: 'Planned delivery', delay_days: 'Delay', overdue_days: 'Overdue',
    late_by_days: 'Late by', horizon_days: 'Horizon',
    requested_delivery: 'Requested delivery', confirmed_delivery: 'Confirmed delivery',
    earliest_available: 'Earliest', required_date: 'Required date', eta: 'ETA',
    as_of: 'As of', checked_on: 'Checked on', read_at: 'Read at',
    risk_flags: 'Risk flags', warnings: 'Warnings', certifications: 'Certifications',
    feasible: 'Feasible', meets_required_date: 'Meets required date',
    on_time_delivery_pct: 'On-time delivery', quality_ppm: 'Quality (ppm)',
    vendor_score: 'Vendor score', tco_vs_price_delta_pct: 'TCO vs price',
    incoterms: 'Incoterms', payment_terms: 'Payment terms', min_order_qty: 'Min order qty',
    completion_pct: 'Completion', plan: 'Plan', actual: 'Actual', commitment: 'Commitment',
    remaining_budget: 'Remaining budget', eac: 'EAC', etc: 'ETC', cpi: 'CPI',
    forecast_variance: 'Forecast variance', forecast_variance_pct: 'Forecast variance',
    total_plan: 'Total plan', total_actual: 'Total actual', total_commitment: 'Total commitment',
    total_eac: 'Total EAC', delayed_share_pct: 'Delayed share',
    shortage_count: 'Shortages', blocked_count: 'Blocked', overdue_count: 'Overdue',
    invoice_count: 'Invoices', wbs_count: 'WBS elements', result_count: 'Results',
    source_count: 'Sources', open_order_count: 'Open orders',
    single_source: 'Single source', used_in_projects: 'Used in projects',
    material_group: 'Material group', procurement_type: 'Procurement type',
    mrp_controller: 'MRP controller', abc: 'ABC class', weight_kg: 'Weight (kg)',
    price_source: 'Price source', base_unit: 'Base unit',
    written_to_sap: 'Written to SAP', write_status: 'Write status', verified: 'Verified',
    idempotency_key: 'Idempotency key', approval_id: 'Approval id',
    payload_sha256: 'Payload SHA-256', denial_code: 'Denial code', sap_code: 'SAP code',
    risk_tier: 'Risk tier', timeout_s: 'Timeout (s)', retryable: 'Retryable',
    submittable: 'Submittable', requires_human_approval: 'Human approval required',
    business_object_id: 'Business object', safe_to_retry: 'Safe to retry',
    conclusion: 'Conclusion', pending_count: 'Pending', chain_complete: 'Chain complete',
    resolved_type: 'Resolved type', workflow_found: 'Workflow found',
    total_steps: 'Total steps', completed_steps: 'Completed', pending_steps: 'Pending',
    final_decision: 'Final decision', has_shortage: 'Has shortage',
    supply_total: 'Total supply', demand_total: 'Total demand', net_position: 'Net position',
    shortage_date: 'First shortage', max_shortage_qty: 'Max shortage',
    critical_item: 'Critical item', critical_path_item: 'Critical path item',
    backend: 'Backend', system_alias: 'System', source_api: 'Source service',
    source_system: 'Source system', version: 'Version', alias: 'Alias', odata: 'OData service',
    purpose: 'Purpose', linked_by: 'Linked by', predecessor: 'Predecessor', item_no: 'Item no',
    stage: 'Stage', type: 'Type', date: 'Date', amount: 'Amount', country: 'Country',
    class_name: 'Class', characteristics: 'Characteristics', note: 'Note',
    po_count: 'PO count', delayed_value: 'Delayed value',
    mrp_element: 'MRP element', gap: 'Gap', available_qty: 'Available', required_qty: 'Required',
    processor_name: 'Processor', requested_by: 'Requested by', payment_block: 'Payment block',
    block_count: 'Block count', block_reasons: 'Block reasons', method_note: 'Method note',
    basis: 'Basis', not_found: 'Not found', recommendation: 'Recommendation',
    interpretation: 'Interpretation', suggestion: 'Suggestion', hint: 'Hint', caution: 'Caution',
    contract_gaps: 'Contract gaps', unsupported_capabilities: 'Unsupported capabilities',
    backend_capabilities: 'Backend capabilities', preferred_order: 'Preferred order',
    service_manifest: 'Service manifest', detail_hint: 'Detail hint', probe: 'Probe',
    connection: 'Connection', received_status: 'Received status', sap_record: 'SAP record',
    created_files: 'Created files', source_references: 'Source references',
    material_ids: 'Materials',
    dry_run: 'Dry run (no writes)',
    recorded_at: 'Recorded',
    prev_hash: 'Previous hash',
    correlation_id: 'Tracking number',
  }
};

function label(key) {
  var table = FIELD[LANG] || FIELD.tr;
  if (table[key]) return table[key];
  if (FIELD.tr[key] && LANG === 'tr') return FIELD.tr[key];
  // Bilinmeyen anahtar: okunur hale getirilir, anlamı uydurulmaz.
  return String(key).replace(/_/g, ' ').replace(/^./, function (c) { return c.toUpperCase(); });
}

/* Araç kodu değil, işin adı. Haritada olmayan araç okunur hale getirilir. */
var TOOL_NAME = {
  tr: {
    sap_connection_health: 'SAP bağlantısı', sap_explain_authorization_failure: 'SAP yetki hatası',
    sap_material_360: 'Malzeme özeti', sap_search_materials: 'Malzeme araması',
    sap_invoice_block_explain: 'Fatura blokaj nedeni', sap_supplier_invoice_status: 'Tedarikçi faturaları',
    sap_document_flow: 'Belge akışı', sap_purchase_order_360: 'Sipariş özeti',
    sap_mrp_shortage_explain: 'Eksik malzemenin kaynağı', sap_stock_overview: 'Stok durumu',
    get_evidence: 'Saklanan kayıt', sap_discover_capabilities: 'SAP servisleri',
    sap_get_execution_audit: 'İşlem geçmişi', sap_list_domains: 'Çalışma alanları',
    sap_reconcile_execution: 'Yazma sonucunun kontrolü', sap_compare_vendors: 'Tedarikçi karşılaştırması',
    sap_supplier_score_360: 'Tedarikçi puanı', sap_track_purchase_orders: 'Açık siparişler',
    sap_pr_prepare: 'Satınalma talebi taslağı', sap_pr_submit: 'Satınalma talebini SAP\'a yazma',
    sap_generate_report: 'Rapor dosyası'
  },
  en: {
    sap_connection_health: 'SAP connection', sap_explain_authorization_failure: 'SAP permission error',
    sap_material_360: 'Material summary', sap_search_materials: 'Material search',
    sap_invoice_block_explain: 'Invoice block reason', sap_supplier_invoice_status: 'Supplier invoices',
    sap_document_flow: 'Document flow', sap_purchase_order_360: 'Order summary',
    sap_mrp_shortage_explain: 'Source of a shortage', sap_stock_overview: 'Stock position',
    get_evidence: 'Stored record', sap_discover_capabilities: 'SAP services',
    sap_get_execution_audit: 'Execution history', sap_list_domains: 'Work areas',
    sap_reconcile_execution: 'Write outcome check', sap_compare_vendors: 'Supplier comparison',
    sap_supplier_score_360: 'Supplier score', sap_track_purchase_orders: 'Open orders',
    sap_pr_prepare: 'Purchase requisition draft', sap_pr_submit: 'Write requisition to SAP',
    sap_generate_report: 'Report file'
  }
};
var TOOL_DESC = {
  tr: {
    sap_connection_health: 'SAP\'a ulaşılıp ulaşılamadığını ve gecikmeyi kontrol eder.',
    sap_explain_authorization_failure: 'SAP\'ın verdiği yetki hatasını eksik rol ve yetkiyle açıklar.',
    sap_material_360: 'Bir malzemenin ana verisini, planlama bilgilerini ve fiyatını tek yerde gösterir.',
    sap_search_materials: 'Malzemeyi adıyla, grubuyla veya numarasıyla bulur.',
    sap_invoice_block_explain: 'Faturanın neden bloke olduğunu kalem bazında fiyat ve miktar farkıyla açıklar.',
    sap_supplier_invoice_status: 'Faturanın kayıtlı, bloke veya ödenmiş olduğunu gösterir.',
    sap_document_flow: 'Talep, sipariş, mal girişi ve faturayı tek zincirde gösterir.',
    sap_purchase_order_360: 'Bir siparişin kalemlerini, teslimatlarını ve faturalarını gösterir.',
    sap_mrp_shortage_explain: 'Eksiğin hangi talep veya gecikmeden doğduğunu gösterir.',
    sap_stock_overview: 'Serbest, rezerve ve yoldaki stoğu emniyet stoğuyla karşılaştırır.',
    get_evidence: 'Yanıta sığmayan sonucun tamamını getirir.',
    sap_discover_capabilities: 'Bağlı SAP sisteminde hangi servislerin açık olduğunu gösterir.',
    sap_get_execution_audit: 'Bir işlemin onayını, SAP çağrısını ve doğrulamasını gösterir.',
    sap_list_domains: 'Asistanın hangi SAP alanlarını kapsadığını listeler.',
    sap_reconcile_execution: 'Yarım kalan bir yazmanın SAP\'ta oluşup oluşmadığını kontrol eder.',
    sap_compare_vendors: 'Tedarikçileri fiyat, lojistik, kalite ve gecikme dahil toplam maliyetle karşılaştırır.',
    sap_supplier_score_360: 'Tedarikçinin fiyat, teslimat ve kalite performansını gösterir.',
    sap_track_purchase_orders: 'Açık siparişleri ve teslimat gecikmelerini listeler.',
    sap_pr_prepare: 'Talebi fiyatlandırıp kontrol eder. SAP\'a yazmaz.',
    sap_pr_submit: 'Onaylanmış talebi SAP\'ta oluşturur.',
    sap_generate_report: 'Sonuçları kaynaklarıyla Excel veya Markdown dosyasına aktarır.'
  },
  en: {
    sap_connection_health: 'Checks whether SAP can be reached and how fast it responds.',
    sap_explain_authorization_failure: 'Explains an SAP permission error by the missing role or authorization.',
    sap_material_360: 'Shows master data, planning data and price of one material.',
    sap_search_materials: 'Finds a material by name, group or number.',
    sap_invoice_block_explain: 'Explains per item which price or quantity difference blocked an invoice.',
    sap_supplier_invoice_status: 'Shows whether an invoice is posted, blocked or paid.',
    sap_document_flow: 'Shows requisition, order, goods receipt and invoice as one chain.',
    sap_purchase_order_360: 'Shows the items, deliveries and invoices of one order.',
    sap_mrp_shortage_explain: 'Shows which demand or delay causes a shortage.',
    sap_stock_overview: 'Compares free, reserved and incoming stock with the safety stock.',
    get_evidence: 'Fetches the full version of a shortened result.',
    sap_discover_capabilities: 'Shows which services are active in the connected SAP system.',
    sap_get_execution_audit: 'Shows approval, SAP call and verification of an operation.',
    sap_list_domains: 'Lists the SAP areas the assistant covers.',
    sap_reconcile_execution: 'Checks whether an interrupted write was created in SAP.',
    sap_compare_vendors: 'Compares suppliers by total cost, including logistics, quality and delay.',
    sap_supplier_score_360: 'Shows price, delivery and quality performance of a supplier.',
    sap_track_purchase_orders: 'Lists open orders and delivery delays.',
    sap_pr_prepare: 'Prices and checks a requisition. Writes nothing to SAP.',
    sap_pr_submit: 'Creates an approved requisition in SAP.',
    sap_generate_report: 'Exports results with their sources to Excel or Markdown.'
  }
};
var AREA = {
  tr: { diagnostics: 'Bağlantı', master_data: 'Malzeme', p2p_finance: 'Fatura', p2p_flow: 'Belge akışı',
        planning: 'Planlama', platform: 'Platform', procurement_read: 'Satınalma', procurement_write: 'Talep oluşturma',
        reporting: 'Raporlama', finance: 'Finans', supply_chain: 'Tedarik zinciri' },
  en: { diagnostics: 'Connection', master_data: 'Materials', p2p_finance: 'Invoices', p2p_flow: 'Document flow',
        planning: 'Planning', platform: 'Platform', procurement_read: 'Purchasing', procurement_write: 'Requisitions',
        reporting: 'Reporting', finance: 'Finance', supply_chain: 'Supply chain' }
};
function readable(code) {
  return String(code).replace(/^sap_/, '').replace(/_/g, ' ')
    .replace(/^./, function (c) { return c.toUpperCase(); });
}
function toolName(code) { return TOOL_NAME[LANG][code] || readable(code); }
function areaName(code) { return AREA[LANG][code] || readable(code); }

/* ==========================================================================
   2. DOM
   Metin daima textContent üzerinden girer.
   ========================================================================== */
function $(s) { return document.querySelector(s); }
function $$(s) { return Array.prototype.slice.call(document.querySelectorAll(s)); }
function el(tag, cls, text) {
  var n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = String(text);
  return n;
}
function add(parent) {
  for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
  return parent;
}
function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }
function frag() { return document.createDocumentFragment(); }

function toast(msg) {
  var box = $('#toasts'), n = el('div', 'toast', msg);
  box.appendChild(n);
  setTimeout(function () { if (n.parentNode) n.parentNode.removeChild(n); }, 2400);
}
function copy(text) {
  var ok = function () { toast(t('ui.copied')); }, no = function () { toast(t('ui.copyFail')); };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(ok, no); return;
  }
  var ta = el('textarea'); ta.value = text; ta.className = 'sr-only';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy') ? ok() : no(); } catch (e) { no(); }
  document.body.removeChild(ta);
}

/* ==========================================================================
   3. DEĞER SINIFLANDIRMASI  —  render kararlarının tek kaynağı

   Buradaki iş, tool sonuçlarının GERÇEK şekillerinden çıkarıldı:
   `by_project` gibi anahtarı bilinmeyen sözlük haritaları, `risk_flags` gibi
   satır içi diziler, `meets_required_date` gibi üç durumlu boolean'lar,
   `error` gibi bazen metin bazen sözlük olan alanlar, `sap_record` gibi
   tamamen serbest gövdeler.
   ========================================================================== */
var RE = {
  money: /(^|_)(value|cost|price|amount|budget|savings|benefit|threshold|plan|actual|commitment|eac|etc|gross|revenue)($|_)/,
  percent: /(_pct|_percent|_percentage|_share)$/,
  days: /_days$/,
  qty: /(qty|quantity|^delivered$|^required$|^shortfall$|^unrestricted$|^reserved$|^unreserved$|^on_order$|^safety_stock$|^quality_inspection$|^blocked$|stock)/,
  count: /(_count$|^count$|^total_steps$|^completed_steps$|^pending_steps$|_ppm$)/,
  ratio: /(^cpi$|score$)/,
  date: /(_date$|^date$|^eta$|^as_of$|^checked_on$|^read_at$|_at$|^at$|_delivery$|^earliest_available$|^expires|^shortage_date$|^due$)/,
  ident: /(_id$|^id$|^etag$|_sha256$|_key$|^wbs_element$|correlation|^alias$|^odata$|^payload_sha256$)/,
  name: /(^name$|_name$|^description$|^purpose$|^title$)/,
  statusish: /(^status$|^risk$|^state$|^outcome$|^verdict$|_flags$|^feasible$|^blocked$|^warnings$)/
};

function isObj(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }

/**
 * Payload'in para birimi. Ust seviyede yoksa satirlardan cikarilir:
 * `compare_vendors` para birimini yalniz aday satirlarinda tasir, ama
 * `recommendation.savings_vs_worst` de o para biriminde bir tutardir.
 */
function guessCurrency(p) {
  if (!isObj(p)) return '';
  if (typeof p.currency === 'string' && p.currency) return p.currency;
  var keys = Object.keys(p);
  for (var i = 0; i < keys.length; i++) {
    var v = p[keys[i]];
    if (Array.isArray(v)) {
      for (var j = 0; j < v.length; j++) {
        if (isObj(v[j]) && typeof v[j].currency === 'string' && v[j].currency) return v[j].currency;
      }
    } else if (isObj(v) && typeof v.currency === 'string' && v.currency) {
      return v.currency;
    }
  }
  return '';
}
function isEmptyish(v) { return v === null || v === undefined || v === ''; }

/** Bir dizinin bütün elemanları düz sözlük mü? (tablo adayı) */
function allObjects(a) {
  return Array.isArray(a) && a.length > 0 && a.every(isObj);
}
/** Bütün elemanlar skaler mi? (rozet listesi adayı) */
function allScalars(a) {
  return Array.isArray(a) && a.every(function (x) { return x === null || typeof x !== 'object'; });
}
/** Sözlüğün bütün değerleri skaler mi? (tanım ızgarası) */
function objAllScalar(o) {
  return Object.keys(o).every(function (k) {
    return o[k] === null || typeof o[k] !== 'object';
  });
}
/** Sözlüğün bütün değerleri sözlük mü? (anahtarlı harita tablosu: by_project) */
function objAllObjects(o) {
  var keys = Object.keys(o);
  return keys.length > 0 && keys.every(function (k) { return isObj(o[k]); });
}
/** Sözlüğün bütün değerleri boolean mı? (yetenek listesi: backend_capabilities) */
function objAllBool(o) {
  var keys = Object.keys(o);
  return keys.length > 1 && keys.every(function (k) { return typeof o[k] === 'boolean'; });
}

/**
 * Bir alanın nasıl çizileceğine karar verir.
 * Önce DEĞERİN tipine, sonra anahtar adına bakar — anahtar adı tek başına
 * güvenilmez (`earliest_available` bir tarih olabilir de "stokta" olabilir de).
 */
function kindOf(key, v) {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'boolean') return 'bool';

  if (typeof v === 'number') {
    if (!isFinite(v)) return 'text';
    if (RE.percent.test(key)) return 'percent';
    if (RE.days.test(key)) return 'days';
    if (RE.money.test(key)) return 'money';
    if (RE.ratio.test(key)) return 'ratio';
    if (RE.count.test(key)) return 'count';
    if (RE.qty.test(key)) return 'qty';
    return Number.isInteger(v) ? 'count' : 'ratio';
  }

  if (typeof v === 'string') {
    if (v === '') return 'null';
    // Tarih ANCAK gerçekten ayrıştırılabiliyorsa tarihtir.
    if (RE.date.test(key) && /^\d{4}-\d{2}-\d{2}/.test(v)) return 'date';
    if (RE.ident.test(key)) return 'ident';
    if (v.length > 90) return 'longtext';
    return 'text';
  }

  if (Array.isArray(v)) {
    if (v.length === 0) return 'emptylist';
    if (allObjects(v)) return 'rows';
    if (allScalars(v)) return 'flags';
    return 'mixedlist';
  }

  if (isObj(v)) {
    if (Object.keys(v).length === 0) return 'null';
    if (objAllBool(v)) return 'caps';
    if (objAllObjects(v)) return 'map';
    if (objAllScalar(v)) return 'flat';
    return 'deep';
  }
  return 'text';
}

/* --- Sayı biçimlendirme --------------------------------------------------- */
function locale() { return LANG === 'tr' ? 'tr-TR' : 'en-US'; }

function num(v, min, max) {
  if (typeof v !== 'number' || !isFinite(v)) return String(v);
  try {
    return v.toLocaleString(locale(), {
      minimumFractionDigits: min === undefined ? 0 : min,
      maximumFractionDigits: max === undefined ? (Number.isInteger(v) ? 0 : 2) : max
    });
  } catch (e) { return String(v); }
}

/**
 * Bir değerin görünen metni. `ctx.currency` satırın kendi para birimidir;
 * yoksa payload'ınki kullanılır — bir tablo satırı kendi para birimini
 * taşıyorsa üstteki asla onun yerine geçmez.
 */
function textOf(key, v, ctx) {
  ctx = ctx || {};
  var kind = ctx.kind || kindOf(key, v);
  var cur = ctx.currency || '';

  switch (kind) {
    case 'null': return '—';
    case 'bool': return v ? t('ui.yes') : t('ui.no');
    case 'money': return cur ? num(v, 0, 2) + ' ' + cur : num(v, 0, 2);
    case 'percent': return LANG === 'tr' ? '%' + num(v, 0, 2) : num(v, 0, 2) + '%';
    case 'days': return num(v, 0, 0) + ' ' + t('ui.days');
    case 'ratio': return num(v, 0, 3);
    case 'count': return num(v, 0, 0);
    case 'qty': return ctx.unit ? num(v, 0, 3) + ' ' + ctx.unit : num(v, 0, 3);
    case 'date': return fmtDate(v);
    case 'ident': return String(v);
    case 'flags': return v.join(', ');
    case 'emptylist': return '—';
    default: return String(v);
  }
}

function fmtDate(v) {
  var d = new Date(v);
  if (isNaN(d.getTime())) return String(v);
  var hasTime = /T\d{2}:/.test(String(v));
  try {
    return hasTime
      ? d.toLocaleString(locale(), { year: 'numeric', month: '2-digit', day: '2-digit',
                                     hour: '2-digit', minute: '2-digit', hour12: false })
      : d.toLocaleDateString(locale(), { year: 'numeric', month: '2-digit', day: '2-digit' });
  } catch (e) { return String(v); }
}
function fmtClock(v) {
  var d = new Date(v);
  if (isNaN(d.getTime())) return String(v || '');
  try { return d.toLocaleTimeString(locale(), { hour12: false }); } catch (e) { return String(v); }
}
function fmtAge(s) {
  var n = Number(s);
  if (!isFinite(n)) return String(s);
  if (n < 60) return Math.round(n) + ' s';
  if (n < 3600) return Math.round(n / 60) + ' min';
  return (n / 3600).toFixed(1) + ' h';
}

/** Bir sayının anlamlı olup olmadığına göre renk sınıfı. */
function toneFor(key, v) {
  if (typeof v === 'boolean') {
    if (/^(blocked|below_safety_stock|single_source|needs_review|payment_block)$/.test(key)) {
      return v ? 'review' : '';
    }
    if (/^(verified|feasible|submittable|safe_to_retry|chain_complete|workflow_found|meets_required_date)$/.test(key)) {
      return v ? 'ok' : 'review';
    }
    if (/^(has_shortage|requires_human_approval)$/.test(key)) return v ? 'review' : 'ok';
    return '';
  }
  if (typeof v === 'number') {
    if (/^(shortage_count|blocked_count|overdue_count|delay_days|overdue_days|late_by_days|shortfall|block_count)$/.test(key)) {
      return v > 0 ? 'review' : '';
    }
    if (/(_variance_pct|_variance)$/.test(key)) return v > 0 ? 'review' : '';
  }
  if (typeof v === 'string') {
    if (/^(kritik|critical|tükendi|blocked|bloke|asim riski)/i.test(v)) return 'deny';
    if (/^(yuksek|yüksek|high|orta|medium|izlemede|kritik)/i.test(v)) return 'review';
    if (/^(dusuk|düşük|low|yeterli|ok|plan dahilinde|stokta)/i.test(v)) return 'ok';
  }
  return '';
}

/* ==========================================================================
   4. ÇİZİCİLER
   ========================================================================== */
var MAX_DEPTH = 3;
var TABLE_ROWS = 25;
var COL_ORNEK = 250;   // sutun puanlamasi icin ornek buyuklugu
var TABLE_COLS = 9;
var FLAG_MAX = 6;

/* Metin tavanları — bir alanın uzunluğu SAP tarafından belirlenir ve
   sınırsızdır: SAP hata gövdesi başarısız alanın değerini yankılar ve o
   yol sonuç bütçesinden geçmez. Tavansız `textContent` doğrudan yerleşim
   maliyetine dönüşür (ölçüm: 2 MB tek alan = 205 ms layout, 633 ms duvar
   saati). Kırpılan metnin tamamı her zaman bir tık uzakta kalır. */
var METIN_TAVANI = 4000;    // gövdedeki düzyazı bloğu
var HUCRE_TAVANI = 300;     // tablo/ızgara hücresi
var OZET_TAVANI = 90;       // istasyon başlığındaki tek satırlık özet
var TITLE_TAVANI = 2000;    // title özniteliği (tarayıcı zaten kırpar)

/** Uzun metni tavana indirir; kırpılmışsa ikinci değer kaç karakter
    gizlendiğidir. Kırpma asla sessiz değildir — çağıran bunu gösterir. */
function kirp(s, tavan) {
  s = String(s);
  return s.length <= tavan ? [s, 0] : [s.slice(0, tavan), s.length - tavan];
}

/** Düzyazı bloğu. Metin tavanı aşıyorsa kırpılır ve tamamı için bir
    düğme konur; değerin kendisi kaybolmaz, yalnız DOM'a girmez. */
function proseNode(text, baslik) {
  var tam = String(text);
  var kesit = kirp(tam, METIN_TAVANI);
  var p = el('p', 'gloss', kesit[0]);
  if (!kesit[1]) return p;

  var kutu = el('div');
  p.appendChild(el('span', 'trunc-mark', '…'));
  var bar = el('div', 'trunc');
  bar.appendChild(el('span', null,
    t('ui.clipped').replace('{n}', num(kesit[1]))));
  var btn = el('button', 'btn', t('ui.full'));
  btn.type = 'button';
  btn.addEventListener('click', function () {
    openSheet(baslik || t('ui.full'), tam);
  });
  bar.appendChild(btn);
  add(kutu, p, bar);
  return kutu;
}

/** Tek bir değeri, tipine uygun bir DOM düğümü olarak döndürür. */
function valueNode(key, v, ctx, depth) {
  ctx = ctx || {}; depth = depth || 0;
  var kind = kindOf(key, v);

  if (kind === 'rows')  return tableOf(v, ctx);
  if (kind === 'map')   return mapTableOf(v, ctx);
  if (kind === 'caps')  return capsOf(v);
  if (kind === 'flags') return flagsOf(v, key);
  if (kind === 'mixedlist') return listOf(v);
  if (kind === 'flat')  return depth < MAX_DEPTH ? kvOf(v, ctx, depth + 1) : jsonOf(v);
  if (kind === 'deep')  return depth < MAX_DEPTH ? objectOf(v, ctx, depth + 1) : jsonOf(v);

  var span = el('span', null, textOf(key, v, { kind: kind, currency: ctx.currency, unit: ctx.unit }));
  var tone = toneFor(key, v);
  if (tone) span.className = 'cell-' + tone;
  if (kind === 'null') span.className = 'cell-null';
  return span;
}

/** Anahtar/değer ızgarası — bütün değerleri skaler olan sözlükler için. */
function kvOf(obj, ctx, depth) {
  ctx = ctx || {}; depth = depth || 0;
  var dl = el('dl', 'kv');
  var cur = ctx.currency || obj.currency || '';
  Object.keys(obj).forEach(function (k) {
    var v = obj[k];
    if (isEmptyish(v) && v !== 0 && v !== false) return;
    dl.appendChild(el('dt', null, label(k)));
    var kind = kindOf(k, v);
    var dd = el('dd');
    if (kind === 'longtext' || kind === 'text') {
      var kes = kirp(v, METIN_TAVANI);
      if (String(v).length > 40) dd.className = 'prose';
      dd.textContent = kes[0] + (kes[1] ? ' …' : '');
      if (kes[1]) dd.setAttribute('title', t('ui.clipped').replace('{n}', num(kes[1])));
    } else if (kind === 'null') {
      dd.className = 'null'; dd.textContent = '—';
      dd.setAttribute('title', t('ui.unset'));
    } else {
      dd.appendChild(valueNode(k, v, { currency: cur, unit: obj.unit }, depth));
      var tone = toneFor(k, v);
      if (tone) dd.classList.add('cell-' + tone);
    }
    dl.appendChild(dd);
  });
  return dl;
}

/** Karma sözlük — skalerler ızgaraya, yapılar kendi bölümüne. */
function objectOf(obj, ctx, depth) {
  ctx = ctx || {}; depth = depth || 0;
  var box = el('div', 'sec');
  var scalars = {}, structured = [];
  var cur = ctx.currency || obj.currency || '';

  Object.keys(obj).forEach(function (k) {
    var v = obj[k];
    if (isEmptyish(v) && v !== 0 && v !== false) return;
    var kind = kindOf(k, v);
    if (kind === 'rows' || kind === 'map' || kind === 'caps' || kind === 'deep' ||
        kind === 'flat' || kind === 'mixedlist' ||
        (kind === 'flags' && v.length > FLAG_MAX)) {
      structured.push([k, v, kind]);
    } else {
      scalars[k] = v;
    }
  });

  if (Object.keys(scalars).length) box.appendChild(kvOf(scalars, { currency: cur }, depth));
  structured.forEach(function (row) {
    var sec = el('div', 'sec');
    sec.appendChild(el('p', 'lbl', label(row[0])));
    sec.appendChild(valueNode(row[0], row[1], { currency: cur }, depth));
    box.appendChild(sec);
  });
  return box;
}

/** Skaler dizi → rozet listesi. Uzunsa kırpılır, tamamı title'da. */
function flagsOf(arr, key) {
  var box = el('div', 'flags');
  var tone = /risk_flags|warnings|alerts|block_reasons|data_gaps|contract_gaps|not_found|unsupported/.test(key || '')
    ? 'flag-review' : '';
  arr.slice(0, FLAG_MAX).forEach(function (x) {
    var chip = el('span', 'flag' + (tone ? ' ' + tone : ''), x === null ? '—' : String(x));
    if (String(x).length > 28) chip.setAttribute('title', kirp(x, TITLE_TAVANI)[0]);
    box.appendChild(chip);
  });
  if (arr.length > FLAG_MAX) {
    var rest = el('span', 'flag', '+' + (arr.length - FLAG_MAX));
    rest.setAttribute('title', kirp(arr.join('\n'), TITLE_TAVANI)[0]);
    box.appendChild(rest);
  }
  return box;
}

/** str→bool haritası → yetenek listesi (✓ / üstü çizili). */
function capsOf(obj) {
  var box = el('div', 'caps');
  Object.keys(obj).forEach(function (k) {
    box.appendChild(el('span', 'cap ' + (obj[k] ? 'on' : 'off'), label(k)));
  });
  return box;
}

function listOf(arr) {
  var ul = el('ul', 'ul');
  arr.forEach(function (x) {
    var li = el('li');
    if (isObj(x) || Array.isArray(x)) li.appendChild(jsonOf(x));
    else li.textContent = x === null ? '—' : String(x);
    ul.appendChild(li);
  });
  return ul;
}

/* --- Tablo ---------------------------------------------------------------
   Sütun seçimi bir sıralama işidir, ilk N anahtar değil: `candidates` 23
   alan taşır, hepsini basmak tabloyu okunmaz yapar. Kimlik ve durum
   sütunları önce gelir; kalanlar satır açılarak görülür. */
function columnScore(key, values) {
  var nonNull = values.filter(function (v) { return !isEmptyish(v); });
  if (!nonNull.length) return -1000;                // tamamen boş sütun düşer

  var sample = nonNull[0];
  var kind = kindOf(key, sample);
  if (kind === 'deep' || kind === 'map' || kind === 'caps') return -500;

  var s = 0;
  if (RE.ident.test(key)) s += 100;
  if (RE.name.test(key)) s += 80;
  if (RE.statusish.test(key)) s += 60;
  if (kind === 'money') s += 50;
  if (kind === 'percent') s += 38;
  if (kind === 'qty') s += 36;
  if (kind === 'count') s += 30;
  if (kind === 'days') s += 28;
  if (kind === 'date') s += 24;
  if (kind === 'bool') s += 20;
  if (kind === 'ratio') s += 18;
  if (kind === 'rows' || kind === 'flat') s -= 60;
  if (kind === 'flags') s -= 10;
  if (kind === 'longtext') s -= 20;
  // Az doldurulmuş sütun daha az değerli.
  s += Math.round((nonNull.length / values.length) * 10);
  return s;
}

function tableOf(rows, ctx) {
  ctx = ctx || {};
  var keys = [];
  rows.forEach(function (r) {
    Object.keys(r).forEach(function (k) { if (keys.indexOf(k) === -1) keys.push(k); });
  });

  // Sutun puanlamasi icin BUTUN satirlari taramak gerekmez: 10 k satirlik
  // bir sonucta sutun basina 10 k'lik dizi kurmak olcumde 668 ms tutuyordu.
  // Bastan ve araliklarla alinan bir ornek ayni karari veriyor.
  var ornek = rows;
  if (rows.length > COL_ORNEK) {
    ornek = rows.slice(0, 50);
    var adim = Math.ceil(rows.length / (COL_ORNEK - 50));
    for (var oi = 50; oi < rows.length; oi += adim) ornek.push(rows[oi]);
  }
  var scored = keys.map(function (k, i) {
    return {
      key: k, i: i,
      score: columnScore(k, ornek.map(function (r) { return r[k]; }))
    };
  }).filter(function (c) { return c.score > -400; });

  scored.sort(function (a, b) { return b.score - a.score || a.i - b.i; });
  var show = scored.slice(0, TABLE_COLS).sort(function (a, b) { return a.i - b.i; })
                   .map(function (c) { return c.key; });
  var hiddenCols = scored.length - show.length;

  // Her sütunun hizası, o sütundaki ilk dolu değerin tipinden gelir.
  var kinds = {};
  show.forEach(function (k) {
    var first = null;
    for (var i = 0; i < rows.length; i++) {
      if (!isEmptyish(rows[i][k])) { first = rows[i][k]; break; }
    }
    kinds[k] = kindOf(k, first);
  });

  var box = el('div', 'tbl-box');
  var table = el('table', 'tbl');
  var thead = el('thead'), hr = el('tr');
  show.forEach(function (k) {
    var numeric = /^(money|percent|days|qty|count|ratio)$/.test(kinds[k]);
    hr.appendChild(el('th', numeric ? 'n' : null, label(k)));
  });
  thead.appendChild(hr);

  var tbody = el('tbody');
  rows.slice(0, TABLE_ROWS).forEach(function (row) {
    var tr = el('tr');
    var rowCur = row.currency || ctx.currency || '';
    show.forEach(function (k) {
      var v = row[k];
      var kind = kindOf(k, v);
      var numeric = /^(money|percent|days|qty|count|ratio)$/.test(kind);
      var td = el('td', numeric ? 'n' : null);

      if (kind === 'null') {
        td.className = 'cell-null'; td.textContent = '—';
        if (typeof row[k] !== 'string') td.setAttribute('title', t('ui.unset'));
      } else if (kind === 'flags') {
        td.appendChild(flagsOf(v, k));
      } else if (kind === 'rows' || kind === 'map' || kind === 'flat' ||
                 kind === 'deep' || kind === 'caps' || kind === 'mixedlist') {
        // Yapısal değer hücreye sığmaz: sayısını göster, tamamı satır
        // açıldığında görünür.
        var n = Array.isArray(v) ? v.length : Object.keys(v).length;
        td.appendChild(el('span', 'flag', n + '×'));
      } else {
        // `unit` kendi sütunu olarak gösteriliyorsa miktara tekrar eklenmez.
        var text = textOf(k, v, { kind: kind, currency: rowCur,
                                  unit: show.indexOf('unit') === -1 ? row.unit : '' });
        // Hucre `nowrap`: kirpilmamis metin, gorunmese bile tek satir
        // olarak sekillendiriliyor ve maliyeti yerlesime binıyor.
        var kes = kirp(text, HUCRE_TAVANI);
        td.textContent = kes[0] + (kes[1] ? '…' : '');
        var tone = toneFor(k, v);
        if (tone) td.classList.add('cell-' + tone);
        if (kind === 'longtext' || (kind === 'text' && text.length > 30)) {
          td.classList.add('t');
          td.setAttribute('title', kirp(text, TITLE_TAVANI)[0]);
        }
      }
      tr.appendChild(td);
    });

    // Satırın tamamı — gizli sütunlar dahil — panelde açılır.
    var ac = function () { openSheet(ctx.title || t('s.result'), row); };
    tr.tabIndex = 0;
    tr.addEventListener('click', ac);
    tr.addEventListener('keydown', function (e) {
      // Varsayılan engellenmezse aynı tuş, odağı alan "Kapat" düğmesine de basar.
      if (e.key === 'Enter') { e.preventDefault(); ac(); }
    });
    tbody.appendChild(tr);
  });

  add(table, thead, tbody);
  box.appendChild(table);

  var bits = [];
  if (rows.length > TABLE_ROWS) bits.push('+' + (rows.length - TABLE_ROWS) + ' ' + t('ui.rows'));
  if (hiddenCols > 0) bits.push('+' + hiddenCols + ' ' + t('ui.cols'));
  if (bits.length) {
    var more = el('tr', 'more');
    var td = el('td', null, bits.join(' · '));
    td.setAttribute('colspan', String(show.length));
    more.appendChild(td);
    tbody.appendChild(more);
  }
  return box;
}

/** Anahtarı bilinmeyen sözlük haritası (by_project) → anahtar sütunlu tablo. */
function mapTableOf(obj, ctx) {
  var rows = Object.keys(obj).map(function (k) {
    var row = { '#': k };
    Object.keys(obj[k]).forEach(function (kk) { row[kk] = obj[k][kk]; });
    return row;
  });
  return tableOf(rows, ctx);
}

/* --- JSON (DOM ile renklendirme, innerHTML yok) ---
   Renklendirme her token icin bir DOM dugumu uretir. Buyuk bir payload'da
   bu yuz binlerce dugum demek ve tarayici kilitlenir; olculdu: 10 k satirlik
   bir sonucta 290 bin dugum / 10,6 saniye. Bu tavanin ustunde renklendirme
   birakilir ve tek bir textContent atamasi yapilir - okunabilirlik biraz
   duser, ama panel aninda acilir. */
var JSON_RENK_TAVANI = 40000;    // ustunde renklendirme birakilir
var JSON_METIN_TAVANI = 400000;  // ustunde metnin kendisi de kirpilir

function jsonOf(value) {
  var pre = el('pre', 'raw');
  var metin;
  try {
    metin = JSON.stringify(value, null, 2);
  } catch (e) {
    // Dairesel yapi vb. Yine de bir sey goster.
    pre.textContent = String(value);
    return pre;
  }
  if (metin === undefined) { pre.textContent = String(value); return pre; }

  if (metin.length > JSON_RENK_TAVANI) {
    var not = el('div', 'band band-mute');
    var kes = kirp(metin, JSON_METIN_TAVANI);
    not.appendChild(el('span', null, t('ui.bigJson')
      + (kes[1] ? ' ' + t('ui.clipped').replace('{n}', num(kes[1])) : '')));
    // Kopyala düğmesi tam kaydı taşır; DOM yalnız tavana kadarını taşır.
    var kutu = el('div');
    pre.textContent = kes[0] + (kes[1] ? '\n…' : '');
    add(kutu, not, pre);
    return kutu;
  }
  writeJson(pre, value, 0);
  return pre;
}
function writeJson(target, value, depth) {
  var pad = function (n) { return new Array(n + 1).join('  '); };
  var put = function (text, cls) {
    target.appendChild(cls ? el('span', cls, text) : document.createTextNode(text));
  };
  if (value === null) { put('null', 'j-x'); return; }
  if (typeof value === 'boolean') { put(String(value), 'j-b'); return; }
  if (typeof value === 'number') { put(String(value), 'j-n'); return; }
  if (typeof value === 'string') { put(JSON.stringify(value), 'j-s'); return; }
  if (Array.isArray(value)) {
    if (!value.length) { put('[]'); return; }
    put('[\n');
    value.forEach(function (item, i) {
      put(pad(depth + 1)); writeJson(target, item, depth + 1);
      put(i < value.length - 1 ? ',\n' : '\n');
    });
    put(pad(depth) + ']'); return;
  }
  var entries = Object.keys(value);
  if (!entries.length) { put('{}'); return; }
  put('{\n');
  entries.forEach(function (k, i) {
    put(pad(depth + 1)); put(JSON.stringify(k), 'j-k'); put(': ');
    writeJson(target, value[k], depth + 1);
    put(i < entries.length - 1 ? ',\n' : '\n');
  });
  put(pad(depth) + '}');
}

/* --- Yardımcı bloklar --- */
function band(tone, title, text) {
  var b = el('div', 'band band-' + tone), body = el('div');
  if (title) body.appendChild(el('b', null, title));
  if (text) body.appendChild(el('p', null, text));
  return add(b, body);
}
function section(labelText, node) {
  var s = el('div', 'sec');
  if (labelText) s.appendChild(el('p', 'lbl', labelText));
  s.appendChild(node);
  return s;
}
function bullets(items, mono) {
  var ul = el('ul', 'ul' + (mono ? ' ul-mono' : ''));
  items.forEach(function (x) {
    ul.appendChild(el('li', null, isObj(x) || Array.isArray(x) ? JSON.stringify(x) : String(x)));
  });
  return ul;
}
/** Bir metin/sözlük karışık hata alanını güvenle metne çevirir. */
function errorText(v) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'string') return v;
  if (isObj(v)) {
    // exc.as_dict() → {error, code, ...}. Anlamlı alanı seç, JSON basma.
    return String(v.error || v.message || v.detail || v.reason ||
                  Object.keys(v).map(function (k) { return k + ': ' + v[k]; }).join(' · '));
  }
  return String(v);
}

/* ==========================================================================
   5. DURUM VE API
   ========================================================================== */
var state = {
  token: '', config: null, session: null, busy: false, view: 'ledger',
  tools: null, toolByName: {}, toolFilter: 'all', toolQuery: '',
  mcp: null, mcpProbe: null,
  logTimer: null, abort: null
};
var K_TOKEN = 'certaops.session.token', K_LANG = 'certaops.lang', K_THEME = 'certaops.theme';

function ss(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
function ssSet(k, v) { try { sessionStorage.setItem(k, v); } catch (e) {} }
function ssDel(k) { try { sessionStorage.removeItem(k); } catch (e) {} }
function ls(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

function ApiError(status, body) {
  this.status = status; this.body = body || {};
  var d = this.body.detail || {};
  this.code = d.code || this.body.code || '';
  this.message = errorText(d.error) || errorText(this.body.error) || ('HTTP ' + status);
  this.detail = d;
}
ApiError.prototype = Object.create(Error.prototype);

function api(path, opts) {
  opts = opts || {};
  var headers = { Accept: 'application/json' };
  if (state.token) headers.Authorization = 'Bearer ' + state.token;
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';

  return fetch(path, {
    method: opts.method || 'GET', headers: headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    signal: opts.signal, credentials: 'same-origin', cache: 'no-store'
  }).catch(function (err) {
    if (err && err.name === 'AbortError') throw err;
    throw new ApiError(0, { error: t('gate.down') });
  }).then(function (res) {
    return res.text().then(function (text) {
      var payload = null;
      if (text) { try { payload = JSON.parse(text); } catch (e) { payload = { error: text }; } }
      if (!res.ok) throw new ApiError(res.status, payload);
      return payload;
    });
  });
}

/* ==========================================================================
   6. KAPI ŞERİDİ  —  execute_tool boru hattı

   Bir çağrının nerede durduğu bütün hikâyedir. Aşamalar registry.py'deki
   gerçek sırayı izler: policy → cache → handler → DLP → bütçe → audit.
   ========================================================================== */
var GATES = ['POL', 'CCH', 'EXE', 'DLP', 'BUD', 'AUD'];
var POLICY_CODES = {
  UNKNOWN_TOOL: 1, AUTH_REQUIRED: 1, MISSING_SCOPE: 1, ORG_SCOPE: 1, WINDOW_CLOSED: 1,
  APPROVAL_REQUIRED: 1, APPROVAL_INVALID: 1, APPROVAL_CONSUMED: 1, ALREADY_CONSUMED: 1,
  APPROVAL_SCOPE_EXCEEDED: 1, DRY_RUN_LOCKED: 1, TOOL_DISABLED: 1, POLICY_DENIED: 1
};

function deriveGates(payload, isError) {
  var p = payload || {};
  var meta = isObj(p._meta) ? p._meta : {};
  var code = p.denial_code || '';
  var S = { pass: 'pass', skip: 'skip', stop: 'stop', hit: 'hit', trim: 'trim' };

  // Denetim defteri her yolda yazar: reddedilen bir çağrı da audit'e düşer.
  if (POLICY_CODES[code]) {
    return { s: [S.stop, S.skip, S.skip, S.skip, S.skip, S.pass], note: t('g.stopPol'), tone: 'stop' };
  }
  if (code === 'DATA_POLICY_DENIED') {
    return { s: [S.pass, S.skip, S.pass, S.stop, S.skip, S.pass], note: t('g.stopDlp'), tone: 'stop' };
  }
  if (code === 'TOOL_EXECUTOR_SATURATED') {
    return { s: [S.pass, S.skip, S.stop, S.skip, S.skip, S.pass], note: t('g.notStarted'), tone: 'stop' };
  }
  if (code === 'TOOL_TIMEOUT' || code === 'CAPABILITY_NOT_SUPPORTED' ||
      p.sap_code || p.expected_schema || (isError && p.error)) {
    return { s: [S.pass, S.skip, S.stop, S.skip, S.skip, S.pass], note: t('g.stopExe'), tone: 'stop' };
  }
  if (meta.cached) {
    return { s: [S.pass, S.hit, S.skip, S.skip, S.pass, S.pass], note: t('g.hit'), tone: 'hit' };
  }
  if (meta.truncated) {
    return { s: [S.pass, S.skip, S.pass, S.pass, S.trim, S.pass], note: t('g.trim'), tone: 'trim' };
  }
  return { s: [S.pass, S.skip, S.pass, S.pass, S.pass, S.pass], note: t('g.pass'), tone: 'pass' };
}

function gateStrip(g) {
  var box = el('div'), gates = el('div', 'gates');
  GATES.forEach(function (name, i) {
    var cell = el('div', 'g');
    cell.setAttribute('data-s', g.s[i]);
    add(cell, el('i', 'g-bar'), el('span', null, t('g.' + name)));
    gates.appendChild(cell);
  });
  return add(box, gates, el('p', 'g-note ' + g.tone, g.note));
}

/* ==========================================================================
   7. SENARYO SINIFLANDIRMASI
   ========================================================================== */
function classify(p, isError) {
  var code = (p && p.denial_code) || '';
  var meta = (p && isObj(p._meta)) ? p._meta : {};
  var flags = [];
  if (meta.cached) flags.push({ txt: t('post.cached'), cls: 'v-info' });
  if (meta.truncated) flags.push({ txt: t('e.trim'), cls: 'v-review' });
  if (p && p.evidence && p.evidence.estimated) flags.push({ txt: t('e.est'), cls: 'v-review' });
  if (p && p.needs_review) flags.push({ txt: t('v.review'), cls: 'v-deny' });

  var mk = function (kind, node, verdict, vcls, title) {
    return { kind: kind, node: node, verdict: verdict, vcls: vcls, title: title, flags: flags };
  };
  if (!p) return mk('opaque', '●', t('v.ok'), 'v-mute', '');

  if (code === 'DATA_POLICY_DENIED') return mk('dataDeny', '✕', t('v.dataDeny'), 'v-deny', t('t.dataDeny'));
  if (code === 'TOOL_TIMEOUT') return mk('timeout', '◷', t('v.timeout'), 'v-review', t('t.timeout'));
  if (code === 'TOOL_EXECUTOR_SATURATED') return mk('saturated', '◷', t('v.saturated'), 'v-review', t('t.saturated'));
  if (code === 'CAPABILITY_NOT_SUPPORTED') return mk('unsupported', '⊘', t('v.unsupported'), 'v-review', t('t.unsupported'));
  if (POLICY_CODES[code]) return mk('deny', '✕', t('v.deny'), 'v-deny', t('t.deny'));
  if (code) return mk('deny', '✕', t('v.deny'), 'v-deny', t('t.deny'));

  if (p.expected_schema) return mk('param', '✕', t('v.param'), 'v-deny', t('t.param'));
  if (p.sap_code) return mk('sap', '✕', t('v.sap'), 'v-deny', t('t.sap'));
  if (p.error || isError) return mk('err', '✕', t('v.err'), 'v-deny', '');

  if (p.requires_human_approval === true) return mk('sign', '▲', t('v.sign'), 'v-review', t('t.sign'));
  if (p.write_status === 'simulated') return mk('sim', '◐', t('v.sim'), 'v-info', t('t.sim'));
  if (p.written_to_sap === true) {
    var rec = p.write_status === 'reconciled';
    return mk('written', '●', rec ? t('v.reconciled') : t('v.written'), 'v-ok', t('t.written'));
  }
  if (p.needs_review) return mk('review', '▲', t('v.review'), 'v-review', t('t.review'));

  var emptyKeys = ['chain', 'results', 'materials', 'invoices', 'shortages', 'orders',
                   'candidates', 'entries', 'items', 'steps', 'wbs_elements', 'timeline'];
  // `shortages: []` iyi haberdir: yanında dolu bir liste varken "kayıt yok" denmez.
  var lists = emptyKeys.filter(function (k) { return Array.isArray(p[k]); });
  if (lists.length && lists.every(function (k) { return !p[k].length; })) return mk('empty', '○', t('v.empty'), 'v-mute', t('t.empty'));

  return mk('ok', '●', t('v.ok'), 'v-ok', '');
}

/* Gövdede özel olarak işlenen alanlar — genel ızgarada TEKRARLANMAZ. */
var HANDLED = {
  error: 1, denial_code: 1, remediation: 1, missing_scopes: 1, expected_schema: 1,
  sap_code: 1, sap_messages: 1, warnings: 1, notes: 1, evidence: 1, _meta: 1,
  interpretation: 1, next_steps: 1, findings: 1, blocking: 1, blocking_findings: 1,
  approval_instruction: 1, approval_task: 1, needs_review: 1, messages: 1,
  tool: 1, diff: 1, stages: 1, risk_tier: 1, timeout_s: 1, retryable: 1,
  data_gaps: 1, insights: 1, alerts: 1, assumptions: 1, caution: 1,
  recommendation: 1, conclusion: 1, hint: 1, note: 1, method_note: 1, basis: 1,
  detail_hint: 1, suggestion: 1, next_step: 1, approval_threshold: 1
};

/** Karar vericinin ilk bakışta görmesi gereken sayılar. */
function pickFigures(p, info) {
  var out = [];
  var cur = guessCurrency(p);
  var push = function (k, v, tone) {
    if (out.length >= 5 || isEmptyish(v)) return;
    out.push({ k: k, v: v, tone: tone || '' });
  };
  var money = function (k, tone) {
    if (typeof p[k] === 'number') push(k, textOf(k, p[k], { kind: 'money', currency: cur }), tone);
  };
  var plain = function (k, tone) {
    if (p[k] !== undefined && p[k] !== null && typeof p[k] !== 'object') {
      push(k, textOf(k, p[k]), tone === undefined ? toneFor(k, p[k]) : tone);
    }
  };

  money('total_value', info.kind === 'sign' ? 'review' : '');
  money('approval_threshold');
  money('total_open_value'); money('delayed_open_value');
  plain('item_count'); plain('order_count'); plain('invoice_count'); plain('wbs_count');
  plain('shortage_count'); plain('blocked_count'); plain('overdue_count');
  plain('net_position'); plain('has_shortage'); plain('chain_complete');
  plain('write_status', p.written_to_sap ? 'ok' : '');
  plain('verified'); plain('submittable'); plain('result_count'); plain('pending_count');

  if (isObj(p.portfolio_summary)) {
    Object.keys(p.portfolio_summary).slice(0, 3).forEach(function (k) {
      push(k, textOf(k, p.portfolio_summary[k], { currency: cur }), toneFor(k, p.portfolio_summary[k]));
    });
  }
  return out;
}

function figureRow(figs) {
  var box = el('div', 'figs');
  figs.forEach(function (f) {
    var dl = el('dl', 'fig');
    add(dl, el('dt', null, label(f.k)), el('dd', f.tone, f.v));
    box.appendChild(dl);
  });
  return box;
}

/* ==========================================================================
   8. KAYNAK AYRINTISI
   ========================================================================== */
function stationBody(call, info) {
  var p = call.result_json;
  var box = el('div', 'ex-body');

  /* Yapısal sonuç yoksa metne düş — asla ham nesne basma. */
  if (!p) {
    box.appendChild(band('mute', '', t('t.noStruct')));
    if (call.result_preview) {
      box.appendChild(section(t('s.result'), el('pre', 'raw', String(call.result_preview))));
    }
    if (isObj(call.arguments) && Object.keys(call.arguments).length) {
      box.appendChild(section(t('s.input'), kvOf(call.arguments)));
    }
    return box;
  }

  var cur = p.currency || '';

  /* 2 · Başlık bandı */
  if (info.title) {
    var tone = info.kind === 'written' ? 'ok'
      : info.kind === 'sim' ? 'info'
      : /timeout|saturated|unsupported|sign|review/.test(info.kind) ? 'review'
      : info.kind === 'empty' ? 'mute' : 'deny';
    box.appendChild(band(tone, info.title, errorText(p.error)));
  } else if (p.error) {
    box.appendChild(band('deny', '', errorText(p.error)));
  }
  if (info.kind === 'timeout' && p.needs_review) {
    box.appendChild(band('deny', '', t('t.timeoutWrite')));
  }

  /* 3 · Red ayrıntısı — buradaki alanlar aşağıda tekrarlanmaz */
  var errFields = {};
  ['denial_code', 'sap_code', 'risk_tier', 'timeout_s', 'retryable'].forEach(function (k) {
    if (!isEmptyish(p[k])) errFields[k] = p[k];
  });
  if (Object.keys(errFields).length) box.appendChild(kvOf(errFields));

  if (Array.isArray(p.missing_scopes) && p.missing_scopes.length) {
    box.appendChild(section(t('s.scopes'), flagsOf(p.missing_scopes, 'missing_scopes')));
  }
  if (p.remediation) box.appendChild(section(t('s.fix'), proseNode(p.remediation, t('s.fix'))));
  if (p.approval_instruction) {
    box.appendChild(section(label('approval_instruction'),
      proseNode(p.approval_instruction, label('approval_instruction'))));
  }
  if (isObj(p.approval_task)) box.appendChild(section(label('approval_task'), kvOf(p.approval_task)));
  if (Array.isArray(p.sap_messages) && p.sap_messages.length) {
    box.appendChild(section('SAP', bullets(p.sap_messages, true)));
  }
  if (Array.isArray(p.messages) && p.messages.length) box.appendChild(bullets(p.messages));

  /* 4 · Tool'un kendi doğal dil çıktısı */
  // Yorum ve sonuç tool'un ana cümlesidir; etiketsiz durur.
  ['interpretation', 'conclusion'].forEach(function (k) {
    if (typeof p[k] === 'string' && p[k]) box.appendChild(proseNode(p[k], label(k)));
  });
  // Kalan açıklamalar etiketli: neyin ne olduğu tahmin edilmemeli.
  ['recommendation', 'suggestion', 'caution', 'hint', 'note', 'basis',
   'method_note', 'next_step', 'detail_hint'].forEach(function (k) {
    var v = p[k];
    if (typeof v === 'string' && v) box.appendChild(section(label(k), proseNode(v, label(k))));
    else if (isObj(v)) box.appendChild(section(label(k), kvOf(v, { currency: cur })));
  });

  /* 5 · Ölçüler */
  var figs = pickFigures(p, info);
  if (figs.length) box.appendChild(figureRow(figs));

  /* 6 · Zincir aşamaları */
  if (Array.isArray(p.stages) && p.stages.length) {
    box.appendChild(section(t('s.stages'), tableOf(p.stages, { currency: cur, title: toolName(call.name) })));
  }

  /* 7 · Bulgular */
  var findings = [];
  if (Array.isArray(p.findings)) findings = findings.concat(p.findings);
  if (Array.isArray(p.blocking)) {
    findings = findings.concat(p.blocking.map(function (m) { return { message: m, blocking: true }; }));
  }
  if (Array.isArray(p.blocking_findings)) {
    findings = findings.concat(p.blocking_findings.map(function (m) {
      return isObj(m) ? m : { message: m, blocking: true };
    }));
  }
  if (findings.length) box.appendChild(section(t('s.findings'), findingList(findings)));

  /* 8 · Diff */
  if (isObj(p.diff)) box.appendChild(section(t('s.diff'), diffOf(p.diff, cur)));
  else if (allObjects(p.diff)) box.appendChild(section(t('s.diff'), tableOf(p.diff, { currency: cur })));

  /* 9 · Kalan bütün alanlar — tipine göre */
  var scalars = {}, blocks = [];
  Object.keys(p).forEach(function (k) {
    if (HANDLED[k]) return;
    var v = p[k];
    if (isEmptyish(v) && v !== 0 && v !== false) return;
    var kind = kindOf(k, v);
    if (kind === 'emptylist') return;
    if (figs.some(function (f) { return f.k === k; })) return;

    if (kind === 'rows' || kind === 'map' || kind === 'caps' || kind === 'deep' ||
        kind === 'flat' || kind === 'mixedlist' ||
        (kind === 'flags' && v.length > 3) || kind === 'longtext') {
      blocks.push([k, v, kind]);
    } else {
      scalars[k] = v;
    }
  });
  if (Object.keys(scalars).length) box.appendChild(kvOf(scalars, { currency: cur }));
  blocks.forEach(function (b) {
    var node = b[2] === 'longtext'
      ? proseNode(b[1], label(b[0]))
      : valueNode(b[0], b[1], { currency: cur, title: toolName(call.name) }, 0);
    box.appendChild(section(label(b[0]), node));
  });

  /* 10 · Uyarılar, notlar, sonraki adımlar */
  ['data_gaps', 'alerts', 'insights', 'assumptions'].forEach(function (k) {
    var v = p[k];
    if (Array.isArray(v) && v.length) box.appendChild(section(label(k), bullets(v)));
    else if (isObj(v)) box.appendChild(section(label(k), kvOf(v, { currency: cur })));
  });
  if (Array.isArray(p.warnings)) {
    p.warnings.forEach(function (w) { box.appendChild(band('review', '', String(w))); });
  }
  if (Array.isArray(p.next_steps) && p.next_steps.length) {
    box.appendChild(section(t('s.next'), bullets(p.next_steps)));
  }
  if (Array.isArray(p.notes) && p.notes.length) box.appendChild(section(t('s.notes'), bullets(p.notes)));
  if (p.expected_schema) box.appendChild(section(t('s.schema'), jsonOf(p.expected_schema)));

  /* 11 · Kaynak ve geçtiği kontroller */
  var ev = evidenceOf(p.evidence, p._meta);
  if (ev) box.appendChild(section(t('s.evidence'), ev));
  box.appendChild(section(t('s.gates'), gateStrip(deriveGates(p, call.is_error))));

  /* 12 · Girdi + tam kayıt */
  if (isObj(call.arguments) && Object.keys(call.arguments).length) {
    box.appendChild(section(t('s.input'), kvOf(call.arguments)));
  }
  var foot = el('div', 'ex-foot');
  var full = el('button', 'btn', t('ui.raw')); full.type = 'button';
  full.addEventListener('click', function () { openSheet(toolName(call.name), p); });
  var cp = el('button', 'btn', t('ui.copy')); cp.type = 'button';
  cp.addEventListener('click', function () { copy(JSON.stringify(p, null, 2)); });
  add(foot, full, cp);
  box.appendChild(foot);

  return box;
}

function findingList(items) {
  var box = el('div', 'finds');
  var norm = items.map(function (f) {
    if (typeof f === 'string') return { message: f, blocking: false };
    return {
      message: String(f.message || f.text || f.detail || JSON.stringify(f)),
      blocking: f.blocking === true,
      severity: String(f.severity || f.level || ''),
      field: f.field ? String(f.field) : ''
    };
  });
  norm.sort(function (a, b) { return (b.blocking ? 1 : 0) - (a.blocking ? 1 : 0); });
  norm.forEach(function (f) {
    var warn = !f.blocking && /warn|uyar/i.test(f.severity);
    var row = el('div', 'find-row' + (f.blocking ? ' find-block' : warn ? ' find-warn' : ''));
    add(row, el('b', null, f.blocking ? '✕' : warn ? '!' : '·'),
             el('span', null, f.field ? f.field + ': ' + f.message : f.message));
    box.appendChild(row);
  });
  return box;
}

/**
 * Yazma farkı. Değerler KENDİ alan adlarıyla biçimlendirilir: satırı
 * `once`/`sonra` diye yeniden adlandırmak `total_value`ı bir tutar olmaktan
 * çıkarıp para birimini düşürüyordu.
 */
function diffOf(diff, cur) {
  var hasBA = ('before' in diff) || ('after' in diff);
  if (!hasBA) return kvOf(diff, { currency: cur });
  var before = isObj(diff.before) ? diff.before : null;
  var after = isObj(diff.after) ? diff.after : null;
  var keys = [];
  [before, after].forEach(function (o) {
    if (o) Object.keys(o).forEach(function (k) { if (keys.indexOf(k) === -1) keys.push(k); });
  });
  if (!keys.length) return kvOf(diff, { currency: cur });

  var box = el('div', 'tbl-box');
  var table = el('table', 'tbl');
  var thead = el('thead'), hr = el('tr');
  add(hr, el('th', null, label('field') === 'Field' ? 'Field' : 'Alan'),
          el('th', 'n', LANG === 'tr' ? 'Önce' : 'Before'),
          el('th', 'n', LANG === 'tr' ? 'Sonra' : 'After'));
  thead.appendChild(hr);

  var tbody = el('tbody');
  keys.forEach(function (k) {
    var b = before && before[k] !== undefined ? before[k] : null;
    var a = after && after[k] !== undefined ? after[k] : null;
    var tr = el('tr');
    var cell = function (v) {
      var kind = kindOf(k, v);
      var numeric = /^(money|percent|days|qty|count|ratio)$/.test(kind);
      var td = el('td', numeric ? 'n' : null);
      if (kind === 'null') { td.className = 'cell-null'; td.textContent = '—'; }
      else td.textContent = textOf(k, v, { kind: kind, currency: cur });
      return td;
    };
    add(tr, el('td', null, label(k)), cell(b), cell(a));
    tbody.appendChild(tr);
  });
  add(table, thead, tbody);
  box.appendChild(table);
  return box;
}

/** Kanıt şeridi: veri nereden, ne zaman, hangi kalitede geldi. */
function evidenceOf(evidence, meta) {
  var ev = isObj(evidence) ? evidence : {};
  var m = isObj(meta) ? meta : {};
  if (!Object.keys(ev).length && !Object.keys(m).length) return null;

  var estimated = ev.estimated === true;
  var strip = el('div', 'evid' + (estimated ? ' evid-est' : ''));
  var pair = function (k, v) {
    if (isEmptyish(v)) return;
    var s = el('span');
    add(s, el('b', null, k + ' '), document.createTextNode(String(v)));
    strip.appendChild(s);
  };

  if (ev.source_system || ev.source_api) {
    pair(t('e.source'), [ev.source_system, ev.source_api].filter(Boolean).join(' / '));
  }
  if (ev.read_at) pair(t('e.read'), fmtDate(ev.read_at));
  // `record_count` ile `_meta.returned_count` ayni seyi soyluyorsa iki kez yazma.
  var metaRows = typeof m.returned_count === 'number';
  if (ev.record_count && !metaRows) pair(t('e.rows'), num(ev.record_count));
  if (ev.etag) pair(t('e.etag'), String(ev.etag).slice(0, 18));
  if (m.detail) pair(t('e.detail'), m.detail);
  if (typeof m.returned_count === 'number') {
    pair(t('e.rows'), m.total_count ? m.returned_count + ' / ' + m.total_count : m.returned_count);
  }
  if (m.cached) pair(t('e.age'), fmtAge(m.age_seconds) + ' · ' + t('post.cached'));
  if (estimated) {
    var f = Array.isArray(ev.estimated_fields) ? ev.estimated_fields.join(', ') : '';
    pair(t('e.est'), t('e.estX') + (f ? ' (' + f + ')' : ''));
  }
  if (m.truncated) pair(t('e.trim'), t('e.trimX') + (m.evidence_id ? ' · ' + m.evidence_id : ''));
  if (Array.isArray(ev.notes)) ev.notes.forEach(function (n) { strip.appendChild(el('span', null, String(n))); });

  return strip.childNodes.length ? strip : null;
}

/* ==========================================================================
   9. MARKDOWN (küçük, güvenli alt küme — HTML üretmez)
   ========================================================================== */
var LI = /^(\s*)([-*•]|\d+[.)])\s+(.*)$/;
function markdown(text) {
  var root = el('div', 'prose');
  var lines = String(text).replace(/\r\n/g, '\n').split('\n');
  var i = 0, para = [];
  var flush = function () {
    if (!para.length) return;
    var p = el('p'); inline(p, para.join('\n')); root.appendChild(p); para = [];
  };
  while (i < lines.length) {
    var line = lines[i];
    var fence = line.match(/^\s*```(\w*)\s*$/);
    if (fence) {
      flush(); var buf = []; i++;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) { buf.push(lines[i]); i++; }
      i++;
      var pre = el('pre'); pre.appendChild(el('code', null, buf.join('\n')));
      root.appendChild(pre); continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      flush();
      var cells = function (r) { return r.trim().replace(/^\||\|$/g, '').split('|').map(function (c) { return c.trim(); }); };
      var table = el('table'), thead = el('thead'), hr = el('tr');
      cells(line).forEach(function (c) { var th = el('th'); inline(th, c); hr.appendChild(th); });
      thead.appendChild(hr);
      var tbody = el('tbody'); i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        var tr = el('tr');
        cells(lines[i]).forEach(function (c) { var td = el('td'); inline(td, c); tr.appendChild(td); });
        tbody.appendChild(tr); i++;
      }
      add(table, thead, tbody);
      var wrap = el('div', 'tbl-box'); wrap.appendChild(table); root.appendChild(wrap); continue;
    }
    var h = line.match(/^\s*(#{1,6})\s+(.*)$/);
    if (h) { flush(); var node = el(h[1].length <= 3 ? 'h3' : 'h4'); inline(node, h[2]); root.appendChild(node); i++; continue; }
    if (/^\s*([-*_])\s*\1\s*\1[\s\-*_]*$/.test(line)) { flush(); root.appendChild(el('hr')); i++; continue; }
    if (LI.test(line)) {
      flush();
      var kok = [];
      while (i < lines.length && LI.test(lines[i])) {
        var mm = lines[i].match(LI), girinti = mm[1].length, sirali = /\d/.test(mm[2]);
        while (kok.length && kok[kok.length - 1].g > girinti) kok.pop();
        var ust = kok[kok.length - 1];
        if (!ust || ust.g < girinti) {
          var liste = el(sirali ? 'ol' : 'ul');
          (ust ? ust.n.lastChild : root).appendChild(liste);
          ust = { g: girinti, n: liste }; kok.push(ust);
        }
        var li = el('li'); inline(li, mm[3]); ust.n.appendChild(li); i++;
      }
      continue;
    }
    if (!line.trim()) { flush(); i++; continue; }
    para.push(line); i++;
  }
  flush();
  return root;
}
function inline(parent, text) {
  var re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(__[^_]+__)|(\*[^*\n]+\*)|((?<![\w])_[^_\n]+_(?![\w]))|(\[dogrulanmadi\])/g, last = 0, m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
    var tok = m[0];
    if (m[6]) parent.appendChild(el('span', 'unv', t('inv.unv')));
    else if (tok.charAt(0) === '`') parent.appendChild(el('code', null, tok.slice(1, -1)));
    else if (tok.slice(0, 2) === '**' || tok.slice(0, 2) === '__') {
      var kalin = el('strong'); inline(kalin, tok.slice(2, -2)); parent.appendChild(kalin);
    }
    else parent.appendChild(el('em', null, tok.slice(1, -1)));
    last = m.index + tok.length;
  }
  if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
}

/* ==========================================================================
   10. ASİSTAN

   Bir tur = soru (başlık) + yanıt + kaynaklar. Kaynak listesi yanıtın
   yanında durur; ayrıntı panelde açılır, böylece okuyan yerini kaybetmez.
   ========================================================================== */
function toEnd() {
  var s = $('#scroll');
  requestAnimationFrame(function () { s.scrollTop = s.scrollHeight; });
}
/** Yeni yanıtın başı görünür olmalı: uzun yanıtta sona atlamak okuyanı yarıda bırakır. */
function toTurn(node) {
  var s = $('#scroll');
  requestAnimationFrame(function () {
    s.scrollTop += node.getBoundingClientRect().top - s.getBoundingClientRect().top - 24;
  });
}

function newTurn(question) {
  var intro = $('#intro');
  if (intro) intro.remove();
  var node = el('article', 'turn'), body = el('div', 'turn-body'), ans = el('div', 'ans');
  add(node, el('h2', 'turn-q', question), el('p', 'turn-t', fmtClock(new Date().toISOString())),
      add(body, ans));
  $('#rail').appendChild(node);
  return { node: node, body: body, ans: ans };
}

/** Sonucun kaynak listesindeki rengi. */
function toneOfKind(kind) {
  if (/^(deny|dataDeny|err|param|sap)$/.test(kind)) return 'deny';
  if (/^(timeout|saturated|unsupported|sign|review)$/.test(kind)) return 'review';
  return kind === 'empty' ? 'warn' : 'ok';
}

function sourceRow(name, state, tone, open) {
  var li = el('li', 'src'), b = el('button', 'src-b');
  li.setAttribute('data-k', tone);
  b.type = 'button';
  b.setAttribute('aria-haspopup', 'dialog');
  add(b, el('span', 'src-n', name), el('span', 'src-s', state));
  b.addEventListener('click', open);
  return add(li, b);
}

function rowCount(p) {
  if (!p) return 0;
  if (isObj(p._meta) && typeof p._meta.returned_count === 'number') return p._meta.returned_count;
  var keys = Object.keys(p);
  for (var i = 0; i < keys.length; i++) if (allObjects(p[keys[i]])) return p[keys[i]].length;
  return 0;
}

function callRow(call) {
  var p = isObj(call.result_json) ? call.result_json : null;
  var info = classify(p, call.is_error);
  var spec = state.toolByName[call.name];
  var bits = [info.kind === 'ok' && spec && spec.risk_tier !== 'R0' ? t('v.done') : info.verdict];
  var n = rowCount(p), tone = toneOfKind(info.kind);
  if (n && tone === 'ok') bits.push(num(n) + ' ' + t('src.rows'));
  info.flags.forEach(function (f) { if (f.txt !== bits[0]) bits.push(f.txt); });
  if (tone === 'ok' && info.flags.some(function (f) { return f.cls === 'v-deny'; })) tone = 'review';
  return sourceRow(toolName(call.name), bits.join(', '), tone, function () {
    showSheet(toolName(call.name), stationBody(call, info), p || call);
  });
}

function sourceList(rows) {
  if (!rows.length) return el('p', 'src-none', t('src.none'));
  var ol = el('ul', 'srcs');
  ol.setAttribute('aria-label', t('s.evidence'));
  rows.forEach(function (r) { ol.appendChild(r); });
  return ol;
}

function tech(values) {
  var d = el('details', 'tech');
  return add(d, el('summary', null, t('ui.tech')), kvOf(values));
}

function renderTurn(turn, view) {
  clear(view.ans);
  var calls = Array.isArray(turn.tool_calls) ? turn.tool_calls : [];
  if (turn.needs_review) {
    // "SAP'ta gerçekleşti mi?" uyarısı yalnız gerçekten bir işlem varken doğrudur.
    var belirsiz = calls.some(function (c) { return isObj(c.result_json) && c.result_json.needs_review; });
    view.ans.appendChild(band('review', t('t.review'), t(belirsiz ? 't.reviewX' : 't.reviewA')));
  }
  if (turn.reply) view.ans.appendChild(markdown(turn.reply));
  if (Array.isArray(turn.artifacts) && turn.artifacts.length) {
    view.ans.appendChild(section(t('s.artifacts'), bullets(turn.artifacts, true)));
  }
  if (turn.direct_answer) view.ans.appendChild(el('p', 'hint', t('t.directX')));

  var facts = {};
  if (turn.model) facts[t('m.model')] = turn.model;
  facts[t('m.tokens')] = num(turn.input_tokens || 0) + ' / ' + num(turn.output_tokens || 0);
  if (typeof turn.model_calls === 'number') facts[t('m.calls')] = num(turn.model_calls);
  if (turn.correlation_id) facts[t('m.id')] = String(turn.correlation_id);
  view.ans.appendChild(tech(facts));
  view.body.appendChild(sourceList(calls.map(callRow)));
}

/* --- Kapsamlı inceleme (çok ajanlı) --- */
function valuesOf(list) {
  return (Array.isArray(list) ? list : []).map(function (c) { return isObj(c) ? String(c.value) : String(c); });
}

function renderInvestigation(res, view, ms) {
  clear(view.ans);
  var v = isObj(res.verification) ? res.verification : {};
  var ok = valuesOf(v.supported), bad = valuesOf(v.unsupported), fromQ = valuesOf(v.from_question);
  if (res.needs_review) view.ans.appendChild(band('review', t('t.review'), t('inv.reviewX')));
  // Sondaki toplu liste "Rakam kontrolü" kaynağında ayrıntısıyla duruyor.
  view.ans.appendChild(markdown(String(res.text || '').replace(/\n*\[Arac sonuclarinda bulunamayan ifadeler:[^\]]*\]\s*$/, '')));
  if (Array.isArray(res.notices) && res.notices.length) view.ans.appendChild(bullets(res.notices));

  var facts = {}, budget = isObj(res.budget) ? res.budget : {};
  facts[t('m.time')] = num(ms / 1000, 0, 1) + ' s';
  if (budget.tokens_used !== undefined) facts.Token = num(budget.tokens_used) + ' / ' + num(budget.token_budget);
  facts[t('m.id')] = String(res.investigation_id || '');
  view.ans.appendChild(tech(facts));

  var tasks = {};
  ((res.plan && res.plan.tasks) || []).forEach(function (x) { tasks[x.domain] = x.task; });
  var rows = (res.specialists || []).map(function (sp) {
    var calls = sp.tool_calls || [];
    var tone = sp.status === 'ok' ? 'ok' : sp.status === 'needs_review' ? 'review' : 'deny';
    var names = calls.map(function (c) { return toolName(c.name); });
    var text = tone === 'ok' ? (names.join(', ') || t('src.none'))
      : (tone === 'review' ? t('v.review') : t('v.err')) + (names.length ? ', ' + names.join(', ') : '');
    return sourceRow(areaName(sp.domain), text, tone, function () {
      var box = el('div', 'ex-body');
      if (tasks[sp.domain]) box.appendChild(section(t('inv.task'), el('p', 'gloss', tasks[sp.domain])));
      if (sp.error) box.appendChild(band('deny', t('v.err'), errorText(sp.error)));
      if (calls.length) {
        box.appendChild(section(t('inv.tools'), bullets(calls.map(function (c) {
          return toolName(c.name) + ': ' + (c.is_error ? t('v.err') + (c.denial_code ? ' (' + c.denial_code + ')' : '') : t('v.ok'));
        }))));
      } else box.appendChild(band('mute', '', t('src.none')));
      showSheet(areaName(sp.domain), box, sp);
    });
  });
  var total = ok.length + bad.length;
  rows.push(sourceRow(t('inv.check'),
    total ? t('inv.checkS').replace('{n}', num(total)).replace('{k}', num(ok.length)) : t('inv.checkNone'),
    bad.length || !total ? 'review' : 'ok', function () {
      var box = add(el('div', 'ex-body'), el('p', 'gloss', t('inv.note')));
      [['inv.uns', bad], ['inv.sup', ok], ['inv.fromQ', fromQ]].forEach(function (g) {
        if (g[1].length) box.appendChild(section(t(g[0]), bullets(g[1])));
      });
      showSheet(t('inv.check'), box, v);
    }));
  view.body.appendChild(sourceList(rows));
}

function renderFailure(err, view) {
  clear(view.ans);
  if (err && err.name === 'AbortError') { view.ans.appendChild(band('mute', '', t('ui.stopped'))); return; }
  view.ans.appendChild(band('deny', t('t.failed'),
    err.code === 'INVESTIGATION_BUSY' ? t('inv.busy') : (err.message || t('ui.failed'))));
  if (err.detail && err.detail.reply) view.ans.appendChild(markdown(err.detail.reply));
  var facts = {};
  if (err.status) facts.HTTP = String(err.status);
  if (err.code) facts[label('denial_code')] = err.code;
  if (err.detail && err.detail.correlation_id) facts[t('m.id')] = String(err.detail.correlation_id);
  if (Object.keys(facts).length) view.ans.appendChild(tech(facts));
  if (err.status === 401) {
    ssDel(K_TOKEN); state.token = '';
    setTimeout(function () { showGate(t('gate.bad')); }, 800);
  }
}

function setBusy(on) {
  state.busy = on;
  var run = $('#run');
  run.textContent = t(on ? 'ui.stop' : 'entry.run');
  run.classList.toggle('btn-solid', !on);
}

function send() {
  var input = $('#cmd'), msg = input.value.trim();
  if (!msg || state.busy) return;
  input.value = ''; grow(input);
  var deep = !$('#deep-l').hidden && $('#deep').checked;
  var view = newTurn(msg), started = Date.now();
  view.ans.appendChild(add(el('p', 'think'), el('i'), el('span', null, t(deep ? 'work.deep' : 'work.chat'))));
  toTurn(view.node);
  setBusy(true);
  $('#live').textContent = t(deep ? 'work.deep' : 'work.chat');
  state.abort = new AbortController();

  api(deep ? '/investigate' : '/chat', {
    method: 'POST', signal: state.abort.signal,
    body: deep ? { message: msg } : { message: msg, session_id: state.session, include_tool_calls: true }
  }).then(function (res) {
    if (deep) renderInvestigation(res, view, Date.now() - started);
    else { state.session = res.session_id || state.session; renderTurn(res, view); }
    announce(deep ? { needs_review: res.needs_review, reply: res.text } : res);
  }).catch(function (err) {
    renderFailure(err, view);
    $('#live').textContent = view.ans.textContent;
  }).then(function () {
    state.abort = null;
    setBusy(false);
    toTurn(view.node);
    if (state.view === 'ledger') input.focus({ preventScroll: true });
  });
}

function announce(turn) {
  var bits = [];
  if (turn.needs_review) bits.push(t('t.review'));
  if (turn.policy_denials) bits.push(turn.policy_denials + ' ' + t('t.denials'));
  bits.push(String(turn.reply || '').slice(0, 200));
  $('#live').textContent = bits.join('. ');
}

/* ==========================================================================
   11. PANELLER
   ========================================================================== */
var RISK_TONE = { R0: '', R1: '', R2: 'tag-info', R3: 'tag-deny', R4: 'tag-deny' };
var RISK_WORD = {
  tr: { R0: 'yalnızca okur', R1: 'okur ve hesaplar', R2: 'taslak hazırlar', R3: 'SAP\'a yazar', R4: 'SAP\'a toplu yazar' },
  en: { R0: 'reads only', R1: 'reads and calculates', R2: 'prepares a draft', R3: 'writes to SAP', R4: 'bulk writes to SAP' }
};
function riskWord(tier) {
  var tbl = RISK_WORD[LANG] || RISK_WORD.tr;
  return tbl[tier] || String(tier || '');
}
function loadView(view) {
  var body = $('#' + view + '-body');
  if (!body) return;
  clear(body);
  body.appendChild(el('p', 'empty', t('ui.loading')));

  var url = {
    tools: '/tools', health: '/health', telemetry: '/telemetry',
    audit: '/audit/recent?limit=' + ($('#audit-limit') ? $('#audit-limit').value : 60),
    logs: '/logs?limit=200&level=' + encodeURIComponent($('#log-level') ? $('#log-level').value : 'INFO'),
    mcp: '/ui/mcp',
    settings: '/ui/settings?lang=' + encodeURIComponent(LANG)
  }[view];

  api(url).then(function (data) {
    clear(body);
    ({ tools: viewTools, health: viewHealth, telemetry: viewTelemetry,
       audit: viewAudit, logs: viewLogs, mcp: viewMcp,
       settings: viewSettings })[view](data, body);
  }).catch(function (err) {
    clear(body);
    body.appendChild(band('deny', t('ui.failed'),
      err.status === 403 ? t('ui.forbidden') : (err.message || t('ui.failed'))));
  });
}

function viewTools(data, body) {
  state.tools = data;
  state.toolByName = {};
  (data.tools || []).forEach(function (s) { state.toolByName[s.tool] = s; });

  var domains = [];
  (data.tools || []).forEach(function (s) {
    if (s.domain && domains.indexOf(s.domain) === -1) domains.push(s.domain);
  });
  domains.sort();

  var chips = $('#tool-chips');
  clear(chips);
  var mk = function (val, text) {
    var c = el('button', 'chip' + (state.toolFilter === val ? ' on' : ''), text);
    c.type = 'button';
    c.setAttribute('aria-pressed', state.toolFilter === val ? 'true' : 'false');
    c.addEventListener('click', function () { state.toolFilter = val; viewTools(state.tools, body); });
    return c;
  };
  chips.appendChild(mk('all', t('tools.all')));
  domains.forEach(function (d) { chips.appendChild(mk(d, areaName(d))); });

  var q = state.toolQuery.trim().toLocaleLowerCase(locale());
  var list = (data.tools || []).filter(function (s) {
    if (state.toolFilter !== 'all' && s.domain !== state.toolFilter) return false;
    if (!q) return true;
    return (s.tool + ' ' + toolName(s.tool) + ' ' + (TOOL_DESC[LANG][s.tool] || '') + ' ' + areaName(s.domain))
      .toLocaleLowerCase(locale()).indexOf(q) !== -1;
  });

  clear(body);
  body.appendChild(el('p', 'pane-note',
    data.visible_to_actor + ' / ' + data.registered + ' ' + t('tools.visible')));
  if (!list.length) { body.appendChild(el('p', 'empty', t('tools.none'))); return; }

  var box = el('div');
  list.forEach(function (s) {
    var row = el('div', 'tool'), left = el('div'), right = el('div', 'tool-r');
    add(left, el('h2', 'tool-n', toolName(s.tool)));
    if (TOOL_DESC[LANG][s.tool]) left.appendChild(el('p', 'tool-d', TOOL_DESC[LANG][s.tool]));
    right.appendChild(el('span', 'tag ' + (RISK_TONE[s.risk_tier] || ''), riskWord(s.risk_tier)));
    if (s.approval_policy && s.approval_policy !== 'none') {
      right.appendChild(el('span', 'tag tag-review', t('tools.approval')));
    }

    var facts = {};
    facts[t('tools.code')] = s.tool + ' ' + s.version;
    facts[label('risk_tier')] = s.risk_tier;
    if ((s.required_scopes || []).length) facts[t('tools.scopes')] = s.required_scopes.join(', ');
    if (s.max_data_class) facts[t('tools.class')] = s.max_data_class;
    if (s.performance_budget) {
      var b = s.performance_budget;
      facts[t('tools.budget')] = 'p95 ' + num(b.p95_ms) + ' ms, ' + b.max_sap_calls + ' SAP, ' + num(b.max_result_tokens) + ' token';
    }
    if (s.cache_policy && s.cache_policy.ttl_seconds) facts[t('post.cached')] = s.cache_policy.ttl_seconds + ' s';
    facts[t('tools.timeout')] = s.timeout_s + ' s';
    box.appendChild(add(row, left, right, tech(facts)));
  });
  body.appendChild(box);
}

function viewHealth(data, body) {
  var ready = data.production_ready === true;
  body.appendChild(band(ready ? 'ok' : 'review',
    t('health.ready') + ': ' + (ready ? t('ui.yes') : t('ui.no')), ''));

  if (Array.isArray(data.warnings) && data.warnings.length) {
    body.appendChild(section(t('health.blockers'), bullets(data.warnings)));
  }
  var chain = isObj(data.audit_head) ? data.audit_head : {};
  var valid = chain.valid === true;
  body.appendChild(band(valid ? 'ok' : 'deny',
    t('health.chain') + ': ' + (valid ? t('health.valid') : t('health.broken')),
    chain.checked !== undefined ? num(chain.checked) + ' ' + t('e.rows') : ''));

  var top = {};
  ['status', 'mode', 'app_env', 'auth_mode', 'session_backend', 'approval_gateway',
   'dry_run', 'registered_tools', 'domains', 'sap_attribution', 'architecture',
   'runtime_scope', 'runtime_count'].forEach(function (k) {
    if (data[k] !== undefined) top[k] = data[k];
  });
  var card = el('div', 'card');
  card.appendChild(el('p', 'lbl', t('health.runtime')));
  card.appendChild(kvOf(top));
  body.appendChild(card);

  Object.keys(data).forEach(function (k) {
    if (k === 'audit_head' || k === 'warnings' || top[k] !== undefined) return;
    var v = data[k];
    if (isEmptyish(v)) return;
    var kind = kindOf(k, v);
    if (kind === 'flat' || kind === 'deep' || kind === 'map' || kind === 'caps' ||
        kind === 'rows' || (kind === 'flags' && v.length)) {
      var c = el('div', 'card');
      c.appendChild(el('p', 'lbl', label(k)));
      c.appendChild(valueNode(k, v, {}, 0));
      body.appendChild(c);
    }
  });
}

function viewTelemetry(data, body) {
  var snap = isObj(data.snapshot) ? data.snapshot : {};
  var scalars = {}, blocks = [];
  Object.keys(snap).forEach(function (k) {
    var v = snap[k];
    if (isEmptyish(v)) return;
    var kind = kindOf(k, v);
    if (/^(flat|deep|map|caps|rows|mixedlist)$/.test(kind) || (kind === 'flags' && v.length > 3)) {
      blocks.push([k, v]);
    } else scalars[k] = v;
  });

  if (Object.keys(scalars).length) {
    var figs = Object.keys(scalars).slice(0, 6).map(function (k) {
      return { k: k, v: textOf(k, scalars[k]), tone: toneFor(k, scalars[k]) };
    });
    body.appendChild(figureRow(figs));
    var card = el('div', 'card');
    card.appendChild(kvOf(scalars));
    body.appendChild(card);
  }
  blocks.forEach(function (b) {
    var c = el('div', 'card');
    c.appendChild(el('p', 'lbl', label(b[0])));
    c.appendChild(valueNode(b[0], b[1], {}, 0));
    body.appendChild(c);
  });
  if (isObj(data.budgets)) {
    var bc = el('div', 'card');
    bc.appendChild(el('p', 'lbl', t('tel.limits')));
    bc.appendChild(kvOf(data.budgets));
    body.appendChild(bc);
  }
}

var EVENT = {
  tr: {
    'turn.completed': 'Soru yanıtlandı', 'turn.direct_answer': 'Yanıt doğrudan kayıttan verildi',
    'tool.completed': 'Kayıt okundu', 'tool.policy_decision': 'Yetki kontrol edildi', 'tool.failed': 'İşlem başarısız oldu',
    'tool.sap_error': 'SAP hata döndürdü', 'tool.timeout': 'İşlem zaman aşımına uğradı', 'tool.saturated': 'Sistem yoğundu',
    'tool.result_denied': 'Sonuç yetki dışı olduğu için verilmedi', 'tool.data_policy_denied': 'Veri koruması engelledi',
    'tool.not_available': 'Araç kullanılamadı', 'approval.granted': 'Onay verildi',
    'write.completed': 'SAP\'a yazıldı', 'write.failed': 'SAP\'a yazılamadı', 'write.unknown_outcome': 'Yazma sonucu belirsiz',
    'write.duplicate_prevented': 'Mükerrer yazma engellendi', 'write.reconciled': 'Yazma SAP\'ta doğrulandı',
    'write.reconciled_after_timeout': 'Zaman aşımından sonra SAP\'ta doğrulandı', 'write.verification_failed': 'Yazma doğrulanamadı',
    'write.in_progress': 'Yazma sürüyor',
    'investigation.completed': 'Kapsamlı inceleme bitti', 'investigation.verified': 'Rakamlar kontrol edildi',
    'investigation.specialist': 'Uzman çalıştı', 'investigation.planned': 'İnceleme planlandı'
  },
  en: {
    'turn.completed': 'Question answered', 'turn.direct_answer': 'Answered directly from the record',
    'tool.completed': 'Record read', 'tool.policy_decision': 'Permission checked', 'tool.failed': 'Operation failed',
    'tool.sap_error': 'SAP returned an error', 'tool.timeout': 'Operation timed out', 'tool.saturated': 'System was busy',
    'tool.result_denied': 'Result withheld: outside permissions', 'tool.data_policy_denied': 'Blocked by data protection',
    'tool.not_available': 'Tool was not available', 'approval.granted': 'Approval granted',
    'write.completed': 'Written to SAP', 'write.failed': 'Write to SAP failed', 'write.unknown_outcome': 'Write outcome uncertain',
    'write.duplicate_prevented': 'Duplicate write prevented', 'write.reconciled': 'Write confirmed in SAP',
    'write.reconciled_after_timeout': 'Confirmed in SAP after a timeout', 'write.verification_failed': 'Write could not be verified',
    'write.in_progress': 'Write in progress',
    'investigation.completed': 'In-depth investigation finished', 'investigation.verified': 'Figures checked',
    'investigation.specialist': 'Specialist ran', 'investigation.planned': 'Investigation planned'
  }
};
var OUTCOME = {
  tr: { ok: 'tamam', allow: 'izin verildi', deny: 'izin verilmedi', denied: 'izin verilmedi', error: 'hata',
        needs_review: 'kontrol gerekiyor', cancelled: 'iptal', needs_clarification: 'soru netleştirilmeli' },
  en: { ok: 'ok', allow: 'permitted', deny: 'not permitted', denied: 'not permitted', error: 'error',
        needs_review: 'needs checking', cancelled: 'cancelled', needs_clarification: 'needs clarification' }
};
function eventName(code) { return EVENT[LANG][code] || String(code || '—'); }
function outcomeName(code) { return OUTCOME[LANG][code] || String(code); }
var OUT_TONE = { ok: 'tag-ok', deny: 'tag-deny', denied: 'tag-deny', error: 'tag-deny', needs_review: 'tag-review' };

function viewAudit(data, body) {
  var chain = isObj(data.chain) ? data.chain : {};
  var valid = chain.valid === true;
  body.appendChild(band(valid ? 'ok' : 'deny',
    t('health.chain') + ': ' + (valid ? t('health.valid') : t('health.broken')),
    num(data.count || 0) + ' ' + t('src.rows') + ', tenant ' + (data.tenant || '—')));

  var entries = Array.isArray(data.entries) ? data.entries : [];
  if (!entries.length) { body.appendChild(el('p', 'empty', t('ui.none'))); return; }

  var box = el('div', 'card');
  entries.forEach(function (e) {
    var row = el('button', 'audrow');
    row.type = 'button';
    var time = el('time', null, fmtDate(e.recorded_at || ''));
    var name = el('span', 'ev-name', eventName(e.event));
    var right = el('span', 'r');
    if (e.tool) right.appendChild(el('span', 'tag', toolName(e.tool)));
    if (e.risk_tier) right.appendChild(el('span', 'tag ' + (RISK_TONE[e.risk_tier] || ''), riskWord(e.risk_tier)));
    if (e.outcome) right.appendChild(el('span', 'tag ' + (OUT_TONE[e.outcome] || ''), outcomeName(e.outcome)));
    add(row, time, name, right);
    row.addEventListener('click', function () { openSheet(eventName(e.event), e); });
    box.appendChild(row);
  });
  body.appendChild(box);
}

function viewLogs(data, body) {
  var bar = el('div', 'pane-bar');
  add(bar,
    el('span', 'tag ' + (data.masked ? 'tag-ok' : 'tag-deny'),
       data.masked ? t('logs.masked') : t('logs.unmasked')),
    el('span', 'pane-note',
       (data.entries || []).length + ' / ' + (data.capacity || '?') + ' · ' + (data.level || '')));
  body.appendChild(bar);

  var entries = Array.isArray(data.entries) ? data.entries : [];
  if (!entries.length) { body.appendChild(el('p', 'empty', t('ui.none'))); return; }

  var box = el('div', 'logbox');
  entries.forEach(function (e) {
    var lvl = String(e.level || 'INFO').toUpperCase();
    var row = el('div', 'logrow');
    add(row,
      el('time', null, fmtClock(e.created_at || e.timestamp || e.time || '')),
      el('b', 'lv-' + lvl, lvl),
      el('span', null, String(e.message || e.msg || '')));
    box.appendChild(row);
  });
  body.appendChild(box);
}

function mcpCard(title, values) {
  var card = el('div', 'card');
  card.appendChild(el('p', 'lbl', title));
  card.appendChild(kvOf(values || {}));
  return card;
}

function viewMcp(data, body) {
  state.mcp = data;
  var installed = data.installed === true;
  body.appendChild(band(installed ? 'ok' : 'deny',
    installed ? t('mcp.ready') : t('mcp.missing'),
    data.server_name + ' · ' + data.transport +
      (data.sdk_version ? ' · SDK ' + data.sdk_version : '')));
  body.appendChild(band('info', t('mcp.channel'), t('mcp.channelNote')));

  var security = data.security || {};
  body.appendChild(band(security.write_tools_exposed ? 'deny' : 'ok',
    security.write_tools_exposed ? t('mcp.write') : t('mcp.safe'),
    t('mcp.safeNote')));

  if (state.mcpProbe) {
    var p = state.mcpProbe;
    body.appendChild(band(p.ok ? 'ok' : 'deny',
      p.ok ? t('mcp.probeOk') : (p.code || t('ui.failed')),
      p.ok
        ? p.server_name + ' · ' + p.protocol_version + ' · ' + p.tool_count +
          ' tools · ' + p.duration_ms + ' ms · SAP calls ' + p.sap_calls
        : (p.message || t('ui.failed'))));
  }

  var grid = el('div', 'mcp-grid');
  grid.appendChild(mcpCard(t('mcp.identity'), data.identity));
  grid.appendChild(mcpCard(t('mcp.sap'), data.sap));
  grid.appendChild(mcpCard(t('mcp.security'), security));
  body.appendChild(grid);

  var tools = data.tools || {};
  var toolCard = el('div', 'card');
  toolCard.appendChild(el('p', 'lbl', t('mcp.tools') + ' (' + (tools.count || 0) + ')'));
  var toolList = el('div', 'mcp-tools');
  (tools.names || []).forEach(function (name) {
    var chip = el('span', 'tag', toolName(name)); chip.title = name;
    toolList.appendChild(chip);
  });
  if (!toolList.childNodes.length) toolList.appendChild(el('p', 'empty', t('ui.none')));
  toolCard.appendChild(toolList);
  body.appendChild(toolCard);

  var cfgCard = el('div', 'card');
  cfgCard.appendChild(el('p', 'lbl', t('mcp.config')));
  cfgCard.appendChild(el('p', 'card-desc', t('mcp.noSecrets')));
  var pre = el('pre', 'mcp-config');
  pre.appendChild(el('code', null, JSON.stringify(data.client_config || {}, null, 2)));
  cfgCard.appendChild(pre);
  body.appendChild(cfgCard);

  if (Array.isArray(data.notes) && data.notes.length) {
    body.appendChild(section(t('mcp.notes'), bullets(data.notes)));
  }
}

function testMcp() {
  var button = $('#mcp-test');
  if (!button || button.disabled) return;
  button.disabled = true;
  button.textContent = t('mcp.testing');
  api('/ui/mcp/test', { method: 'POST' }).then(function (probe) {
    state.mcpProbe = probe;
    if (state.mcp && state.view === 'mcp') {
      clear($('#mcp-body')); viewMcp(state.mcp, $('#mcp-body'));
    }
  }).catch(function (err) {
    state.mcpProbe = { ok: false, code: err.code, message: err.message };
    if (state.mcp && state.view === 'mcp') {
      clear($('#mcp-body')); viewMcp(state.mcp, $('#mcp-body'));
    }
  }).then(function () {
    button.disabled = false;
    button.textContent = t('mcp.test');
  });
}

/* ==========================================================================
   12. TAM KAYIT PANELİ
   ========================================================================== */
var sheetData = null, sheetStack = [];

/* --- Ayarlar -------------------------------------------------------------
   Bu ekran bir yonetim yuzeyi: her alan neyin degistirilebildigini VE
   degistirilemiyorsa nedenini soyler. Sessizce devre disi birakilmis bir
   kontrol, kullaniciyi kendi yetkisi hakkinda yaniltir.

   Renk yalniz anlam tasir: sonuc doguran ayarlar risk centigi alir, kilitli
   olanlar renk degil doku degistirir. */

function cfgControl(alan, onChange) {
  var kutu = el('div', 'cfg-ctl');
  var girdi;

  if (alan.kind === 'bool') {
    girdi = el('select');
    [['true', t('ui.yes')], ['false', t('ui.no')]].forEach(function (c) {
      var o = el('option', null, c[1]);
      o.value = c[0];
      if (String(alan.value).toLowerCase() === c[0]) o.selected = true;
      girdi.appendChild(o);
    });
  } else if (alan.kind === 'enum') {
    girdi = el('select');
    alan.choices.forEach(function (c) {
      var o = el('option', null, c);
      o.value = c;
      if (String(alan.value).toLowerCase() === String(c).toLowerCase()) o.selected = true;
      girdi.appendChild(o);
    });
  } else {
    girdi = el('input');
    girdi.type = 'number';
    girdi.value = alan.value === null || alan.value === undefined ? '' : String(alan.value);
    if (alan.minimum !== null && alan.minimum !== undefined) girdi.min = String(alan.minimum);
    if (alan.maximum !== null && alan.maximum !== undefined) girdi.max = String(alan.maximum);
  }

  girdi.disabled = !!alan.locked;
  girdi.id = 'cfg-' + alan.key;
  kutu.appendChild(girdi);

  if (!alan.locked) {
    var kaydet = el('button', 'btn', t('cfg.apply'));
    kaydet.type = 'button';
    kaydet.disabled = true;
    girdi.addEventListener('change', function () { kaydet.disabled = false; });
    girdi.addEventListener('input', function () { kaydet.disabled = false; });
    kaydet.addEventListener('click', function () {
      kaydet.disabled = true;
      onChange(alan.key, girdi.value);
    });
    kutu.appendChild(kaydet);
  }
  return kutu;
}

function cfgField(alan, onChange) {
  var satir = el('div', 'cfg-f');
  if (alan.consequential) satir.setAttribute('data-consequential', '1');
  if (alan.locked) satir.setAttribute('data-locked', '1');

  var sol = el('div', 'cfg-l');
  sol.appendChild(el('div', 'cfg-name', alan.label || alan.key));
  sol.appendChild(el('code', 'cfg-key', alan.key));
  if (alan.note) sol.appendChild(el('p', 'cfg-note', alan.note));

  var isaret = el('div', 'cfg-marks');
  if (alan.consequential) {
    var c = el('span', 'cfg-mark cfg-mark-conseq', t('cfg.consequential'));
    c.setAttribute('title', t('cfg.consequentialNote'));
    isaret.appendChild(c);
  }
  if (!alan.live) isaret.appendChild(el('span', 'cfg-mark', t('cfg.restart')));
  if (alan.overridden) {
    var o = el('span', 'cfg-mark', t('cfg.overridden'));
    if (alan.changed_by) o.setAttribute('title', alan.changed_by + ' · ' + fmtClock(alan.changed_at));
    isaret.appendChild(o);
  }
  if (alan.locked) {
    var neden = alan.locked_reason === 'env_pinned' ? t('cfg.envPinned') : t('cfg.noScope');
    var k = el('span', 'cfg-mark cfg-mark-lock', neden);
    k.setAttribute('title', alan.locked_reason === 'env_pinned'
      ? t('cfg.envPinnedNote') : t('cfg.noScopeNote'));
    isaret.appendChild(k);
  }
  if (isaret.childNodes.length) sol.appendChild(isaret);

  add(satir, sol, cfgControl(alan, onChange));
  return satir;
}

function viewSettings(data, body) {
  function yenile() { loadView('settings'); }

  function gonder(yol, govde, basarisiz) {
    api(yol, { method: 'POST', body: govde })
      .then(function (r) {
        toast(r.message || t('cfg.saved'));
        yenile();
      })
      .catch(function (err) {
        // ApiError FastAPI'nin `detail` sarmalayicisini zaten aciyor:
        // err.code ve err.message hazir, err.detail ham govde.
        var metin = err.message || t('ui.failed');
        var ek = err.detail && err.detail.detail;
        if (ek && ek.length) metin += ' — ' + [].concat(ek).join(' · ');
        (basarisiz || function () {})();
        body.insertBefore(band('deny', err.code || t('ui.failed'), metin), body.firstChild);
        toast(err.code || t('ui.failed'));
      });
  }

  function degistir(key, value) {
    gonder('/ui/settings', { key: key, value: value });
  }

  /* Uretim durumu once: bir ayari degistirmeden once nerede oldugunu bil. */
  var hazir = data.production_ready === true;
  body.appendChild(band(hazir ? 'ok' : 'review',
    t('cfg.posture') + ': ' + (data.app_env || ''),
    hazir ? t('cfg.compliant') : t('cfg.blockersPresent')));
  if (Array.isArray(data.production_blockers) && data.production_blockers.length) {
    body.appendChild(section(t('health.blockers'), bullets(data.production_blockers)));
  }

  if (!data.can_change) {
    body.appendChild(band('mute', t('cfg.readOnly'),
      t('cfg.readOnlyNote').replace('{scope}', data.required_scope || 'platform.config')));
  }

  /* Bekleyen degisiklikler: ikinci kimlik bekleyenler en ustte durur. */
  if (Array.isArray(data.pending) && data.pending.length) {
    var kutu = el('div', 'card');
    kutu.appendChild(el('p', 'lbl', t('cfg.pending')));
    data.pending.forEach(function (b) {
      var satir = el('div', 'cfg-pend');
      var metin = el('div', 'cfg-pend-t');
      metin.appendChild(el('code', 'cfg-key', b.key));
      metin.appendChild(el('span', null, ' ' + String(b.before) + ' → ' + String(b.value)));
      var kim = el('div', 'cfg-pend-m',
        t('cfg.requestedBy') + ' ' + (b.requested_by || '?') +
        (b.reason ? ' · ' + b.reason : ''));
      add(satir, metin, kim);

      var eylem = el('div', 'cfg-pend-a');
      var onay = el('button', 'btn', t('cfg.approve'));
      onay.type = 'button';
      onay.addEventListener('click', function () {
        onay.disabled = true;
        gonder('/ui/settings/approve', { change_id: b.change_id },
               function () { onay.disabled = false; });
      });
      var iptal = el('button', 'btn', t('cfg.cancel'));
      iptal.type = 'button';
      iptal.addEventListener('click', function () {
        iptal.disabled = true;
        gonder('/ui/settings/cancel', { change_id: b.change_id },
               function () { iptal.disabled = false; });
      });
      add(eylem, onay, iptal);
      satir.appendChild(eylem);
      kutu.appendChild(satir);
    });
    body.appendChild(kutu);
  }

  /* Bolumler */
  var bolumler = {};
  (data.settings || []).forEach(function (a) {
    (bolumler[a.section] = bolumler[a.section] || []).push(a);
  });
  ['sap', 'onay', 'veri', 'gozlem'].forEach(function (ad) {
    var alanlar = bolumler[ad];
    if (!alanlar || !alanlar.length) return;
    var kart = el('div', 'card');
    kart.appendChild(el('p', 'lbl', t('cfg.sec.' + ad)));
    alanlar.forEach(function (a) { kart.appendChild(cfgField(a, degistir)); });
    body.appendChild(kart);
  });

  /* Degistirilemeyenler acikca yazilir: bir yonetim ekraninin
     gostermedigi sey, gosterdigi kadar bilgi tasir. */
  var uyari = el('div', 'card');
  uyari.appendChild(el('p', 'lbl', t('cfg.never')));
  uyari.appendChild(bullets([t('cfg.never1'), t('cfg.never2'), t('cfg.never3'),
                             t('cfg.never4')]));
  body.appendChild(uyari);
}

/** Panel zaten açıksa önceki içerik saklanır; "Geri" onu olduğu gibi getirir. */
function showSheet(title, node, data) {
  var sheet = $('#sheet'), body = $('#sheet-body');
  if (sheet.open) {
    sheetStack.push({ title: $('#sheet-title').textContent, nodes: Array.prototype.slice.call(body.childNodes),
                      data: sheetData, top: body.scrollTop, focus: document.activeElement });
  }
  clear(body);
  $('#sheet-title').textContent = title;
  body.appendChild(node);
  sheetData = data;
  $('#sheet-back').hidden = !sheetStack.length;
  if (!sheet.open) sheet.showModal();
  body.scrollTop = 0;
  $('#sheet-x').focus();
}
function backSheet() {
  var last = sheetStack.pop(), body = $('#sheet-body');
  if (!last) return;
  clear(body);
  $('#sheet-title').textContent = last.title;
  last.nodes.forEach(function (n) { body.appendChild(n); });
  sheetData = last.data;
  body.scrollTop = last.top;
  if (last.focus && body.contains(last.focus)) last.focus.focus({ preventScroll: true });
  else $('#sheet-x').focus();
  $('#sheet-back').hidden = !sheetStack.length;
}
function openSheet(title, data) {
  var box = el('div', 'ex-body');
  if (isObj(data)) box.appendChild(objectOf(data, { currency: data.currency }, 0));
  box.appendChild(section(t('ui.raw'), jsonOf(data)));
  showSheet(title, box, data);
}

/* ==========================================================================
   13. TEMA, DİL, GÖRÜNÜM
   ========================================================================== */
function applyTheme(v) {
  document.documentElement.setAttribute('data-theme', v);
  $('#theme').textContent = t('ui.theme.' + v);
  lsSet(K_THEME, v);
}
function cycleTheme() {
  var order = ['auto', 'light', 'dark'];
  var cur = document.documentElement.getAttribute('data-theme') || 'auto';
  applyTheme(order[(order.indexOf(cur) + 1) % order.length]);
}

function applyLang(lang) {
  LANG = I18N[lang] ? lang : 'tr';
  document.documentElement.setAttribute('lang', LANG);
  lsSet(K_LANG, LANG);
  $$('[data-i18n]').forEach(function (n) { n.textContent = t(n.dataset.i18n); });
  $$('[data-i18n-attr]').forEach(function (n) {
    var p = n.dataset.i18nAttr.split(':'); n.setAttribute(p[0], t(p[1]));
  });
  $$('[data-i18n-attr2]').forEach(function (n) {
    var p = n.dataset.i18nAttr2.split(':'); n.setAttribute(p[0], t(p[1]));
  });
  $$('.seg-b').forEach(function (b) {
    b.classList.toggle('on', b.dataset.lang === LANG);
    b.setAttribute('aria-pressed', b.dataset.lang === LANG ? 'true' : 'false');
  });
  applyTheme(document.documentElement.getAttribute('data-theme') || 'auto');
  $('#token-eye').textContent = t($('#token').type === 'password' ? 'gate.show' : 'gate.hide');
  setBusy(state.busy);
  applyDeep();
  renderSeeds();
  applyMode();
  if (state.config && state.view !== 'ledger') loadView(state.view);
}

function applyMode() {
  var cfg = state.config || {}, live = cfg.mode === 'live';
  $('#mode').setAttribute('data-mode', cfg.mode || '');
  $('#mode-text').textContent = t(cfg.mode ? (live ? 'mode.live' : 'mode.sim') : 'mode.wait');
  $('#mode-sub').textContent = !cfg.mode ? '' : t(!live ? 'mode.simX' : (cfg.dry_run || cfg.read_only) ? 'mode.lockX' : 'mode.openX');
}

function applyDeep() {
  $('#deep-l').hidden = !(state.config && state.config.multi_agent_enabled);
  var deep = !$('#deep-l').hidden && $('#deep').checked;
  $('#deep-n').textContent = t(deep ? 'entry.deepHint' : 'entry.hint');
}

function toggleMenu(open) {
  $('#side').classList.toggle('open', open);
  $('#menu').setAttribute('aria-expanded', open ? 'true' : 'false');
}

function switchView(view) {
  state.view = view;
  toggleMenu(false);
  $$('.nav-b').forEach(function (b) {
    b.classList.toggle('on', b.dataset.view === view);
    if (b.dataset.view === view) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });
  // Gorunum listesi DOM'dan turetilir. Sabit bir dizi, yeni bir sekme
  // eklendiginde sessizce unutulur: sekme aktif gorunur, icerik uretilir,
  // ama bolum hicbir zaman gorunur olmaz.
  $$('.view').forEach(function (bolum) {
    bolum.hidden = bolum.id !== ('v-' + view);
  });
  if (state.logTimer) { clearInterval(state.logTimer); state.logTimer = null; }
  if (view === 'ledger') { $('#cmd').focus(); return; }
  loadView(view);
  if (view === 'logs' && $('#log-follow').checked) {
    state.logTimer = setInterval(function () { loadView('logs'); }, 5000);
  }
}

/* Örnekler bölüme göre. Simülasyonda var olan kayıtlarla hemen sorulur; canlı
   sistemde o numaralar yoktur, bu yüzden numara yeri seçili olarak kutuya gelir. */
var SEEDS = {
  tr: [
    ['Satınalma', 'Geciken açık siparişleri listele', '{m} için 4 adetlik tedarikçi karşılaştırması yap',
     '{m} için 4 adetlik satınalma talebi taslağı hazırla'],
    ['Planlama', '{m} stok durumu nedir?', '{m} için eksik oluşuyor mu, neden?', '{m} malzemesinin özetini göster'],
    ['Finans', 'Bloke tedarikçi faturalarını ve nedenlerini listele', '{po} numaralı siparişin faturası kesildi mi?',
     '{po} siparişinin belge akışını göster']
  ],
  en: [
    ['Purchasing', 'List delayed open orders', 'Compare suppliers of {m} for 4 units',
     'Prepare a purchase requisition draft for 4 units of {m}'],
    ['Planning', 'What is the stock position of {m}?', 'Is there a shortage of {m}, and why?', 'Show a summary of material {m}'],
    ['Finance', 'List blocked supplier invoices and the reason for each', 'Has purchase order {po} been invoiced?',
     'Show the document flow of order {po}']
  ]
};
var SEED_ID = { m: 'SFT-SCN-270', po: '4500019014' };
var SEED_PH = { tr: { m: '[malzeme no]', po: '[sipariş no]' }, en: { m: '[material no]', po: '[order no]' } };

function renderSeeds() {
  var box = $('#seeds');
  if (!box) return;
  clear(box);
  var sim = !!(state.config && state.config.mode === 'simulation');
  SEEDS[LANG].forEach(function (group) {
    var col = el('section');
    col.appendChild(el('h2', null, group[0]));
    group.slice(1).forEach(function (tpl) {
      var ph = null;
      var text = tpl.replace(/\{(m|po)\}/g, function (_, k) {
        if (sim) return SEED_ID[k];
        ph = SEED_PH[LANG][k]; return ph;
      });
      var b = el('button', 'seed', text);
      b.type = 'button';
      b.addEventListener('click', function () {
        var cmd = $('#cmd');
        cmd.value = text; grow(cmd);
        if (!ph) { send(); return; }
        cmd.focus();
        cmd.setSelectionRange(text.indexOf(ph), text.indexOf(ph) + ph.length);
      });
      col.appendChild(b);
    });
    box.appendChild(col);
  });
}

function grow(ta) {
  ta.style.height = 'auto';
  ta.style.height = Math.min(ta.scrollHeight, 168) + 'px';
}

/* ==========================================================================
   14. GİRİŞ VE OLAYLAR
   ========================================================================== */
function showGate(msg) {
  $('#gate').hidden = false;
  $('#app').hidden = true;
  var box = $('#gate-err');
  if (msg) { box.textContent = msg; box.hidden = false; } else { box.hidden = true; }
  var input = $('#token'); input.value = '';
  setTimeout(function () { input.focus(); }, 40);
}

function enterApp() {
  $('#gate').hidden = true;
  $('#app').hidden = false;
  var actor = (state.config && state.config.actor) || {};
  $('#who').textContent = actor.subject || '';

  var canAudit = !!(state.config && state.config.can_read_audit);
  $$('[data-scope="audit"]').forEach(function (b) { b.hidden = !canAudit; });
  if (!canAudit && $('.nav-b.on').hidden) switchView('ledger');

  applyMode();
  applyDeep();
  renderSeeds();
  $('#cmd').focus();

  // Risk basamağı sohbet yanıtında gelmez, katalogdan alınır.
  api('/tools').then(function (data) {
    state.tools = data;
    state.toolByName = {};
    (data.tools || []).forEach(function (s) { state.toolByName[s.tool] = s; });
  }).catch(function () {});
}

function gateError(err) {
  if (err.status === 401) return t('gate.bad');
  if (err.status === 403) return t('gate.scope');
  if (err.status === 429) return t('gate.wait');
  return t('gate.down');
}

function boot() {
  applyTheme(ls(K_THEME) || 'auto');
  applyLang(ls(K_LANG) || 'tr');
  wire();

  var saved = ss(K_TOKEN);
  if (saved) state.token = saved;
  api('/ui/config').then(function (cfg) {
    state.config = cfg; enterApp();
  }).catch(function (err) {
    // Geçici hata (429, kesinti) geçerli anahtarı sildirmez.
    if (err.status === 401 || err.status === 403) ssDel(K_TOKEN);
    state.token = '';
    showGate(saved ? gateError(err) : '');
  });
}

function wire() {
  $('#gate-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var tok = $('#token').value.trim();
    if (!tok) return;
    state.token = tok;
    api('/ui/config').then(function (cfg) {
      state.config = cfg; ssSet(K_TOKEN, tok); $('#gate-err').hidden = true; enterApp();
    }).catch(function (err) {
      state.token = '';
      var box = $('#gate-err');
      box.textContent = gateError(err);
      box.hidden = false;
    });
  });
  $('#token-eye').addEventListener('click', function () {
    var i = $('#token'), show = i.type === 'password';
    i.type = show ? 'text' : 'password';
    this.textContent = t(show ? 'gate.hide' : 'gate.show');
    this.setAttribute('aria-pressed', show ? 'true' : 'false');
  });
  $('#out').addEventListener('click', function () {
    ssDel(K_TOKEN); location.reload();
  });

  $$('.nav-b').forEach(function (b) {
    b.addEventListener('click', function () { switchView(b.dataset.view); });
  });
  $('#theme').addEventListener('click', cycleTheme);
  $$('.seg-b').forEach(function (b) {
    b.addEventListener('click', function () { applyLang(b.dataset.lang); });
  });

  var cmd = $('#cmd');
  cmd.addEventListener('input', function () { grow(cmd); });
  cmd.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  });
  $('#entry').addEventListener('submit', function (e) {
    e.preventDefault();
    if (state.busy && state.abort) { state.abort.abort(); return; }
    send();
  });

  var sc = $('#scroll');
  sc.addEventListener('scroll', function () {
    $('#to-end').hidden = sc.scrollHeight - sc.scrollTop - sc.clientHeight < 200;
  });
  $('#to-end').addEventListener('click', toEnd);

  $('#deep').addEventListener('change', applyDeep);
  $('#menu').addEventListener('click', function () { toggleMenu(!$('#side').classList.contains('open')); });

  $$('[data-load]').forEach(function (b) {
    b.addEventListener('click', function () { loadView(b.dataset.load); });
  });
  $('#tool-q').addEventListener('input', function (e) {
    state.toolQuery = e.target.value;
    if (state.tools) viewTools(state.tools, $('#tools-body'));
  });
  $('#audit-limit').addEventListener('change', function () { loadView('audit'); });
  $('#log-level').addEventListener('change', function () { loadView('logs'); });
  $('#log-follow').addEventListener('change', function (e) {
    if (state.logTimer) { clearInterval(state.logTimer); state.logTimer = null; }
    if (e.target.checked) state.logTimer = setInterval(function () { loadView('logs'); }, 5000);
  });
  $('#mcp-test').addEventListener('click', testMcp);
  $('#mcp-copy').addEventListener('click', function () {
    if (state.mcp) copy(JSON.stringify(state.mcp.client_config || {}, null, 2));
  });

  var sheet = $('#sheet');
  $('#sheet-x').addEventListener('click', function () { sheet.close(); });
  $('#sheet-back').addEventListener('click', backSheet);
  sheet.addEventListener('click', function (e) { if (e.target === sheet) sheet.close(); });
  sheet.addEventListener('close', function () {
    sheetStack = []; sheetData = null; clear($('#sheet-body'));
  });
  $('#sheet-copy').addEventListener('click', function () {
    if (sheetData) copy(JSON.stringify(sheetData, null, 2));
  });
}

document.addEventListener('DOMContentLoaded', boot);
