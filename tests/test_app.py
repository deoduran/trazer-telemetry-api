"""Testes da Tracker Telemetry API.

Roda sem instalar nada além do Flask:
    python -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402

# Ponto válido dentro da cerca padrão (Centro de Salvador), sem alertas.
VALID_POINT = {
    "device_id": "GT06-1001",
    "plate": "ABC1D23",
    "latitude": -12.9714,
    "longitude": -38.5014,
    "speed_kmh": 40,
    "battery_pct": 90,
    "ignition": True,
    "timestamp": "2026-12-21T12:00:00+00:00",
}


class TelemetryTestCase(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_ON_START": False,
                "GEOFENCE_LAT": -12.9714,
                "GEOFENCE_LNG": -38.5014,
                "GEOFENCE_RADIUS_M": 8000,
                "SPEED_LIMIT_KMH": 80,
                "BATTERY_MIN_PCT": 20,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def post(self, **overrides):
        payload = {**VALID_POINT, **overrides}
        return self.client.post("/api/telemetry", json=payload)

    # -- ingestão ---------------------------------------------------------

    def test_ingestao_valida_retorna_201_sem_alertas(self):
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        data = resp.get_json()
        self.assertEqual(data["telemetry"]["device_id"], "GT06-1001")
        self.assertEqual(data["telemetry"]["plate"], "ABC1D23")
        self.assertTrue(data["telemetry"]["ignition"])
        self.assertEqual(data["alerts"], [])

    def test_timestamp_opcional_usa_horario_do_servidor(self):
        payload = {k: v for k, v in VALID_POINT.items() if k != "timestamp"}
        resp = self.client.post("/api/telemetry", json=payload)
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.get_json()["telemetry"]["timestamp"])

    # -- validação --------------------------------------------------------

    def test_coordenada_fora_do_intervalo_rejeitada(self):
        resp = self.post(latitude=91)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("latitude", resp.get_json()["fields"])

        resp = self.post(longitude=-181)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("longitude", resp.get_json()["fields"])

    def test_velocidade_negativa_rejeitada(self):
        resp = self.post(speed_kmh=-5)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("speed_kmh", resp.get_json()["fields"])

    def test_bateria_fora_de_0_a_100_rejeitada(self):
        resp = self.post(battery_pct=150)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("battery_pct", resp.get_json()["fields"])

    def test_campo_obrigatorio_faltando_rejeitado(self):
        payload = {k: v for k, v in VALID_POINT.items() if k != "device_id"}
        resp = self.client.post("/api/telemetry", json=payload)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("device_id", resp.get_json()["fields"])

    def test_corpo_sem_json_rejeitado(self):
        resp = self.client.post(
            "/api/telemetry", data="não é json", content_type="text/plain"
        )
        self.assertEqual(resp.status_code, 400)

    def test_dado_invalido_nao_e_salvo(self):
        self.post(latitude=999)
        resp = self.client.get("/api/telemetry")
        self.assertEqual(resp.get_json()["telemetry"], [])

    # -- alertas ----------------------------------------------------------

    def test_alerta_fora_da_cerca_virtual(self):
        # Lauro de Freitas/BA, bem fora do raio de 8 km do Centro.
        resp = self.post(latitude=-12.8940, longitude=-38.3270)
        self.assertEqual(resp.status_code, 201)
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertIn("geofence_exit", types)

        resp = self.client.get("/api/alerts?type=geofence_exit")
        self.assertEqual(len(resp.get_json()["alerts"]), 1)

    def test_alerta_excesso_de_velocidade(self):
        resp = self.post(speed_kmh=120)
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertEqual(types, ["speeding"])

    def test_alerta_bateria_baixa(self):
        resp = self.post(battery_pct=10)
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertEqual(types, ["low_battery"])

    def test_tipo_de_alerta_invalido_retorna_400(self):
        resp = self.client.get("/api/alerts?type=qualquer")
        self.assertEqual(resp.status_code, 400)

    # -- consultas --------------------------------------------------------

    def test_historico_por_moto(self):
        self.post(timestamp="2026-12-21T12:00:00+00:00", speed_kmh=30)
        self.post(timestamp="2026-12-21T12:05:00+00:00", speed_kmh=45)
        self.post(device_id="TK103-2041", plate="GHI3F67")

        resp = self.client.get("/api/devices/GT06-1001/history")
        self.assertEqual(resp.status_code, 200)
        history = resp.get_json()["telemetry"]
        self.assertEqual(len(history), 2)
        # Mais recente primeiro.
        self.assertEqual(history[0]["speed_kmh"], 45)

    def test_historico_de_rastreador_desconhecido_retorna_404(self):
        resp = self.client.get("/api/devices/NAO-EXISTE/history")
        self.assertEqual(resp.status_code, 404)

    def test_ultima_posicao_por_dispositivo(self):
        self.post(timestamp="2026-12-21T12:00:00+00:00", speed_kmh=30)
        self.post(timestamp="2026-12-21T12:10:00+00:00", speed_kmh=0,
                  ignition=False)
        self.post(device_id="TK103-2041", plate="GHI3F67")

        resp = self.client.get("/api/devices")
        devices = resp.get_json()["devices"]
        self.assertEqual(len(devices), 2)
        gt06 = next(d for d in devices if d["device_id"] == "GT06-1001")
        self.assertEqual(gt06["speed_kmh"], 0)
        self.assertFalse(gt06["ignition"])

    # -- dashboard e simulador --------------------------------------------

    def test_dashboard_carrega(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Tracker Telemetry", resp.get_data(as_text=True))

    def test_simulador_insere_pontos_e_alertas(self):
        resp = self.client.post("/api/simulate", json={"rounds": 12})
        self.assertEqual(resp.status_code, 201)
        data = resp.get_json()
        self.assertEqual(data["inserted"], 180)  # 15 motos x 12 pontos
        self.assertGreater(data["alerts_created"], 0)

        resp = self.client.get("/api/devices")
        devices = resp.get_json()["devices"]
        self.assertEqual(len(devices), 15)
        self.assertEqual(len({d["plate"] for d in devices}), 15)

        # Os cenários de demonstração geram todos os tipos de alerta.
        for alert_type in ("geofence_exit", "speeding", "low_battery",
                           "furto_roubo", "circulacao_invalida"):
            resp = self.client.get(f"/api/alerts?type={alert_type}&limit=1000")
            self.assertGreater(len(resp.get_json()["alerts"]), 0, alert_type)

        # Frota simulada: exatamente 2 furto/roubo + 1 inválida + 12 normais.
        statuses = [d["status"] for d in devices]
        self.assertEqual(statuses.count("furto_roubo"), 2)
        self.assertEqual(statuses.count("invalida"), 1)
        self.assertEqual(statuses.count("normal"), 12)

    def test_seed_inicial_tem_15_motos_e_alertas(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app = create_app(
                {
                    "TESTING": True,
                    "DATABASE": os.path.join(tmp_dir, "seed.db"),
                    "SEED_ON_START": True,
                    "GEOFENCE_LAT": -12.9714,
                    "GEOFENCE_LNG": -38.5014,
                    "GEOFENCE_RADIUS_M": 12000,
                    "SPEED_LIMIT_KMH": 80,
                    "BATTERY_MIN_PCT": 20,
                }
            )
            client = app.test_client()

            resp = client.get("/api/devices")
            devices = resp.get_json()["devices"]
            self.assertEqual(len(devices), 15)
            statuses = [d["status"] for d in devices]
            self.assertEqual(statuses.count("furto_roubo"), 2)
            self.assertEqual(statuses.count("invalida"), 1)
            self.assertEqual(statuses.count("normal"), 12)

            resp = client.get("/api/alerts?limit=1000")
            types = {a["type"] for a in resp.get_json()["alerts"]}
            self.assertEqual(
                types,
                {"geofence_exit", "speeding", "low_battery",
                 "furto_roubo", "circulacao_invalida"},
            )

    # -- status da moto: furto/roubo e inválida ---------------------------

    def patch_status(self, identifier, status):
        return self.client.patch(
            f"/api/devices/{identifier}/status", json={"status": status}
        )

    def test_marcar_furto_roubo_e_telemetria_gera_alerta(self):
        self.post()
        resp = self.patch_status("GT06-1001", "furto_roubo")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["device"]["status"], "furto_roubo")

        resp = self.client.get("/api/devices")
        device = resp.get_json()["devices"][0]
        self.assertEqual(device["status"], "furto_roubo")

        # Moto roubada enviando telemetria (mesmo parada) gera o alerta.
        resp = self.post(speed_kmh=0, ignition=False,
                         timestamp="2026-12-21T12:05:00+00:00")
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertEqual(types, ["furto_roubo"])

        resp = self.client.get("/api/alerts?type=furto_roubo")
        self.assertEqual(len(resp.get_json()["alerts"]), 1)

    def test_desmarcar_furto_roubo_volta_ao_normal(self):
        self.post()
        self.patch_status("GT06-1001", "furto_roubo")
        resp = self.patch_status("GT06-1001", "normal")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["device"]["status"], "normal")

        resp = self.post(timestamp="2026-12-21T12:05:00+00:00")
        self.assertEqual(resp.get_json()["alerts"], [])

    def test_marcar_pela_placa(self):
        self.post()
        resp = self.patch_status("ABC1D23", "furto_roubo")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["device"]["device_id"], "GT06-1001")

    def test_invalida_em_movimento_gera_alerta(self):
        self.post()
        resp = self.patch_status("GT06-1001", "invalida")
        self.assertEqual(resp.status_code, 200)

        resp = self.post(speed_kmh=40, ignition=True,
                         timestamp="2026-12-21T12:05:00+00:00")
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertEqual(types, ["circulacao_invalida"])

    def test_invalida_so_ignicao_ligada_gera_alerta(self):
        self.post()
        self.patch_status("GT06-1001", "invalida")
        resp = self.post(speed_kmh=0, ignition=True,
                         timestamp="2026-12-21T12:05:00+00:00")
        types = [a["type"] for a in resp.get_json()["alerts"]]
        self.assertEqual(types, ["circulacao_invalida"])

    def test_invalida_parada_nao_gera_alerta(self):
        self.post()
        self.patch_status("GT06-1001", "invalida")
        resp = self.post(speed_kmh=0, ignition=False,
                         timestamp="2026-12-21T12:05:00+00:00")
        self.assertEqual(resp.get_json()["alerts"], [])

    def test_status_invalido_retorna_400(self):
        self.post()
        resp = self.patch_status("GT06-1001", "roubada")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("status", resp.get_json()["fields"])

        resp = self.client.patch("/api/devices/GT06-1001/status", json={})
        self.assertEqual(resp.status_code, 400)

    def test_marcar_moto_inexistente_retorna_404(self):
        resp = self.patch_status("NAO-EXISTE", "furto_roubo")
        self.assertEqual(resp.status_code, 404)
        resp = self.patch_status("ZZZ9Z99", "invalida")
        self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
