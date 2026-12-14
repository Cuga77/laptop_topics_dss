import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.domain.model import CriteriaWeights, Laptop, User
from src.domain.topsis import compute_pareto_mask, rank_laptops_topsis
from src.entrypoints.fastapi_app import create_app


class TopsisAndParetoDomainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cheap = Laptop("Budget", "BrandA", 50.0, 6000, 8, 256, 7.0, 1.8, 6.5)
        self.powerful = Laptop("Pro", "BrandB", 200.0, 15000, 32, 1024, 12.0, 1.4, 9.5)
        self.balanced = Laptop("Mid", "BrandC", 100.0, 10000, 16, 512, 10.0, 1.3, 8.5)
        # Строго доминируемый ноутбук: дороже и хуже по всем параметрам, чем balanced
        self.dominated = Laptop("Dominated", "BrandD", 140.0, 8000, 8, 256, 7.0, 1.9, 7.0)

    def test_weights_are_normalized_to_one(self) -> None:
        w = CriteriaWeights({"price": 30, "cpu_score": 20, "ram_gb": 50})
        self.assertAlmostEqual(sum(w.as_vector()), 1.0, places=6)
        self.assertAlmostEqual(w.values["price"], 0.3, places=6)

    def test_cost_criterion_prefers_cheapest_when_price_dominates(self) -> None:
        w = CriteriaWeights({"price": 1.0})
        result = rank_laptops_topsis([self.cheap, self.powerful, self.balanced], w)
        self.assertEqual(result.items[0].laptop.name, "Budget")
        self.assertEqual(result.items[-1].laptop.name, "Pro")

    def test_pareto_mask_identifies_dominated_and_duplicates(self) -> None:
        self.assertEqual(compute_pareto_mask([]), [])
        self.assertEqual(compute_pareto_mask([self.balanced]), [True])

        clone = Laptop("Mid Clone", "BrandC", 100.0, 10000, 16, 512, 10.0, 1.3, 8.5)
        mask = compute_pareto_mask([self.balanced, clone, self.dominated, self.powerful])
        self.assertEqual(mask, [True, True, False, True])

    def test_user_domain_validation(self) -> None:
        with self.assertRaises(ValueError):
            User(username="bad user", display_name="Test", role="user")
        with self.assertRaises(ValueError):
            User(
                username="valid",
                display_name="Test",
                role="superadmin",  # type: ignore[arg-type]
            )


