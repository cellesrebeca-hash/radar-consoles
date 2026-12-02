# 🎮 Radar de Consoles — Xbox Series S e PlayStation 5

Monitor automático de preços de consoles novos em lojas brasileiras confiáveis, com alertas no
Telegram, histórico em banco SQLite e painel web. **Não usa IA nem créditos do Claude**: todas as
consultas, comparações e regras são feitas em Python puro (biblioteca padrão, zero dependências).

---

## 1. O que o sistema faz

| Etapa | Como |
|---|---|
| Coleta | KaBuM! (API pública do catálogo) e Zoom (comparador que agrega Amazon, Magazine Luiza, Casas Bahia, Ponto, Fast Shop, Carrefour, Webcontinental...). Mercado Livre pela API oficial, opcional. |
| Identificação | Classificador por regras: Xbox Series S 512 GB / 1 TB / outras; PS5 Slim com leitor, Slim Digital, modelo original com leitor, Digital 825 GB, PS5 Pro. Rejeita Series X, Xbox One/360, PS4, controles, jogos, Portal, usados, recondicionados, vitrine e open box. |
| Confiabilidade | Alta / Média / Baixa conforme loja, quem vende (loja x terceiro), garantia e sinais de importação. |
| Falsas promoções | Compara com o histórico próprio de cada oferta (mediana de 30 dias), detecta "aumenta-e-baixa" (preço inflado nos 14 dias anteriores) e preço "bom demais" (< 55% da mediana do mercado). |
| Alertas | Telegram, imediatamente, apenas para ofertas ≤ R$ 3.000, disponíveis, de confiabilidade Alta/Média e sem sinais de golpe. Sem repetição: novo alerta só se o preço cair ≥ 3% ou ≥ R$ 50. |
| Histórico | SQLite: registro a cada mudança de preço + 1 ponto por dia por oferta. |
| Painel | Página HTML (docs/index.html): resumo por console, status das fontes, promoções, ofertas atuais, ofertas que precisam de verificação, estatísticas e gráficos. |
| Relatório diário | Resumo no Telegram 1x por dia (padrão: a partir das 9h de Brasília). |

Faixas: **EXCELENTE** ≤ R$ 2.000 · **ÓTIMA** ≤ R$ 2.300 · **MUITO BOA** ≤ R$ 2.600 · **BOA** ≤ R$ 2.800 ·
**DENTRO DO ORÇAMENTO** ≤ R$ 3.000. Acima de R$ 3.000 nunca vira alerta.

### Cobertura real das lojas (testada em 01/12/2026)

| Loja | Situação | Como é coberta |
|---|---|---|
| KaBuM! | ✅ funciona | Direto (API do catálogo: Pix, cartão, parcelamento, vendedor, garantia, frete grátis) |
| Amazon | ✅ via comparador | Zoom. Acesso direto bloqueado para robôs (HTTP 503). API oficial (PA-API) exige conta de Associado com vendas. |
| Magazine Luiza, Casas Bahia, Ponto, Fast Shop, Carrefour | ✅ via comparador, quando o Zoom tiver oferta | Os sites bloqueiam robôs (HTTP 403) — não contornamos. |
| Mercado Livre | ⚙️ depende de configuração | API oficial; desde 2025 exige credenciais de app. Ainda **não testado** (precisa do seu app). |
| Pichau, TerabyteShop | ❌ bloqueiam robôs (Cloudflare "Just a moment") | Aparecem só se o Zoom listar |
| Bemol | ❌ robots.txt proíbe `/api/` | Aparece só se o Zoom listar |
| GK InfoStore, Havan | ❌ HTTP 403/404 | Aparecem só se o Zoom listar |
| Shopee, lojas oficiais PlayStation/Xbox | ❌ sem acesso automatizado legítimo / sem venda direta de console | — |

Limitações honestas do comparador: o Zoom informa o preço **à vista**, mas não o vendedor exato,
parcelamento ou frete (dependem do CEP). Esses alertas dizem "confirme no site da loja".

---

## 2. Custos estimados

| Item | Opção recomendada | Custo mensal |
|---|---|---|
| Execução 24h | GitHub Actions (repositório público) | **R$ 0** |
| Banco de dados | SQLite salvo no próprio repositório | **R$ 0** |
| Painel | GitHub Pages | **R$ 0** |
| Telegram Bot API | — | **R$ 0** |
| APIs de preço | KaBuM e Zoom públicos; API do Mercado Livre gratuita | **R$ 0** |
| IA / Claude | Não usado nas verificações | **R$ 0** |
| **Total** | | **R$ 0** |

