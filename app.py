"""Tracker Telemetry API — Flask + SQLite.

API REST que recebe telemetria de rastreadores GPS instalados em motos
(posição, velocidade, bateria, ignição), guarda o histórico e gera
alertas automáticos de cerca virtual, excesso de velocidade, bateria
baixa, furto/roubo e circulação inválida. Cada moto tem um status
persistido (normal, furto_roubo ou invalida). Inclui dashboard com
mapa e um simulador de telemetria.

Inspirado no trabalho real com IoT e rastreadores GPS em frota de motos,
mas com dados 100% fictícios — nenhuma informação real de empresa,
cliente ou veículo.

Como rodar:
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
    pip install -r requirements.txt
    flask --app app run --debug     # ou: python app.py

O banco SQLite é criado automaticamente na primeira execução e já vem
com telemetria simulada de exemplo (veja simulator.py).

Configuração por variável de ambiente (tudo opcional):
    GEOFENCE_LAT, GEOFENCE_LNG   centro da cerca virtual (padrão: Centro
                                 de Salvador/BA)
    GEOFENCE_RADIUS_M            raio da cerca em metros (padrão: 12000)
    SPEED_LIMIT_KMH              limite de velocidade (padrão: 80)
    BATTERY_MIN_PCT              bateria mínima antes do alerta (padrão: 20)
"""

import math
import os
import sqlite3
from datetime import datetime, timezone

from flask import Flask, current_app, g, jsonify, render_template, request

from simulator import INITIAL_DEVICE_STATUSES, generate_points

# Status possíveis de uma moto na frota:
#   normal      — operação comum
#   furto_roubo — em alerta de furto/roubo; qualquer telemetria gera alerta
#   invalida    — inválida para circulação (documentação irregular etc.);
#                 telemetria com ignição ligada ou em movimento gera alerta
DEVICE_STATUSES = ("normal", "furto_roubo", "invalida")

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    plate TEXT,
    status TEXT NOT NULL DEFAULT 'normal'
        CHECK (status IN ('normal', 'furto_roubo', 'invalida')),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    plate TEXT,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    speed_kmh REAL NOT NULL,
    battery_pct REAL NOT NULL,
    ignition INTEGER NOT NULL DEFAULT 0,
    recorded_at TEXT NOT NULL,
    received_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_device_time
    ON telemetry (device_id, recorded_at);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    type TEXT NOT NULL,
    message TEXT NOT NULL,
    telemetry_id INTEGER NOT NULL REFERENCES telemetry (id),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alerts_device_time
    ON alerts (device_id, created_at);
