"""End-to-end API and UI verification tests for FAXX (SRS-complete)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.parse import quote

import requests

PROJECT_DIR = Path(__file__).resolve().parent.parent
BASE_URL = "http://127.0.0.1:8011"


class FaxxServerTests(unittest.TestCase):
    """Start uvicorn on an isolated port and test all FAXX endpoints and SRS modules."""

    proc: subprocess.Popen | None = None

    @classmethod
    def setUpClass(cls) -> None:
        test_db = PROJECT_DIR / "test_faxx.db"
        if test_db.exists():
            test_db.unlink()
        test_uploads = PROJECT_DIR / "test_uploads"
        if test_uploads.exists():
            shutil.rmtree(test_uploads, ignore_errors=True)

        env = {
            **os.environ,
            "ADMIN_PASSCODE": "",
            "MONGODB_URI": "mongodb+srv://<playzonex007_db_user>:<ChXT8nqVQSZRPINP>@cluster0.ze31ygs.mongodb.net/",
            "DB_PATH": str(test_db),
            "UPLOAD_DIR": str(test_uploads),
        }
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8011"],
            cwd=str(PROJECT_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for _ in range(35):
            try:
                r = requests.get(f"{BASE_URL}/api/health", timeout=1)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.3)
        raise RuntimeError("FAXX server failed to start within timeout.")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        test_db = PROJECT_DIR / "test_faxx.db"
        if test_db.exists():
            test_db.unlink()
        test_uploads = PROJECT_DIR / "test_uploads"
        if test_uploads.exists():
            shutil.rmtree(test_uploads, ignore_errors=True)

    def test_api_root_health_and_cors(self) -> None:
        root = requests.get(f"{BASE_URL}/", timeout=5)
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json()["service"], "FAXX API")

        health_resp = requests.get(
            f"{BASE_URL}/api/health",
            headers={"Origin": "https://example.vercel.app"},
            timeout=5,
        )
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.headers.get("access-control-allow-origin"), "*")
        health = health_resp.json()
        self.assertEqual(health["status"], "ok")
        self.assertIn("absolute determination of truth", health["disclaimer"])

    def test_trending_all_four_verdicts_and_topics(self) -> None:
        resp = requests.get(f"{BASE_URL}/api/trending", timeout=5)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(len(data["checks"]), 6)
        self.assertGreaterEqual(len(data["topics"]), 5)
        self.assertTrue(all("why_trending" in t for t in data["topics"]))

        verdicts_present = {c["overall_verdict"] for c in data["checks"]}
        self.assertTrue({"Correct", "Partially Correct", "Incorrect", "Unverified"}.issubset(verdicts_present))

        unverified = requests.get(f"{BASE_URL}/api/trending?verdict=Unverified", timeout=5).json()
        self.assertGreaterEqual(len(unverified["checks"]), 1)
        self.assertTrue(all(c["overall_verdict"] == "Unverified" for c in unverified["checks"]))

    def test_cached_demo_lookup_and_srs_fields(self) -> None:
        resp = requests.post(
            f"{BASE_URL}/api/check",
            json={"url": "https://www.youtube.com/shorts/demo-usb-charge"},
            timeout=5,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["cached"])
        self.assertEqual(data["overall_verdict"], "Correct")
        self.assertIn(data["evidence_strength"], {"High", "Medium-High", "Medium", "Low"})
        self.assertGreaterEqual(data["context_score"], 0)
        self.assertIn("disclaimer", data)
        self.assertGreater(len(data["sources"]), 0)

    def test_ssrf_url_rejected(self) -> None:
        resp = requests.post(
            f"{BASE_URL}/api/check",
            json={"url": "http://127.0.0.1:8000/admin"},
            timeout=5,
        )
        self.assertEqual(resp.status_code, 400)

    def test_prediction_classified_as_unverified(self) -> None:
        resp = requests.post(
            f"{BASE_URL}/api/check",
            json={
                "url": "https://www.youtube.com/shorts/test-prediction-2030",
                "manual_transcript": "I predict flying quantum cars will replace all trains by 2035!",
            },
            timeout=10,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["overall_verdict"], "Unverified")
        self.assertEqual(data["claims"][0]["statement_type"], "PREDICTION")

    def test_upload_video_fallback_caption_and_mp4(self) -> None:
        srt_payload = (
            "1\n00:00:08,000 --> 00:00:14,000\n"
            "Secret trick doctors hate: drinking alkaline lemon water cures cancer overnight!\n"
        ).encode("utf-8")

        resp = requests.post(
            f"{BASE_URL}/api/upload-video",
            headers={
                "Content-Type": "text/plain",
                "X-Filename": "demo_clip.srt",
                "X-Title": quote("Uploaded Alkaline Myth Clip"),
            },
            data=srt_payload,
            timeout=10,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["input_method"], "upload")
        self.assertEqual(data["overall_verdict"], "Incorrect")
        self.assertEqual(data["claims"][0]["timestamp_label"], "0:08")
        self.assertIn(data["claim_severity"], {"High", "Critical"})

        # Also test binary MP4 upload with manual spoken note fallback
        resp2 = requests.post(
            f"{BASE_URL}/api/upload-video",
            headers={
                "Content-Type": "video/mp4",
                "X-Filename": "clip_sample.mp4",
                "X-Manual-Transcript": quote("Every UPI transfer always loses 1.1% fee for all users."),
            },
            data=b"\x00\x00\x00\x18ftypmp42",
            timeout=10,
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["input_method"], "upload")

    def test_user_auth_history_and_admin_workflow(self) -> None:
        # Register & login
        reg = requests.post(
            f"{BASE_URL}/api/auth/register",
            json={"name": "Aarav Tester", "email": "aarav@faxx.test", "password": "password123"},
            timeout=5,
        )
        self.assertEqual(reg.status_code, 200)
        token = reg.json()["token"]
        auth_h = {"Authorization": f"Bearer {token}"}

        # Submit check as authenticated user
        chk = requests.post(
            f"{BASE_URL}/api/check",
            headers=auth_h,
            json={
                "url": "https://www.instagram.com/reel/test-user-history",
                "manual_transcript": "Secret trick: miracle tea melts belly fat overnight!",
            },
            timeout=10,
        )
        self.assertEqual(chk.status_code, 200)
        check_id = chk.json()["id"]

        hist = requests.get(f"{BASE_URL}/api/history", headers=auth_h, timeout=5).json()
        self.assertTrue(hist["scoped_to_user"])
        self.assertTrue(any(item["id"] == check_id for item in hist["checks"]))

        # Dispute check
        dispute = requests.post(
            f"{BASE_URL}/api/checks/{check_id}/dispute",
            json={"reason": "Testing admin dispute resolution flow."},
            timeout=5,
        )
        self.assertEqual(dispute.status_code, 200)
        self.assertEqual(dispute.json()["dispute_count"], 1)

        # Admin dashboard & moderation actions
        dash = requests.get(f"{BASE_URL}/api/admin/dashboard", timeout=5)
        self.assertEqual(dash.status_code, 200)
        dash_data = dash.json()
        self.assertGreaterEqual(dash_data["stats"]["total_videos"], 6)
        self.assertGreaterEqual(len(dash_data["trusted_sources"]), 10)
        self.assertGreaterEqual(len(dash_data["disputes"]), 1)

        # Add trusted source
        src_add = requests.post(
            f"{BASE_URL}/api/admin/sources",
            json={"domain": "icmr.gov.in", "name": "ICMR India", "tier": 1, "source_type": "Official / Gov", "status": "trusted"},
            timeout=5,
        )
        self.assertEqual(src_add.status_code, 200)
        src_id = src_add.json()["id"]

        src_del = requests.delete(f"{BASE_URL}/api/admin/sources/{src_id}", timeout=5)
        self.assertEqual(src_del.status_code, 200)

        # Resolve dispute & delete test check
        dispute_id = dash_data["disputes"][0]["id"]
        res = requests.post(
            f"{BASE_URL}/api/admin/disputes/{dispute_id}/resolve",
            json={"status": "resolved", "admin_note": "Verified by admin"},
            timeout=5,
        )
        self.assertEqual(res.status_code, 200)

        override = requests.patch(
            f"{BASE_URL}/api/admin/checks/{check_id}",
            json={"overall_verdict": "Incorrect", "flagged_for_review": False},
            timeout=5,
        )
        self.assertEqual(override.status_code, 200)
        self.assertFalse(override.json()["flagged_for_review"])

        removed = requests.delete(f"{BASE_URL}/api/admin/checks/{check_id}", timeout=5)
        self.assertEqual(removed.status_code, 200)


class _InMemoryCollection:
    """Minimal PyMongo collection stub for isolated unit testing."""

    def __init__(self) -> None:
        self.docs: list[dict] = []

    def create_index(self, *_args, **_kwargs) -> None:
        return None

    def find_one(self, query: dict, projection: dict | None = None) -> dict | None:
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                if not projection:
                    return dict(doc)
                if any(val == 0 for val in projection.values()):
                    excluded = {k for k, val in projection.items() if val == 0}
                    return {k: v for k, v in doc.items() if k not in excluded}
                included = {k for k, val in projection.items() if val == 1}
                return {k: v for k, v in doc.items() if k in included}
        return None

    def insert_one(self, doc: dict) -> None:
        item = dict(doc)
        item.setdefault("_id", f"obj_{len(self.docs)}")
        self.docs.append(item)

    def count_documents(self, query: dict) -> int:
        return sum(1 for doc in self.docs if all(doc.get(k) == v for k, v in query.items()))


class MongoAuthAndAdminProtectionTests(unittest.TestCase):
    """Verify MongoDB user sign-in/registration and Admin Passcode enforcement."""

    def test_mongo_auth_register_login_and_token_lookup(self) -> None:
        from app.database import _hash_password, _verify_password
        from app.services.mongo_auth import (
            count_users_mongo,
            get_user_by_token_mongo,
            login_user_mongo,
            register_user_mongo,
        )

        fake_db = {
            "users": _InMemoryCollection(),
            "user_sessions": _InMemoryCollection(),
        }

        created = register_user_mongo("Alex", "Alex@Example.com", "secret123", _hash_password, db=fake_db)
        self.assertEqual(created["email"], "alex@example.com")
        self.assertTrue(created["token"])
        self.assertEqual(count_users_mongo(db=fake_db), 1)

        with self.assertRaises(ValueError):
            register_user_mongo("Alex2", "alex@example.com", "secret123", _hash_password, db=fake_db)

        self.assertIsNone(login_user_mongo("alex@example.com", "wrongpass", _verify_password, db=fake_db))
        logged_in = login_user_mongo("alex@example.com", "secret123", _verify_password, db=fake_db)
        self.assertIsNotNone(logged_in)

        profile = get_user_by_token_mongo(logged_in["token"], db=fake_db)
        self.assertIsNotNone(profile)
        self.assertEqual(profile["email"], "alex@example.com")
        self.assertNotIn("password_hash", profile)

    def test_admin_passcode_protection_enforced(self) -> None:
        test_db = PROJECT_DIR / "test_admin_lock.db"
        if test_db.exists():
            test_db.unlink()
        env = {
            **os.environ,
            "ADMIN_PASSCODE": "Spyderop@6969",
            "MONGODB_URI": "mongodb+srv://<playzonex007_db_user>:<ChXT8nqVQSZRPINP>@cluster0.ze31ygs.mongodb.net/",
            "DB_PATH": str(test_db),
        }
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8012"],
            cwd=str(PROJECT_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            url = "http://127.0.0.1:8012"
            for _ in range(35):
                try:
                    if requests.get(f"{url}/api/health", timeout=1).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.3)

            health = requests.get(f"{url}/api/health", timeout=5).json()
            self.assertTrue(health["admin_protected"])

            no_pass = requests.get(f"{url}/api/admin/dashboard", timeout=5)
            self.assertEqual(no_pass.status_code, 403)

            wrong_pass = requests.get(f"{url}/api/admin/dashboard", headers={"X-Admin-Passcode": "wrong"}, timeout=5)
            self.assertEqual(wrong_pass.status_code, 403)

            ok_pass = requests.get(
                f"{url}/api/admin/dashboard",
                headers={"X-Admin-Passcode": "Spyderop@6969"},
                timeout=5,
            )
            self.assertEqual(ok_pass.status_code, 200)
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            if test_db.exists():
                test_db.unlink()


if __name__ == "__main__":
    unittest.main(verbosity=2)