Uso estimado: ~24 execuções/dia × ~1 min ≈ 750 min/mês (repositórios públicos não têm limite de
minutos; privados têm 2.000 min/mês grátis, mas aí o GitHub Pages exige plano pago).

Alternativas:
- **VPS barata** (ex.: Hetzner CX22 ≈ € 4/mês ≈ R$ 25–30/mês; ou VPS brasileira de ~R$ 30/mês): sem
  nenhuma ambiguidade de termos de uso e IP fixo. Roda com `python -m radar loop` (seção 6).
- **Oracle Cloud Always Free** (R$ 0): exige cartão para cadastro; a Oracle pode recuperar instâncias
  gratuitas ociosas, então é menos previsível.
- **Seu próprio PC** (R$ 0): só monitora enquanto estiver ligado.

> Observação sobre o GitHub: os termos do Actions pedem que ele seja usado para o projeto do
> repositório; aqui o repositório *é* o monitor e o volume é baixo (~16 requisições/hora), um uso
> comum ("git scraping"). Se preferir zero ambiguidade, use a VPS. Além disso, o GitHub desativa
> agendamentos de repositórios públicos sem atividade por 60 dias — os commits automáticos de dados
> contam como atividade, mas confira de vez em quando a aba Actions.

---

## 3. Configurar o Telegram (≈ 3 minutos)

1. No Telegram, abra **@BotFather** → envie `/newbot` → escolha um nome e um usuário terminado em `bot`.
2. Ele responde com um **token** (algo como `123456789:AA...`). Guarde: é a senha do seu bot.
3. Abra o seu bot recém-criado, toque em **Iniciar** e mande qualquer mensagem (ex.: "oi").
4. Na pasta do projeto, copie `.env.example` para `.env` e preencha `TELEGRAM_BOT_TOKEN=`.
5. Descubra o seu chat ID:
   ```powershell
   python -m radar telegram-setup
   ```
   Copie o número exibido para `TELEGRAM_CHAT_ID=` no `.env`.
6. Teste:
   ```powershell
   python -m radar telegram-test
   ```
   ```powershell
   python -m radar test-alert
   ```
   O segundo envia um alerta de exemplo marcado como **TESTE** para você ver o formato.

Nunca coloque o token no código nem em arquivos enviados ao GitHub — o `.env` já está no `.gitignore`.

---

## 4. Colocar no ar 24h no GitHub (grátis)

1. Crie uma conta em https://github.com (se ainda não tiver).
2. Crie um repositório **público** vazio, por exemplo `radar-consoles` (sem README).
3. Na pasta do projeto:
   ```powershell
   git init -b main
   ```
   ```powershell
   git add .
   ```
   ```powershell
   git commit -m "Radar de Consoles"
   ```
   ```powershell
   git remote add origin https://github.com/SEU_USUARIO/radar-consoles.git
   ```
   ```powershell
   git push -u origin main
   ```
4. No GitHub: **Settings → Secrets and variables → Actions → New repository secret** e crie:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - (opcional) `ML_CLIENT_ID` e `ML_CLIENT_SECRET`
5. (Opcional) Na aba **Variables** do mesmo menu, ajuste `RADAR_MAX_PRICE`,
   `RADAR_INTERVAL_PRIORITY_MIN`, `RADAR_INTERVAL_SECONDARY_MIN`.
6. **Settings → Pages** → *Deploy from a branch* → branch `main`, pasta `/docs` → Save.
   O painel fica em `https://SEU_USUARIO.github.io/radar-consoles/`.
7. Aba **Actions** → workflow "Radar de Consoles" → **Run workflow** (marque *force*) para o primeiro
   ciclo. Depois disso ele roda sozinho a cada hora.
8. **Confira o primeiro ciclo**: no painel, a tabela de fontes deve mostrar "ok" para KaBuM e Zoom.
   As máquinas do GitHub ficam nos EUA; se alguma loja recusar esse IP, aparecerá "erro" ali — nesse
   caso, use a VPS ou o PC.

---

## 5. Mercado Livre (opcional)

