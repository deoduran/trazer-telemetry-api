# Changelog

## Não publicado

- Status de frota por moto, persistido no banco: `normal`, `furto_roubo`
  (alerta de furto/roubo) e `invalida` (inválida para circulação), com
  endpoint `PATCH /api/devices/<device_id ou placa>/status` para marcar e
  desmarcar (status inválido volta 400, moto inexistente volta 404).
- Novos alertas automáticos: `furto_roubo`, gerado a cada telemetria de
  moto em alerta de furto/roubo, e `circulacao_invalida`, gerado quando
  moto inválida envia telemetria com ignição ligada ou em movimento.
- Frota simulada de 15 motos agora tem exatamente 2 em furto/roubo
  (GHI3F67/Brotas e STU7K56/Ondina), 1 inválida para circulação
  (EFG1P34/Cabula, parada até sair circulando no fim da simulação) e
  12 normais; cenários de cerca, velocidade e bateria mantidos.
- Dashboard destaca os status: marcador vermelho pulsante e selo para
  furto/roubo, marcador cinza e selo próprio para a inválida, status no
  popup do mapa e na lista de motos.
- Frota simulada ampliada de 5 para 15 motos fictícias, espalhadas por
  bairros de Salvador (Centro, Barra, Brotas, Pirajá, Pituba, Rio Vermelho,
  Ondina, Campo Grande, Nazaré, Liberdade, Cabula, Costa Azul, Amaralina,
  Imbuí e São Caetano), cada uma com rastreador e placa próprios.
- Cenários de demonstração mantidos e reforçados: uma moto sai da cerca
  virtual acelerando, outra passa do limite de velocidade dentro da cerca
  e outra está com a bateria do rastreador baixa; as outras 12 rodam em
  operação normal.
- Seed inicial, README e testes atualizados para as 15 motos
  (180 pontos de exemplo: 15 motos × 12 pontos).

## 0.1.0 — 2026-12-21

- Primeira versão: API REST de telemetria GPS em Flask + SQLite.
- Ingestão de telemetria com validação de entrada (coordenadas, velocidade,
  bateria, campos obrigatórios) e erros 400 com detalhe por campo.
- Alertas automáticos de cerca virtual circular, excesso de velocidade e
  bateria baixa, com limites configuráveis por variável de ambiente.
- Histórico de telemetria por rastreador e última posição de cada moto.
- Simulador de telemetria de motos em Salvador/BA (biblioteca, CLI e botão
  no dashboard), sem precisar de hardware.
- Dashboard com mapa (Leaflet/OpenStreetMap), motos e alertas recentes.
- Testes automatizados com `unittest` cobrindo ingestão, validação,
  os três tipos de alerta, histórico e simulador.

## Não publicado

- Demo pública clicável publicada: https://muse.ai/s/tracker-telemetry-api-demo-ft6xkxb8s9h0xf/ETDRAa47KF8WL76Y_ZLWPMWPOK7rnhcOAU4i2G2y0eo
