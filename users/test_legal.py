from unittest.mock import patch

from django.test import SimpleTestCase


class LegalPagesTests(SimpleTestCase):
    def test_pages_are_public_html_and_describe_real_google_data(self):
        for url, marker in (("/privacy/", "sub"), ("/terms/", "Google")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/html", response["Content-Type"])
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            text = response.content.decode()
            self.assertIn(marker, text)
            self.assertNotIn("<script", text)

    def test_privacy_states_what_is_stored_and_how_to_delete(self):
        text = self.client.get("/privacy/").content.decode()
        for phrase in ("не сохраняем", "Расшифровать", "удаление аккаунта", "openid"):
            self.assertIn(phrase, text)

    def test_privacy_describes_ai_data_actually_stored(self):
        text = self.client.get("/privacy/").content.decode()
        for phrase in ("Память о клиенте", "Журнал действий ИИ", "Учёт расходов ИИ", "только язык и краткость", "вымышленные сценарии", "1 января 2027"):
            self.assertIn(phrase, text)

    def test_privacy_describes_analyst_access_limits(self):
        text = self.client.get("/privacy/").content.decode()
        for phrase in ("ИИ-аналитик для сотрудников", "только читает", "не удаляет и не изменяет", "явному", "без паролей", "только свои"):
            self.assertIn(phrase, text)

    def test_contact_comes_from_environment_and_is_escaped(self):
        with patch.dict("os.environ", {"LEGAL_CONTACT_EMAIL": 'help@example.org"><b>'}):
            text = self.client.get("/privacy/").content.decode()
        self.assertNotIn('"><b>', text)
        self.assertNotIn("Черновик", text)
        self.assertIn("mailto:help@example.org", text)

    def test_missing_contact_shows_draft_notice(self):
        with patch.dict("os.environ", {"LEGAL_CONTACT_EMAIL": ""}):
            self.assertIn("Черновик", self.client.get("/terms/").content.decode())

    def test_only_get_allowed(self):
        self.assertEqual(self.client.post("/privacy/").status_code, 405)
