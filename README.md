# Tracker Telemetry API

**Demo que abre direto no celular, sem instalar nada:** https://muse.ai/s/tracker-telemetry-api-demo-ft6xkxb8s9h0xf/ETDRAa47KF8WL76Y_ZLWPMWPOK7rnhcOAU4i2G2y0eo


API REST que recebe telemetria de rastreadores GPS instalados em motos — posição, velocidade, bateria e ignição — guarda o histórico e gera alertas automáticos de **cerca virtual**, **excesso de velocidade**, **bateria baixa**, **furto/roubo** e **circulação inválida**. Cada moto tem um status na frota (normal, em alerta de furto/roubo ou inválida para circulação). Inclui dashboard com mapa e um simulador de telemetria para demonstrar sem hardware.

> **Atenção:** todos os dados do projeto são fictícios. O projeto foi inspirado no trabalho real com IoT e instalação de rastreadores GPS em frota de motos, mas não usa nenhum dado real de empresa, cliente ou veículo.

Histórico de atualizações em [CHANGELOG.md](CHANGELOG.md).

## Por que este projeto

Trabalho com IoT em frota de motos: controle de estoque de rastreadores GPS e instalação nos veículos. Este projeto pega a outra ponta desse mundo — o que acontece depois que o rastreador está instalado e começa a enviar dados. Ele complementa o [gestao-frota-motos](https://github.com/deoduran/gestao-frota-motos) (cadastro e estoque) mostrando outra habilidade: **API REST com ingestão de dados, validação, regras de alerta e visualização em mapa**.

## O que a API faz

- **Ingestão de telemetria** — `POST /api/telemetry` recebe o ponto do rastreador e valida tudo: latitude entre -90 e 90, longitude entre -180 e 180, velocidade entre 0 e 300 km/h, bateria entre 0 e 100%. Dado inválido volta **400** com o erro detalhado por campo e não é salvo.
- **Alertas automáticos** — cada ponto é conferido contra as regras:
  - **Cerca virtual** circular (padrão: Centro de Salvador/BA, raio de 12 km) — alerta ao sair;
  - **Excesso de velocidade** (padrão: acima de 80 km/h);
  - **Bateria baixa** do rastreador (padrão: abaixo de 20%);
  - **Furto/roubo** — moto marcada em alerta de furto/roubo gera alerta a cada telemetria recebida, com posição, velocidade e ignição (o rastreador denunciando onde ela está);
  - **Circulação inválida** — moto marcada inválida para circulação (documentação irregular, fora de circulação) gera alerta se enviar telemetria com ignição ligada ou em movimento; parada e desligada, não gera.
- **Status da moto** — cada rastreador tem status persistido no banco: `normal`, `furto_roubo` ou `invalida`, marcável e desmarcável pela API (ver endpoint abaixo).
- **Histórico por moto** — todos os pontos de um rastreador, do mais recente para o mais antigo.
- **Última posição e status** de cada rastreador, para alimentar o mapa.
- **Dashboard** com mapa (Leaflet + OpenStreetMap), círculo da cerca virtual, lista de motos com selo de status e alertas recentes, atualizando sozinho a cada 5 segundos. Moto em furto/roubo aparece com marcador vermelho pulsante e destaque na lista; a inválida, com marcador cinza e selo próprio.
- **Simulador** — gera telemetria falsa de 15 motos andando por bairros de Salvador: **12 normais, 2 em alerta de furto/roubo e 1 inválida para circulação**. Cenários de demonstração para os alertas aparecerem: uma sai da cerca virtual acelerando, outra passa do limite de velocidade, outra está com a bateria do rastreador baixa, as duas em furto/roubo alertam a cada ponto e a inválida fica parada até sair circulando no fim da simulação. O banco já nasce populado com essa frota de exemplo (15 motos, 12 pontos de cada uma).

## Tecnologias

- **Python 3.12** + **Flask 3** (única dependência)
- **SQLite** via `sqlite3` da biblioteca padrão (banco criado automaticamente, sem configuração)
- HTML + CSS + JavaScript puro no dashboard, mapa com Leaflet via CDN

## Como rodar

```bash
# 1. Clone o repositório
git clone https://github.com/deoduran/tracker-telemetry-api.git
cd tracker-telemetry-api

# 2. Crie e ative o ambiente virtual
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Instale a dependência
pip install -r requirements.txt

# 4. Suba a API (o banco é criado e populado com dados simulados)
flask --app app run --debug      # ou: python app.py
```

Abra <http://127.0.0.1:5000> para ver o dashboard. Clique em **"Simular nova rodada de telemetria"** para gerar pontos novos, ou rode o simulador como um rastreador de verdade, em outro terminal:

```bash
python simulator.py --rounds 20 --interval 1
```

## Endpoints

| Método | Rota | O que faz |
| --- | --- | --- |
| `GET` | `/` | Dashboard com mapa |
| `GET` | `/api/health` | Saúde da API |
| `GET` | `/api/config` | Cerca virtual e limites configurados |
| `POST` | `/api/telemetry` | Recebe um ponto de telemetria |
| `GET` | `/api/telemetry?device_id=GT06-1001&limit=50` | Pontos recentes (filtro opcional) |
| `GET` | `/api/devices` | Última posição e status de cada rastreador |
| `PATCH` | `/api/devices/<device_id ou placa>/status` | Marca o status da moto: `normal`, `furto_roubo` ou `invalida` |
| `GET` | `/api/devices/<device_id>/history` | Histórico de um rastreador |
| `GET` | `/api/alerts?type=speeding&limit=15` | Alertas (filtros: `device_id`, `type`) |
| `POST` | `/api/simulate` | Insere telemetria simulada (`{"rounds": 6}`) |

### Exemplo: enviar telemetria

```bash
curl -X POST http://127.0.0.1:5000/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{
    "device_id": "GT06-1001",
    "plate": "ABC1D23",
    "latitude": -12.9714,
    "longitude": -38.5014,
    "speed_kmh": 95,
    "battery_pct": 15,
    "ignition": true,
    "timestamp": "2026-12-21T12:00:00+00:00"
  }'
```

Resposta `201` com o ponto salvo e os alertas gerados (neste exemplo: excesso de velocidade e bateria baixa). Campos obrigatórios: `device_id`, `latitude`, `longitude`, `speed_kmh`, `battery_pct`. Opcionais: `plate`, `ignition` (padrão `false`) e `timestamp` ISO 8601 (padrão: horário do servidor).

### Exemplo: dado inválido

```bash
curl -X POST http://127.0.0.1:5000/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{"device_id": "GT06-1001", "latitude": 999, "longitude": -38.5,
       "speed_kmh": -5, "battery_pct": 150}'
```

Resposta `400`:

```json
{
  "error": "telemetria inválida",
  "fields": {
    "latitude": "deve estar entre -90 e 90",
    "speed_kmh": "deve estar entre 0 e 300",
    "battery_pct": "deve estar entre 0 e 100"
  }
}
```

### Exemplo: marcar furto/roubo (e desmarcar)

```bash
# Coloca a moto em alerta de furto/roubo (aceita device_id ou placa)
curl -X PATCH http://127.0.0.1:5000/api/devices/ABC1D23/status \
  -H "Content-Type: application/json" \
  -d '{"status": "furto_roubo"}'

# Moto recuperada: volta ao normal
curl -X PATCH http://127.0.0.1:5000/api/devices/ABC1D23/status \
  -H "Content-Type: application/json" \
  -d '{"status": "normal"}'

# Inválida para circulação
curl -X PATCH http://127.0.0.1:5000/api/devices/GT06-1001/status \
  -H "Content-Type: application/json" \
  -d '{"status": "invalida"}'
```

Status fora de `normal`/`furto_roubo`/`invalida` volta **400**; moto/rastreador que não existe volta **404**. A partir da marcação, a telemetria dessa moto gera os alertas de furto/roubo ou circulação inválida descritos acima, consultáveis em `GET /api/alerts?type=furto_roubo` e `GET /api/alerts?type=circulacao_invalida`.

## Configuração

Limites e cerca virtual são configuráveis por variável de ambiente, sem mexer no código:

| Variável | Padrão | Significado |
| --- | --- | --- |
| `GEOFENCE_LAT` / `GEOFENCE_LNG` | `-12.9714` / `-38.5014` | Centro da cerca (Salvador/BA) |
| `GEOFENCE_RADIUS_M` | `12000` | Raio da cerca em metros |
| `SPEED_LIMIT_KMH` | `80` | Limite de velocidade |
| `BATTERY_MIN_PCT` | `20` | Bateria mínima antes do alerta |

## Estrutura do projeto

```
tracker-telemetry-api/
├── app.py               # API Flask: rotas, validação, alertas, banco
├── simulator.py         # Gerador de telemetria falsa (+ CLI via HTTP)
├── requirements.txt     # Única dependência: Flask
├── templates/
│   └── dashboard.html   # Dashboard com mapa Leaflet
├── static/
│   └── style.css
└── tests/
    └── test_app.py      # Testes automatizados (unittest)
```

## Testes

```bash
python -m unittest discover -s tests -v
```

Cobrem ingestão válida, rejeição de coordenadas/velocidade/bateria inválidas e campo faltando, os cinco tipos de alerta, marcação/desmarcação de furto/roubo e inválida (incluindo status inválido 400 e moto inexistente 404), histórico por moto, última posição e status por dispositivo, dashboard, simulador e o seed com exatamente 2 motos em furto/roubo + 1 inválida + 12 normais.

## Baixar e rodar no seu computador

Qualquer pessoa roda sem conta em nada, só precisa de Python 3.10+:
baixe o ZIP (botão verde **Code** → **Download ZIP**), extraia e dê dois cliques
em `iniciar.bat` (Windows) ou rode `./iniciar.sh` (Linux/macOS).
Passo a passo completo em [COMO-INSTALAR.md](COMO-INSTALAR.md).
