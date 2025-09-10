import unittest
from unittest.mock import patch, MagicMock

# Stubs para dependências opcionais
import sys, types, os
if 'dotenv' not in sys.modules:
    dotenv_stub = types.ModuleType('dotenv')
    def load_dotenv(*args, **kwargs):
        return None
    dotenv_stub.load_dotenv = load_dotenv
    sys.modules['dotenv'] = dotenv_stub

if 'requests' not in sys.modules:
    requests_stub = types.ModuleType('requests')
    def _post_stub(*args, **kwargs):
        raise AssertionError("requests.post deve ser mockado no teste")
    requests_stub.post = _post_stub
    sys.modules['requests'] = requests_stub

# Garante variáveis necessárias no ambiente
os.environ.setdefault('ZAPI_INSTANCE_ID', '3E63E118660030AA7BC42A0F6D289E3A')
# Usa o token e secret reais do .env para compatibilidade com logs/mascaração
os.environ.setdefault('ZAPI_CLIENT_TOKEN', '5A8BAF20B748D6EACA230447')
os.environ.setdefault('ZAPI_CLIENT_SECRET', 'F234c661b373f492bab509e77964fe271')

from app.config import settings
from app.services.zapi_service import send_text_message


class TestZapiService(unittest.TestCase):
    def setUp(self):
        # Garantir que variáveis de ambiente de teste estão carregadas
        self.instance_id = settings.ZAPI_INSTANCE_ID
        self.client_token = settings.ZAPI_CLIENT_TOKEN
        self.client_secret = settings.ZAPI_CLIENT_SECRET
        self.base_url = settings.ZAPI_API_URL
        self.phone = "559183516957"
        self.message = "Mensagem de teste"

    @patch("app.services.zapi_service.requests.post")
    def test_send_text_message_success(self, mock_post):
        # Simula resposta OK da primeira tentativa
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.status_code = 200
        mock_resp.text = '{"messageId": "abc123"}'
        mock_resp.json.return_value = {"messageId": "abc123"}
        mock_post.return_value = mock_resp

        result = send_text_message(self.phone, self.message)

        # Verifica retorno
        self.assertIsInstance(result, dict)
        self.assertIn("messageId", result)

        # Verifica chamada do requests.post
        expected_url = f"{self.base_url}/message/send-message-text"
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], expected_url)
        self.assertIn("headers", kwargs)
        self.assertIn("json", kwargs)

        # Verifica headers
        headers = kwargs["headers"]
        self.assertEqual(headers.get("Instance-Id"), self.instance_id)
        self.assertEqual(headers.get("Client-Token"), self.client_token)
        self.assertEqual(headers.get("Client-Secret"), self.client_secret)

        # Verifica payload
        payload = kwargs["json"]
        self.assertEqual(payload.get("phone"), self.phone)
        self.assertEqual(payload.get("message"), self.message)

    @patch("app.services.zapi_service.requests.post")
    def test_send_text_message_fallback_to_send_text(self, mock_post):
        # 1ª tentativa: ok com body error NOT_FOUND -> tenta próxima
        resp1 = MagicMock()
        resp1.ok = True
        resp1.status_code = 200
        resp1.text = '{"error":"NOT_FOUND"}'
        resp1.json.return_value = {"error": "NOT_FOUND"}
        # 2ª tentativa: sucesso
        resp2 = MagicMock()
        resp2.ok = True
        resp2.status_code = 200
        resp2.text = '{"messageId":"ok456"}'
        resp2.json.return_value = {"messageId": "ok456"}
        mock_post.side_effect = [resp1, resp2]

        result = send_text_message(self.phone, self.message)
        self.assertIsInstance(result, dict)
        self.assertIn("messageId", result)
        # Verifica que chamou 2 vezes com URLs esperadas
        urls = [call.args[0] for call in mock_post.call_args_list]
        self.assertEqual(urls[0], f"{self.base_url}/message/send-message-text")
        self.assertEqual(urls[1], f"{self.base_url}/message/send-text")

    @patch("app.services.zapi_service.requests.post")
    def test_send_text_message_swap_headers_success(self, mock_post):
        # 1ª chamada: 403 (headers padrão)
        resp1 = MagicMock(); resp1.ok = False; resp1.status_code = 403; resp1.text = '{"error":"Client-Token not allowed"}'
        # 2ª chamada (swap): sucesso
        resp2 = MagicMock(); resp2.ok = True; resp2.status_code = 200; resp2.text = '{"messageId":"swapOK"}'; resp2.json.return_value = {"messageId":"swapOK"}
        mock_post.side_effect = [resp1, resp2]

        result = send_text_message(self.phone, self.message)
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("messageId"), "swapOK")
        # Deve ter chamado duas vezes o mesmo endpoint inicial
        self.assertEqual(len(mock_post.call_args_list), 2)
        first_call = mock_post.call_args_list[0]
        second_call = mock_post.call_args_list[1]
        # 1ª chamada com headers padrão
        hdr1 = first_call.kwargs.get("headers", {})
        self.assertEqual(hdr1.get("Client-Token"), self.client_token)
        self.assertEqual(hdr1.get("Client-Secret"), self.client_secret)
        # 2ª chamada com headers trocados
        hdr2 = second_call.kwargs.get("headers", {})
        self.assertEqual(hdr2.get("Client-Token"), self.client_secret)
        self.assertEqual(hdr2.get("Client-Secret"), self.client_token)

    @patch("app.services.zapi_service.requests.post")
    def test_send_text_message_all_fail(self, mock_post):
        # Side effect dinâmico: 1ª = NOT_FOUND (200), 2ª = 404, 3ª = 403, demais = 400
        call_counter = {"n": 0}

        def dynamic_side_effect(*args, **kwargs):
            call_counter["n"] += 1
            if call_counter["n"] == 1:
                r = MagicMock(); r.ok = True; r.status_code = 200; r.text = '{"error":"NOT_FOUND"}'; r.json.return_value = {"error":"NOT_FOUND"}; return r
            if call_counter["n"] == 2:
                r = MagicMock(); r.ok = False; r.status_code = 404; r.text = 'Not Found'; return r
            if call_counter["n"] == 3:
                r = MagicMock(); r.ok = False; r.status_code = 403; r.text = '{"error":"forbidden"}'; return r
            # Para todas as demais tentativas
            r = MagicMock(); r.ok = False; r.status_code = 400; r.text = '{"error":"bad request"}'; return r

        mock_post.side_effect = dynamic_side_effect

        result = send_text_message(self.phone, self.message)
        self.assertIsNone(result)
        urls = [call.args[0] for call in mock_post.call_args_list]
        # Checa início da sequência
        self.assertGreaterEqual(len(urls), 4)
        self.assertEqual(urls[0], f"{self.base_url}/message/send-message-text")
        self.assertEqual(urls[1], f"{self.base_url}/message/send-text")
        # Checa que o último é o endpoint token send-text
        self.assertTrue(urls[-1].endswith(f"/token/{self.client_token}/send-text"))


if __name__ == "__main__":
    suite = unittest.TestLoader().loadTestsFromTestCase(TestZapiService)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    # Sair com código apropriado
    import sys
    sys.exit(0 if result.wasSuccessful() else 1)