class FastApiV4IntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test_v4.db"
        self.app = create_app(database_url=f"sqlite:///{db_path}")
        self.client = TestClient(self.app)

        users = self.client.get("/api/users").json()
        self.admin = next(u for u in users if u["role"] == "admin")
        self.regular = next(u for u in users if u["role"] == "user")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_seeded_20_laptops_and_users(self) -> None:
        res_ui = self.client.get("/")
        self.assertEqual(res_ui.status_code, 200)
        self.assertIn("Парето", res_ui.text)

        laptops = self.client.get("/api/laptops").json()
        self.assertEqual(len(laptops), 20)

        users = self.client.get("/api/users").json()
        self.assertEqual(len(users), 4)

    def test_login_and_fractional_preferences_ranking(self) -> None:
        res_login = self.client.post("/api/auth/login", json={"username": "ilya"})
        self.assertEqual(res_login.status_code, 200)
        ilya = res_login.json()

        # Задаём дробные веса и проверяем, что при weights=None берутся точные значения из БД
        res_pref = self.client.put(
            f"/api/users/{ilya['id']}/preferences",
            headers={"X-User-Id": str(ilya["id"])},
            json={"weights": {"price": 87.5, "cpu_score": 12.0, "ram_gb": 0.5}},
        )
        self.assertEqual(res_pref.status_code, 200)
        self.assertAlmostEqual(res_pref.json()["weights"]["price"], 0.875, places=4)
        self.assertAlmostEqual(res_pref.json()["weights"]["ram_gb"], 0.005, places=4)

        res_rank = self.client.post(
            "/api/rank",
            headers={"X-User-Id": str(ilya["id"])},
            json={"weights": None},
        )
        self.assertEqual(res_rank.status_code, 200)
        data = res_rank.json()
        self.assertEqual(data["username"], "ilya")
        self.assertGreater(data["pareto_count"], 0)
        self.assertAlmostEqual(data["normalized_weights"]["price"], 0.875, places=4)
        self.assertAlmostEqual(data["normalized_weights"]["ram_gb"], 0.005, places=4)

    def test_rbac_permissions_and_full_crud(self) -> None:
        laptop_payload = {
            "name": "Test Ultrabook 2026",
            "brand": "TestBrand",
            "price": 99.0,
            "cpu_score": 13500,
            "ram_gb": 16,
            "ssd_gb": 512,
            "battery_hours": 14.0,
            "weight_kg": 1.15,
            "screen_score": 9.0,
            "notes": "Test",
        }

        # Обычный пользователь не может добавлять и обновлять ноутбук -> 403
        res_forbidden = self.client.post(
            "/api/laptops",
            headers={"X-User-Id": str(self.regular["id"])},
            json=laptop_payload,
        )
        self.assertEqual(res_forbidden.status_code, 403)

        # Администратор добавляет, обновляет (PUT) и удаляет ноутбук
        res_add = self.client.post(
            "/api/laptops",
            headers={"X-User-Id": str(self.admin["id"])},
            json=laptop_payload,
        )
        self.assertEqual(res_add.status_code, 201)
        new_id = res_add.json()["id"]

        res_put_forbidden = self.client.put(
            f"/api/laptops/{new_id}",
            headers={"X-User-Id": str(self.regular["id"])},
            json={**laptop_payload, "price": 95.0},
        )
        self.assertEqual(res_put_forbidden.status_code, 403)

        res_put_ok = self.client.put(
            f"/api/laptops/{new_id}",
            headers={"X-User-Id": str(self.admin["id"])},
            json={**laptop_payload, "name": "Test Ultrabook 2026 Pro", "price": 105.0},
        )
        self.assertEqual(res_put_ok.status_code, 200)
        self.assertEqual(res_put_ok.json()["name"], "Test Ultrabook 2026 Pro")
        self.assertEqual(res_put_ok.json()["price"], 105.0)

        res_del = self.client.delete(
            f"/api/laptops/{new_id}",
            headers={"X-User-Id": str(self.admin["id"])},
        )
        self.assertEqual(res_del.status_code, 200)

        # Обычный пользователь не может создавать других пользователей -> 403
        res_u_forbidden = self.client.post(
            "/api/users",
            headers={"X-User-Id": str(self.regular["id"])},
            json={"username": "hacker", "display_name": "H", "role": "admin"},
        )
        self.assertEqual(res_u_forbidden.status_code, 403)

        # Администратор создаёт, обновляет роль (PUT) и удаляет пользователя
        res_u_ok = self.client.post(
            "/api/users",
            headers={"X-User-Id": str(self.admin["id"])},
            json={"username": "tester", "display_name": "Tester", "role": "user"},
        )
        self.assertEqual(res_u_ok.status_code, 201)
        tester_id = res_u_ok.json()["id"]

        res_u_put = self.client.put(
            f"/api/users/{tester_id}",
            headers={"X-User-Id": str(self.admin["id"])},
            json={"display_name": "Tester Updated", "role": "admin"},
        )
        self.assertEqual(res_u_put.status_code, 200)
        self.assertEqual(res_u_put.json()["role"], "admin")

        res_u_del = self.client.delete(
            f"/api/users/{tester_id}",
            headers={"X-User-Id": str(self.admin["id"])},
        )
        self.assertEqual(res_u_del.status_code, 200)

        # Нельзя снять роль admin с последнего администратора или удалить его -> 400
        res_demote_last = self.client.put(
            f"/api/users/{self.admin['id']}",
            headers={"X-User-Id": str(self.admin["id"])},
            json={"display_name": "Demoted", "role": "user"},
        )
        self.assertEqual(res_demote_last.status_code, 400)

        res_self_del = self.client.delete(
            f"/api/users/{self.admin['id']}",
            headers={"X-User-Id": str(self.admin["id"])},
        )
        self.assertEqual(res_self_del.status_code, 400)

        # Проверяем, что события аудита сохранились в БД в транзакции команды
        events = self.client.get("/api/events").json()
        event_types = {ev["event_type"] for ev in events}
        self.assertIn("LaptopUpdated", event_types)
        self.assertIn("UserUpdated", event_types)
        self.assertIn("UserDeleted", event_types)


if __name__ == "__main__":
    unittest.main()
