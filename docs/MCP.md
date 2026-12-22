# CertaOps MCP sunucusu

CertaOps tool'larını MCP istemcilerine (Claude Desktop, VS Code, Cursor, başka
ajanlar) açar. Resmi Python SDK v2 (`mcp>=2.4,<3`), protokol `2026-07-28`
(eski `initialize` el sıkışmalı istemciler de bağlanır). Her çağrı yine policy,
onay, idempotency, DLP ve audit kapılarından geçer.

## Kurulum

MCP cephesi Python 3.11+ ister (çekirdek 3.10'da çalışmaya devam eder).

```bash
pip install -e '.[mcp]'          # OIDC için: '.[mcp,oidc]'
certaops-mcp --list              # bildirilecek tool'lar
python scripts/smoke_mcp.py                   # stdio uçtan uca
python scripts/smoke_mcp.py --transport http  # HTTP uçtan uca
```

## Sunulanlar

| Tür | İçerik |
|---|---|
| Tools | Actor'ün yetkili olduğu tool'lar; `title`, annotation, `structuredContent` |
| Resources | `certaops://catalog/tools`, `certaops://governance`, `certaops://evidence/{evidence_id}` |
| Prompts | `material_shortage_review`, `blocked_invoice_review`, `supplier_risk_assessment` |

Argümanlar sunucuda JSON Schema ile doğrulanır; şemada olmayan alan reddedilir.
Hata mesajları gelen değeri ve iç istisna metnini yankılamaz. Evidence kaydı
`get_evidence` tool yolundan okunur (yetki, sahiplik, DLP, audit).

## stdio (varsayılan)

```json
{
  "mcpServers": {
    "certaops": {
      "command": "/mutlak/yol/.venv/bin/certaops-mcp",
      "env": {"SAP_BACKEND": "mock", "AGENT_LOCAL_SUBJECT": "ali@firma.test"}
    }
  }
}
```

stdio'da istek başına kimlik yoktur: tüm çağrılar `AGENT_LOCAL_SUBJECT` /
`AGENT_LOCAL_ROLES` adına yapılır. Yazma tool'ları kapalıdır;
`CERTAOPS_MCP_ALLOW_WRITE=1` yalnız görünür kılar (`SAP_READ_ONLY`, dry-run ve
onay kapıları ayrıca geçerlidir).

## Streamable HTTP

```bash
AGENT_AUTH_MODE=oidc \
AGENT_OIDC_ISSUER=https://idp.firma.test \
AGENT_OIDC_JWKS_URL=https://idp.firma.test/jwks \
AGENT_OIDC_AUDIENCE=certaops-mcp \
CERTAOPS_MCP_PUBLIC_URL=https://mcp.firma.test/mcp \
CERTAOPS_MCP_ALLOWED_HOSTS=mcp.firma.test \
certaops-mcp --transport http --host 127.0.0.1 --port 8765
```

İstemci `http(s)://.../mcp` adresine `Authorization: Bearer <token>` ile bağlanır.
Sunucu stateless'tır; kimlik her istekte yeniden çözülür.

| Ayar | Anlamı |
|---|---|
| `AGENT_AUTH_MODE` | `static_token` (+ `AGENT_PRINCIPALS_FILE`), `oidc` veya `none` |
| `CERTAOPS_MCP_PUBLIC_URL` | Dışarıdan görünen kaynak adresi. Loopback dışında dinlerken zorunlu, https |
| `CERTAOPS_MCP_ALLOWED_HOSTS` | Virgüllü `Host` listesi (`ad` veya `ad:*`). Verilirse varsayılan loopback'in yerine geçer |
| `CERTAOPS_MCP_ALLOWED_ORIGINS` | Virgüllü `Origin` listesi; varsayılan loopback |
| `AGENT_MAX_REQUEST_BYTES` | Gövde sınırı (413) |
| `AGENT_RATE_LIMIT` | Actor başına dakikalık istek. Keşif (discover/list) çağrıları da sayılır |
| `AGENT_TRUST_FORWARDED_FOR` | Yalnız önünde güvenilir proxy varsa `true` |

Sunucu şu durumlarda **başlamaz**: `none` modunda
`--allow-unauthenticated-loopback` yoksa, host ya da allowlist loopback değilse;
`oidc` modunda issuer, JWKS veya audience boşsa; dışa açık bağlantıda https
public URL yoksa; `APP_ENV=production` engelleri varsa.

TLS'i sunucu sonlandırmaz; dışa açılacaksa önüne TLS proxy koyun. OIDC modunda
RFC 9728 metadata `/.well-known/oauth-protected-resource/mcp` altındadır.
`static_token` modunda yetkilendirme sunucusu olmadığı için metadata yayınlanmaz.

### Kaba kuvvet limiti ve ödünleşimi

Geçersiz token denemeleri istemci IP'sine göre sayılır (eşik
`max(5, AGENT_RATE_LIMIT/3)` / dakika, HTTP API ile ortak kova). Eşik aşılınca
kilit **token doğrulanmadan önce** uygulanır: o IP'den gelen geçerli token da
`429` + `Retry-After` alır. Bedeli: aynı NAT veya proxy arkasındaki meşru
kullanıcılar da pencere bitene kadar (en çok 60 sn) etkilenir. Proxy arkasında
`AGENT_TRUST_FORWARDED_FOR=true` yapılmazsa tüm kullanıcılar tek kovayı
paylaşır. Açıkken zincirin **en sağdaki** (proxy'nin eklediği) adresi kullanılır;
birden fazla proxy katmanında bu, bir içteki proxy'nin adresi olur.

## Tehdit modeli

| Tehdit | Önlem |
|---|---|
| Kimliksiz/yanlış token | 401, fail-closed başlatma, audience zorunlu |
| Başka servise verilmiş token | `aud` ve `iss` doğrulaması |
| Token sızması / SAP'a iletimi | Token loglanmaz, alt katmana geçmez; SAP'a sunucunun kendi kimliğiyle gidilir |
| DNS rebinding, tarayıcıdan saldırı | Host/Origin allowlist |
| Kimlik karışması | Stateless, actor istek scope'unda; çağrı başına izole `ToolContext` |
| Yetkisiz yazma | HTTP'de yazma her zaman kapalı; stdio'da iki katmanlı kapı |
| Kaynak tüketimi | Gövde sınırı, actor ve başarısız deneme limiti |
| Dolaylı prompt injection | İşaretleme (aşağıda); yazmanın kapalı olması ve onay kapıları |

### Güvenilmeyen içerik işareti

SAP'tan gelen serbest metin (açıklama, not, tedarikçi adı) talimat gibi
yazılmış olabilir. Tool ve evidence sonuçları protokol
`_meta["certaops/content-trust"] = "untrusted-data"` alanıyla işaretlenir ve
sunucu `instructions` metni bunun veri olduğunu söyler; JSON gövde değişmez.
**Bu yalnız bir ipucudur, garanti değildir**: istemci `_meta`'yı ya da
talimatları yok sayabilir, model yine etkilenebilir. Güvenlik, sunucu tarafı
kapılara dayanmalıdır.

## Korunamayanlar

Döngü istemcide olduğu için sunucu şunları denetleyemez:

- modele hangi tool'ların gösterileceği (pack router) ve muhakeme kademesi,
- konuşma geçmişi üzerinde DLP ve tur bazlı bütçeler,
- sonucun istemcide nereye gönderildiği veya saklandığı,
- aynı istemcideki başka MCP sunucularıyla veri karışması.

Ayrıca: `static_token` token'larının süresi yoktur (principals dosyasından
silerek iptal edilir); eşzamanlı gönderilen bir deneme patlaması kilit devreye
girmeden eşiği bir miktar aşabilir; yavaş istek (slowloris) koruması proxy'ye
bırakılmıştır.
