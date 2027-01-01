import unittest
from unittest.mock import Mock, patch

import requests

from app import agent


class CkanDiscoverySecurityTests(unittest.TestCase):
    def test_rejects_loopback_address_before_requesting_it(self):
        with patch("app.agent.requests.Session") as session_factory:
            with self.assertRaises(ValueError):
                agent.discover_ckan("http://127.0.0.1")

        session_factory.assert_not_called()

    @patch("app.agent.socket.getaddrinfo")
    def test_rejects_hostname_resolving_to_private_address(self, getaddrinfo):
        getaddrinfo.return_value = [
            (agent.socket.AF_INET, agent.socket.SOCK_STREAM, 6, "", ("10.0.0.4", 443))
        ]

        with patch("app.agent.requests.Session") as session_factory:
            with self.assertRaises(ValueError):
                agent.discover_ckan("https://ckan.example")

        session_factory.assert_not_called()

    @patch("app.agent.finish_run")
    @patch("app.agent.register_source", return_value=7)
    @patch("app.agent.start_run", return_value=41)
    @patch("app.agent.socket.getaddrinfo")
    @patch("app.agent.requests.Session")
    def test_public_ckan_request_disables_proxies_and_redirects(
        self, session_factory, getaddrinfo, start_run, register_source, finish_run
    ):
        getaddrinfo.return_value = [
            (agent.socket.AF_INET, agent.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        session = session_factory.return_value.__enter__.return_value
        response = Mock(is_redirect=False)
        response.json.return_value = {
            "success": True,
            "result": {"results": []},
        }
        session.get.return_value = response

        result = agent.discover_ckan("https://ckan.example")

        self.assertEqual(result["discovered"], 0)
        self.assertFalse(session.trust_env)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
        self.assertIn("93.184.216.34", session.get.call_args.args[0])
        self.assertEqual(
            session.get.call_args.kwargs["headers"]["Host"],
            "ckan.example",
        )
        adapter = session.mount.call_args.args[1]
        self.assertEqual(
            adapter.poolmanager.connection_pool_kw["server_hostname"],
            "ckan.example",
        )
        finish_run.assert_called_once()

    @patch("app.agent.fail_run")
    @patch("app.agent.register_source", return_value=7)
    @patch("app.agent.start_run", return_value=41)
    @patch("app.agent.socket.getaddrinfo")
    @patch("app.agent.requests.Session")
    def test_rejects_redirect_from_public_ckan_server(
        self, session_factory, getaddrinfo, start_run, register_source, fail_run
    ):
        getaddrinfo.return_value = [
            (agent.socket.AF_INET, agent.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ]
        session = session_factory.return_value.__enter__.return_value
        session.get.return_value = Mock(is_redirect=True)

        with self.assertRaises(requests.exceptions.TooManyRedirects):
            agent.discover_ckan("https://ckan.example")

        fail_run.assert_called_once()
