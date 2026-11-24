import json
import os
import random
import time
from pathlib import Path

from gevent.lock import Semaphore
from locust import HttpUser, between, task

random.seed(int(os.environ.get("LOCUST_RANDOM_SEED", "20261123")))

state = json.loads(Path(os.environ["LOADTEST_STATE"]).read_text())
profiles: list[dict[str, int | str]] = state["profiles"]
restaurants: list[dict[str, int | str]] = state["restaurants"]
run_token: str = state["run_token"]

_assignment_lock = Semaphore()
_assigned = 0


class FoodGramUser(HttpUser):
    wait_time = between(0.2, 0.5)

    def on_start(self) -> None:
        global _assigned
        with _assignment_lock:
            self.profile = profiles[_assigned % len(profiles)]
            self.index = _assigned
            _assigned += 1
        self.reviewed = False
        self.created_account = False
        self.target = restaurants[self.index % len(restaurants)]

    @task(4)
    def identify_user(self) -> None:
        self.client.get(
            f"/users/by-username/{self.profile['username']}", name="identify user"
        )

    @task(3)
    def read_feed(self) -> None:
        self.client.get(f"/users/{self.profile['id']}/feed", name="read feed")

    @task(4)
    def read_recommendations(self) -> None:
        self.client.get(
            f"/recommendations?user_id={self.profile['id']}",
            name="read recommendations",
        )

    @task(3)
    def like_restaurant(self) -> None:
        with self.client.post(
            f"/restaurants/{self.target['id']}/like",
            json={"user_id": self.profile["id"]},
            name="like restaurant",
            catch_response=True,
        ) as response:
            if response.status_code not in {200, 201}:
                response.failure(f"status inesperado: {response.status_code}")

    @task(2)
    def follow_user(self) -> None:
        followee = profiles[(self.index + 1) % len(profiles)]
        with self.client.post(
            "/follow",
            json={"follower_id": self.profile["id"], "followee_id": followee["id"]},
            name="follow user",
            catch_response=True,
        ) as response:
            if response.status_code not in {200, 201}:
                response.failure(f"status inesperado: {response.status_code}")

    @task(1)
    def create_and_identify_user(self) -> None:
        if self.created_account:
            return
        username = f"mvp_{run_token}_{self.index}"
        with self.client.post(
            "/users",
            json={
                "username": username,
                "email": f"{username}@test.com",
                "display_name": f"MVP {self.index}",
            },
            name="create user",
            catch_response=True,
        ) as response:
            if response.status_code == 201:
                self.created_account = True
            else:
                response.failure(f"status inesperado: {response.status_code}")

    @task(1)
    def create_review_once(self) -> None:
        if self.reviewed:
            return
        rating = random.choice([3, 4, 5])
        with self.client.post(
            "/reviews",
            json={
                "user_id": self.profile["id"],
                "restaurant_id": self.target["id"],
                "rating": rating,
                "text": f"Carga {int(time.time())}",
            },
            name="create review",
            catch_response=True,
        ) as response:
            if response.status_code == 201:
                self.reviewed = True
            else:
                response.failure(f"status inesperado: {response.status_code}")
