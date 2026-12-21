"""Simulador de telemetria GPS — gera dados falsos de motos em Salvador/BA.

Serve para demonstrar a API sem hardware: cria pontos plausíveis andando
por bairros reais de Salvador (coordenadas aproximadas) e, no modo CLI,
envia cada ponto para a API via HTTP, como um rastreador de verdade faria.

Uso como biblioteca (a API usa para o seed e para o botão do dashboard):
    from simulator import generate_points
    pontos = generate_points(rounds=10)

Uso como programa (com a API rodando em outro terminal):
    python simulator.py --rounds 20 --interval 1
    python simulator.py --url http://127.0.0.1:5000 --rounds 5 --interval 0
"""

import argparse
import json
import math
import random
import time
import urllib.request
from datetime import datetime, timedelta, timezone

# Motos fictícias: rastreador, placa, ponto de partida (lat, lng) em
# Salvador e status inicial na frota. São 15 motos espalhadas por bairros
# da cidade: 12 normais, 2 em alerta de furto/roubo e 1 inválida para
# circulação. Cenários de demonstração (ver generate_points): a primeira
# sai da cerca virtual acelerando, a segunda passa do limite de
# velocidade, a última está com a bateria do rastreador baixa, as duas
# em furto/roubo alertam a cada telemetria e a inválida fica parada até
# sair circulando no fim da simulação.
DEVICES = [
    # device_id, placa, latitude, longitude, bairro, status inicial
    ("GT06-1001", "ABC1D23", -12.9714, -38.5014, "Centro", "normal"),
    ("GT06-1002", "DEF2E45", -13.0010, -38.5070, "Barra", "normal"),
    ("TK103-2041", "GHI3F67", -12.9350, -38.4750, "Brotas", "furto_roubo"),
    ("ST43-3301", "JKL4G89", -12.8930, -38.4400, "Pirajá", "normal"),
    ("GT06-1003", "MNO5H01", -12.9790, -38.4550, "Pituba", "normal"),
    ("TK103-2042", "PQR6J34", -13.0100, -38.4870, "Rio Vermelho", "normal"),
    ("ST43-3302", "STU7K56", -13.0040, -38.5060, "Ondina", "furto_roubo"),
    ("GT06-1004", "VWX8L78", -12.9890, -38.5220, "Campo Grande", "normal"),
    ("TK103-2043", "YZA9M90", -12.9740, -38.5140, "Nazaré", "normal"),
    ("ST43-3303", "BCD0N12", -12.9500, -38.4910, "Liberdade", "normal"),
    ("GT06-1005", "EFG1P34", -12.9560, -38.4560, "Cabula", "invalida"),
    ("TK103-2044", "HIJ2Q56", -12.9940, -38.4540, "Costa Azul", "normal"),
    ("ST43-3304", "KLM3R78", -13.0050, -38.4660, "Amaralina", "normal"),
    ("GT06-1006", "NOP4S90", -12.9690, -38.4380, "Imbuí", "normal"),
    ("TK103-2045", "QRS5T12", -12.9420, -38.4900, "São Caetano", "normal"),
]

# Status inicial de cada rastreador da frota simulada. A API usa isto só
# quando o dispositivo ainda não existe no banco (seed e primeira
# simulação); marcações feitas depois pela API nunca são sobrescritas.
INITIAL_DEVICE_STATUSES = {d[0]: d[5] for d in DEVICES}

# Uma das motos "foge" da cerca virtual no fim da simulação (vai para
# Lauro de Freitas, fora do raio padrão) para o alerta aparecer na demo.
ESCAPE_TARGET = (-12.8940, -38.3270)  # Lauro de Freitas/BA


def _move(lat, lng, heading_deg, distance_m):
    """Desloca um ponto (lat, lng) por distance_m metros na direção dada."""
    earth_radius_m = 6_371_000
    angular = distance_m / earth_radius_m
    heading = math.radians(heading_deg)
    lat_rad = math.radians(lat)
    lng_rad = math.radians(lng)

    new_lat = math.asin(
        math.sin(lat_rad) * math.cos(angular)
        + math.cos(lat_rad) * math.sin(angular) * math.cos(heading)
    )
    new_lng = lng_rad + math.atan2(
        math.sin(heading) * math.sin(angular) * math.cos(lat_rad),
        math.cos(angular) - math.sin(lat_rad) * math.sin(new_lat),
    )
    return math.degrees(new_lat), math.degrees(new_lng)


