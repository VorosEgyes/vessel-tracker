"""Synthetic API load; the caller must supply an isolated seeded instance."""

import json
import math
import os
from contextlib import contextmanager
from pathlib import Path

import gevent
from gevent.event import Event
from locust import HttpUser, between, events, task

VESSEL_ID = int(os.environ["PERF_VESSEL_ID"])
NAMES = (
    ("moving_true", "moving_false")
    if os.environ.get("PERF_MOVING") == "1"
    else (
        "catalog",
        "catalog_identifier",
        "catalog_destination",
        "catalog_filtered",
        "catalog_literal",
        "detail",
        "search",
        "search_literal",
    )
)
samples = {name: [] for name in NAMES}
interrupted = dict.fromkeys(NAMES, 0)
pending = dict.fromkeys(NAMES, 0)
recorded = set()
load_complete = Event()


@events.spawning_complete.add_listener
def finish_load_after_sampling(**_kwargs):
    if "PERF_READY_PATH" in os.environ:
        Path(os.environ["PERF_READY_PATH"]).write_text("ready", encoding="utf-8")

    def finish():
        load_complete.set()
        if "PERF_FINISHED_PATH" in os.environ:
            Path(os.environ["PERF_FINISHED_PATH"]).write_text("finished", encoding="utf-8")

    gevent.spawn_later(int(os.environ["PERF_LOAD_SECONDS"]), finish)


@contextmanager
def tracked(name):
    pending[name] += 1
    token = object()
    try:
        yield token
    finally:
        pending[name] -= 1
        if token not in recorded:
            interrupted[name] += 1
        recorded.discard(token)


@events.request.add_listener
def record_sample(request_type, name, response_time, context, **_kwargs):
    if request_type == "GET" and name in samples:
        samples[name].append(response_time)
        recorded.add(context["perf_token"])


@events.test_stop.add_listener
def write_final_stats(environment, **_kwargs):
    results = {}
    for name in NAMES:
        entry = environment.stats.get(name, "GET")
        timings = sorted(samples[name])
        results[name] = {
            "count": entry.num_requests,
            "failures": entry.num_failures,
            "interrupted": interrupted[name] + pending[name],
            "sample_count": len(timings),
            "p95": timings[math.ceil(0.95 * len(timings)) - 1] if timings else None,
        }
    Path(os.environ["PERF_STATS_PATH"]).write_text(json.dumps(results), encoding="utf-8")


class CatalogUser(HttpUser):
    wait_time = between(0.05, 0.1)

    def on_start(self):
        self.client.trust_env = False

    @task
    def catalog(self):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("catalog") as token,
            self.client.get(
                "/api/v1/vessels?area=duna&per_page=50",
                name="catalog",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok and len(response.json().get("data", [])) != 50:
                response.failure("Catalogue did not return 50 vessels")

    def filtered_catalog(self, name, query):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked(name) as token,
            self.client.get(
                "/api/v1/vessels",
                params={"area": "duna", "q": query},
                name=name,
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok:
                data = response.json().get("data", [])
                if len(data) != 1 or data[0].get("id") != VESSEL_ID:
                    response.failure("Catalogue search did not return the seeded vessel")

    @task
    def catalog_identifier(self):
        self.filtered_catalog("catalog_identifier", "PERF-REG-1")

    @task
    def catalog_destination(self):
        self.filtered_catalog("catalog_destination", "zzq9z")

    @task
    def catalog_literal(self):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("catalog_literal") as token,
            self.client.get(
                "/api/v1/vessels?area=duna&q=absent%25",
                name="catalog_literal",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok and response.json().get("data") != []:
                response.failure("Literal catalogue search returned unexpected vessels")

    @task
    def catalog_filtered(self):
        """**A SZURT KATALOGUS** (az R1-es szurokkel: a `status`) ->
        **a balatoni utaskapacitas-szuro NINCS a nyilvános feluleten**
        (a `funkcio-leiras` §3.1) -> **a forgatokonyv az R1-es
        szuroket mieri**.
        """
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("catalog_filtered") as token,
            self.client.get(
                "/api/v1/vessels?area=duna&status=active&sort=name&order=asc&per_page=50",
                name="catalog_filtered",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok:
                body = response.json()
                data = body.get("data", [])
                if len(data) != 50 or any(item.get("status") != "active" for item in data):
                    response.failure("Filtered catalogue did not return the expected vessels")

    @task
    def detail(self):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("detail") as token,
            self.client.get(
                f"/api/v1/vessels/{VESSEL_ID}",
                name="detail",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok:
                data = response.json().get("data", {})
                if data.get("id") != VESSEL_ID or not {
                    "waterway",
                    "river_km",
                    "section",
                }.issubset({part["kind"] for part in data.get("location_parts", [])}):
                    response.failure("Detail did not return the seeded vessel and location")

    @task
    def search(self):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("search") as token,
            self.client.get(
                "/api/v1/search?q=perf%20vessel&area=duna",
                name="search",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok and not response.json().get("data"):
                response.failure("Search did not return seeded vessels")

    @task
    def search_literal(self):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        with (
            tracked("search_literal") as token,
            self.client.get(
                "/api/v1/search?q=absent%25&area=duna",
                name="search_literal",
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok and response.json().get("data") != []:
                response.failure("Literal search returned unexpected vessels")


class MovingUser(HttpUser):
    wait_time = between(0.05, 0.1)

    def on_start(self):
        self.client.trust_env = False

    def filtered_catalog(self, moving):
        if load_complete.is_set():
            gevent.sleep(0.1)
            return
        name = f"moving_{str(moving).lower()}"
        with (
            tracked(name) as token,
            self.client.get(
                f"/api/v1/vessels?area=duna&per_page=50&moving={str(moving).lower()}",
                name=name,
                catch_response=True,
                timeout=5,
                context={"perf_token": token},
            ) as response,
        ):
            if response.ok:
                body = response.json()
                data = body.get("data", [])
                if (
                    len(data) != 50
                    or body.get("meta", {}).get("total") != (75 if moving else 225)
                    or any(
                        (int(item["slug"].removeprefix("perf-vessel-")) % 4 == 0) != moving
                        for item in data
                    )
                ):
                    response.failure("Movement filter did not return the expected seeded vessels")

    @task
    def moving_true(self):
        self.filtered_catalog(True)

    @task
    def moving_false(self):
        self.filtered_catalog(False)