"""

ALERT_TYPES = (
    "geofence_exit",
    "speeding",
    "low_battery",
    "furto_roubo",
    "circulacao_invalida",
)


# ---------------------------------------------------------------------------
# Banco de dados
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_device(db, device_id, plate=None, initial_status="normal"):
    """Garante a linha do dispositivo e retorna o status atual dele.

    Dispositivo novo nasce com `initial_status`; quem já existe mantém o
    status que tiver (marcação manual nunca é sobrescrita pela telemetria
    nem pelo simulador). A placa é atualizada quando informada.
    """
    row = db.execute(
        "SELECT * FROM devices WHERE device_id = ?", (device_id,)
    ).fetchone()
    now = datetime.now(timezone.utc).isoformat()
    if row is None:
        db.execute(
            "INSERT INTO devices (device_id, plate, status, updated_at)"
            " VALUES (?, ?, ?, ?)",
            (device_id, plate, initial_status, now),
        )
        return initial_status
    if plate and plate != row["plate"]:
        db.execute(
            "UPDATE devices SET plate = ?, updated_at = ? WHERE device_id = ?",
            (plate, now, device_id),
        )
    return row["status"]


def init_db(app):
    os.makedirs(os.path.dirname(app.config["DATABASE"]) or ".", exist_ok=True)
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        # Bancos criados antes da tabela de dispositivos: registra quem já
        # tinha telemetria como moto normal, sem perder o histórico.
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            """
            INSERT OR IGNORE INTO devices (device_id, plate, status, updated_at)
            SELECT device_id, MAX(plate), 'normal', ? FROM telemetry
            GROUP BY device_id
            """,
            (now,),
        )
        db.commit()
        if app.config["SEED_ON_START"]:
            count = db.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
            if count == 0:
                for raw in generate_points(rounds=12):
                    point, errors = validate_payload(raw)
                    if not errors:
                        _insert_point(
                            db, app.config, point,
                            initial_status=INITIAL_DEVICE_STATUSES.get(
                                point["device_id"], "normal"
                            ),
                        )
                db.commit()


# ---------------------------------------------------------------------------
# Validação de entrada
# ---------------------------------------------------------------------------

def _is_number(value):
    # bool é subclasse de int em Python; True/False não é número válido aqui.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_payload(data):
    """Valida o JSON de telemetria.

    Retorna (ponto_limpo, erros). Se `erros` não estiver vazio, o ponto
    não deve ser salvo — cada chave de `erros` é o campo com problema.
    """
    errors = {}
    if not isinstance(data, dict):
        return None, {"body": "corpo da requisição deve ser um objeto JSON"}

    device_id = data.get("device_id")
    if not isinstance(device_id, str) or not device_id.strip():
        errors["device_id"] = "obrigatório e deve ser texto não vazio"
    elif len(device_id.strip()) > 64:
        errors["device_id"] = "deve ter no máximo 64 caracteres"

    plate = data.get("plate")
    if plate is not None and (not isinstance(plate, str) or len(plate) > 16):
        errors["plate"] = "deve ser texto de até 16 caracteres"

    latitude = data.get("latitude")
    if not _is_number(latitude):
        errors["latitude"] = "obrigatória e deve ser número"
    elif not -90 <= latitude <= 90:
        errors["latitude"] = "deve estar entre -90 e 90"

    longitude = data.get("longitude")
    if not _is_number(longitude):
        errors["longitude"] = "obrigatória e deve ser número"
    elif not -180 <= longitude <= 180:
        errors["longitude"] = "deve estar entre -180 e 180"

    speed = data.get("speed_kmh")
    if not _is_number(speed):
        errors["speed_kmh"] = "obrigatória e deve ser número"
    elif not 0 <= speed <= 300:
        errors["speed_kmh"] = "deve estar entre 0 e 300"

    battery = data.get("battery_pct")
    if not _is_number(battery):
        errors["battery_pct"] = "obrigatória e deve ser número"
    elif not 0 <= battery <= 100:
        errors["battery_pct"] = "deve estar entre 0 e 100"

    ignition = data.get("ignition", False)
    if isinstance(ignition, bool):
        pass
    elif ignition in (0, 1):
        ignition = bool(ignition)
    else:
        errors["ignition"] = "deve ser true/false (ou 1/0)"

    timestamp = data.get("timestamp")
    recorded_at = None
    if timestamp is None:
        recorded_at = datetime.now(timezone.utc)
    elif isinstance(timestamp, str):
        try:
            recorded_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if recorded_at.tzinfo is None:
                recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        except ValueError:
            errors["timestamp"] = "deve ser data/hora ISO 8601 válida"
    else:
        errors["timestamp"] = "deve ser texto ISO 8601"

    if errors:
        return None, errors

    return {
        "device_id": device_id.strip(),
        "plate": plate.strip().upper() if isinstance(plate, str) and plate.strip() else None,
        "latitude": float(latitude),
        "longitude": float(longitude),
        "speed_kmh": float(speed),
        "battery_pct": float(battery),
        "ignition": ignition,
        "recorded_at": recorded_at.astimezone(timezone.utc).isoformat(),
    }, {}


# ---------------------------------------------------------------------------
# Alertas
# ---------------------------------------------------------------------------

def haversine_m(lat1, lng1, lat2, lng2):
    """Distância em metros entre dois pontos (fórmula de haversine)."""
    earth_radius_m = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * earth_radius_m * math.asin(math.sqrt(a))


def check_alerts(config, point, status="normal"):
    """Retorna a lista de alertas (type, message) gerados por um ponto.

    Além das regras de cerca/velocidade/bateria, o status da moto gera
    alerta próprio: moto em furto/roubo alerta a cada telemetria recebida
    (é o rastreador denunciando onde ela está); moto inválida para
    circulação alerta se estiver com a ignição ligada ou em movimento.
    """
    alerts = []
    label = point["plate"] or point["device_id"]

    if status == "furto_roubo":
        alerts.append((
            "furto_roubo",
            f"{label} em alerta de furto/roubo enviou telemetria: "
            f"{point['speed_kmh']:.0f} km/h, ignição "
            f"{'ligada' if point['ignition'] else 'desligada'} "
            f"({point['latitude']:.5f}, {point['longitude']:.5f})",
        ))

    if status == "invalida" and (point["ignition"] or point["speed_kmh"] > 0):
        alerts.append((
            "circulacao_invalida",
            f"{label} inválida para circulação com ignição "
            f"{'ligada' if point['ignition'] else 'desligada'} a "
            f"{point['speed_kmh']:.0f} km/h",
        ))

    distance = haversine_m(
        config["GEOFENCE_LAT"], config["GEOFENCE_LNG"],
        point["latitude"], point["longitude"],
    )
    if distance > config["GEOFENCE_RADIUS_M"]:
        alerts.append((
            "geofence_exit",
            f"{label} fora da cerca virtual: {distance / 1000:.1f} km do centro "
            f"(raio permitido: {config['GEOFENCE_RADIUS_M'] / 1000:.1f} km)",
        ))

    if point["speed_kmh"] > config["SPEED_LIMIT_KMH"]:
        alerts.append((
            "speeding",
            f"{label} em excesso de velocidade: {point['speed_kmh']:.0f} km/h "
            f"(limite: {config['SPEED_LIMIT_KMH']:.0f} km/h)",
        ))

    if point["battery_pct"] < config["BATTERY_MIN_PCT"]:
        alerts.append((
            "low_battery",
            f"{label} com bateria baixa do rastreador: "
            f"{point['battery_pct']:.0f}% (mínimo: {config['BATTERY_MIN_PCT']:.0f}%)",
        ))

    return alerts


def _insert_point(db, config, point, initial_status="normal"):
    """Salva um ponto já validado e os alertas dele. Retorna (id, alertas).

    `initial_status` só vale se o dispositivo ainda não existir no banco
    (seed/simulador); telemetria comum de rastreador novo nasce normal.
    """
    status = _ensure_device(
        db, point["device_id"], point["plate"], initial_status
    )
    cursor = db.execute(
        """
        INSERT INTO telemetry
            (device_id, plate, latitude, longitude, speed_kmh,
             battery_pct, ignition, recorded_at, received_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            point["device_id"], point["plate"], point["latitude"],
            point["longitude"], point["speed_kmh"], point["battery_pct"],
            1 if point["ignition"] else 0, point["recorded_at"],
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    telemetry_id = cursor.lastrowid

    alerts = []
    for alert_type, message in check_alerts(config, point, status):
        cursor = db.execute(
            "INSERT INTO alerts (device_id, type, message, telemetry_id, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (point["device_id"], alert_type, message, telemetry_id,
             point["recorded_at"]),
        )
        alerts.append({
            "id": cursor.lastrowid,
            "device_id": point["device_id"],
            "type": alert_type,
            "message": message,
            "telemetry_id": telemetry_id,
            "created_at": point["recorded_at"],
        })
    return telemetry_id, alerts