def generate_points(rounds=12, seed=42, start=None):
    """Gera `rounds` pontos por moto, em ordem cronológica.

    Retorna uma lista de dicts no formato aceito por POST /api/telemetry.
    Com seed fixa a saída é determinística (bom para testes e demo).
    """
    rng = random.Random(seed)
    start = start or (datetime.now(timezone.utc) - timedelta(minutes=rounds))
    points = []

    for index, (device_id, plate, lat, lng, _bairro, status) in enumerate(DEVICES):
        heading = rng.uniform(0, 360)
        battery = rng.uniform(55, 98)
        # A última moto começa com bateria baixa para gerar alerta na demo.
        if index == len(DEVICES) - 1:
            battery = 18.0

        for step in range(rounds):
            recorded_at = start + timedelta(minutes=step)

            if index == 0 and step >= rounds - 3:
                # Moto 1 sai da cerca: caminha em direção a Lauro de Freitas.
                fraction = (step - (rounds - 4)) / 3
                cur_lat = lat + (ESCAPE_TARGET[0] - lat) * fraction
                cur_lng = lng + (ESCAPE_TARGET[1] - lng) * fraction
                speed = 88.0  # também passa do limite padrão de 80 km/h
            elif index == 1 and step >= rounds - 3:
                # Moto 2 acelera acima do limite padrão de 80 km/h no fim
                # da simulação, mas continua dentro da cerca virtual.
                heading += rng.uniform(-35, 35)
                speed = 92.0
                distance_m = speed * 1000 / 60  # 1 minuto de deslocamento
                lat, lng = _move(lat, lng, heading, distance_m)
                cur_lat, cur_lng = lat, lng
            elif status == "invalida" and step < rounds - 2:
                # Moto inválida para circulação fica parada, ignição
                # desligada — sem alerta enquanto não circular.
                speed = 0.0
                cur_lat, cur_lng = lat, lng
            elif status == "invalida":
                # No fim alguém sai com ela mesmo inválida: ignição ligada
                # e em movimento geram o alerta de circulação inválida.
                heading += rng.uniform(-35, 35)
                speed = 35.0
                distance_m = speed * 1000 / 60
                lat, lng = _move(lat, lng, heading, distance_m)
                cur_lat, cur_lng = lat, lng
            else:
                heading += rng.uniform(-35, 35)
                speed = round(rng.uniform(0, 62), 1)
                distance_m = speed * 1000 / 60  # 1 minuto de deslocamento
                lat, lng = _move(lat, lng, heading, distance_m)
                cur_lat, cur_lng = lat, lng

            battery = max(3.0, battery - rng.uniform(0.1, 0.6))
            points.append(
                {
                    "device_id": device_id,
                    "plate": plate,
                    "latitude": round(cur_lat, 6),
                    "longitude": round(cur_lng, 6),
                    "speed_kmh": round(speed, 1),
                    "battery_pct": round(battery, 1),
                    "ignition": speed > 0,
                    "timestamp": recorded_at.isoformat(),
                }
            )

    points.sort(key=lambda p: p["timestamp"])
    return points


def post_point(url, point):
    """Envia um ponto para a API e retorna a resposta decodificada."""
    request = urllib.request.Request(
        url.rstrip("/") + "/api/telemetry",
        data=json.dumps(point).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Simulador de telemetria GPS")
    parser.add_argument("--url", default="http://127.0.0.1:5000",
                        help="URL base da API (padrão: http://127.0.0.1:5000)")
    parser.add_argument("--rounds", type=int, default=12,
                        help="pontos gerados por moto (padrão: 12)")
    parser.add_argument("--interval", type=float, default=1.0,
                        help="segundos entre envios (padrão: 1)")
    args = parser.parse_args()

    points = generate_points(rounds=args.rounds, start=datetime.now(timezone.utc))
    for point in points:
        result = post_point(args.url, point)
        alerts = result.get("alerts", [])
        suffix = f"  ALERTAS: {[a['type'] for a in alerts]}" if alerts else ""
        print(
            f"{point['device_id']} {point['plate']} "
            f"({point['latitude']:.5f}, {point['longitude']:.5f}) "
            f"{point['speed_kmh']} km/h bateria {point['battery_pct']}%{suffix}"
        )
        if args.interval > 0:
            time.sleep(args.interval)
    print(f"Pronto: {len(points)} pontos enviados para {args.url}")


if __name__ == "__main__":
    main()
