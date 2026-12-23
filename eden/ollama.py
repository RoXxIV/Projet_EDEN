"""Client minimal pour le serveur Ollama local (API REST, sans dépendance externe)."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request


class OllamaUnavailable(RuntimeError):
    """Serveur injoignable : la partie doit être gelée, jamais basculée en douce vers un faux contrôleur."""


class OllamaClient:
    def __init__(self, cfg: dict):
        self.host = cfg["host"].rstrip("/")
        self.model = cfg["model"]
        self.options = {
            "temperature": cfg.get("temperature", 0.7),
            "num_ctx": cfg.get("num_ctx", 4096),
            "num_predict": cfg.get("num_predict", 200),
        }
        # Réglages d'échantillonnage facultatifs : absents, Ollama prend ceux du modèle (« ollama show <modèle> »).
        for key in ("top_p", "top_k", "min_p", "repeat_penalty", "presence_penalty", "frequency_penalty", "seed"):
            if cfg.get(key) is not None:
                self.options[key] = cfg[key]
        if "use_mmap" in cfg:  # false : pas de copie du modèle en RAM quand il tient entièrement sur le GPU
            self.options["use_mmap"] = bool(cfg["use_mmap"])
        # Réflexion de qwen3 : la réflexion compte dans la longueur produite et dans la fenêtre de lecture.
        self.think = bool(cfg.get("think", False))
        if self.think:
            self.options["num_ctx"] = max(self.options["num_ctx"], cfg.get("num_ctx_think", 7168))
            self.think_predict = cfg.get("num_predict_think", 2500)
        self.keep_alive = cfg.get("keep_alive", "30m")
        self.timeout = cfg.get("timeout_s", 180) * (3 if self.think else 1)
        self.think_supported = True

    def _req(self, path: str, payload: dict | None = None, timeout: float | None = None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.host + path, data=data,
                                     headers={"Content-Type": "application/json"},
                                     method="GET" if payload is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            raise RuntimeError(f"Ollama HTTP {e.code} : {body[:300]}") from None
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            raise OllamaUnavailable(f"Ollama injoignable sur {self.host} ({e})") from None

    def version(self) -> str:
        return self._req("/api/version", timeout=5).get("version", "?")

    def has_model(self) -> bool:
        tags = self._req("/api/tags", timeout=10)
        names = {m.get("name") for m in tags.get("models", [])} | {m.get("model") for m in tags.get("models", [])}
        want = self.model if ":" in self.model else self.model + ":latest"
        return want in names

    def unload(self):
        """Décharge le modèle : le prochain appel le recharge avec nos options (use_mmap compris)."""
        try:
            self._req("/api/generate", {"model": self.model, "keep_alive": 0}, timeout=30)
        except (RuntimeError, OllamaUnavailable):
            pass

    def pull(self, progress=None):
        """Télécharge le modèle (flux de progression)."""
        req = urllib.request.Request(self.host + "/api/pull",
                                     data=json.dumps({"model": self.model, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                for line in r:
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if progress:
                        total, done = msg.get("total"), msg.get("completed")
                        pct = f" {100 * done // total}%" if total and done else ""
                        progress(f"Téléchargement de {self.model} : {msg.get('status', '')}{pct}")
                    if msg.get("error"):
                        raise RuntimeError(msg["error"])
        except (urllib.error.URLError, OSError) as e:
            raise OllamaUnavailable(str(e)) from None

    def try_start_server(self) -> bool:
        """Tente de lancer `ollama serve` si le serveur ne répond pas (Windows : sans fenêtre)."""
        exe = shutil.which("ollama")
        if not exe:
            return False
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        try:
            subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
        except OSError:
            return False
        for _ in range(20):
            time.sleep(0.5)
            try:
                self.version()
                return True
            except OllamaUnavailable:
                pass
        return False

    def chat(self, messages: list[dict], schema: dict | None, options: dict | None = None,
             think: bool | None = None) -> dict:
        """think=None : réglage du monde (décisions) ; False forcé pour les résumés (souvenirs, chronique)."""
        think = self.think if think is None else think
        opts = {**self.options, **(options or {})}
        if think:
            opts["num_predict"] = self.think_predict
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "options": opts, "keep_alive": self.keep_alive}
        if schema is not None:
            payload["format"] = schema
        if self.think_supported:
            payload["think"] = think
        t0 = time.perf_counter()
        try:
            res = self._req("/api/chat", payload)
        except RuntimeError as e:
            if self.think_supported and "think" in str(e).lower():
                self.think_supported = False
                payload.pop("think", None)
                res = self._req("/api/chat", payload)
            else:
                raise
        latency = time.perf_counter() - t0
        msg = res.get("message", {})
        return {
            "content": msg.get("content", ""),
            "thinking": msg.get("thinking", "") or "",
            "latency": latency,
            "tokens_in": res.get("prompt_eval_count", 0) or 0,
            "tokens_out": res.get("eval_count", 0) or 0,
            "truncated": res.get("done_reason") == "length",
        }