def _row_to_point(row):
    keys = row.keys()
    return {
        "id": row["id"],
        "device_id": row["device_id"],
        "plate": row["plate"],
        # Status da moto quando a consulta traz a tabela de dispositivos.
        "status": row["status"] if "status" in keys else "normal",
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "speed_kmh": row["speed_kmh"],
        "battery_pct": row["battery_pct"],
        "ignition": bool(row["ignition"]),
        "timestamp": row["recorded_at"],
        "received_at": row["received_at"],
    }


def _limit_arg(default=100, maximum=1000):
    try:
        return max(1, min(int(request.args.get("limit", default)), maximum))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Aplicação
# ---------------------------------------------------------------------------

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "telemetry.db"),
        SEED_ON_START=True,
        # Cerca virtual padrão: Centro de Salvador/BA, raio de 12 km.
        GEOFENCE_LAT=float(os.environ.get("GEOFENCE_LAT", -12.9714)),
        GEOFENCE_LNG=float(os.environ.get("GEOFENCE_LNG", -38.5014)),
        GEOFENCE_RADIUS_M=float(os.environ.get("GEOFENCE_RADIUS_M", 12000)),
        SPEED_LIMIT_KMH=float(os.environ.get("SPEED_LIMIT_KMH", 80)),
        BATTERY_MIN_PCT=float(os.environ.get("BATTERY_MIN_PCT", 20)),
    )
    if test_config:
        app.config.update(test_config)

    app.teardown_appcontext(close_db)
    init_db(app)

    @app.get("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    @app.get("/api/config")
    def api_config():
        return jsonify(
            geofence={
                "latitude": app.config["GEOFENCE_LAT"],
                "longitude": app.config["GEOFENCE_LNG"],
                "radius_m": app.config["GEOFENCE_RADIUS_M"],
            },
            speed_limit_kmh=app.config["SPEED_LIMIT_KMH"],
            battery_min_pct=app.config["BATTERY_MIN_PCT"],
            device_statuses=list(DEVICE_STATUSES),
            alert_types=list(ALERT_TYPES),
        )

    @app.post("/api/telemetry")
    def ingest_telemetry():
        data = request.get_json(silent=True)
        if data is None:
            return jsonify(error="corpo deve ser JSON válido",
                           fields={"body": "JSON inválido ou ausente"}), 400

        point, errors = validate_payload(data)
        if errors:
            return jsonify(error="telemetria inválida", fields=errors), 400

        db = get_db()
        telemetry_id, alerts = _insert_point(db, app.config, point)
        db.commit()
        row = db.execute(
            "SELECT * FROM telemetry WHERE id = ?", (telemetry_id,)
        ).fetchone()
        return jsonify(telemetry=_row_to_point(row), alerts=alerts), 201

    @app.get("/api/telemetry")
    def list_telemetry():
        query = "SELECT * FROM telemetry WHERE 1 = 1"
        params = []
        device_id = request.args.get("device_id")
        if device_id:
            query += " AND device_id = ?"
            params.append(device_id)
        query += " ORDER BY recorded_at DESC, id DESC LIMIT ?"
        params.append(_limit_arg())
        rows = get_db().execute(query, params).fetchall()
        return jsonify(telemetry=[_row_to_point(r) for r in rows])

    @app.get("/api/devices")
    def list_devices():
        """Última posição e status de cada rastreador."""
        rows = get_db().execute(
            """
            SELECT t.id, t.device_id,
                   COALESCE(d.plate, t.plate) AS plate,
                   t.latitude, t.longitude, t.speed_kmh, t.battery_pct,
                   t.ignition, t.recorded_at, t.received_at,
                   COALESCE(d.status, 'normal') AS status
            FROM telemetry t
            JOIN (
                SELECT device_id, MAX(recorded_at) AS max_at
                FROM telemetry GROUP BY device_id
            ) latest
              ON latest.device_id = t.device_id
             AND latest.max_at = t.recorded_at
            LEFT JOIN devices d ON d.device_id = t.device_id
            GROUP BY t.device_id
            ORDER BY t.device_id
            """
        ).fetchall()
        return jsonify(devices=[_row_to_point(r) for r in rows])

    @app.patch("/api/devices/<identifier>/status")
    def update_device_status(identifier):
        """Marca/desmarca o status de uma moto.

        Aceita o device_id do rastreador ou a placa no caminho, e o corpo
        {"status": "normal" | "furto_roubo" | "invalida"}. Serve para
        colocar em alerta de furto/roubo, marcar inválida para circulação
        e voltar ao normal quando a situação se resolve.
        """
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="corpo deve ser JSON válido",
                           fields={"body": "JSON inválido ou ausente"}), 400
        status = data.get("status")
        if status not in DEVICE_STATUSES:
            return jsonify(
                error="status inválido",
                fields={"status": "deve ser um de: "
                        + ", ".join(DEVICE_STATUSES)},
            ), 400

        db = get_db()
        row = db.execute(
            "SELECT * FROM devices WHERE device_id = ? OR plate = ?",
            (identifier, identifier.strip().upper()),
        ).fetchone()
        if row is None:
            # Moto com telemetria mas sem linha de dispositivo (banco antigo).
            known = db.execute(
                "SELECT device_id, MAX(plate) AS plate FROM telemetry"
                " WHERE device_id = ? OR plate = ? GROUP BY device_id",
                (identifier, identifier.strip().upper()),
            ).fetchone()
            if known is None:
                return jsonify(
                    error=f"moto/rastreador {identifier} não encontrado"
                ), 404
            _ensure_device(db, known["device_id"], known["plate"])
            device_id = known["device_id"]
        else:
            device_id = row["device_id"]

        db.execute(
            "UPDATE devices SET status = ?, updated_at = ?"
            " WHERE device_id = ?",
            (status, datetime.now(timezone.utc).isoformat(), device_id),
        )
        db.commit()
        row = db.execute(
            "SELECT * FROM devices WHERE device_id = ?", (device_id,)
        ).fetchone()
        return jsonify(device=dict(row))

    @app.get("/api/devices/<device_id>/history")
    def device_history(device_id):
        rows = get_db().execute(
            "SELECT * FROM telemetry WHERE device_id = ?"
            " ORDER BY recorded_at DESC, id DESC LIMIT ?",
            (device_id, _limit_arg()),
        ).fetchall()
        if not rows:
            return jsonify(error=f"rastreador {device_id} sem telemetria"), 404
        return jsonify(device_id=device_id,
                       telemetry=[_row_to_point(r) for r in rows])

    @app.get("/api/alerts")
    def list_alerts():
        query = "SELECT * FROM alerts WHERE 1 = 1"
        params = []
        device_id = request.args.get("device_id")
        if device_id:
            query += " AND device_id = ?"
            params.append(device_id)
        alert_type = request.args.get("type")
        if alert_type:
            if alert_type not in ALERT_TYPES:
                return jsonify(
                    error=f"type deve ser um de: {', '.join(ALERT_TYPES)}"
                ), 400
            query += " AND type = ?"
            params.append(alert_type)
        query += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(_limit_arg(default=50))
        rows = get_db().execute(query, params).fetchall()
        return jsonify(alerts=[dict(r) for r in rows])

    @app.post("/api/simulate")
    def simulate():
        """Insere uma rodada de telemetria simulada (botão do dashboard)."""
        body = request.get_json(silent=True) or {}
        try:
            rounds = max(1, min(int(body.get("rounds", 6)), 60))
        except (TypeError, ValueError):
            return jsonify(error="rounds deve ser um número inteiro"), 400

        db = get_db()
        inserted, alerts_created = 0, 0
        for raw in generate_points(rounds=rounds, seed=None):
            point, errors = validate_payload(raw)
            if errors:  # simulador nunca deve gerar ponto inválido
                continue
            _telemetry_id, alerts = _insert_point(
                db, app.config, point,
                initial_status=INITIAL_DEVICE_STATUSES.get(
                    point["device_id"], "normal"
                ),
            )
            inserted += 1
            alerts_created += len(alerts)
        db.commit()
        return jsonify(inserted=inserted, alerts_created=alerts_created), 201

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