1. Acesse https://developers.mercadolivre.com.br → *Criar aplicação* (gratuito; usa sua conta do ML).
2. Preencha nome/descrição; em *Redirect URI* pode usar `https://localhost`.
3. Copie **Client ID** e **Client Secret** para `ML_CLIENT_ID` / `ML_CLIENT_SECRET` (no `.env` e nos
   Secrets do GitHub).
4. Teste: `python -m radar run --force --only mercadolivre`. Se o Mercado Livre recusar a busca para o
   seu app, a fonte aparece com erro no painel e o resto continua funcionando normalmente.

---

## 6. Uso local / VPS

Requisito: Python 3.10+ (nenhum pacote extra).

| Comando | Para quê |
|---|---|
| `python -m radar run` | Um ciclo (só fontes cujo intervalo venceu) |
| `python -m radar run --force` | Consulta tudo agora |
| `python -m radar loop` | Roda para sempre (VPS/PC), checando a cada 5 min o que venceu |
| `python -m radar status` | Menores preços e status no terminal |
| `python -m radar report` | Envia a análise diária agora |
| `python -m radar dashboard` | Regenera `docs/index.html` |
| `python -m unittest discover -s tests -t .` | Testes automáticos |

**Windows (Agendador de Tarefas)** — executa a cada hora enquanto o PC estiver ligado:
```powershell
schtasks /Create /SC HOURLY /TN "RadarConsoles" /TR "cmd /c cd /d \"C:\Users\celle\Downloads\radar video games\" && python -m radar run"
```

**Linux (VPS) com systemd** — `/etc/systemd/system/radar.service`:
```ini
[Unit]
Description=Radar de Consoles
After=network-online.target
[Service]
WorkingDirectory=/opt/radar
ExecStart=/usr/bin/python3 -m radar loop
Restart=always
[Install]
WantedBy=multi-user.target
```
Depois: `sudo systemctl enable --now radar`.

---

## 7. Configurações (variáveis de ambiente / `.env`)

| Variável | Padrão | Significado |
|---|---|---|
| `RADAR_MAX_PRICE` | 3000 | Orçamento máximo |
| `RADAR_INTERVAL_PRIORITY_MIN` | 60 | Intervalo das fontes prioritárias (KaBuM, Zoom, ML) |
| `RADAR_INTERVAL_SECONDARY_MIN` | 120 | Intervalo das fontes secundárias |
| `RADAR_INTERVAL_<FONTE>_MIN` | — | Intervalo próprio de uma fonte (ex.: `RADAR_INTERVAL_ZOOM_MIN=120`) |
| `RADAR_INTERVAL_DISCOVERY_MIN` | 1440 | Busca de novos produtos no Zoom |
| `RADAR_REALERT_DROP_PCT` / `_ABS` | 3 / 50 | Queda mínima para re-alertar a mesma oferta |
| `RADAR_DAILY_REPORT` / `_HOUR` | 1 / 9 | Análise diária no Telegram |
| `RADAR_SUSPICIOUS_RATIO` | 0.55 | Abaixo disso × mediana = oferta suspeita |
| `RADAR_SOURCE_ZOOM` / `RADAR_SOURCE_KABUM` | 1 | 0 desativa a fonte |

---

## 8. Estrutura

```
radar/
  config.py        configurações (env/.env)
  http.py          cliente HTTP educado: robots.txt, limite por host, sem contornar bloqueios
  classify.py      identificação da versão do console (regras)
  stores.py        lojas verificadas e cálculo de confiabilidade
  sources/         kabum.py, zoom.py, mercadolivre.py
  db.py            SQLite (histórico, alertas, status)
  engine.py        ciclo, falsas promoções, ranking, alertas, relatório diário
  telegram.py      Telegram Bot API
  dashboard.py     painel HTML
tests/             testes automáticos
.github/workflows/monitor.yml   agendamento 24h no GitHub Actions
data/radar.sql     histórico versionado (gerado automaticamente)
docs/index.html    painel (gerado automaticamente)
```

Boas práticas adotadas: User-Agent que identifica o robô, respeito ao robots.txt (com curingas), no
máximo 1 requisição a cada 3 s por site, ~16 requisições por hora no total, nenhuma tentativa de
contornar CAPTCHA/bloqueio, e nenhum preço ou link inventado — tudo vem das páginas/APIs consultadas.
