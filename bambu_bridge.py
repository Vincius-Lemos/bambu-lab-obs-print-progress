#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ponte Bambu Lab -> OBS.

Conecta por MQTT (TLS, porta 8883) na impressora em modo LAN, acompanha o
relatorio de status e serve:

    http://127.0.0.1:7788/         -> overlay bambu.html (use no Browser Source)
    http://127.0.0.1:7788/status   -> JSON com o estado atual

Configure em bambu.config.json (criado na primeira execucao).
"""

import json
import os
import queue
import re
import ssl
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("Falta a biblioteca paho-mqtt. Rode:  python -m pip install paho-mqtt")

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "bambu.config.json")

CFG_DEFAULT = {
    "ip": "192.168.0.00",
    "serial": "SEU_NUMERO_DE_SERIE",
    "access_code": "SEU_CODIGO_DE_ACESSO",
    "mqtt_port": 8883,
    "http_port": 7788,
    "pushall_seconds": 60,
    "beacon": {
        "enabled": False,
        "python": sys.executable,
        "script": os.path.join(BASE, "beacon.py"),
        "start_spin": 10,      # ao comecar a imprimir: gira X s
        "finish_cycles": 3,    # ao concluir: repete X vezes...
        "finish_spin": 5,      # ...girando X s
        "finish_flash": 5,     # ...e piscando X s
        "fail_flash": 30,      # se a impressao falhar: pisca X s
    },
}

# stg_cur -> etapa atual (nomes do Bambu Studio, em pt-BR)
STAGES = {
    -1: "", 255: "",
    0: "Imprimindo",
    1: "Nivelamento automático da mesa",
    2: "Aquecendo a mesa",
    3: "Verificando mecânica XY",
    4: "Trocando filamento",
    5: "Pausa M400",
    6: "Pausado: filamento acabou",
    7: "Aquecendo o hotend",
    8: "Calibrando extrusão",
    9: "Escaneando a superfície da mesa",
    10: "Inspecionando a primeira camada",
    11: "Identificando a placa",
    12: "Calibrando o micro lidar",
    13: "Referenciando o eixo",
    14: "Limpando o bico",
    15: "Conferindo temperatura do extrusor",
    16: "Pausado pelo usuário",
    17: "Pausado: tampa frontal aberta",
    18: "Calibrando o micro lidar",
    19: "Calibrando o fluxo de extrusão",
    20: "Pausado: falha de temperatura do bico",
    21: "Pausado: falha de temperatura da mesa",
    22: "Descarregando filamento",
    23: "Pausado: perda de passo",
    24: "Carregando filamento",
    25: "Calibrando ruído do motor",
    26: "Pausado: AMS perdido",
    27: "Pausado: ventoinha do heat break lenta",
    28: "Pausado: erro de temperatura da câmara",
    29: "Resfriando a câmara",
    30: "Pausado por G-code do usuário",
    31: "Demonstração de ruído do motor",
    32: "Pausado: filamento sobre o bico",
    33: "Pausado: erro do cortador",
    34: "Pausado: erro na primeira camada",
    35: "Pausado: entupimento do bico",
}

GCODE_STATE = {
    "IDLE": "Ociosa",
    "PREPARE": "Preparando",
    "RUNNING": "Imprimindo",
    "PAUSE": "Pausada",
    "FINISH": "Concluída",
    "FAILED": "Falhou",
    "SLICING": "Fatiando",
}


def load_cfg():
    if not os.path.exists(CFG_PATH):
        with open(CFG_PATH, "w", encoding="utf-8") as fh:
            json.dump(CFG_DEFAULT, fh, indent=2, ensure_ascii=False)
        print("Criei " + CFG_PATH)
        print("Preencha ip, serial e access_code e rode de novo.")
        print("  IP e codigo de acesso: tela da impressora > engrenagem > LAN Only")
        print("  Numero de serie: tela da impressora > engrenagem > Dispositivo")
        sys.exit(1)
    with open(CFG_PATH, encoding="utf-8") as fh:
        cfg = json.load(fh)
    out = dict(CFG_DEFAULT)
    out["beacon"] = dict(CFG_DEFAULT["beacon"])
    beacon = cfg.pop("beacon", None)
    out.update(cfg)
    if isinstance(beacon, dict):
        out["beacon"].update(beacon)
    if "--demo" in sys.argv:
        return out
    if "SEU_" in str(out["serial"]) or "SEU_" in str(out["access_code"]):
        sys.exit("Preencha serial e access_code em " + CFG_PATH)
    return out


CFG = load_cfg()

STATE = {
    "connected": False,
    "error": "",
    "updated": 0,          # epoch do ultimo relatorio
    "percent": 0,
    "remaining_min": 0,    # minutos informados pela impressora
    "layer": 0,
    "layers_total": 0,
    "state": "",           # gcode_state cru
    "state_label": "",
    "stage": "",
    "file": "",
    "nozzle": 0,
    "nozzle_target": 0,
    "bed": 0,
    "bed_target": 0,
    "speed": "",
    "printing": False,
}

RAW = {}
LOCK = threading.Lock()

SPEED = {1: "Silencioso", 2: "Padrão", 3: "Esporte", 4: "Turbo"}


def deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v


# ---------------------------------------------------------------- luz (beacon)
BEACON_Q = queue.Queue()
LAST_STATE = {"v": None}


def beacon_cmd(mode, seconds):
    """Roda um comando do beacon.py e espera terminar (ele desliga sozinho)."""
    b = CFG["beacon"]
    script = b["script"]
    if not os.path.isabs(script):
        script = os.path.join(BASE, script)
    if not os.path.exists(script):
        print("beacon.py não encontrado em %s" % script)
        return
    exe = b["python"] if os.path.exists(b["python"]) else sys.executable
    try:
        r = subprocess.run([exe, script, mode, str(seconds)],
                           timeout=float(seconds) + 20,
                           capture_output=True, text=True)
        if "not found" in (r.stdout or ""):
            print("luz: beacon não encontrado no USB (VID 340D / PID 1710)")
    except Exception as exc:
        print("falha ao acionar a luz (%s %s): %s" % (mode, seconds, exc))


def beacon_sequence(kind):
    b = CFG["beacon"]
    if kind == "start":
        print("luz: impressão iniciada -> girando %ss" % b["start_spin"])
        beacon_cmd("spin", b["start_spin"])
    elif kind == "finish":
        print("luz: impressão concluída -> %dx (girar %ss + piscar %ss)"
              % (b["finish_cycles"], b["finish_spin"], b["finish_flash"]))
        for _ in range(int(b["finish_cycles"])):
            beacon_cmd("spin", b["finish_spin"])
            beacon_cmd("flash", b["finish_flash"])
    elif kind == "fail":
        print("luz: impressão falhou -> piscando %ss" % b["fail_flash"])
        beacon_cmd("flash", b["fail_flash"])
    beacon_cmd("stop", 0)


def beacon_worker():
    while True:
        kind = BEACON_Q.get()
        try:
            beacon_sequence(kind)
        except Exception as exc:
            print("erro na sequência da luz: %s" % exc)
        finally:
            BEACON_Q.task_done()


def beacon_event(kind):
    if CFG["beacon"].get("enabled"):
        BEACON_Q.put(kind)


def check_transition(gstate):
    """Dispara a luz quando o estado da impressora muda."""
    prev = LAST_STATE["v"]
    if not gstate or gstate == prev:
        return
    LAST_STATE["v"] = gstate
    if prev is None:
        return  # primeiro relatorio ao conectar: nao e um evento
    if gstate == "RUNNING" and prev != "PAUSE":
        beacon_event("start")
    elif gstate == "FINISH":
        beacon_event("finish")
    elif gstate == "FAILED":
        beacon_event("fail")


def dedupe_name(name):
    """A Bambu repete o nome: 'Peugeot_306_XR_Peugeot 306 XR' -> 'Peugeot 306 XR'."""
    def norm(s):
        return "".join(ch.lower() for ch in s if ch.isalnum())

    # a Bambu acrescenta o nome da placa: 'Xbox Stand_plate_1' -> 'Xbox Stand'
    name = re.sub(r"[_\s-]*plate[_\s-]*\d+$", "", name, flags=re.I)
    for i in range(1, len(name)):
        head, tail = name[:i], name[i:]
        if norm(head) and norm(head) == norm(tail):
            name = tail
            break
    return name.strip(" _-")


def refresh_state():
    p = RAW.get("print", {})
    if not p:
        return
    gstate = str(p.get("gcode_state", "") or "")
    name = p.get("subtask_name") or p.get("gcode_file") or ""
    name = os.path.basename(str(name))
    for ext in (".gcode.3mf", ".3mf", ".gcode"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
            break
    name = dedupe_name(name)
    try:
        stg = int(p.get("stg_cur", -1))
    except (TypeError, ValueError):
        stg = -1

    with LOCK:
        STATE["updated"] = time.time()
        if "mc_percent" in p:
            STATE["percent"] = int(p.get("mc_percent") or 0)
        if "mc_remaining_time" in p:
            STATE["remaining_min"] = int(p.get("mc_remaining_time") or 0)
        if "layer_num" in p:
            STATE["layer"] = int(p.get("layer_num") or 0)
        if "total_layer_num" in p:
            STATE["layers_total"] = int(p.get("total_layer_num") or 0)
        if gstate:
            STATE["state"] = gstate
            STATE["state_label"] = GCODE_STATE.get(gstate, gstate)
            STATE["printing"] = gstate in ("RUNNING", "PREPARE", "PAUSE")
        if name:
            STATE["file"] = name
        if stg in STAGES:
            STATE["stage"] = STAGES[stg]
        for key, src in (("nozzle", "nozzle_temper"), ("nozzle_target", "nozzle_target_temper"),
                         ("bed", "bed_temper"), ("bed_target", "bed_target_temper")):
            if src in p:
                try:
                    STATE[key] = round(float(p.get(src) or 0))
                except (TypeError, ValueError):
                    pass
        if "spd_lvl" in p:
            try:
                STATE["speed"] = SPEED.get(int(p["spd_lvl"]), "")
            except (TypeError, ValueError):
                pass

    # fora do lock: so enfileira, nao executa
    check_transition(gstate)


# ---------------------------------------------------------------- MQTT
TOPIC_REPORT = "device/%s/report" % CFG["serial"]
TOPIC_REQUEST = "device/%s/request" % CFG["serial"]


def on_connect(client, userdata, *args):
    # paho 1.x: (flags, rc) / paho 2.x: (flags, reason_code, properties)
    rc = args[1] if len(args) > 1 else 0
    ok = (getattr(rc, "is_failure", None) is False) or (rc == 0)
    if ok:
        with LOCK:
            STATE["connected"] = True
            STATE["error"] = ""
        client.subscribe(TOPIC_REPORT)
        pushall(client)
        print("Conectado em %s, ouvindo %s" % (CFG["ip"], TOPIC_REPORT))
    else:
        with LOCK:
            STATE["connected"] = False
            STATE["error"] = "MQTT recusou a conexão (%s) — confira o código de acesso" % rc
        print(STATE["error"])


def on_disconnect(client, userdata, *args):
    with LOCK:
        STATE["connected"] = False
    print("Desconectado, tentando de novo...")


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode("utf-8", "replace"))
    except ValueError:
        return
    deep_merge(RAW, data)
    refresh_state()


def pushall(client):
    client.publish(TOPIC_REQUEST, json.dumps(
        {"pushing": {"sequence_id": "0", "command": "pushall"}}))


def mqtt_loop():
    try:
        from paho.mqtt.client import CallbackAPIVersion
        client = mqtt.Client(CallbackAPIVersion.VERSION2,
                             client_id="obs-bambu-bridge", protocol=mqtt.MQTTv311)
    except (ImportError, AttributeError, TypeError):
        client = mqtt.Client(client_id="obs-bambu-bridge", protocol=mqtt.MQTTv311)

    client.username_pw_set("bblp", str(CFG["access_code"]))
    client.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    client.tls_insecure_set(True)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    def repush():
        while True:
            time.sleep(max(10, int(CFG["pushall_seconds"])))
            if STATE["connected"]:
                try:
                    pushall(client)
                except Exception:
                    pass
    threading.Thread(target=repush, daemon=True).start()

    while True:
        try:
            client.connect(CFG["ip"], int(CFG["mqtt_port"]), keepalive=60)
            client.loop_forever()
        except Exception as exc:
            name = type(exc).__name__
            if name in ("ConnectionRefusedError", "TimeoutError", "OSError", "socket.timeout"):
                msg = ("Impressora não respondeu em %s:%s — confira o IP e se o modo LAN "
                       "está ligado." % (CFG["ip"], CFG["mqtt_port"]))
            else:
                msg = "%s: %s" % (name, exc)
            with LOCK:
                STATE["connected"] = False
                STATE["error"] = msg
            print("Sem conexão com %s (%s). Nova tentativa em 5 s." % (CFG["ip"], exc))
            time.sleep(5)


# ---------------------------------------------------------------- HTTP
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=BASE, **kw)

    def log_message(self, *a):
        pass

    def end_headers(self):
        # evita o OBS (e o navegador) servirem uma versao antiga do overlay
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/status", "/status/"):
            with LOCK:
                body = json.dumps(STATE).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ("/", "/index.html"):
            self.path = "/bambu.html"
        return super().do_GET()


def demo_loop():
    """Simula uma impressao para conferir o overlay sem a impressora."""
    total_layers = 854
    minutes = 299
    t0 = time.time()
    with LOCK:
        STATE.update({
            "connected": True, "error": "", "file": "Peugeot_306_XR",
            "state": "RUNNING", "state_label": "Imprimindo", "printing": True,
            "layers_total": total_layers, "nozzle_target": 220, "bed_target": 65,
            "nozzle": 220, "bed": 64, "speed": "Padrão", "stage": "Imprimindo",
        })
    while True:
        # 1 min simulado a cada 2 s reais
        done = (time.time() - t0) / 2.0
        left = max(0, minutes - done)
        frac = 1 - (left / minutes)
        with LOCK:
            STATE["updated"] = time.time()
            STATE["remaining_min"] = int(left)
            STATE["percent"] = min(100, int(frac * 100))
            STATE["layer"] = min(total_layers, int(frac * total_layers))
            if left <= 0:
                STATE.update({"state": "FINISH", "state_label": "Concluída",
                              "printing": False, "stage": "", "percent": 100})
        time.sleep(1)


def main():
    threading.Thread(target=beacon_worker, daemon=True).start()

    if "--luz" in sys.argv:
        # testa as sequencias da luz sem depender da impressora
        which = sys.argv[sys.argv.index("--luz") + 1] if len(sys.argv) > sys.argv.index("--luz") + 1 else "all"
        for kind in (["start", "finish", "fail"] if which == "all" else [which]):
            beacon_sequence(kind)
        return

    if "--demo" in sys.argv:
        print("MODO DEMO — dados simulados, a impressora não é consultada.")
        threading.Thread(target=demo_loop, daemon=True).start()
    else:
        threading.Thread(target=mqtt_loop, daemon=True).start()
    port = int(CFG["http_port"])
    # sem isto o Windows deixa DUAS pontes escutarem a mesma porta ao mesmo tempo,
    # e aí a luz dispara duas vezes por impressão
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        print("A porta %d ja esta em uso: outra ponte ja esta rodando." % port)
        print("Encerre a outra (ou rode remover-autostart.ps1) antes de abrir esta.")
        return
    print("Overlay:  http://127.0.0.1:%d/      (use esta URL no Browser Source do OBS)" % port)
    print("JSON:     http://127.0.0.1:%d/status" % port)
    print("Ctrl+C para encerrar.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")


if __name__ == "__main__":
    main()
